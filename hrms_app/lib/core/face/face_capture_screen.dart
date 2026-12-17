import 'dart:async';
import 'dart:typed_data';

import 'package:camera/camera.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:google_mlkit_face_detection/google_mlkit_face_detection.dart';
import 'package:material_ui/material_ui.dart';

/// What the capture screen returns (via `Navigator.pop`).
class FaceCaptureResult {
  const FaceCaptureResult({required this.jpeg, required this.liveness});

  /// One still photo of the face, sent to the server for matching / enrolment.
  final Uint8List jpeg;

  /// On-device evidence, recorded by the server with the punch.
  final Map<String, dynamic> liveness;
}

enum _Step { starting, center, blink, turn, straight, capturing, failed }

/// Front camera + Google ML Kit face detection, with a simple active liveness challenge:
/// look at the camera -> blink -> turn your head -> look straight again, then one photo is taken.
///
/// ML Kit's tracking id must stay the same through the whole challenge, so the face cannot be swapped
/// (e.g. a printed photo shown after a real blink). This stops casual spoofing; it is not certified
/// presentation-attack detection - a production build should use a licensed passive-liveness SDK (SOW AE-01).
class FaceCaptureScreen extends StatefulWidget {
  const FaceCaptureScreen({super.key, required this.title, this.timeout = const Duration(seconds: 40)});

  final String title;
  final Duration timeout;

  /// Opens the screen and returns the capture, or null if the user backed out.
  static Future<FaceCaptureResult?> open(BuildContext context, {required String title}) => Navigator.of(
    context,
  ).push<FaceCaptureResult>(MaterialPageRoute(builder: (_) => FaceCaptureScreen(title: title), fullscreenDialog: true));

  @override
  State<FaceCaptureScreen> createState() => _FaceCaptureScreenState();
}

class _FaceCaptureScreenState extends State<FaceCaptureScreen> {
  CameraController? _camera;
  final _detector = FaceDetector(
    options: FaceDetectorOptions(
      enableClassification: true, // eye-open probabilities (blink)
      enableTracking: true, // same face through the whole challenge
      minFaceSize: 0.2,
      performanceMode: FaceDetectorMode.fast,
    ),
  );

  _Step _step = _Step.starting;
  String _hint = 'Starting camera…';
  String? _error;
  bool _busy = false;
  bool _closed = false;
  int? _trackingId;
  bool _eyesWereClosed = false;
  // Blink detection works on the lowest eye-open score seen during the blink step, relative to the person's own
  // open-eye score: at a few analysed frames per second a quick blink is often between frames, so a single
  // "both eyes < 0.25" frame is not required.
  double? _openBaseline;
  double _minEyes = 1;
  DateTime? _startedAt;
  Timer? _timeout;

  @override
  void initState() {
    super.initState();
    SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]);
    _start();
  }

  @override
  void dispose() {
    _closed = true;
    _timeout?.cancel();
    final c = _camera;
    _camera = null;
    () async {
      try {
        if (c != null && c.value.isStreamingImages) await c.stopImageStream();
      } catch (_) {}
      await c?.dispose();
      await _detector.close();
    }();
    SystemChrome.setPreferredOrientations(DeviceOrientation.values);
    super.dispose();
  }

  Future<void> _start() async {
    setState(() {
      _step = _Step.starting;
      _error = null;
      _hint = 'Starting camera…';
      _trackingId = null;
      _eyesWereClosed = false;
    });
    try {
      var c = _camera;
      if (c == null) {
        final cams = await availableCameras();
        if (cams.isEmpty) throw CameraException('no_camera', 'No camera found on this device');
        final front = cams.firstWhere((d) => d.lensDirection == CameraLensDirection.front, orElse: () => cams.first);
        c = CameraController(
          front,
          ResolutionPreset.high, // 1280x720: sharper preview + photo; upload stays well under the 3 MB limit
          enableAudio: false,
          imageFormatGroup: defaultTargetPlatform == TargetPlatform.iOS
              ? ImageFormatGroup.bgra8888
              : ImageFormatGroup.nv21,
        );
        await c.initialize();
        if (_closed) {
          await c.dispose();
          return;
        }
        _camera = c;
      }
      _startedAt = DateTime.now();
      _timeout?.cancel();
      _timeout = Timer(widget.timeout, () => _fail('Time is up. Make sure your face is well lit and try again.'));
      await c.startImageStream(_onFrame);
      if (mounted) setState(() => _setStep(_Step.center));
    } on CameraException catch (e) {
      _fail(e.code == 'CameraAccessDenied' ? 'Camera permission is required' : (e.description ?? e.code));
    }
  }

  void _setStep(_Step s) {
    _step = s;
    _hint = switch (s) {
      _Step.center => 'Look straight at the camera',
      _Step.blink => 'Close your eyes for a moment, then open them',
      _Step.turn => 'Slowly turn your head to one side',
      _Step.straight => 'Now look straight again',
      _Step.capturing => 'Hold still…',
      _ => _hint,
    };
  }

  void _restartChallenge(String hint) {
    _trackingId = null;
    _eyesWereClosed = false;
    _openBaseline = null;
    _minEyes = 1;
    _setStep(_Step.center);
    _hint = hint;
  }

  Future<void> _onFrame(CameraImage image) async {
    if (_busy || _closed || _step.index >= _Step.capturing.index) return;
    final c = _camera;
    if (c == null) return;
    _busy = true;
    try {
      final input = _toInputImage(image, c.description);
      if (input == null) return;
      final faces = await _detector.processImage(input);
      if (_closed || !mounted || _step.index >= _Step.capturing.index) return;
      _evaluate(faces, input.metadata!);
    } catch (e) {
      debugPrint('face detection error: $e');
    } finally {
      _busy = false;
    }
  }

  void _evaluate(List<Face> faces, InputImageMetadata meta) {
    final before = (_step, _hint);
    if (faces.isEmpty) {
      if (_step != _Step.center) {
        _restartChallenge('Face lost - look at the camera');
      } else {
        _hint = 'Show your face in the oval';
      }
    } else if (faces.length > 1) {
      _restartChallenge('Only one person should be in the frame');
    } else {
      final f = faces.first;
      final rotated =
          meta.rotation == InputImageRotation.rotation90deg || meta.rotation == InputImageRotation.rotation270deg;
      final uprightWidth = rotated ? meta.size.height : meta.size.width;
      final sizeRatio = f.boundingBox.width / uprightWidth;
      final yaw = f.headEulerAngleY ?? 0;
      final left = f.leftEyeOpenProbability, right = f.rightEyeOpenProbability;
      final eyesOpen = left != null && right != null && left > 0.6 && right > 0.6;
      final eyesAvg = left != null && right != null ? (left + right) / 2 : null;

      if (_trackingId != null && f.trackingId != null && f.trackingId != _trackingId) {
        _restartChallenge('Face changed - start again');
      } else if (sizeRatio < 0.28) {
        _hint = 'Move closer to the camera';
      } else {
        switch (_step) {
          case _Step.center:
            if (yaw.abs() < 12 && eyesOpen) {
              _trackingId = f.trackingId;
              _openBaseline = eyesAvg;
              _minEyes = 1;
              _setStep(_Step.blink);
            } else {
              _hint = 'Look straight at the camera';
            }
          case _Step.blink:
            if (eyesAvg != null && eyesAvg < _minEyes) _minEyes = eyesAvg;
            final base = _openBaseline ?? 0.9;
            if (_minEyes < 0.3 || _minEyes < base * 0.5) _eyesWereClosed = true;
            if (_eyesWereClosed && eyesOpen) {
              _setStep(_Step.turn);
            } else if (_eyesWereClosed) {
              _hint = 'Now open your eyes';
            }
          case _Step.turn:
            if (yaw.abs() > 22) _setStep(_Step.straight);
          case _Step.straight:
            if (yaw.abs() < 10 && eyesOpen) {
              _setStep(_Step.capturing);
              unawaited(_capture());
            }
          default:
            break;
        }
      }
    }
    if ((_step, _hint) != before) setState(() {});
  }

  Future<void> _capture() async {
    final c = _camera;
    if (c == null) return;
    try {
      if (c.value.isStreamingImages) await c.stopImageStream();
      final file = await c.takePicture();
      // The photo must still contain exactly one face (guards against a last-moment swap or blur).
      final faces = await _detector.processImage(InputImage.fromFilePath(file.path));
      if (faces.length != 1) {
        _fail(
          faces.isEmpty ? 'Photo was not clear - try again in better light' : 'Only one person should be in the frame',
        );
        return;
      }
      final jpeg = await file.readAsBytes();
      _timeout?.cancel();
      if (!mounted) return;
      Navigator.of(context).pop(
        FaceCaptureResult(
          jpeg: jpeg,
          liveness: {
            'method': 'mlkit_active_challenge',
            'blink': true,
            'head_turn': true,
            'single_track': true,
            'duration_ms': DateTime.now().difference(_startedAt ?? DateTime.now()).inMilliseconds,
          },
        ),
      );
    } on CameraException catch (e) {
      _fail(e.description ?? 'Could not take the photo');
    }
  }

  void _fail(String message) {
    _timeout?.cancel();
    final c = _camera;
    if (c != null && c.value.isStreamingImages) c.stopImageStream().catchError((_) {});
    if (!mounted) return;
    setState(() {
      _step = _Step.failed;
      _error = message;
    });
  }

  /// CameraImage -> ML Kit input. Android streams NV21 (single plane), iOS BGRA8888. App is portrait-locked
  /// here, so the rotation is just the sensor orientation.
  InputImage? _toInputImage(CameraImage image, CameraDescription cam) {
    final rotation = InputImageRotationValue.fromRawValue(cam.sensorOrientation);
    if (rotation == null) return null;
    final ios = defaultTargetPlatform == TargetPlatform.iOS;
    final format = ios ? InputImageFormat.bgra8888 : InputImageFormat.nv21;
    final Uint8List bytes;
    if (image.planes.length == 1) {
      bytes = image.planes.first.bytes;
    } else {
      final b = BytesBuilder(copy: false);
      for (final p in image.planes) {
        b.add(p.bytes);
      }
      bytes = b.toBytes();
    }
    return InputImage.fromBytes(
      bytes: bytes,
      metadata: InputImageMetadata(
        size: Size(image.width.toDouble(), image.height.toDouble()),
        rotation: rotation,
        format: format,
        bytesPerRow: image.planes.first.bytesPerRow,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = _camera;
    final scheme = Theme.of(context).colorScheme;
    final stepsDone = switch (_step) {
      _Step.blink => 1,
      _Step.turn => 2,
      _Step.straight => 3,
      _Step.capturing => 4,
      _ => 0,
    };
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        title: Text(widget.title),
        backgroundColor: Colors.black,
        foregroundColor: Colors.white,
        titleTextStyle: const TextStyle(color: Colors.white, fontSize: 20, fontWeight: FontWeight.w700),
      ),
      body: SafeArea(
        child: Column(
          children: [
            const SizedBox(height: 24),
            Expanded(
              child: Center(
                child: SizedBox(
                  width: 280,
                  height: 360,
                  child: ClipOval(
                    child: c != null && c.value.isInitialized
                        ? FittedBox(
                            fit: BoxFit.cover,
                            child: SizedBox(
                              width: c.value.previewSize!.height,
                              height: c.value.previewSize!.width,
                              child: CameraPreview(c),
                            ),
                          )
                        : const ColoredBox(color: Colors.white10),
                  ),
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 32),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  for (var i = 0; i < 4; i++)
                    Container(
                      margin: const EdgeInsets.all(4),
                      width: 40,
                      height: 6,
                      decoration: BoxDecoration(
                        color: i < stepsDone ? scheme.primary : Colors.white24,
                        borderRadius: BorderRadius.circular(3),
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(height: 16),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 24),
              child: _step == _Step.failed
                  ? Column(
                      children: [
                        Text(
                          _error ?? 'Something went wrong',
                          textAlign: TextAlign.center,
                          style: const TextStyle(color: Colors.white, fontSize: 18),
                        ),
                        const SizedBox(height: 16),
                        FilledButton.icon(
                          onPressed: _start,
                          icon: const Icon(Icons.refresh),
                          label: const Text('Try again'),
                        ),
                      ],
                    )
                  : Text(
                      _hint,
                      textAlign: TextAlign.center,
                      style: const TextStyle(color: Colors.white, fontSize: 22, fontWeight: FontWeight.w600),
                    ),
            ),
            const SizedBox(height: 40),
          ],
        ),
      ),
    );
  }
}
