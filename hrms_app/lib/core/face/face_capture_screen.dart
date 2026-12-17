import 'dart:async';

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

/// Packed NV21 (Y plane, then interleaved V/U at half resolution) from camera planes, removing row padding.
/// Returns null if the planes are not a layout we understand.
Uint8List? nv21Bytes(int width, int height, List<Plane> planes) {
  final w = width, h = height, cw = w ~/ 2, ch = h ~/ 2;
  final out = Uint8List(w * h + 2 * cw * ch);
  if (planes.length == 1) {
    final p = planes.first;
    if (p.bytesPerRow == w && p.bytes.length >= out.length) {
      return p.bytes.length == out.length ? p.bytes : Uint8List.sublistView(p.bytes, 0, out.length);
    }
    // NV21 with row padding: h rows of Y, then h/2 rows of VU, each bytesPerRow long
    var o = 0;
    for (var r = 0; r < h + ch; r++) {
      final from = r * p.bytesPerRow;
      final len = r < h ? w : 2 * cw;
      if (from + len > p.bytes.length) return null;
      out.setRange(o, o + len, p.bytes, from);
      o += len;
    }
    return out;
  }
  if (planes.length >= 3) {
    final y = planes[0], u = planes[1], v = planes[2];
    var o = 0;
    for (var r = 0; r < h; r++) {
      final from = r * y.bytesPerRow;
      if (from + w > y.bytes.length) return null;
      out.setRange(o, o + w, y.bytes, from);
      o += w;
    }
    final up = u.bytesPerPixel ?? 1, vp = v.bytesPerPixel ?? 1;
    for (var r = 0; r < ch; r++) {
      final ur = r * u.bytesPerRow, vr = r * v.bytesPerRow;
      for (var c = 0; c < cw; c++) {
        final vi = vr + c * vp, ui = ur + c * up;
        if (vi >= v.bytes.length || ui >= u.bytes.length) return null;
        out[o++] = v.bytes[vi];
        out[o++] = u.bytes[ui];
      }
    }
    return out;
  }
  return null;
}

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
  DateTime? _lastStreamFace;
  bool _photoProbeDone = false;
  bool _photoMode = false;
  bool _loggedLayout = false;
  // on-screen diagnostics (shown only when no face has been found for a while), so a failing phone can be
  // diagnosed from a screenshot without adb
  int _frames = 0, _framesWithFace = 0, _errors = 0;
  String _layout = '-', _lastError = '', _probe = 'not run';
  Timer? _diagTick;
  Timer? _timeout;

  @override
  void initState() {
    super.initState();
    SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]);
    _diagTick = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted && _showDiag) setState(() {});
    });
    _start();
  }

  @override
  void dispose() {
    _closed = true;
    _timeout?.cancel();
    _diagTick?.cancel();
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
      _lastStreamFace = null;
      _photoProbeDone = false;
      _photoMode = false;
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
      _frames++;
      if (faces.isNotEmpty) _framesWithFace++;
      if (_closed || !mounted || _step.index >= _Step.capturing.index) return;
      final meta = input.metadata!;
      final rotated =
          meta.rotation == InputImageRotation.rotation90deg || meta.rotation == InputImageRotation.rotation270deg;
      if (faces.isNotEmpty) _lastStreamFace = DateTime.now();
      _evaluate(faces, rotated ? meta.size.height : meta.size.width);
      // Live frames found nothing for a while: check a real photo. If the photo has a face, this phone's frame
      // stream is not usable by the detector, so the challenge continues on photos instead.
      if (faces.isEmpty && _step == _Step.center && !_photoProbeDone) {
        final since = _lastStreamFace ?? _startedAt ?? DateTime.now();
        if (DateTime.now().difference(since) > const Duration(seconds: 4)) {
          _photoProbeDone = true;
          unawaited(_probeWithPhoto());
        }
      }
    } catch (e) {
      _errors++;
      _lastError = '$e';
      debugPrint('face detection error: $e');
    } finally {
      _busy = false;
    }
  }

  /// Takes one photo and runs detection on it (JPEG + EXIF rotation, always readable by ML Kit).
  Future<List<Face>?> _detectOnPhoto() async {
    final c = _camera;
    if (c == null || _closed) return null;
    final file = await c.takePicture();
    return _detector.processImage(InputImage.fromFilePath(file.path));
  }

  Future<void> _probeWithPhoto() async {
    final c = _camera;
    if (c == null) return;
    try {
      if (c.value.isStreamingImages) await c.stopImageStream();
      final faces = await _detectOnPhoto();
      _probe = 'photo found ${faces?.length ?? 0} face(s)';
      debugPrint('face capture: live frames found no face; still photo found ${faces?.length ?? 0}');
      if (_closed || !mounted || faces == null) return;
      if (faces.isNotEmpty) {
        _photoMode = true;
        _evaluate(faces, null);
        unawaited(_photoLoop());
      } else {
        await c.startImageStream(_onFrame); // nothing in the photo either: lighting/position, keep the live hints
        _photoProbeDone = false;
        _lastStreamFace = DateTime.now();
      }
    } catch (e) {
      _probe = 'photo failed: $e';
      debugPrint('face capture: photo probe failed: $e');
      if (!_closed && c.value.isInitialized && !c.value.isStreamingImages) {
        try {
          await c.startImageStream(_onFrame);
        } catch (_) {}
      }
    }
  }

  /// Fallback for phones whose live frames the detector cannot read: run the same challenge on back-to-back photos.
  Future<void> _photoLoop() async {
    while (!_closed && mounted && _photoMode && _step.index < _Step.capturing.index) {
      try {
        final faces = await _detectOnPhoto();
        if (faces == null || _closed || !mounted || _step.index >= _Step.capturing.index) break;
        _evaluate(faces, null);
      } on CameraException catch (e) {
        debugPrint('face capture: photo loop error: ${e.code}');
        await Future<void>.delayed(const Duration(milliseconds: 300));
      }
    }
  }

  void _evaluate(List<Face> faces, double? uprightWidth) {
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
      // photos are larger than the preview stream and their size is not known here: skip the distance check
      final sizeRatio = uprightWidth == null ? 1.0 : f.boundingBox.width / uprightWidth;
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

  /// CameraImage -> ML Kit input. Android: NV21 rebuilt from whatever the phone delivers (one packed plane, one
  /// plane with row padding, or three YUV_420_888 planes); iOS: BGRA8888. The screen is portrait-locked, so the
  /// rotation is just the sensor orientation.
  InputImage? _toInputImage(CameraImage image, CameraDescription cam) {
    final rotation = InputImageRotationValue.fromRawValue(cam.sensorOrientation);
    if (rotation == null) return null;
    final ios = defaultTargetPlatform == TargetPlatform.iOS;
    if (!_loggedLayout) {
      _loggedLayout = true;
      _layout =
          '${image.width}x${image.height} rot${cam.sensorOrientation} fmt${image.format.raw} '
          '${[for (final p in image.planes) '${p.bytes.length}/${p.bytesPerRow}/${p.bytesPerPixel}']}';
      debugPrint(
        'face capture: ${image.width}x${image.height} sensor=${cam.sensorOrientation} planes='
        '${[for (final p in image.planes) '${p.bytes.length}/row${p.bytesPerRow}/px${p.bytesPerPixel}']}',
      );
    }
    final bytes = ios ? image.planes.first.bytes : nv21Bytes(image.width, image.height, image.planes);
    if (bytes == null) return null;
    return InputImage.fromBytes(
      bytes: bytes,
      metadata: InputImageMetadata(
        size: Size(image.width.toDouble(), image.height.toDouble()),
        rotation: rotation,
        format: ios ? InputImageFormat.bgra8888 : InputImageFormat.nv21,
        bytesPerRow: ios ? image.planes.first.bytesPerRow : image.width,
      ),
    );
  }

  bool get _showDiag =>
      _framesWithFace == 0 &&
      !_photoMode &&
      _startedAt != null &&
      DateTime.now().difference(_startedAt!) > const Duration(seconds: 6) &&
      (_step == _Step.center || _step == _Step.failed);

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
            if (_showDiag)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
                child: Text(
                  'Diagnostics (screenshot this for support)\n'
                  'frames $_frames · with face $_framesWithFace · errors $_errors · ${kReleaseMode ? 'release' : 'debug'}\n'
                  'camera $_layout\n'
                  'photo check: $_probe${_lastError.isEmpty ? '' : '\nlast error: $_lastError'}',
                  textAlign: TextAlign.center,
                  maxLines: 6,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(color: Colors.white54, fontSize: 11, height: 1.3),
                ),
              ),
            const SizedBox(height: 40),
          ],
        ),
      ),
    );
  }
}
