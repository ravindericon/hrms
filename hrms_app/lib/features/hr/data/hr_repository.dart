import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:open_filex/open_filex.dart';
import 'package:path_provider/path_provider.dart';

import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';
import '../../auth/application/auth_controller.dart';
import '../../auth/domain/auth_models.dart';
import 'hr_models.dart';

class HrRepository {
  HrRepository(this._ref);
  final Ref _ref;
  ApiClient get _api => _ref.read(apiClientProvider);

  Future<MonthCalendar> calendar(String month) async =>
      MonthCalendar.fromJson(await _api.get('/me/calendar', query: {'month': month}) as Map<String, dynamic>);

  Future<({List<EmpDocument> docs, List<DocType> types})> documents() async {
    final j = await _api.get('/me/documents') as Map<String, dynamic>;
    return (
      docs: [for (final d in (j['documents'] as List)) EmpDocument.fromJson(d as Map<String, dynamic>)],
      types: [for (final t in (j['types'] as List)) DocType.fromJson(t as Map<String, dynamic>)],
    );
  }

  Future<void> uploadDocument({
    required String type,
    String? number,
    Map<String, String> details = const {},
    Uint8List? bytes,
    String? fileName,
  }) async {
    final ext = (fileName ?? '').split('.').last.toLowerCase();
    final ct = switch (ext) {
      'pdf' => 'application/pdf',
      'png' => 'image/png',
      'webp' => 'image/webp',
      _ => 'image/jpeg',
    };
    await _api.postMultipart('/me/documents',
        fields: {
          'doc_type': type,
          if (number != null && number.trim().isNotEmpty) 'doc_number': number.trim(),
          if (details.isNotEmpty) 'details': jsonEncode(details),
        },
        fileBytes: bytes,
        fileName: fileName,
        contentType: bytes == null ? null : ct);
  }

  Future<void> deleteDocument(String id) => _api.delete('/me/documents/$id');

  Future<MyPayslips> payslips() async => MyPayslips.fromJson(await _api.get('/me/payslips') as Map<String, dynamic>);

  Future<void> verifyPayslip(String id) => _api.post('/me/payslips/$id/verify');

  Future<void> queryPayslip(String id, String text) => _api.post('/me/payslips/$id/query', body: {'text': text});

  /// Download a file from the API into the app's temp folder and open it with the phone's viewer.
  Future<void> openFile(String apiPath, String fileName) async {
    final bytes = await _api.getBytes(apiPath);
    final dir = await getTemporaryDirectory();
    final f = File('${dir.path}/$fileName');
    await f.writeAsBytes(bytes, flush: true);
    await OpenFilex.open(f.path);
  }
}

final hrRepositoryProvider = Provider<HrRepository>(HrRepository.new);

final myCalendarProvider = FutureProvider.autoDispose.family<MonthCalendar, String>(
  (ref, month) => ref.read(hrRepositoryProvider).calendar(month),
);

final myDocumentsProvider = FutureProvider.autoDispose(
  (ref) => ref.read(hrRepositoryProvider).documents(),
);

/// Kept alive for the home banner ("verify your payslip").
final myPayslipsProvider = FutureProvider<MyPayslips?>((ref) async {
  if (ref.watch(authControllerProvider) is! UserSession) return null;
  try {
    return await ref.read(hrRepositoryProvider).payslips();
  } on ApiException {
    return null; // offline / not an employee login: no banner
  }
});
