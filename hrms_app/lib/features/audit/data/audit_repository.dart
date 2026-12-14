import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';

import '../../../core/network/api_client.dart';
import '../../../core/sync/outbox_item.dart';
import '../../../core/sync/sync_providers.dart';
import '../../../core/time/iso_time.dart';

/// Item from `GET /audit-attendance/notifications/pending` (the kiosk "buzzer" queue).
class AuditNotification {
  const AuditNotification({
    required this.id,
    required this.stationId,
    required this.channel,
    required this.kind,
    this.staffId,
    this.auditId,
    this.respondBy,
  });

  final String id;
  final String stationId;
  final String? staffId;
  final String channel;
  final String kind;
  final String? auditId;
  final DateTime? respondBy;

  factory AuditNotification.fromJson(Map<String, dynamic> j) {
    final p = (j['payload'] as Map?)?.cast<String, dynamic>() ?? const {};
    return AuditNotification(
      id: j['id'] as String,
      stationId: j['station_id'] as String,
      staffId: j['staff_id'] as String?,
      channel: j['channel'] as String,
      kind: j['kind'] as String,
      auditId: p['audit_id'] as String?,
      respondBy: p['respond_by'] == null ? null : DateTime.parse(p['respond_by'] as String),
    );
  }
}

class AuditRepository {
  AuditRepository(this._ref);

  final Ref _ref;
  static const _uuid = Uuid();

  ApiClient get _api => _ref.read(apiClientProvider);

  /// Poll this every ~30 s on the kiosk, and right after reconnecting.
  Future<List<AuditNotification>> pendingNotifications() async {
    final list = (await _api.get('/audit-attendance/notifications/pending') as List).cast<Map<String, dynamic>>();
    return list.map(AuditNotification.fromJson).toList();
  }

  Future<void> ack(String notificationId) => _api.post('/audit-attendance/notifications/$notificationId/ack');

  /// Queued like a punch. Offline responses count if captured before `respond_by` and synced within the
  /// server's grace period (`audit_offline_grace_minutes`, default 120).
  Future<String> enqueueResponse({
    required String auditId,
    required List<double> faceEmbedding,
    bool online = true,
  }) async {
    final id = _uuid.v4();
    final now = DateTime.now();
    final store = await _ref.read(outboxStoreProvider.future);
    await store.add(
      OutboxItem(
        clientUuid: id,
        kind: OutboxKind.auditResponse,
        createdAt: now,
        payload: {
          'audit_id': auditId,
          'client_uuid': id,
          'face_embedding': faceEmbedding,
          'captured_at': toIsoWithOffset(now),
          'is_offline': !online,
        },
      ),
    );
    _ref.read(syncControllerProvider.notifier).syncNow();
    return id;
  }
}

final auditRepositoryProvider = Provider<AuditRepository>(AuditRepository.new);
