import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../app/theme.dart';

import '../../../core/sync/sync_providers.dart';

/// Always-visible queue indicator (contract: "show queue size and last sync time").
class SyncStatusChip extends ConsumerWidget {
  const SyncStatusChip({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final pending = ref.watch(pendingCountProvider).value ?? 0;
    final status = ref.watch(syncControllerProvider);
    final color = status.lastError != null
        ? Colors.orange
        : pending > 0
        ? Colors.amber
        : Brand.success;
    final label = status.running
        ? 'Syncing…'
        : pending > 0
        ? '$pending queued'
        : 'Synced ${formatAgo(status.lastSyncAt)}';
    return ActionChip(
      avatar: Icon(Icons.cloud_sync, color: color, size: 18),
      label: Text(label),
      onPressed: () => context.push('/sync'),
    );
  }
}

String formatAgo(DateTime? t) {
  if (t == null) return 'never';
  final d = DateTime.now().difference(t);
  if (d.inMinutes < 1) return 'just now';
  if (d.inHours < 1) return '${d.inMinutes} min ago';
  if (d.inDays < 1) return '${d.inHours} h ago';
  return '${d.inDays} d ago';
}
