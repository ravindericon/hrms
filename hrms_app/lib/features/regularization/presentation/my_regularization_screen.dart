import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/network/api_exception.dart';
import '../../leave/data/leave_models.dart';
import '../../leave/data/leave_repository.dart';
import '../../leave/presentation/leave_widgets.dart';
import '../../self_service/presentation/formatting.dart';

/// My attendance-correction requests + "New request".
class MyRegularizationScreen extends ConsumerWidget {
  const MyRegularizationScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final list = ref.watch(myRegularizationsProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Regularization')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () async {
          final ok = await context.push<bool>('/regularize/new');
          if (ok == true) ref.invalidate(myRegularizationsProvider);
        },
        icon: const Icon(Icons.edit_calendar),
        label: const Text('New request'),
      ),
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(myRegularizationsProvider.future),
        child: switch (list) {
          AsyncData(:final value) => ListView(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 96),
            children: [
              Card(
                color: Brand.blueTint,
                child: const Padding(
                  padding: EdgeInsets.all(14),
                  child: Row(
                    children: [
                      Icon(Icons.info_outline, color: Brand.blueDark),
                      SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          'Forgot to punch? Ask your manager to correct the day (last 30 days). '
                          'Once approved, the punch is added to your attendance.',
                          style: TextStyle(color: Brand.ink),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              if (value.isEmpty)
                const Padding(
                  padding: EdgeInsets.all(32),
                  child: Center(child: Text('No requests yet')),
                ),
              for (final r in value) _RegCard(r),
            ],
          ),
          AsyncError(:final error) => ListView(
            children: [
              const SizedBox(height: 120),
              Center(child: Text(error is ApiException ? error.message : '$error')),
            ],
          ),
          _ => const Center(child: CircularProgressIndicator()),
        },
      ),
    );
  }
}

class _RegCard extends ConsumerWidget {
  const _RegCard(this.r);
  final RegRequest r;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final text = Theme.of(context).textTheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(child: Text(formatDay(r.date), style: text.titleSmall)),
                LeaveStatusChip(r.status),
              ],
            ),
            const SizedBox(height: 4),
            Text('${r.kindLabel} · ${r.times}'),
            Text(r.reason, style: text.bodySmall),
            const SizedBox(height: 4),
            Text(
              r.status == 'pending'
                  ? 'Waiting for ${r.approverName ?? 'your supervisor'}'
                  : r.decidedByName != null
                  ? '${r.status == 'approved' ? 'Approved' : 'Rejected'} by ${r.decidedByName}'
                        '${r.decisionNote != null ? ' - "${r.decisionNote}"' : ''}'
                  : 'Cancelled',
              style: text.bodySmall,
            ),
            if (r.status == 'pending')
              Align(
                alignment: Alignment.centerRight,
                child: TextButton(
                  onPressed: () async {
                    try {
                      await ref.read(leaveRepositoryProvider).cancelRegularization(r.id);
                      ref.invalidate(myRegularizationsProvider);
                    } on ApiException catch (e) {
                      if (context.mounted) {
                        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
                      }
                    }
                  },
                  child: const Text('Cancel'),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
