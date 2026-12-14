import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/sync/sync_providers.dart';
import '../../auth/application/auth_controller.dart';
import '../../auth/domain/auth_models.dart';
import '../../sync_status/presentation/sync_status_chip.dart';

class KioskHomeScreen extends ConsumerStatefulWidget {
  const KioskHomeScreen({super.key});

  @override
  ConsumerState<KioskHomeScreen> createState() => _KioskHomeScreenState();
}

class _KioskHomeScreenState extends ConsumerState<KioskHomeScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => ref.read(syncControllerProvider.notifier).start());
    // TODO(audit): poll AuditRepository.pendingNotifications() every 30 s and show a full-screen alert.
  }

  @override
  Widget build(BuildContext context) {
    final auth = ref.watch(authControllerProvider);
    final station = auth is DeviceSession ? auth.station : null;
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(
        title: Text(station == null ? 'Kiosk' : '${station.name} (${station.code})'),
        actions: [
          const SyncStatusChip(),
          const SizedBox(width: 8),
          // TODO(kiosk): protect behind an admin PIN once lock-task mode is enabled.
          PopupMenuButton<String>(
            onSelected: (v) {
              if (v == 'enrol') context.push('/enrol');
              if (v == 'deactivate') ref.read(authControllerProvider.notifier).signOut();
            },
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'enrol', child: Text('Enrol face')),
              PopupMenuItem(value: 'deactivate', child: Text('Deactivate device')),
            ],
          ),
        ],
      ),
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.face_retouching_natural, size: 120, color: theme.colorScheme.primary),
            const SizedBox(height: 24),
            Text('Look at the camera to punch', style: theme.textTheme.headlineSmall),
            const SizedBox(height: 32),
            Wrap(
              spacing: 24,
              children: [
                _BigButton(label: 'Punch IN', icon: Icons.login, onTap: () => context.push('/punch?type=in')),
                _BigButton(label: 'Punch OUT', icon: Icons.logout, onTap: () => context.push('/punch?type=out')),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _BigButton extends StatelessWidget {
  const _BigButton({required this.label, required this.icon, required this.onTap});
  final String label;
  final IconData icon;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => SizedBox(
    width: 220,
    height: 96,
    child: FilledButton.icon(
      onPressed: onTap,
      icon: Icon(icon, size: 32),
      label: Text(label, style: const TextStyle(fontSize: 22)),
    ),
  );
}
