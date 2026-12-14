import 'dart:math' as math;

import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Turns a captured face into the vector the server compares (`face_embedding`).
///
/// Pipeline (to implement): camera frame -> ML Kit face detection (one face, size/pose/eyes-open checks)
/// -> crop + align on eye landmarks -> 112x112 -> TFLite model -> float[dimensions] -> L2 normalise.
///
/// IMPORTANT: enrolment and punching must use the same model on every device, or matching fails.
/// The server setting `face_embedding_dims` (default 128) must equal [dimensions].
abstract class FaceEmbedder {
  int get dimensions;

  /// [faceImage] is the cropped, aligned face (RGB bytes) produced by the capture step.
  Future<List<double>> embed(FaceImage faceImage);
}

class FaceImage {
  const FaceImage({required this.rgbBytes, required this.width, required this.height});
  final List<int> rgbBytes;
  final int width;
  final int height;
}

class FaceEmbeddingException implements Exception {
  const FaceEmbeddingException(this.message);
  final String message;
  @override
  String toString() => message;
}

List<double> l2Normalize(List<double> v) {
  final norm = math.sqrt(v.fold<double>(0, (s, x) => s + x * x));
  if (norm == 0 || norm.isNaN) throw const FaceEmbeddingException('Embedding is empty');
  return v.map((x) => x / norm).toList(growable: false);
}

/// Placeholder until the TFLite model is chosen with the backend team.
class UnimplementedFaceEmbedder implements FaceEmbedder {
  @override
  int get dimensions => 128;

  @override
  Future<List<double>> embed(FaceImage faceImage) =>
      throw const FaceEmbeddingException('Face model not integrated yet');
}

final faceEmbedderProvider = Provider<FaceEmbedder>((ref) => UnimplementedFaceEmbedder());
