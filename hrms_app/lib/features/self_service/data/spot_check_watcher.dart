import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/api_exception.dart';
import 'my_models.dart';
import 'self_service_repository.dart';

/// Polls `GET /me/audits` while a staff session is on screen (stand-in for push notifications).
/// Keeps the last good answer when a poll fails (offline).
class SpotCheckWatcher extends AsyncNotifier<MyAudits> {
  static const interval = Duration(seconds: 20);
  Timer? _timer;

  @override
  Future<MyAudits> build() async {
    _timer = Timer.periodic(interval, (_) => refresh());
    ref.onDispose(() => _timer?.cancel());
    return ref.read(selfServiceRepositoryProvider).audits();
  }

  Future<void> refresh() async {
    try {
      final a = await ref.read(selfServiceRepositoryProvider).audits();
      state = AsyncData(a);
    } on ApiException catch (e, st) {
      if (!state.hasValue) state = AsyncError(e, st);
    }
  }
}

final spotCheckWatcherProvider = AsyncNotifierProvider.autoDispose<SpotCheckWatcher, MyAudits>(SpotCheckWatcher.new);
