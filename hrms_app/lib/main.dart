// Default entry point (`flutter run` with no -t) starts the mobile flavor.
// Kiosk: flutter run -t lib/main_kiosk.dart
import 'app/app_config.dart';
import 'app/bootstrap.dart';

void main() => bootstrap(Flavor.mobile);
