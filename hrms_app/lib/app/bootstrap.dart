import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'app.dart';
import 'app_config.dart';

Future<void> bootstrap(Flavor flavor) async {
  WidgetsFlutterBinding.ensureInitialized();
  final config = AppConfig(flavor: flavor, apiBaseUrl: AppConfig.defaultBaseUrl);
  runApp(ProviderScope(overrides: [appConfigProvider.overrideWithValue(config)], child: const HrmsApp()));
}
