import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Which app is being built. Same codebase, different entry point (`main_kiosk.dart` / `main_mobile.dart`).
enum Flavor { kiosk, mobile }

class AppConfig {
  const AppConfig({required this.flavor, required this.apiBaseUrl});

  final Flavor flavor;

  /// Includes the `/api` prefix, e.g. `http://10.0.2.2:8000/api`.
  final String apiBaseUrl;

  bool get isKiosk => flavor == Flavor.kiosk;

  /// Override with `--dart-define=API_BASE_URL=http://192.168.1.20:8000/api`.
  /// Default `10.0.2.2` is the host machine as seen from the Android emulator.
  static const String defaultBaseUrl = String.fromEnvironment('API_BASE_URL', defaultValue: 'http://10.0.2.2:8000/api');
}

/// Overridden in [bootstrap]; reading it without an override is a programming error.
final appConfigProvider = Provider<AppConfig>(
  (ref) => throw UnimplementedError('appConfigProvider must be overridden in bootstrap()'),
);
