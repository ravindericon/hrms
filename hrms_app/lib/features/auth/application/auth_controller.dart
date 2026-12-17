import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../app/app_config.dart';
import '../../../core/network/credentials.dart';
import '../../../core/sync/sync_providers.dart';
import '../data/auth_repository.dart';
import '../domain/auth_models.dart';

class AuthController extends Notifier<AuthState> {
  @override
  AuthState build() {
    ref.read(credentialsProvider).onUnauthorized = () => signOut(message: 'Session expired. Please sign in again.');
    Future.microtask(_restore);
    return const AuthLoading();
  }

  AuthRepository get _repo => ref.read(authRepositoryProvider);

  Future<void> _restore() async {
    if (ref.read(appConfigProvider).isKiosk) {
      final station = await _repo.restoreDevice();
      state = station == null ? const SignedOut() : DeviceSession(station);
    } else {
      final user = await _repo.restoreUser();
      state = user == null ? const SignedOut() : UserSession(user);
    }
  }

  /// Throws ApiException on failure so the form can show the message.
  Future<void> login(String email, String password) async {
    state = UserSession(await _repo.login(email, password));
  }

  Future<void> register(Map<String, dynamic> body) async {
    state = UserSession(await _repo.register(body));
  }

  Future<void> activateDevice(String key) async {
    state = DeviceSession(await _repo.activateDevice(key));
  }

  Future<void> signOut({String? message}) async {
    ref.read(syncControllerProvider.notifier).stop();
    await _repo.signOut();
    state = SignedOut(message: message);
  }
}

final authControllerProvider = NotifierProvider<AuthController, AuthState>(AuthController.new);
