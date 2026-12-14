import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';

import '../../../core/location/location_service.dart';
import '../../../core/sync/outbox_item.dart';
import '../../../core/sync/sync_providers.dart';
import '../../../core/time/iso_time.dart';

enum PunchType { punchIn, punchOut }

enum CaptureMethod { kiosk, mobile }

/// Every punch goes to the outbox first (even online), then a sync is kicked off.
/// The result is read back from the outbox once the server has answered.
class AttendanceRepository {
  AttendanceRepository(this._ref);

  final Ref _ref;
  static const _uuid = Uuid();

  /// Returns the `client_uuid` of the queued punch.
  Future<String> enqueuePunch({
    required String staffId,
    required String stationId,
    required PunchType punchType,
    required CaptureMethod method,
    required List<double> faceEmbedding,
    GpsFix? gps,
    double? clientFaceMatchScore,
    bool online = true,
  }) async {
    final id = _uuid.v4();
    final now = DateTime.now();
    final payload = <String, dynamic>{
      'client_uuid': id,
      'staff_id': staffId,
      'station_id': stationId,
      'punch_type': punchType == PunchType.punchIn ? 'in' : 'out',
      'capture_method': method.name,
      'captured_at': toIsoWithOffset(now),
      'face_embedding': faceEmbedding,
      'is_offline_captured': !online,
      'client_face_match_score': ?clientFaceMatchScore,
      if (gps != null) ...{'gps_lat': gps.lat, 'gps_lon': gps.lon, 'gps_accuracy_m': gps.accuracyM},
    };
    final store = await _ref.read(outboxStoreProvider.future);
    await store.add(OutboxItem(clientUuid: id, kind: OutboxKind.attendance, payload: payload, createdAt: now));
    _ref.read(syncControllerProvider.notifier).syncNow();
    return id;
  }
}

final attendanceRepositoryProvider = Provider<AttendanceRepository>(AttendanceRepository.new);
