import 'outbox_item.dart';

/// Persistence for the offline queue. Production: [DriftOutboxStore] (SQLite, payloads AES-GCM encrypted).
/// Tests: an in-memory implementation.
abstract class OutboxStore {
  Future<void> add(OutboxItem item);

  /// Oldest first.
  Future<List<OutboxItem>> pending({OutboxKind? kind, int limit = 500});

  Future<void> markDone(String clientUuid, Map<String, dynamic> result);
  Future<void> markRejected(String clientUuid, Map<String, dynamic> result);
  Future<void> markFailed(String clientUuid, String error);

  /// Still pending; remember the error and bump the attempt count.
  Future<void> recordAttempt(String clientUuid, String error);

  /// Items needing attention in the UI (rejected / failed), newest first.
  Future<List<OutboxItem>> problems({int limit = 50});

  Stream<int> watchPendingCount();

  /// One item by id, whatever its state (null once it no longer exists).
  Future<OutboxItem?> find(String clientUuid);
}
