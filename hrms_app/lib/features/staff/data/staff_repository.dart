import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/api_client.dart';

class StaffMember {
  const StaffMember({
    required this.id,
    required this.employeeCode,
    required this.name,
    required this.stationId,
    required this.status,
    required this.hasFaceTemplate,
    this.contactNumber = '',
  });

  final String id;
  final String employeeCode;
  final String name;
  final String stationId;

  /// active | pending_kyc | blacklisted | inactive. Only `active` staff can punch.
  final String status;
  final bool hasFaceTemplate;
  final String contactNumber;

  factory StaffMember.fromJson(Map<String, dynamic> j) => StaffMember(
    id: j['id'] as String,
    employeeCode: j['employee_code'] as String,
    name: j['name'] as String,
    stationId: j['station_id'] as String,
    status: j['status'] as String,
    hasFaceTemplate: j['has_face_template'] == true,
    contactNumber: (j['contact_number'] as String?) ?? '',
  );
}

class StaffRepository {
  StaffRepository(this._api);
  final ApiClient _api;

  /// `GET /staff` is paged (max 500 per page).
  Future<List<StaffMember>> stationStaff(String stationId, {String? status}) async {
    final out = <StaffMember>[];
    const pageSize = 500;
    while (true) {
      final res = await _api.get(
        '/staff',
        query: {'station_id': stationId, 'status': status, 'limit': pageSize, 'offset': out.length},
      ) as Map<String, dynamic>;
      final items = (res['items'] as List).cast<Map<String, dynamic>>().map(StaffMember.fromJson).toList();
      out.addAll(items);
      if (items.length < pageSize || out.length >= (res['total'] as int)) return out;
    }
  }
}

final staffRepositoryProvider = Provider<StaffRepository>((ref) => StaffRepository(ref.watch(apiClientProvider)));

/// Station roster for the kiosk's staff picker (offline fallback when face identify is unavailable).
final stationStaffProvider = FutureProvider.family<List<StaffMember>, String>(
  (ref, stationId) => ref.watch(staffRepositoryProvider).stationStaff(stationId, status: 'active'),
);
