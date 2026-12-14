import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hrms_app/core/network/api_client.dart';
import 'package:hrms_app/core/network/api_exception.dart';
import 'package:hrms_app/core/sync/outbox_item.dart';
import 'package:hrms_app/core/sync/outbox_store.dart';
import 'package:hrms_app/core/sync/sync_engine.dart';

class MemoryOutboxStore implements OutboxStore {
  final items = <String, OutboxItem>{};

  @override
  Future<void> add(OutboxItem item) async => items[item.clientUuid] = item;

  @override
  Future<List<OutboxItem>> pending({OutboxKind? kind, int limit = 500}) async => items.values
      .where((i) => i.state == OutboxState.pending && (kind == null || i.kind == kind))
      .take(limit)
      .toList();

  @override
  Future<void> markDone(String id, Map<String, dynamic> r) async =>
      items[id] = items[id]!.copyWith(state: OutboxState.done, result: r);

  @override
  Future<void> markRejected(String id, Map<String, dynamic> r) async =>
      items[id] = items[id]!.copyWith(state: OutboxState.rejected, result: r);

  @override
  Future<void> markFailed(String id, String e) async =>
      items[id] = items[id]!.copyWith(state: OutboxState.failed, lastError: e);

  @override
  Future<void> recordAttempt(String id, String e) async =>
      items[id] = items[id]!.copyWith(attempts: items[id]!.attempts + 1, lastError: e);

  @override
  Future<List<OutboxItem>> problems({int limit = 50}) async =>
      items.values.where((i) => i.state == OutboxState.rejected || i.state == OutboxState.failed).toList();

  @override
  Stream<int> watchPendingCount() => const Stream.empty();

  @override
  Future<OutboxItem?> find(String clientUuid) async => items[clientUuid];

  OutboxState stateOf(String id) => items[id]!.state;
}

/// Answers POSTs with a handler; records the paths called.
class FakeApi extends ApiClient {
  FakeApi(this.handler) : super(Dio());

  final Object? Function(String path, Object? body) handler;
  final calls = <String>[];

  @override
  Future<dynamic> post(String path, {Object? body, Map<String, dynamic>? query}) async {
    calls.add(path);
    final r = handler(path, body);
    if (r is ApiException) throw r;
    return r;
  }
}

OutboxItem punch(String id) => OutboxItem(
      clientUuid: id,
      kind: OutboxKind.attendance,
      payload: {'client_uuid': id},
      createdAt: DateTime(2026),
    );

OutboxItem selfPunch(String id) => OutboxItem(
      clientUuid: id,
      kind: OutboxKind.selfPunch,
      payload: {'client_uuid': id, 'image_base64': 'x'},
      createdAt: DateTime(2026),
    );

void main() {
  late MemoryOutboxStore store;

  setUp(() => store = MemoryOutboxStore());

  test('self punches go one by one to /me/punch; 422 is final, rejected is recorded', () async {
    for (final id in ['ok', 'bad', 'rej']) {
      await store.add(selfPunch(id));
    }
    final api = FakeApi((path, body) {
      final id = (body as Map)['client_uuid'];
      if (id == 'bad') return const ApiException('No face found in the photo', statusCode: 422);
      return {'client_uuid': id, 'status': id == 'ok' ? 'accepted' : 'rejected', 'duplicate': false};
    });

    final report = await SyncEngine(api, store).flush();

    expect(api.calls, ['/me/punch', '/me/punch', '/me/punch']);
    expect(store.stateOf('ok'), OutboxState.done);
    expect(store.stateOf('bad'), OutboxState.failed);
    expect(store.stateOf('rej'), OutboxState.rejected);
    expect(report.accepted, 1);
    expect(report.rejected, 1);
    expect(report.failed, 1);
  });

  test('spot-check answers go to /me/audits/{id}/respond; non_compliant is recorded as rejected', () async {
    for (final id in ['v', 'n']) {
      await store.add(OutboxItem(
        clientUuid: id,
        kind: OutboxKind.selfAuditResponse,
        payload: {'audit_id': 'A-$id', 'client_uuid': id},
        createdAt: DateTime.now(),
      ));
    }
    final bodies = <Map>[];
    final api = FakeApi((path, body) {
      bodies.add(body as Map);
      return {'id': path, 'status': body['client_uuid'] == 'v' ? 'verified' : 'non_compliant'};
    });

    await SyncEngine(api, store).flush();

    expect(api.calls, ['/me/audits/A-v/respond', '/me/audits/A-n/respond']);
    expect(bodies.every((b) => !b.containsKey('audit_id') && b['is_offline'] == false), isTrue);
    expect(store.stateOf('v'), OutboxState.done);
    expect(store.stateOf('n'), OutboxState.rejected);
    expect(store.items['n']!.result!['reject_reason'], 'non_compliant');
  });

  test('self punch network failure stays pending and stops the run', () async {
    await store.add(selfPunch('a'));
    await store.add(punch('b'));
    final api = FakeApi((_, _) => const ApiException('Cannot reach the server'));

    final report = await SyncEngine(api, store).flush();

    expect(api.calls, ['/me/punch']);
    expect(store.stateOf('a'), OutboxState.pending);
    expect(store.stateOf('b'), OutboxState.pending);
    expect(report.interrupted, isTrue);
  });

  test('accepted, rejected, duplicate and invalid events each end in the right state', () async {
    for (final id in ['a', 'r', 'd', 'e']) {
      await store.add(punch(id));
    }
    final api = FakeApi((path, body) => {
          'results': [
            {'client_uuid': 'a', 'status': 'accepted', 'duplicate': false},
            {'client_uuid': 'r', 'status': 'rejected', 'duplicate': false, 'reject_reason': 'face_mismatch'},
            {'client_uuid': 'd', 'status': 'accepted', 'duplicate': true},
            {'client_uuid': 'e', 'status': 'error', 'error': 'Invalid staff_id', 'http_status': 404},
          ],
        });

    final report = await SyncEngine(api, store).flush();

    expect(api.calls, ['/attendance/sync']);
    expect(store.stateOf('a'), OutboxState.done);
    expect(store.stateOf('r'), OutboxState.rejected);
    expect(store.stateOf('d'), OutboxState.done);
    expect(store.stateOf('e'), OutboxState.failed);
    expect(report.accepted, 1);
    expect(report.rejected, 1);
    expect(report.duplicates, 1);
    expect(report.failed, 1);
    expect(report.interrupted, isFalse);
  });

  test('network failure keeps everything pending and stops', () async {
    await store.add(punch('a'));
    final api = FakeApi((_, _) => const ApiException('Cannot reach the server'));

    final report = await SyncEngine(api, store).flush();

    expect(store.stateOf('a'), OutboxState.pending);
    expect(store.items['a']!.attempts, 1);
    expect(report.interrupted, isTrue);
  });

  test('retryable per-event error stays pending without looping', () async {
    await store.add(punch('a'));
    final api = FakeApi((_, _) => {
          'results': [
            {'client_uuid': 'a', 'status': 'error', 'error': 'db busy', 'http_status': 503},
          ],
        });

    await SyncEngine(api, store).flush();

    expect(api.calls.length, 1);
    expect(store.stateOf('a'), OutboxState.pending);
  });

  test('401 is rethrown so the app can sign out', () async {
    await store.add(punch('a'));
    final api = FakeApi((_, _) => const ApiException('Invalid device key', statusCode: 401));

    expect(SyncEngine(api, store).flush(), throwsA(isA<ApiException>()));
  });

  test('audit responses: audit_id goes in the path, 409 is final', () async {
    await store.add(OutboxItem(
      clientUuid: 'x',
      kind: OutboxKind.auditResponse,
      payload: {'audit_id': 'A1', 'client_uuid': 'x'},
      createdAt: DateTime(2026),
    ));
    Object? sentBody;
    final api = FakeApi((path, body) {
      sentBody = body;
      return const ApiException('Already resolved', statusCode: 409);
    });

    await SyncEngine(api, store).flush();

    expect(api.calls, ['/audit-attendance/A1/respond']);
    expect((sentBody as Map).containsKey('audit_id'), isFalse);
    expect(store.stateOf('x'), OutboxState.failed);
  });
}
