import 'dart:async';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../network/api_client.dart';
import '../network/api_exception.dart';
import '../storage/app_database.dart';
import '../storage/payload_cipher.dart';
import '../storage/secure_store.dart';
import 'drift_outbox_store.dart';
import 'outbox_store.dart';
import 'sync_engine.dart';

final appDatabaseProvider = Provider<AppDatabase>((ref) {
  final db = AppDatabase();
  ref.onDispose(db.close);
  return db;
});

final outboxStoreProvider = FutureProvider<OutboxStore>((ref) async {
  final cipher = await PayloadCipher.load(ref.watch(secureStoreProvider));
  return DriftOutboxStore(ref.watch(appDatabaseProvider), cipher);
});

final pendingCountProvider = StreamProvider<int>((ref) async* {
  final store = await ref.watch(outboxStoreProvider.future);
  yield* store.watchPendingCount();
});

class SyncStatus {
  const SyncStatus({this.running = false, this.lastSyncAt, this.lastReport, this.lastError});
  final bool running;

  /// Last run that reached the server and finished without interruption.
  final DateTime? lastSyncAt;
  final SyncReport? lastReport;
  final String? lastError;

  SyncStatus copyWith({bool? running, DateTime? lastSyncAt, SyncReport? lastReport, String? lastError}) => SyncStatus(
    running: running ?? this.running,
    lastSyncAt: lastSyncAt ?? this.lastSyncAt,
    lastReport: lastReport ?? this.lastReport,
    lastError: lastError,
  );
}

/// Runs the [SyncEngine] when connectivity returns, on a timer, and on demand ([syncNow]).
/// Started by the home screens once a session exists.
class SyncController extends Notifier<SyncStatus> {
  static const interval = Duration(minutes: 1);

  Timer? _timer;
  StreamSubscription<List<ConnectivityResult>>? _connSub;

  @override
  SyncStatus build() {
    ref.onDispose(() {
      _timer?.cancel();
      _connSub?.cancel();
    });
    return const SyncStatus();
  }

  void start() {
    if (_timer != null) return;
    _timer = Timer.periodic(interval, (_) => syncNow());
    _connSub = Connectivity().onConnectivityChanged.listen((r) {
      if (!r.contains(ConnectivityResult.none)) syncNow();
    });
    syncNow();
  }

  void stop() {
    _timer?.cancel();
    _connSub?.cancel();
    _timer = null;
    _connSub = null;
  }

  bool _again = false;

  Future<void> syncNow() async {
    if (state.running) {
      _again = true; // something was queued mid-run: go once more when this run ends
      return;
    }
    _again = false;
    state = state.copyWith(running: true, lastError: state.lastError);
    try {
      final store = await ref.read(outboxStoreProvider.future);
      final report = await SyncEngine(ref.read(apiClientProvider), store).flush();
      state = state.copyWith(
        running: false,
        lastReport: report,
        lastSyncAt: report.interrupted ? null : DateTime.now(),
        lastError: report.error,
      );
    } on ApiException catch (e) {
      // 401: the API client already notified the auth layer, which signs out.
      state = state.copyWith(running: false, lastError: e.message);
      return;
    }
    if (_again && !(state.lastReport?.interrupted ?? false)) await syncNow();
  }
}

final syncControllerProvider = NotifierProvider<SyncController, SyncStatus>(SyncController.new);
