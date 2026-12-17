import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/network/credentials.dart';
import '../../../core/storage/secure_store.dart';
import '../domain/auth_models.dart';

class AuthRepository {
  AuthRepository(this._api, this._store, this._creds);

  final ApiClient _api;
  final SecureStore _store;
  final CredentialsHolder _creds;

  // ---------- mobile: user login ----------

  Future<AuthUser> login(String email, String password) async {
    final res =
        await _api.post('/auth/login', body: {'email': email.trim(), 'password': password}) as Map<String, dynamic>;
    return _startSession(res);
  }

  // ---------- mobile: self-onboarding (no login yet) ----------

  /// Branches a new employee can pick: `[{id, code, name}]`.
  Future<List<({String id, String code, String name})>> onboardingBranches() async {
    final rows = await _api.get('/onboarding/branches') as List;
    return [
      for (final r in rows.cast<Map<String, dynamic>>())
        (id: r['id'] as String, code: r['code'] as String, name: r['name'] as String),
    ];
  }

  /// Creates the employee (pending KYC) with their face, and signs straight in.
  Future<AuthUser> register(Map<String, dynamic> body) async =>
      _startSession(await _api.post('/onboarding/register', body: body) as Map<String, dynamic>);

  Future<AuthUser> _startSession(Map<String, dynamic> res) async {
    final token = res['token'] as String;
    final user = AuthUser.fromJson(res['user'] as Map<String, dynamic>);
    _creds.current = BearerCredentials(token);
    await _store.writeToken(token);
    await _store.writeUserJson(jsonEncode(user.toJson()));
    return user;
  }

  /// Saved token -> fresh `/auth/me`; offline falls back to the cached user. Null = must log in.
  Future<AuthUser?> restoreUser() async {
    final token = await _store.readToken();
    if (token == null) return null;
    _creds.current = BearerCredentials(token);
    try {
      final user = AuthUser.fromJson(await _api.get('/auth/me') as Map<String, dynamic>);
      await _store.writeUserJson(jsonEncode(user.toJson()));
      return user;
    } on ApiException catch (e) {
      if (!e.isNetwork) {
        await signOut();
        return null;
      }
      final cached = await _store.readUserJson();
      return cached == null ? null : AuthUser.fromJson(jsonDecode(cached) as Map<String, dynamic>);
    }
  }

  // ---------- kiosk: device key ----------

  /// The key `dk_…` is shown once in the dashboard (Configuration → Devices). There is no device "me"
  /// endpoint: a valid key returns exactly its own station from `GET /stations`.
  Future<Station> activateDevice(String deviceKey) async {
    final key = deviceKey.trim();
    _creds.current = DeviceKeyCredentials(key);
    try {
      final station = await _fetchDeviceStation();
      await _store.writeDeviceKey(key);
      return station;
    } catch (_) {
      _creds.current = const NoCredentials();
      rethrow;
    }
  }

  Future<Station?> restoreDevice() async {
    final key = await _store.readDeviceKey();
    if (key == null) return null;
    _creds.current = DeviceKeyCredentials(key);
    try {
      return await _fetchDeviceStation();
    } on ApiException catch (e) {
      if (!e.isNetwork) {
        await signOut();
        return null;
      }
      final cached = await _store.readStationJson();
      return cached == null ? null : Station.fromJson(jsonDecode(cached) as Map<String, dynamic>);
    }
  }

  Future<Station> _fetchDeviceStation() async {
    final list = (await _api.get('/stations') as List).cast<Map<String, dynamic>>();
    if (list.length != 1) {
      throw ApiException('This key is not a station device key (got ${list.length} stations)', statusCode: 403);
    }
    final station = Station.fromJson(list.single);
    await _store.writeStationJson(jsonEncode(station.toJson()));
    return station;
  }

  Future<void> signOut() async {
    _creds.current = const NoCredentials();
    await _store.clearSession();
  }
}

final authRepositoryProvider = Provider<AuthRepository>(
  (ref) => AuthRepository(ref.watch(apiClientProvider), ref.watch(secureStoreProvider), ref.watch(credentialsProvider)),
);
