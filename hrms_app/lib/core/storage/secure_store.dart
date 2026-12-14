import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Everything secret lives here (Android Keystore / iOS Keychain backed). Nothing secret goes in prefs or the DB.
class SecureStore {
  SecureStore([FlutterSecureStorage? storage]) : _s = storage ?? const FlutterSecureStorage();

  final FlutterSecureStorage _s;

  static const _token = 'auth_token';
  static const _user = 'auth_user_json';
  static const _deviceKey = 'device_key';
  static const _station = 'device_station_json';
  static const _outboxKey = 'outbox_key_b64';
  static const _myProfile = 'my_profile_json';

  Future<String?> readToken() => _s.read(key: _token);
  Future<void> writeToken(String v) => _s.write(key: _token, value: v);

  /// Last known `/auth/me` payload, so the mobile app can open offline.
  Future<String?> readUserJson() => _s.read(key: _user);
  Future<void> writeUserJson(String v) => _s.write(key: _user, value: v);

  Future<String?> readDeviceKey() => _s.read(key: _deviceKey);
  Future<void> writeDeviceKey(String v) => _s.write(key: _deviceKey, value: v);

  /// The kiosk's station, so the kiosk can open offline.
  Future<String?> readStationJson() => _s.read(key: _station);
  Future<void> writeStationJson(String v) => _s.write(key: _station, value: v);

  /// AES key that encrypts outbox payloads (face embeddings, GPS) at rest.
  Future<String?> readOutboxKey() => _s.read(key: _outboxKey);
  Future<void> writeOutboxKey(String v) => _s.write(key: _outboxKey, value: v);

  /// Sign-out keeps the outbox key: queued punches must still be sendable after the next login.
  /// Staff profile from `GET /me` (station + geo-fence), cached so the punch screen works offline.
  Future<String?> readMyProfileJson() => _s.read(key: _myProfile);
  Future<void> writeMyProfileJson(String v) => _s.write(key: _myProfile, value: v);

  Future<void> clearSession() async {
    await Future.wait([
      _s.delete(key: _token),
      _s.delete(key: _user),
      _s.delete(key: _deviceKey),
      _s.delete(key: _station),
      _s.delete(key: _myProfile),
    ]);
  }
}

final secureStoreProvider = Provider<SecureStore>((ref) => SecureStore());
