import 'package:dio/dio.dart';

/// Every failed API call surfaces as this. [statusCode] is null for network failures (no response).
class ApiException implements Exception {
  const ApiException(this.message, {this.statusCode});

  final String message;
  final int? statusCode;

  bool get isNetwork => statusCode == null;
  bool get isUnauthorized => statusCode == 401;

  /// Worth retrying later with the same payload: no response, timeouts, rate limits, server errors.
  /// 4xx (403/404/409/422) means the payload itself is wrong — retrying will never help.
  bool get isRetryable {
    final s = statusCode;
    return s == null || s == 408 || s == 429 || s >= 500;
  }

  factory ApiException.fromDio(DioException e) {
    final res = e.response;
    if (res == null) {
      return ApiException(_networkMessage(e));
    }
    return ApiException(parseDetail(res.data, res.statusCode), statusCode: res.statusCode);
  }

  /// FastAPI returns `{"detail": "text"}` or `{"detail": [{"loc": [...], "msg": "..."}]}` (validation errors).
  static String parseDetail(Object? body, int? status) {
    if (body is Map) {
      final d = body['detail'];
      if (d is String) return d;
      if (d is List) {
        return d
            .map((e) {
              if (e is! Map) return e.toString();
              final loc = (e['loc'] as List?)?.skip(1).join('.') ?? '';
              return loc.isEmpty ? '${e['msg']}' : '$loc: ${e['msg']}';
            })
            .join('; ');
      }
    }
    return 'Request failed (${status ?? 'no response'})';
  }

  static String _networkMessage(DioException e) => switch (e.type) {
    DioExceptionType.connectionTimeout ||
    DioExceptionType.sendTimeout ||
    DioExceptionType.receiveTimeout => 'The server took too long to respond',
    DioExceptionType.connectionError => 'Cannot reach the server',
    _ => e.message ?? 'Network error',
  };

  @override
  String toString() => 'ApiException(${statusCode ?? '-'}): $message';
}
