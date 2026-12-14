import 'dart:convert';

import 'package:drift/drift.dart';

import '../storage/app_database.dart';
import '../storage/payload_cipher.dart';
import 'outbox_item.dart';
import 'outbox_store.dart';

class DriftOutboxStore implements OutboxStore {
  DriftOutboxStore(this._db, this._cipher);

  final AppDatabase _db;
  final PayloadCipher _cipher;

  @override
  Future<void> add(OutboxItem item) async {
    final now = DateTime.now();
    await _db
        .into(_db.outboxItems)
        .insert(
          OutboxItemsCompanion.insert(
            clientUuid: item.clientUuid,
            kind: item.kind.name,
            payload: Uint8List.fromList(await _cipher.encryptJson(item.payload)),
            createdAt: item.createdAt,
            updatedAt: now,
          ),
        );
  }

  @override
  Future<List<OutboxItem>> pending({OutboxKind? kind, int limit = 500}) async {
    final q = _db.select(_db.outboxItems)
      ..where((t) => t.state.equals(OutboxState.pending.name))
      ..orderBy([(t) => OrderingTerm.asc(t.createdAt)])
      ..limit(limit);
    if (kind != null) q.where((t) => t.kind.equals(kind.name));
    return Future.wait((await q.get()).map(_toItem));
  }

  @override
  Future<List<OutboxItem>> problems({int limit = 50}) async {
    final q = _db.select(_db.outboxItems)
      ..where((t) => t.state.isIn([OutboxState.rejected.name, OutboxState.failed.name]))
      ..orderBy([(t) => OrderingTerm.desc(t.updatedAt)])
      ..limit(limit);
    return Future.wait((await q.get()).map(_toItem));
  }

  @override
  Future<void> markDone(String clientUuid, Map<String, dynamic> result) =>
      _finish(clientUuid, OutboxState.done, result: result);

  @override
  Future<void> markRejected(String clientUuid, Map<String, dynamic> result) =>
      _finish(clientUuid, OutboxState.rejected, result: result);

  @override
  Future<void> markFailed(String clientUuid, String error) => _finish(clientUuid, OutboxState.failed, error: error);

  @override
  Future<void> recordAttempt(String clientUuid, String error) async {
    await _db.customUpdate(
      'UPDATE outbox_items SET attempts = attempts + 1, last_error = ?, updated_at = ? WHERE client_uuid = ?',
      variables: [Variable.withString(error), Variable.withDateTime(DateTime.now()), Variable.withString(clientUuid)],
      updates: {_db.outboxItems},
    );
  }

  @override
  Stream<int> watchPendingCount() {
    final count = _db.outboxItems.clientUuid.count();
    final q = _db.selectOnly(_db.outboxItems)
      ..addColumns([count])
      ..where(_db.outboxItems.state.equals(OutboxState.pending.name));
    return q.map((row) => row.read(count) ?? 0).watchSingle();
  }

  @override
  Future<OutboxItem?> find(String clientUuid) async {
    final r = await (_db.select(_db.outboxItems)..where((t) => t.clientUuid.equals(clientUuid))).getSingleOrNull();
    return r == null ? null : _toItem(r);
  }

  /// Finished items: the encrypted payload (embedding, GPS) is wiped; only the server result is kept.
  Future<void> _finish(String clientUuid, OutboxState state, {Map<String, dynamic>? result, String? error}) async {
    await (_db.update(_db.outboxItems)..where((t) => t.clientUuid.equals(clientUuid))).write(
      OutboxItemsCompanion(
        state: Value(state.name),
        payload: Value(Uint8List(0)),
        result: Value(result == null ? null : jsonEncode(result)),
        lastError: Value(error),
        updatedAt: Value(DateTime.now()),
      ),
    );
  }

  Future<OutboxItem> _toItem(OutboxRow r) async => OutboxItem(
    clientUuid: r.clientUuid,
    kind: OutboxKind.values.byName(r.kind),
    payload: r.payload.isEmpty ? const {} : await _cipher.decryptJson(r.payload),
    createdAt: r.createdAt,
    state: OutboxState.values.byName(r.state),
    attempts: r.attempts,
    lastError: r.lastError,
    result: r.result == null ? null : jsonDecode(r.result!) as Map<String, dynamic>,
  );
}
