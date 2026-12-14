import 'package:flutter_riverpod/flutter_riverpod.dart';

/// How requests authenticate. Kiosk: `X-Device-Key`. Mobile: `Authorization: Bearer`.
sealed class Credentials {
  const Credentials();
}

class NoCredentials extends Credentials {
  const NoCredentials();
}

class BearerCredentials extends Credentials {
  const BearerCredentials(this.token);
  final String token;
}

class DeviceKeyCredentials extends Credentials {
  const DeviceKeyCredentials(this.key);
  final String key;
}

/// In-memory holder read synchronously by the Dio interceptor on every request.
/// The auth layer writes it; persisting it is the job of [SecureStore].
class CredentialsHolder {
  Credentials current = const NoCredentials();

  /// Called when the server answers 401 to an authenticated request (token expired / device disabled).
  void Function()? onUnauthorized;

  Map<String, String> headers() => switch (current) {
    BearerCredentials(:final token) => {'Authorization': 'Bearer $token'},
    DeviceKeyCredentials(:final key) => {'X-Device-Key': key},
    NoCredentials() => const {},
  };
}

final credentialsProvider = Provider<CredentialsHolder>((ref) => CredentialsHolder());
