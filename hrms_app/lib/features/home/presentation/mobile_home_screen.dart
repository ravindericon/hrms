import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/sync/sync_providers.dart';
import '../../auth/application/auth_controller.dart';
import '../../auth/domain/auth_models.dart';
import '../../leave/data/leave_repository.dart';
import '../../kyc/presentation/kyc_screens.dart';
import '../../leave/presentation/team_leave_screen.dart';
import '../../sync_status/presentation/sync_status_chip.dart';

class MobileHomeScreen extends ConsumerStatefulWidget {
  const MobileHomeScreen({super.key});

  @override
  ConsumerState<MobileHomeScreen> createState() => _MobileHomeScreenState();
}

class _MobileHomeScreenState extends ConsumerState<MobileHomeScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => ref.read(syncControllerProvider.notifier).start());
  }

  @override
  Widget build(BuildContext context) {
    final auth = ref.watch(authControllerProvider);
    if (auth is! UserSession) return const SizedBox.shrink();
    final user = auth.user;

    // Tiles are driven by server capabilities, not role names.
    final tiles = <_Tile>[
      if (user.can('attendance.ingest')) _Tile('Punch', Icons.fingerprint, '/punch?type=in'),
      if (user.can('audit_attendance.read')) _Tile('Spot checks', Icons.notifications_active, '/audit'),
      if (user.can('attendance.read')) _Tile('Attendance', Icons.history, null),
      // leave approvals: see TeamApprovalsTile (shown when this login is someone's reporting manager)
      _Tile('Sync status', Icons.cloud_sync, '/sync'),
    ];

    return Scaffold(
      appBar: AppBar(
        title: const Text('Empvanta HRMS'),
        actions: [
          IconButton(
            tooltip: 'Sign out',
            icon: const Icon(Icons.logout),
            onPressed: () => ref.read(authControllerProvider.notifier).signOut(),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          ListTile(
            leading: CircleAvatar(child: Text(user.name.isEmpty ? '?' : user.name[0])),
            title: Text(user.name),
            subtitle: Text('${user.roleLabel} · ${user.email}'),
          ),
          const Align(alignment: Alignment.centerLeft, child: SyncStatusChip()),
          const SizedBox(height: 8),
          TeamApprovalsTile(
            onTap: () async {
              await context.push('/team/leave');
              ref.invalidate(teamSummaryProvider);
            },
          ),
          const NewJoinersTile(),
          const SizedBox(height: 8),
          GridView.count(
            crossAxisCount: 2,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 12,
            crossAxisSpacing: 12,
            children: [
              for (final t in tiles)
                Card(
                  clipBehavior: Clip.antiAlias,
                  child: InkWell(
                    onTap: t.route == null
                        ? () =>
                              ScaffoldMessenger.of(context)
                                  .showSnackBar(SnackBar(content: Text('${t.label}: coming soon')))
                        : () => context.push(t.route!),
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [Icon(t.icon, size: 40), const SizedBox(height: 8), Text(t.label)],
                    ),
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

class _Tile {
  const _Tile(this.label, this.icon, this.route);
  final String label;
  final IconData icon;
  final String? route;
}
