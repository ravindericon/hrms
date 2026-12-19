// Renders the main screens with real API data into PNGs for design review.
// Not part of the normal test run (no _test suffix). Run:
//   flutter test --update-goldens test/screens/screenshots.dart
import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hrms_app/app/app_config.dart';
import 'package:hrms_app/app/theme.dart';
import 'package:hrms_app/core/location/location_service.dart';
import 'package:hrms_app/core/network/api_client.dart';
import 'package:hrms_app/core/sync/outbox_store.dart';
import 'package:hrms_app/core/sync/sync_providers.dart';
import 'package:hrms_app/features/auth/application/auth_controller.dart';
import 'package:hrms_app/features/auth/domain/auth_models.dart';
import 'package:hrms_app/features/auth/presentation/login_screen.dart';
import 'package:hrms_app/features/hr/presentation/attendance_calendar_screen.dart';
import 'package:hrms_app/features/hr/presentation/documents_screen.dart';
import 'package:hrms_app/features/hr/presentation/payslips_screen.dart';
import 'package:hrms_app/features/leave/presentation/apply_leave_screen.dart';
import 'package:hrms_app/features/leave/presentation/my_leave_screen.dart';
import 'package:hrms_app/features/self_service/data/my_models.dart';
import 'package:hrms_app/features/social/presentation/feed_screen.dart';
import 'package:hrms_app/features/social/presentation/people_screen.dart';
import 'package:hrms_app/features/social/presentation/staff_shell.dart';
import 'package:hrms_app/features/onboarding/presentation/pending_approval_screen.dart';
import 'package:hrms_app/features/onboarding/presentation/register_screen.dart';
import 'package:hrms_app/features/kyc/presentation/kyc_screens.dart';
import 'package:hrms_app/features/regularization/presentation/regularize_form_screen.dart';
import 'package:material_ui/material_ui.dart';

import '../core/sync_engine_test.dart' show MemoryOutboxStore;

const fx = 'test/screens/fixtures';
dynamic fixture(String n) => jsonDecode(File('$fx/$n.json').readAsStringSync());

class FixtureApi extends ApiClient {
  FixtureApi() : super(Dio());
  @override
  Future<dynamic> get(String path, {Map<String, dynamic>? query}) async {
    if (path.startsWith('/directory/')) return fixture('profile');
    return fixture(path.substring(1).replaceAll('/', '_'));
  }
}

class FakeLocation extends LocationService {
  @override
  Future<GpsFix> currentFix({Duration timeout = const Duration(seconds: 20)}) async =>
      const GpsFix(lat: 28.6201, lon: 77.3801, accuracyM: 8);
}

var authFixture = 'user';

class FakeAuth extends AuthController {
  @override
  AuthState build() => UserSession(AuthUser.fromJson(fixture(authFixture) as Map<String, dynamic>));
}

Future<void> loadFonts() async {
  Future<void> load(String family, List<String> files) async {
    final l = FontLoader(family);
    for (final f in files) {
      l.addFont(Future.value(ByteData.sublistView(File(f).readAsBytesSync())));
    }
    await l.load();
  }

  final home = Platform.environment['HOME'];
  await load('Inter', [for (final w in ['Regular', 'Medium', 'SemiBold', 'Bold']) 'assets/fonts/Inter-$w.ttf']);
  await load('MaterialIcons', ['$home/development/flutter/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf']);
}

void main() {
  setUpAll(loadFonts);

  final me = MyProfile.fromJson(fixture('me') as Map<String, dynamic>);
  final pendingJson = jsonDecode(jsonEncode(fixture('me'))) as Map<String, dynamic>;
  (pendingJson['staff'] as Map)['status'] = 'pending_kyc';
  final pending = MyProfile.fromJson(pendingJson);
  final profileId = (fixture('profile') as Map)['id'] as String;
  final screens = <String, Widget>{
    'login': const LoginScreen(),
    'home': StaffShell(me: me),
    'calendar': const AttendanceCalendarScreen(),
    'feed': const FeedScreen(),
    'people': const PeopleScreen(),
    'profile': ProfileScreen(id: profileId),
    'payslips': const PayslipsScreen(),
    'leave': const MyLeaveScreen(),
    'apply_leave': const ApplyLeaveScreen(),
    'documents': const DocumentsScreen(),
    'register_1': const RegisterScreen(),
    'register_2': const RegisterScreen(),
    'register_3': const RegisterScreen(),
    'pending': PendingApprovalScreen(me: pending),
    'hr_home': StaffShell(me: me),
    'kyc_list': const NewJoinersScreen(),
    'kyc_detail': const JoinerDetailScreen(id: 'j1'),
    'select_leave': const ApplyLeaveScreen(),
    'select_regularize': RegularizeFormScreen(initialDate: DateTime(2026, 12, 15), initialKind: 'missed_out'),
  };

  for (final e in screens.entries) {
    testWidgets(e.key, (tester) async {
      authFixture = e.key.startsWith('kyc') || e.key == 'hr_home' ? 'user_hr' : 'user';
      tester.view.physicalSize = const Size(1080, 2340);
      tester.view.devicePixelRatio = 2.625;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(ProviderScope(
        overrides: [
          appConfigProvider.overrideWithValue(const AppConfig(flavor: Flavor.mobile, apiBaseUrl: 'http://x/api')),
          apiClientProvider.overrideWithValue(FixtureApi()),
          locationServiceProvider.overrideWithValue(FakeLocation()),
          outboxStoreProvider.overrideWith((ref) async => MemoryOutboxStore() as OutboxStore),
          authControllerProvider.overrideWith(FakeAuth.new),
        ],
        child: MaterialApp(debugShowCheckedModeBanner: false, theme: AppTheme.light(), home: e.value),
      ));
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 200));
      }
      if (e.key == 'select_leave') {
        await tester.tap(find.text('Casual'));
        for (var i = 0; i < 4; i++) {
          await tester.pump(const Duration(milliseconds: 100));
        }
      }
      if (e.key == 'register_2' || e.key == 'register_3') {
        final fields = find.byType(TextFormField);
        await tester.enterText(fields.at(0), 'Ravi Kumar');
        await tester.enterText(fields.at(1), '9876543210');
        await tester.enterText(fields.at(2), 'ravi@company.com');
        await tester.tap(find.text('Continue'));
        for (var i = 0; i < 6; i++) {
          await tester.pump(const Duration(milliseconds: 200));
        }
        if (e.key == 'register_3') {
          await tester.tap(find.text('Mumbai Branch'));
          await tester.pump();
          await tester.enterText(find.byType(TextFormField).at(2), 'secret123');
          await tester.enterText(find.byType(TextFormField).at(3), 'secret123');
          await tester.tap(find.text('Continue'));
          for (var i = 0; i < 6; i++) {
            await tester.pump(const Duration(milliseconds: 200));
          }
        } else {
          await tester.tap(find.text('Head Office - Noida'));
          await tester.pump();
          await tester.pump(const Duration(milliseconds: 400));
        }
      }
      await expectLater(find.byType(MaterialApp), matchesGoldenFile('out/${e.key}.png'));
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 1));
    });
  }
}
