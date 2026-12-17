// ignore_for_file: deprecated_member_use
import 'dart:typed_data';

import 'package:camera/camera.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hrms_app/core/face/face_capture_screen.dart';

/// A 6x4 test image: Y = 10*row + col, U = 100 + i, V = 200 + i (per 2x2 block i).
const w = 6, h = 4;
List<int> get yRows => [
  for (var r = 0; r < h; r++)
    for (var c = 0; c < w; c++) 10 * r + c,
];
List<int> get expected => [
  ...yRows,
  for (var i = 0; i < (w ~/ 2) * (h ~/ 2); i++) ...[200 + i, 100 + i],
];

List<Plane> planes(List<Map<String, Object?>> ps) =>
    CameraImage.fromPlatformData({'format': 17, 'width': w, 'height': h, 'planes': ps}).planes;

void main() {
  test('packed single-plane NV21 is passed through', () {
    final p = planes([
      {'bytes': Uint8List.fromList(expected), 'bytesPerRow': w, 'bytesPerPixel': 1},
    ]);
    expect(nv21Bytes(w, h, p), expected);
  });

  test('single-plane NV21 with row padding is compacted', () {
    const stride = 8; // 2 padding bytes per row
    final padded = <int>[];
    for (var r = 0; r < h + h ~/ 2; r++) {
      padded
        ..addAll(expected.sublist(r * w, r * w + w))
        ..addAll([0, 0]);
    }
    final p = planes([
      {'bytes': Uint8List.fromList(padded), 'bytesPerRow': stride, 'bytesPerPixel': 1},
    ]);
    expect(nv21Bytes(w, h, p), expected);
  });

  test('three YUV_420_888 planes (padded rows, interleaved chroma) become NV21', () {
    const yStride = 8, cStride = 8;
    final y = <int>[];
    for (var r = 0; r < h; r++) {
      y
        ..addAll(yRows.sublist(r * w, r * w + w))
        ..addAll([0, 0]);
    }
    // pixelStride 2: U plane bytes are U,V,U,V... and V plane bytes are V,U,V,U... (shared buffer on Android)
    final u = <int>[], v = <int>[];
    for (var r = 0; r < h ~/ 2; r++) {
      for (var c = 0; c < w ~/ 2; c++) {
        final i = r * (w ~/ 2) + c;
        u.addAll([100 + i, 200 + i]);
        v.addAll([200 + i, 100 + i]);
      }
      u.addAll([0, 0]);
      v.addAll([0, 0]);
    }
    final p = planes([
      {'bytes': Uint8List.fromList(y), 'bytesPerRow': yStride, 'bytesPerPixel': 1},
      {'bytes': Uint8List.fromList(u), 'bytesPerRow': cStride, 'bytesPerPixel': 2},
      {'bytes': Uint8List.fromList(v), 'bytesPerRow': cStride, 'bytesPerPixel': 2},
    ]);
    expect(nv21Bytes(w, h, p), expected);
  });

  test('truncated buffers are rejected instead of crashing', () {
    final p = planes([
      {'bytes': Uint8List(10), 'bytesPerRow': 8, 'bytesPerPixel': 1},
    ]);
    expect(nv21Bytes(w, h, p), isNull);
  });
}
