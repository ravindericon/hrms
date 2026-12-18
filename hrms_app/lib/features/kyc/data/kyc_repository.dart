import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/api_client.dart';
import '../../auth/application/auth_controller.dart';
import '../../auth/domain/auth_models.dart';
import '../../hr/data/hr_models.dart';

/// A new employee waiting for KYC (HR view): `GET /staff/{id}` with documents.
class Joiner {
  const Joiner({
    required this.id,
    required this.code,
    required this.name,
    required this.phone,
    required this.stationId,
    required this.status,
    required this.enrolledVia,
    required this.hasFace,
    required this.createdAt,
    required this.fields,
    required this.documents,
    this.email,
  });

  factory Joiner.fromJson(Map<String, dynamic> j) => Joiner(
    id: j['id'] as String,
    code: j['employee_code'] as String,
    name: j['name'] as String,
    phone: j['contact_number'] as String,
    stationId: j['station_id'] as String,
    status: j['status'] as String,
    enrolledVia: (j['enrolled_via'] as String?) ?? 'web',
    hasFace: (j['has_face_template'] as bool?) ?? false,
    createdAt: DateTime.tryParse('${j['created_at']}')?.toLocal(),
    fields: {for (final e in ((j['custom_fields'] as Map?) ?? const {}).entries) e.key as String: '${e.value}'},
    documents: [
      for (final d in ((j['documents'] as List?) ?? const [])) EmpDocument.fromJson(d as Map<String, dynamic>),
    ],
    email: j['app_login_email'] as String?,
  );

  final String id;
  final String code;
  final String name;
  final String phone;
  final String stationId;
  final String status;
  final String enrolledVia;
  final bool hasFace;
  final DateTime? createdAt;
  final Map<String, String> fields;
  final List<EmpDocument> documents;
  final String? email;

  bool get selfRegistered => enrolledVia == 'mobile_self_onboard';
  bool get hasVerifiedDoc => documents.any((d) => d.status == 'verified');
  bool get canActivate => hasFace && hasVerifiedDoc && status == 'pending_kyc';
}

class KycRepository {
  KycRepository(this._ref);
  final Ref _ref;
  ApiClient get _api => _ref.read(apiClientProvider);

  Future<List<Joiner>> pending() async {
    final j = await _api.get('/staff', query: {'status': 'pending_kyc', 'limit': 200}) as Map<String, dynamic>;
    final list = [for (final s in (j['items'] as List)) Joiner.fromJson(s as Map<String, dynamic>)];
    list.sort((a, b) => (b.createdAt ?? DateTime(2000)).compareTo(a.createdAt ?? DateTime(2000)));
    return list;
  }

  Future<Joiner> joiner(String id) async => Joiner.fromJson(await _api.get('/staff/$id') as Map<String, dynamic>);

  Future<Map<String, String>> stationNames() async {
    final rows = await _api.get('/stations') as List;
    return {for (final r in rows.cast<Map<String, dynamic>>()) r['id'] as String: r['name'] as String};
  }

  Future<void> verifyDocument(String docId, {required bool ok, String? reason}) =>
      _api.post('/staff/documents/$docId/verify', body: {'status': ok ? 'verified' : 'rejected', 'reason': ?reason});

  Future<void> activate(String staffId) => _api.post('/staff/$staffId/activate');

  /// Turn the registration down (the record becomes inactive; the reason goes to the audit log).
  Future<void> decline(String staffId, String reason) =>
      _api.post('/staff/$staffId/deactivate', body: {'reason': reason});
}

final kycRepositoryProvider = Provider<KycRepository>(KycRepository.new);

/// Only for logins that can verify KYC (HR); null for everyone else.
final pendingJoinersProvider = FutureProvider.autoDispose<List<Joiner>?>((ref) async {
  final auth = ref.watch(authControllerProvider);
  if (auth is! UserSession || !auth.user.can('kyc.verify')) return null;
  return ref.read(kycRepositoryProvider).pending();
});

final joinerProvider = FutureProvider.autoDispose.family<Joiner, String>(
  (ref, id) => ref.read(kycRepositoryProvider).joiner(id),
);

final stationNamesProvider = FutureProvider<Map<String, String>>(
  (ref) => ref.read(kycRepositoryProvider).stationNames(),
);
