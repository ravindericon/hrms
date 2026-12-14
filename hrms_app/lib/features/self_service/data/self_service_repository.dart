import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';

import '../../../core/location/location_service.dart';
import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/storage/secure_store.dart';
import '../../../core/sync/outbox_item.dart';
import '../../../core/sync/sync_providers.dart';
import '../../../core/time/iso_time.dart';
import '../../auth/application/auth_controller.dart';
import '../../auth/domain/auth_models.dart';
import 'my_models.dart';

/// Result of a queued punch as seen by the UI.
sealed class PunchOutcome {
  const PunchOutcome();
}

class PunchAccepted extends PunchOutcome {
  const PunchAccepted(this.result);
  final Map<String, dynamic> result;
}

class PunchRejected extends PunchOutcome {
  const PunchRejected(this.reason, this.result);
  final String? reason;
  final Map<String, dynamic> result;
}

/// Server refused the request itself (e.g. no face in the photo). Not recorded as attendance.
class PunchFailed extends PunchOutcome {
  const PunchFailed(this.message);
  final String message;
}

/// No answer yet (offline / slow): it stays in the outbox and syncs later.
class PunchQueued extends PunchOutcome {
  const PunchQueued();
}

/// Staff self-service: everything the logged-in staff member does about themselves.
class SelfServiceRepository {
  SelfServiceRepository(this._ref);

  final Ref _ref;
  static const _uuid = Uuid();

  ApiClient get _api => _ref.read(apiClientProvider);
  SecureStore get _store => _ref.read(secureStoreProvider);

  /// `GET /me`. Returns null when this login has no linked staff record (e.g. a supervisor).
  /// Falls back to the cached profile when offline.
  Future<MyProfile?> fetchProfile() async {
    try {
      final j = await _api.get('/me') as Map<String, dynamic>;
      await _store.writeMyProfileJson(jsonEncode(j));
      return MyProfile.fromJson(j);
    } on ApiException catch (e) {
      if (e.statusCode == 404 || e.statusCode == 403) return null;
      if (e.isRetryable) {
        final cached = await _store.readMyProfileJson();
        if (cached != null) return MyProfile.fromJson(jsonDecode(cached) as Map<String, dynamic>);
      }
      rethrow;
    }
  }

  /// `PUT /me/face` - one-time self-enrolment (online only).
  Future<void> enrolFace(Uint8List jpeg, Map<String, dynamic> liveness) async {
    await _api.put('/me/face', body: {'image_base64': base64Encode(jpeg), 'liveness': liveness});
  }

  /// Queue a punch (always outbox first), kick a sync, and wait up to [wait] for the server's answer.
  Future<PunchOutcome> punch({
    required String punchType,
    required Uint8List jpeg,
    required GpsFix gps,
    required Map<String, dynamic> liveness,
    Duration wait = const Duration(seconds: 25),
  }) async {
    final id = _uuid.v4();
    final now = DateTime.now();
    final payload = <String, dynamic>{
      'client_uuid': id,
      'punch_type': punchType,
      'captured_at': toIsoWithOffset(now),
      'image_base64': base64Encode(jpeg),
      'gps_lat': gps.lat,
      'gps_lon': gps.lon,
      'gps_accuracy_m': gps.accuracyM,
      'is_mock_location': gps.isMocked,
      'liveness': liveness,
    };
    final outbox = await _ref.read(outboxStoreProvider.future);
    await outbox.add(OutboxItem(clientUuid: id, kind: OutboxKind.selfPunch, payload: payload, createdAt: now));
    return _awaitOutcome(id, wait);
  }

  /// Kick a sync and poll the outbox item until the server has answered (or [wait] runs out).
  Future<PunchOutcome> _awaitOutcome(String id, Duration wait) async {
    final outbox = await _ref.read(outboxStoreProvider.future);
    final sync = _ref.read(syncControllerProvider.notifier);
    final deadline = DateTime.now().add(wait);
    var first = true;
    while (DateTime.now().isBefore(deadline)) {
      if (first) {
        await sync.syncNow();
        first = false;
      } else {
        await Future<void>.delayed(const Duration(milliseconds: 700));
      }
      final item = await outbox.find(id);
      switch (item?.state) {
        case OutboxState.done:
          return PunchAccepted(item!.result ?? const {});
        case OutboxState.rejected:
          return PunchRejected(item!.result?['reject_reason'] as String?, item.result ?? const {});
        case OutboxState.failed:
          return PunchFailed(item!.lastError ?? 'The server refused this request');
        case OutboxState.pending:
          // A network error interrupted the run: don't spin, it is queued for the next sync.
          if (item!.attempts > 0) return const PunchQueued();
        case null:
          return const PunchQueued();
      }
    }
    return const PunchQueued();
  }

  /// `GET /me/audits` - open spot checks + recent results.
  Future<MyAudits> audits() async => MyAudits.fromJson(await _api.get('/me/audits') as Map<String, dynamic>);

  /// Answer a spot check with a face photo (outbox first, so an offline answer still counts within the grace).
  Future<PunchOutcome> respondAudit({
    required String auditId,
    required Uint8List jpeg,
    required Map<String, dynamic> liveness,
    Duration wait = const Duration(seconds: 25),
  }) async {
    final id = _uuid.v4();
    final now = DateTime.now();
    final outbox = await _ref.read(outboxStoreProvider.future);
    await outbox.add(
      OutboxItem(
        clientUuid: id,
        kind: OutboxKind.selfAuditResponse,
        payload: {
          'audit_id': auditId,
          'client_uuid': id,
          'captured_at': toIsoWithOffset(now),
          'image_base64': base64Encode(jpeg),
          'liveness': liveness,
        },
        createdAt: now,
      ),
    );
    return _awaitOutcome(id, wait);
  }

  /// `GET /me/attendance`
  Future<MyHistory> history({int days = 30}) async =>
      MyHistory.fromJson(await _api.get('/me/attendance', query: {'days': days}) as Map<String, dynamic>);
}

final selfServiceRepositoryProvider = Provider<SelfServiceRepository>(SelfServiceRepository.new);

/// The logged-in staff member's profile; null = not a staff login. `ref.invalidate` to refresh.
/// Re-fetched whenever the session changes (sign-in as someone else).
final myProfileProvider = FutureProvider<MyProfile?>((ref) {
  if (ref.watch(authControllerProvider) is! UserSession) return null;
  return ref.read(selfServiceRepositoryProvider).fetchProfile();
});

final myHistoryProvider = FutureProvider.autoDispose<MyHistory>(
  (ref) => ref.read(selfServiceRepositoryProvider).history(),
);
