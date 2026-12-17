import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/network/api_exception.dart';
import '../../../core/sync/sync_providers.dart';
import '../../auth/application/auth_controller.dart';
import '../../home/presentation/mobile_home_screen.dart';
import '../data/self_service_repository.dart';
import '../../onboarding/presentation/pending_approval_screen.dart';
import '../../social/presentation/staff_shell.dart';

/// Mobile `/`: a staff login gets the self-service home; any other login (supervisor...) the capability tiles.
class MobileEntry extends ConsumerStatefulWidget {
  const MobileEntry({super.key});

  @override
  ConsumerState<MobileEntry> createState() => _MobileEntryState();
}

class _MobileEntryState extends ConsumerState<MobileEntry> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => ref.read(syncControllerProvider.notifier).start());
  }

  @override
  Widget build(BuildContext context) {
    final profile = ref.watch(myProfileProvider);
    return switch (profile) {
      // self-registered and not yet activated by HR: joining checklist instead of the punch home
      AsyncData(value: final me?) when me.status == 'pending_kyc' => PendingApprovalScreen(me: me),
      AsyncData(value: final me?) => StaffShell(me: me),
      AsyncData() => const MobileHomeScreen(),
      AsyncError(:final error) => Scaffold(
        body: Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(error is ApiException ? error.message : '$error', textAlign: TextAlign.center),
                const SizedBox(height: 16),
                FilledButton(onPressed: () => ref.invalidate(myProfileProvider), child: const Text('Retry')),
                TextButton(
                  onPressed: () => ref.read(authControllerProvider.notifier).signOut(),
                  child: const Text('Sign out'),
                ),
              ],
            ),
          ),
        ),
      ),
      _ => const Scaffold(body: Center(child: CircularProgressIndicator())),
    };
  }
}
