import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/network/api_exception.dart';
import '../../self_service/presentation/formatting.dart';
import '../../self_service/presentation/manager_card.dart';
import '../data/leave_models.dart';
import '../data/leave_repository.dart';
import 'leave_widgets.dart';

/// My leave: balance per type, my requests (with the manager's decision), apply / cancel.
class MyLeaveScreen extends ConsumerWidget {
  const MyLeaveScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final leave = ref.watch(myLeaveProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('My leave')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: leave.hasValue
            ? () async {
                final ok = await context.push<bool>('/leave/apply');
                if (ok == true) ref.invalidate(myLeaveProvider);
              }
            : null,
        icon: const Icon(Icons.add),
        label: const Text('Apply leave'),
      ),
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(myLeaveProvider.future),
        child: switch (leave) {
          AsyncData(:final value) => _body(context, ref, value),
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

  Widget _body(BuildContext context, WidgetRef ref, MyLeave m) {
    final text = Theme.of(context).textTheme;
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 96),
      children: [
        Text('Leave balance ${DateTime.now().year}', style: text.titleMedium?.copyWith(fontWeight: FontWeight.w800)),
        const SizedBox(height: 8),
        SizedBox(
          height: 150,
          child: ListView.separated(
            scrollDirection: Axis.horizontal,
            itemCount: m.balances.length,
            separatorBuilder: (_, _) => const SizedBox(width: 8),
            itemBuilder: (_, i) => _BalanceCard(m.balances[i]),
          ),
        ),
        const SizedBox(height: 8),
        Text('Approved by', style: text.titleMedium),
        const SizedBox(height: 8),
        ManagerCard(manager: m.manager, compact: true),
        const SizedBox(height: 16),
        Text('My requests', style: text.titleMedium),
        if (m.requests.isEmpty)
          const Padding(
            padding: EdgeInsets.all(24),
            child: Center(
              child: Column(
                children: [
                  Icon(Icons.event_available_rounded, size: 48, color: Brand.muted),
                  SizedBox(height: 8),
                  Text('No leave requests yet', style: TextStyle(fontWeight: FontWeight.w600)),
                  Text('Tap "Apply leave" to request time off', style: TextStyle(color: Brand.inkSoft, fontSize: 12.5)),
                ],
              ),
            ),
          ),
        for (final l in m.requests) _RequestCard(l),
      ],
    );
  }
}

class _BalanceCard extends StatelessWidget {
  const _BalanceCard(this.b);
  final LeaveBalance b;

  @override
  Widget build(BuildContext context) {
    final st = leaveTypeStyle(b.code);
    final frac = b.limited && (b.quota ?? 0) > 0 ? ((b.remaining ?? 0) / b.quota!).clamp(0.0, 1.0) : 1.0;
    return Container(
      width: 156,
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(Brand.radius),
        boxShadow: Brand.softShadow,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 34,
                height: 34,
                decoration: BoxDecoration(
                  color: st.color.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Icon(st.icon, color: st.color, size: 19),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  shortLeaveName(b.name),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                ),
              ),
            ],
          ),
          const Spacer(),
          Row(
            crossAxisAlignment: CrossAxisAlignment.baseline,
            textBaseline: TextBaseline.alphabetic,
            children: [
              Text(
                b.limited ? _n(b.remaining!) : '∞',
                style: TextStyle(fontSize: 28, fontWeight: FontWeight.w800, color: st.color, letterSpacing: -0.5),
              ),
              const SizedBox(width: 4),
              Text(
                b.limited ? '/ ${_n(b.quota!)}' : 'no limit',
                style: const TextStyle(color: Brand.inkSoft, fontSize: 12.5),
              ),
            ],
          ),
          const SizedBox(height: 6),
          ClipRRect(
            borderRadius: BorderRadius.circular(99),
            child: LinearProgressIndicator(
              value: frac,
              minHeight: 6,
              color: st.color,
              backgroundColor: st.color.withValues(alpha: 0.12),
            ),
          ),
          const SizedBox(height: 4),
          Text(
            b.pending > 0 ? '${_n(b.pending)} pending' : (b.used > 0 ? '${_n(b.used)} used' : 'Available'),
            style: const TextStyle(color: Brand.inkSoft, fontSize: 11.5),
          ),
        ],
      ),
    );
  }

  static String _n(double d) => d == d.roundToDouble() ? '${d.toInt()}' : '$d';
}

class _RequestCard extends ConsumerWidget {
  const _RequestCard(this.l);
  final LeaveRequestItem l;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final text = Theme.of(context).textTheme;
    final decided = l.decidedByName != null && l.status != 'pending';
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(child: Text(l.typeName, style: text.titleSmall)),
                LeaveStatusChip(l.status),
              ],
            ),
            const SizedBox(height: 4),
            Text(
              '${formatLeaveDates(l)} · ${formatDays(l.days)}'
              '${l.holidaysInRange.isEmpty ? '' : ' · ${l.holidaysInRange.map((h) => h.name).join(', ')} not counted'}',
            ),
            if (l.reason != null) Text(l.reason!, style: text.bodySmall),
            const SizedBox(height: 4),
            Text(
              decided
                  ? '${l.status == 'approved' ? 'Approved' : 'Rejected'} by ${l.decidedByName}'
                        '${l.decidedAt != null ? ' on ${formatDay(l.decidedAt!)}' : ''}'
                        '${l.decisionNote != null ? ' - "${l.decisionNote}"' : ''}'
                  : l.status == 'pending'
                  ? 'Waiting for ${l.approverName ?? 'your supervisor'}'
                  : 'Applied ${formatDay(l.createdAt)}',
              style: text.bodySmall,
            ),
            if (l.canCancel)
              Align(
                alignment: Alignment.centerRight,
                child: TextButton(
                  onPressed: () async {
                    final yes = await showDialog<bool>(
                      context: context,
                      builder: (c) => AlertDialog(
                        title: const Text('Cancel this leave?'),
                        content: Text('${l.typeName}, ${formatLeaveDates(l)}'),
                        actions: [
                          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Keep')),
                          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Cancel leave')),
                        ],
                      ),
                    );
                    if (yes != true) return;
                    try {
                      await ref.read(leaveRepositoryProvider).cancel(l.id);
                      ref.invalidate(myLeaveProvider);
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
