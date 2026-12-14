import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/sync/outbox_item.dart';
import '../../../core/sync/sync_providers.dart';
import 'sync_status_chip.dart';

final _problemsProvider = FutureProvider.autoDispose<List<OutboxItem>>((ref) async {
  ref.watch(pendingCountProvider); // refresh when the queue changes
  final store = await ref.watch(outboxStoreProvider.future);
  return store.problems();
});

class SyncStatusScreen extends ConsumerWidget {
  const SyncStatusScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final pending = ref.watch(pendingCountProvider).value ?? 0;
    final status = ref.watch(syncControllerProvider);
    final problems = ref.watch(_problemsProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Sync status')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          ListTile(
            leading: const Icon(Icons.schedule_send),
            title: const Text('Waiting to send'),
            trailing: Text('$pending'),
          ),
          ListTile(
            leading: const Icon(Icons.cloud_done),
            title: const Text('Last successful sync'),
            trailing: Text(formatAgo(status.lastSyncAt)),
          ),
          if (status.lastError != null)
            ListTile(
              leading: const Icon(Icons.warning_amber),
              title: const Text('Last error'),
              subtitle: Text(status.lastError!),
            ),
          const SizedBox(height: 8),
          FilledButton.icon(
            onPressed: status.running ? null : () => ref.read(syncControllerProvider.notifier).syncNow(),
            icon: const Icon(Icons.sync),
            label: Text(status.running ? 'Syncing…' : 'Sync now'),
          ),
          const Divider(height: 32),
          Text('Rejected / failed', style: Theme.of(context).textTheme.titleMedium),
          ...switch (problems) {
            AsyncData(:final value) when value.isEmpty => [const ListTile(title: Text('Nothing to review'))],
            AsyncData(:final value) => value.map(_problemTile),
            AsyncError(:final error) => [ListTile(title: Text('$error'))],
            _ => [const Center(child: CircularProgressIndicator())],
          },
        ],
      ),
    );
  }

  Widget _problemTile(OutboxItem i) {
    final reason = i.result?['reject_reason'] ?? i.result?['response_status'] ?? i.lastError ?? i.state.name;
    return ListTile(
      leading: Icon(i.state == OutboxState.rejected ? Icons.block : Icons.error_outline),
      title: Text(i.kind == OutboxKind.attendance ? 'Punch' : 'Audit response'),
      subtitle: Text('$reason · ${i.createdAt.toLocal()}'),
    );
  }
}
