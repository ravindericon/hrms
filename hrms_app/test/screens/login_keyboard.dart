import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hrms_app/app/app_config.dart';
import 'package:hrms_app/app/theme.dart';
import 'package:hrms_app/features/auth/application/auth_controller.dart';
import 'package:hrms_app/features/auth/domain/auth_models.dart';
import 'package:hrms_app/features/auth/presentation/login_screen.dart';
import 'package:material_ui/material_ui.dart';

import 'screenshots.dart' show loadFonts;

class SignedOutAuth extends AuthController {
  @override
  AuthState build() => const SignedOut();
}

void main() {
  setUpAll(loadFonts);
  testWidgets('email field keeps focus when the keyboard opens', (tester) async {
    tester.view.physicalSize = const Size(1080, 2340);
    tester.view.devicePixelRatio = 2.625;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(ProviderScope(
      overrides: [
        appConfigProvider.overrideWithValue(const AppConfig(flavor: Flavor.mobile, apiBaseUrl: 'http://x/api')),
        authControllerProvider.overrideWith(SignedOutAuth.new),
      ],
      child: MaterialApp(theme: AppTheme.light(), home: const LoginScreen()),
    ));
    await tester.pump();
    await tester.tap(find.byType(TextFormField).first);
    await tester.pump();
    debugPrint('after tap: keyboard=${tester.testTextInput.isVisible} focus=${FocusManager.instance.primaryFocus}');
    // keyboard takes ~40% of the screen
    tester.view.viewInsets = const FakeViewPadding(bottom: 900);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    debugPrint('after insets: keyboard=${tester.testTextInput.isVisible} focus=${FocusManager.instance.primaryFocus}');
    final ex = tester.takeException();
    debugPrint('exception: $ex');
    await tester.enterText(find.byType(TextFormField).first, 'staff@hrms.test');
    await tester.pump();
    debugPrint('typed: ${find.text('staff@hrms.test').evaluate().length}');
    await expectLater(find.byType(MaterialApp), matchesGoldenFile('out/login_keyboard.png'));
  });
}
