/// One queued request. Attendance punches and audit responses are always written here first and only
/// leave once the server has answered 200 for their `client_uuid` (contract: "never queue-and-forget").
enum OutboxKind {
  /// Device/kiosk punch with a precomputed embedding -> `POST /attendance/sync` (batched).
  attendance,
  auditResponse,

  /// User-app punch by the logged-in staff member, carrying a face photo -> `POST /me/punch` (one by one).
  selfPunch,

  /// User-app answer to a spot check (face photo) -> `POST /me/audits/{audit_id}/respond`.
  selfAuditResponse,
}

enum OutboxState {
  /// Waiting to be sent (or to be retried after a network/server error).
  pending,

  /// Server recorded it (accepted, or a duplicate of something already recorded).
  done,

  /// Server recorded it as rejected (face_mismatch, outside_geofence, ...). Final; show it, never retry.
  rejected,

  /// Server refused the payload (4xx). Final; needs a human to look at it.
  failed,
}

class OutboxItem {
  const OutboxItem({
    required this.clientUuid,
    required this.kind,
    required this.payload,
    required this.createdAt,
    this.state = OutboxState.pending,
    this.attempts = 0,
    this.lastError,
    this.result,
  });

  final String clientUuid;
  final OutboxKind kind;

  /// Exact request body. For [OutboxKind.auditResponse] it also carries `audit_id` (stripped before sending).
  final Map<String, dynamic> payload;
  final DateTime createdAt;
  final OutboxState state;
  final int attempts;
  final String? lastError;

  /// Server response for finished items (status, reject_reason, score...). Embeddings are never kept here.
  final Map<String, dynamic>? result;

  OutboxItem copyWith({OutboxState? state, int? attempts, String? lastError, Map<String, dynamic>? result}) =>
      OutboxItem(
        clientUuid: clientUuid,
        kind: kind,
        payload: payload,
        createdAt: createdAt,
        state: state ?? this.state,
        attempts: attempts ?? this.attempts,
        lastError: lastError ?? this.lastError,
        result: result ?? this.result,
      );
}
