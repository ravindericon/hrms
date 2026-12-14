import '../network/api_client.dart';
import '../network/api_exception.dart';
import 'outbox_item.dart';
import 'outbox_store.dart';

class SyncReport {
  int sent = 0;
  int accepted = 0;
  int rejected = 0;
  int duplicates = 0;
  int failed = 0;

  /// True when the run stopped early on a network/server error; remaining items stay pending.
  bool interrupted = false;
  String? error;

  @override
  String toString() =>
      'SyncReport(sent=$sent accepted=$accepted rejected=$rejected dup=$duplicates failed=$failed interrupted=$interrupted)';
}

/// Drains the outbox following the Phase 2 contract:
///  * attendance in batches via `POST /attendance/sync` (≤ 500); one bad event never fails the batch
///  * audit responses one by one via `POST /audit-attendance/{id}/respond`
///  * user-app punches (face photo) one by one via `POST /me/punch`
///  * any 200 for a `client_uuid` removes it from the queue (duplicates included)
///  * network / 5xx -> keep and retry later; 4xx -> mark failed, never loop on it
///  * 401 -> rethrown so the app can send the user back to login / activation
class SyncEngine {
  SyncEngine(this._api, this._store);

  final ApiClient _api;
  final OutboxStore _store;

  static const batchSize = 500;

  Future<SyncReport> flush() async {
    final report = SyncReport();
    try {
      await _flushSelfAudits(report);
      if (!report.interrupted) await _flushSelfPunches(report);
      if (!report.interrupted) await _flushAttendance(report);
      if (!report.interrupted) await _flushAuditResponses(report);
    } on ApiException catch (e) {
      if (e.isUnauthorized) rethrow;
      report
        ..interrupted = true
        ..error = e.message;
    }
    return report;
  }

  Future<void> _flushAttendance(SyncReport report) async {
    while (true) {
      final batch = await _store.pending(kind: OutboxKind.attendance, limit: batchSize);
      if (batch.isEmpty) return;
      final Map<String, dynamic> res;
      try {
        res = await _api.post(
          '/attendance/sync',
          body: {'events': batch.map((i) => i.payload).toList()},
        ) as Map<String, dynamic>;
      } on ApiException catch (e) {
        if (e.isUnauthorized) rethrow;
        if (e.isRetryable) {
          for (final i in batch) {
            await _store.recordAttempt(i.clientUuid, e.message);
          }
          report
            ..interrupted = true
            ..error = e.message;
          return;
        }
        // The whole request was refused (e.g. 422 on the envelope). Fall back to one-by-one so a single
        // malformed event cannot block the queue forever.
        await _sendIndividually(batch, report);
        if (report.interrupted) return;
        continue;
      }
      final results = (res['results'] as List).cast<Map<String, dynamic>>();
      var keptPending = 0;
      for (final r in results) {
        if (!await _applyAttendanceResult(r, report)) keptPending++;
      }
      // Items left pending (retryable per-event errors, or not mentioned by the server) would come back
      // in the next batch: stop here and let the next sync run retry them.
      if (keptPending > 0 || results.length < batch.length || batch.length < batchSize) return;
    }
  }

  /// Spot checks go first: they have a deadline.
  Future<void> _flushSelfAudits(SyncReport report) async {
    final items = await _store.pending(kind: OutboxKind.selfAuditResponse, limit: 50);
    for (final i in items) {
      final body = Map<String, dynamic>.of(i.payload);
      final auditId = body.remove('audit_id') as String;
      // Answers that sat in the queue count as offline: the server then honours the offline grace period.
      body['is_offline'] = DateTime.now().difference(i.createdAt) > const Duration(seconds: 45);
      try {
        final r = await _api.post('/me/audits/$auditId/respond', body: body) as Map<String, dynamic>;
        report.sent++;
        if (r['status'] == 'verified') {
          await _store.markDone(i.clientUuid, r);
          report.accepted++;
        } else {
          await _store.markRejected(i.clientUuid, {...r, 'reject_reason': r['status']});
          report.rejected++;
        }
      } on ApiException catch (e) {
        if (e.isUnauthorized) rethrow;
        if (e.isRetryable) {
          await _store.recordAttempt(i.clientUuid, e.message);
          report
            ..interrupted = true
            ..error = e.message;
          return;
        }
        // 409 = already resolved / window closed; 404/422 = invalid. Final.
        await _store.markFailed(i.clientUuid, e.message);
        report.failed++;
      }
    }
  }

  Future<void> _flushSelfPunches(SyncReport report) async {
    final items = await _store.pending(kind: OutboxKind.selfPunch, limit: 50);
    for (final i in items) {
      try {
        final r = await _api.post('/me/punch', body: i.payload) as Map<String, dynamic>;
        await _applyAttendanceResult(r, report);
      } on ApiException catch (e) {
        if (e.isUnauthorized) rethrow;
        if (e.isRetryable) {
          await _store.recordAttempt(i.clientUuid, e.message);
          report
            ..interrupted = true
            ..error = e.message;
          return;
        }
        // 422 = photo unusable (no face...), 404 = login not linked to staff: final, shown to the user.
        await _store.markFailed(i.clientUuid, e.message);
        report.failed++;
      }
    }
  }

  Future<void> _sendIndividually(List<OutboxItem> items, SyncReport report) async {
    for (final i in items) {
      try {
        final r = await _api.post('/attendance', body: i.payload) as Map<String, dynamic>;
        await _applyAttendanceResult(r, report);
      } on ApiException catch (e) {
        if (e.isUnauthorized) rethrow;
        if (e.isRetryable) {
          await _store.recordAttempt(i.clientUuid, e.message);
          report
            ..interrupted = true
            ..error = e.message;
          return;
        }
        await _store.markFailed(i.clientUuid, e.message);
        report.failed++;
      }
    }
  }

  /// Returns false when the item stays pending.
  Future<bool> _applyAttendanceResult(Map<String, dynamic> r, SyncReport report) async {
    final id = r['client_uuid'] as String;
    report.sent++;
    if (r['status'] == 'error') {
      final status = r['http_status'] as int?;
      final err = (r['error'] as String?) ?? 'Invalid event';
      final e = ApiException(err, statusCode: status);
      if (e.isRetryable) {
        await _store.recordAttempt(id, err);
        return false;
      }
      await _store.markFailed(id, err);
      report.failed++;
      return true;
    }
    if (r['duplicate'] == true) report.duplicates++;
    if (r['status'] == 'rejected') {
      await _store.markRejected(id, r);
      report.rejected++;
    } else {
      await _store.markDone(id, r);
      if (r['duplicate'] != true) report.accepted++;
    }
    return true;
  }

  Future<void> _flushAuditResponses(SyncReport report) async {
    final items = await _store.pending(kind: OutboxKind.auditResponse);
    for (final i in items) {
      final body = Map<String, dynamic>.of(i.payload);
      final auditId = body.remove('audit_id') as String;
      try {
        final r = await _api.post('/audit-attendance/$auditId/respond', body: body) as Map<String, dynamic>;
        report.sent++;
        if (r['response_status'] == 'non_compliant') {
          await _store.markRejected(i.clientUuid, r);
          report.rejected++;
        } else {
          await _store.markDone(i.clientUuid, r);
          report.accepted++;
        }
      } on ApiException catch (e) {
        if (e.isUnauthorized) rethrow;
        if (e.isRetryable) {
          await _store.recordAttempt(i.clientUuid, e.message);
          report
            ..interrupted = true
            ..error = e.message;
          return;
        }
        // 409 = already resolved by a different submission; 404/422 = invalid. Either way final.
        await _store.markFailed(i.clientUuid, e.message);
        report.failed++;
      }
    }
  }
}
