import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/app_config.dart';
import 'api_exception.dart';
import 'credentials.dart';

/// Thin wrapper over Dio: adds auth headers, converts every failure into [ApiException],
/// and returns the decoded JSON body.
class ApiClient {
  ApiClient(this._dio);

  factory ApiClient.create(AppConfig config, CredentialsHolder creds) {
    final dio = Dio(
      BaseOptions(
        baseUrl: config.apiBaseUrl,
        connectTimeout: const Duration(seconds: 10),
        receiveTimeout: const Duration(seconds: 30),
        contentType: Headers.jsonContentType,
        responseType: ResponseType.json,
      ),
    );
    dio.interceptors.add(
      InterceptorsWrapper(
        onRequest: (options, handler) {
          options.headers.addAll(creds.headers());
          handler.next(options);
        },
        onError: (e, handler) {
          final authed = creds.current is! NoCredentials;
          if (e.response?.statusCode == 401 && authed && !e.requestOptions.path.contains('/auth/login')) {
            creds.onUnauthorized?.call();
          }
          handler.next(e);
        },
      ),
    );
    if (kDebugMode) {
      dio.interceptors.add(
        LogInterceptor(requestBody: false, responseBody: false, logPrint: (o) => debugPrint(o.toString())),
      );
    }
    return ApiClient(dio);
  }

  final Dio _dio;

  Future<dynamic> get(String path, {Map<String, dynamic>? query}) =>
      _send(() => _dio.get<dynamic>(path, queryParameters: _clean(query)));

  Future<dynamic> post(String path, {Object? body, Map<String, dynamic>? query}) =>
      _send(() => _dio.post<dynamic>(path, data: body, queryParameters: _clean(query)));

  Future<dynamic> put(String path, {Object? body}) => _send(() => _dio.put<dynamic>(path, data: body));

  Future<dynamic> patch(String path, {Object? body}) => _send(() => _dio.patch<dynamic>(path, data: body));

  Future<dynamic> delete(String path) => _send(() => _dio.delete<dynamic>(path));

  /// multipart/form-data POST (document upload). [file] is optional.
  Future<dynamic> postMultipart(
    String path, {
    required Map<String, String> fields,
    Uint8List? fileBytes,
    String? fileName,
    String? contentType,
  }) {
    final form = FormData.fromMap({
      ...fields,
      if (fileBytes != null)
        'file': MultipartFile.fromBytes(fileBytes, filename: fileName ?? 'file', contentType: _media(contentType)),
    });
    return _send(
      () => _dio.post<dynamic>(
        path,
        data: form,
        options: Options(contentType: 'multipart/form-data'),
      ),
    );
  }

  /// Raw bytes (PDF payslip, uploaded document).
  Future<Uint8List> getBytes(String path) async {
    final r = await _send(() => _dio.get<dynamic>(path, options: Options(responseType: ResponseType.bytes)));
    return Uint8List.fromList((r as List).cast<int>());
  }

  static DioMediaType? _media(String? ct) => ct == null ? null : DioMediaType.parse(ct);

  Future<dynamic> _send(Future<Response<dynamic>> Function() call) async {
    try {
      return (await call()).data;
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  static Map<String, dynamic>? _clean(Map<String, dynamic>? q) =>
      q == null ? null : (Map.of(q)..removeWhere((_, v) => v == null || v == ''));
}

final apiClientProvider = Provider<ApiClient>(
  (ref) => ApiClient.create(ref.watch(appConfigProvider), ref.watch(credentialsProvider)),
);
