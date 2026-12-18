import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../features/auth/application/auth_controller.dart';
import '../features/auth/domain/auth_models.dart';
import '../features/auth/presentation/device_activation_screen.dart';
import '../features/auth/presentation/login_screen.dart';
import '../features/onboarding/presentation/register_screen.dart';
import '../features/kyc/presentation/kyc_screens.dart';
import '../features/home/presentation/kiosk_home_screen.dart';
import '../features/hr/presentation/attendance_calendar_screen.dart';
import '../features/social/presentation/people_screen.dart';
import '../features/hr/presentation/documents_screen.dart';
import '../features/hr/presentation/payslips_screen.dart';
import '../features/leave/presentation/apply_leave_screen.dart';
import '../features/leave/presentation/holiday_calendar_screen.dart';
import '../features/regularization/presentation/my_regularization_screen.dart';
import '../features/regularization/presentation/regularize_form_screen.dart';
import '../features/leave/presentation/my_leave_screen.dart';
import '../features/leave/presentation/team_leave_screen.dart';
import '../features/self_service/presentation/enrol_screen.dart';
import '../features/self_service/presentation/history_screen.dart';
import '../features/self_service/presentation/mobile_entry.dart';
import '../features/self_service/presentation/punch_screen.dart';
import '../features/self_service/presentation/spot_check_screen.dart';
import '../features/sync_status/presentation/sync_status_screen.dart';
import '../shared/widgets/placeholder_screen.dart';
import 'app_config.dart';

final routerProvider = Provider<GoRouter>((ref) {
  final config = ref.watch(appConfigProvider);
  // Re-run redirects whenever the auth state changes.
  final refresh = ValueNotifier<int>(0);
  ref.listen(authControllerProvider, (_, _) => refresh.value++);
  ref.onDispose(refresh.dispose);

  final signInPath = config.isKiosk ? '/activate' : '/login';

  final router = GoRouter(
    initialLocation: '/splash',
    refreshListenable: refresh,
    redirect: (context, state) {
      final auth = ref.read(authControllerProvider);
      final loc = state.matchedLocation;
      return switch (auth) {
        AuthLoading() => loc == '/splash' ? null : '/splash',
        SignedOut() => (loc == signInPath || loc == '/register') ? null : signInPath,
        _ => (loc == '/splash' || loc == signInPath || loc == '/register') ? '/' : null,
      };
    },
    routes: [
      GoRoute(path: '/splash', builder: (_, _) => const _Splash()),
      GoRoute(path: '/login', builder: (_, _) => const LoginScreen()),
      GoRoute(path: '/register', builder: (_, _) => const RegisterScreen()),
      GoRoute(path: '/activate', builder: (_, _) => const DeviceActivationScreen()),
      GoRoute(path: '/', builder: (_, _) => config.isKiosk ? const KioskHomeScreen() : const MobileEntry()),
      GoRoute(path: '/sync', builder: (_, _) => const SyncStatusScreen()),
      GoRoute(path: '/history', builder: (_, _) => const HistoryScreen()),
      GoRoute(path: '/leave', builder: (_, _) => const MyLeaveScreen()),
      GoRoute(path: '/leave/apply', builder: (_, _) => const ApplyLeaveScreen()),
      GoRoute(
        path: '/team/leave',
        builder: (_, state) =>
            TeamLeaveScreen(initialTab: state.uri.queryParameters['tab'] == 'regularization' ? 1 : 0),
      ),
      GoRoute(path: '/holidays', builder: (_, _) => const HolidayCalendarScreen()),
      GoRoute(path: '/calendar', builder: (_, _) => const AttendanceCalendarScreen()),
      GoRoute(
        path: '/people/:id',
        builder: (_, state) => ProfileScreen(id: state.pathParameters['id']!),
      ),
      GoRoute(path: '/documents', builder: (_, _) => const DocumentsScreen()),
      // HR: new joiners waiting for KYC (documents + activation)
      GoRoute(path: '/kyc', builder: (_, _) => const NewJoinersScreen()),
      GoRoute(
        path: '/kyc/:id',
        builder: (_, state) => JoinerDetailScreen(id: state.pathParameters['id']!),
      ),
      GoRoute(path: '/payslips', builder: (_, _) => const PayslipsScreen()),
      GoRoute(
        path: '/payslips/:id',
        builder: (_, state) => PayslipDetailScreen(id: state.pathParameters['id']!),
      ),
      GoRoute(path: '/regularize', builder: (_, _) => const MyRegularizationScreen()),
      GoRoute(
        path: '/regularize/new',
        builder: (_, state) => RegularizeFormScreen(
          initialDate: DateTime.tryParse(state.uri.queryParameters['date'] ?? ''),
          initialKind: state.uri.queryParameters['kind'],
        ),
      ),
      GoRoute(
        path: '/spot-check/:id',
        builder: (_, state) => SpotCheckScreen(auditId: state.pathParameters['id']!),
      ),
      // Kiosk punch / audit / enrol are not built yet (demo scope = user app).
      GoRoute(
        path: '/punch',
        builder: (_, state) => config.isKiosk
            ? const PlaceholderScreen(title: 'Kiosk punch', steps: ['Not in the demo scope (user app only)'])
            : PunchScreen(punchType: state.uri.queryParameters['type'] == 'out' ? 'out' : 'in'),
      ),
      GoRoute(
        path: '/enrol',
        builder: (_, _) => config.isKiosk
            ? const PlaceholderScreen(title: 'Kiosk enrolment', steps: ['Not in the demo scope (user app only)'])
            : const EnrolScreen(),
      ),
      GoRoute(
        path: '/audit',
        builder: (_, _) => const PlaceholderScreen(
          title: 'Spot checks',
          steps: [
            'Poll GET /audit-attendance/notifications/pending (every ~30 s and on reconnect)',
            'Ack each notification, show a full-screen alert with a countdown to respond_by',
            'Capture the face and AuditRepository.enqueueResponse(...)',
            'Show verified / non_compliant / timed_out',
          ],
        ),
      ),
    ],
  );
  ref.onDispose(router.dispose);
  return router;
});

class _Splash extends StatelessWidget {
  const _Splash();

  @override
  // Same navy + logo as the native launch screen, so the hand-over from the OS splash is seamless.
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: const Color(0xFF14181F),
    body: Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          ClipRRect(
            borderRadius: BorderRadius.circular(24),
            child: Image.asset('assets/branding/icon_rounded_1024.png', width: 92, height: 92),
          ),
          const SizedBox(height: 18),
          const Text(
            'Empvanta HRMS',
            style: TextStyle(color: Colors.white, fontSize: 28, fontWeight: FontWeight.w700, letterSpacing: -0.5),
          ),
          const SizedBox(height: 6),
          const Text('Attendance  ·  Leave  ·  Payroll', style: TextStyle(color: Color(0xFFAAB2C0), fontSize: 13)),
          const SizedBox(height: 36),
          const SizedBox(
            width: 22,
            height: 22,
            child: CircularProgressIndicator(strokeWidth: 2.4, color: Color(0xFFF7B418)),
          ),
        ],
      ),
    ),
  );
}
