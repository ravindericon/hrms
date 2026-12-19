import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/network/api_exception.dart';
import '../../self_service/presentation/formatting.dart';
import '../data/leave_models.dart';
import '../data/leave_repository.dart';
import 'leave_widgets.dart';

/// Reporting manager: approve / reject my team's leave and attendance regularizations.
class TeamLeaveScreen extends ConsumerWidget {
  const TeamLeaveScreen({super.key, this.initialTab = 0});
  final int initialTab;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final s = ref.watch(teamSummaryProvider).value;
    String count(int n) => n > 0 ? ' ($n)' : '';
    return DefaultTabController(
      length: 2,
      initialIndex: initialTab,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Team approvals'),
          bottom: TabBar(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
            tabs: [
              Tab(text: 'Leave${count(s?.pendingLeave ?? 0)}'),
              Tab(text: 'Regularization${count(s?.pendingRegularization ?? 0)}'),
            ],
          ),
        ),
        body: const TabBarView(children: [_LeaveTab(), _RegTab()]),
      ),
    );
  }
}

/// Pending items first (actionable), then recent decisions.
Widget _approvalList<T>({
  required WidgetRef ref,
  required AsyncValue<List<T>> pending,
  required AsyncValue<List<T>> decided,
  required Widget Function(T) card,
  required Future<void> Function() onRefresh,
}) {
  return RefreshIndicator(
    onRefresh: onRefresh,
    child: switch (pending) {
      AsyncData(value: final p) => ListView(
        padding: const EdgeInsets.all(12),
        children: [
          if (p.isEmpty)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 40),
              child: Column(
                children: [
                  Icon(Icons.task_alt, size: 56, color: Colors.grey),
                  SizedBox(height: 8),
                  Text('Nothing waiting for you'),
                ],
              ),
            ),
          for (final x in p) card(x),
          if ((decided.value ?? const []).isNotEmpty) ...[
            const Padding(
              padding: EdgeInsets.fromLTRB(4, 20, 4, 6),
              child: Text('Recent decisions', style: TextStyle(fontWeight: FontWeight.w600)),
            ),
            for (final x in decided.value!.take(20)) card(x),
          ],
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
  );
}

class _LeaveTab extends ConsumerWidget {
  const _LeaveTab();

  @override
  Widget build(BuildContext context, WidgetRef ref) => _approvalList<LeaveRequestItem>(
    ref: ref,
    pending: ref.watch(teamLeaveProvider(true)),
    decided: ref.watch(teamLeaveProvider(false)),
    card: _TeamLeaveCard.new,
    onRefresh: () async {
      ref
        ..invalidate(teamSummaryProvider)
        ..invalidate(teamLeaveProvider(false));
      return ref.refresh(teamLeaveProvider(true).future);
    },
  );
}

class _RegTab extends ConsumerWidget {
  const _RegTab();

  @override
  Widget build(BuildContext context, WidgetRef ref) => _approvalList<RegRequest>(
    ref: ref,
    pending: ref.watch(teamRegularizationsProvider(true)),
    decided: ref.watch(teamRegularizationsProvider(false)),
    card: _TeamRegCard.new,
    onRefresh: () async {
      ref
        ..invalidate(teamSummaryProvider)
        ..invalidate(teamRegularizationsProvider(false));
      return ref.refresh(teamRegularizationsProvider(true).future);
    },
  );
}

Future<String?> _askRejectReason(BuildContext context, String title) {
  final c = TextEditingController();
  return showDialog<String>(
    context: context,
    builder: (ctx) => StatefulBuilder(
      builder: (ctx, setS) => AlertDialog(
        title: Text(title),
        content: TextField(
          controller: c,
          autofocus: true,
          maxLines: 3,
          onChanged: (_) => setS(() {}),
          decoration: const InputDecoration(labelText: 'Reason (shown to the staff member)'),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Back')),
          FilledButton(
            onPressed: c.text.trim().length < 3 ? null : () => Navigator.pop(ctx, c.text.trim()),
            child: const Text('Reject'),
          ),
        ],
      ),
    ),
  );
}

class _TeamRegCard extends ConsumerStatefulWidget {
  const _TeamRegCard(this.r);
  final RegRequest r;

  @override
  ConsumerState<_TeamRegCard> createState() => _TeamRegCardState();
}

class _TeamRegCardState extends ConsumerState<_TeamRegCard> {
  bool _busy = false;

  Future<void> _decide(bool approve) async {
    String? note;
    if (!approve) {
      note = await _askRejectReason(context, 'Reject correction');
      if (note == null) return;
    }
    setState(() => _busy = true);
    try {
      await ref.read(leaveRepositoryProvider).decideRegularization(widget.r.id, approve: approve, note: note);
      ref
        ..invalidate(teamRegularizationsProvider(true))
        ..invalidate(teamRegularizationsProvider(false))
        ..invalidate(teamSummaryProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              approve ? '${widget.r.staffName}: punch added to attendance' : '${widget.r.staffName}: rejected',
            ),
          ),
        );
      }
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.r;
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                CircleAvatar(radius: 18, child: Text(r.staffName.isEmpty ? '?' : r.staffName[0])),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(r.staffName, style: text.titleSmall),
                      Text(r.employeeCode, style: text.bodySmall),
                    ],
                  ),
                ),
                LeaveStatusChip(r.status),
              ],
            ),
            const SizedBox(height: 10),
            Text(r.kindLabel, style: text.titleMedium),
            Text('${formatDay(r.date)} · ${r.times}'),
            const SizedBox(height: 4),
            Text('"${r.reason}"', style: text.bodyMedium?.copyWith(fontStyle: FontStyle.italic)),
            if (r.status == 'pending') ...[
              const SizedBox(height: 4),
              Text(
                r.dayPunches.isEmpty ? 'No punches recorded that day' : 'Punches that day: ${r.dayPunches.join(', ')}',
                style: text.bodySmall,
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton.icon(
                      onPressed: _busy ? null : () => _decide(false),
                      icon: Icon(Icons.close, color: scheme.error),
                      label: Text('Reject', style: TextStyle(color: scheme.error)),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: FilledButton.icon(
                      onPressed: _busy ? null : () => _decide(true),
                      icon: const Icon(Icons.check),
                      label: const Text('Approve'),
                    ),
                  ),
                ],
              ),
            ] else
              Text(
                [
                  if (r.decidedByName != null) 'By ${r.decidedByName}',
                  if (r.decidedAt != null) formatDay(r.decidedAt!),
                  if (r.decisionNote != null) '"${r.decisionNote}"',
                ].join(' · '),
                style: text.bodySmall,
              ),
          ],
        ),
      ),
    );
  }
}

class _TeamLeaveCard extends ConsumerStatefulWidget {
  const _TeamLeaveCard(this.l);
  final LeaveRequestItem l;

  @override
  ConsumerState<_TeamLeaveCard> createState() => _TeamLeaveCardState();
}

class _TeamLeaveCardState extends ConsumerState<_TeamLeaveCard> {
  bool _busy = false;

  Future<void> _decide(bool approve) async {
    String? note;
    if (!approve) {
      note = await _askRejectReason(context, 'Reject leave');
      if (note == null) return;
    }
    setState(() => _busy = true);
    try {
      await ref.read(leaveRepositoryProvider).decide(widget.l.id, approve: approve, note: note);
      ref
        ..invalidate(teamLeaveProvider(true))
        ..invalidate(teamLeaveProvider(false))
        ..invalidate(teamSummaryProvider);
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('${widget.l.staffName}: leave ${approve ? 'approved' : 'rejected'}')));
      }
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = widget.l;
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                CircleAvatar(radius: 18, child: Text(l.staffName.isEmpty ? '?' : l.staffName[0])),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(l.staffName, style: text.titleSmall),
                      Text(l.employeeCode, style: text.bodySmall),
                    ],
                  ),
                ),
                LeaveStatusChip(l.status),
              ],
            ),
            const SizedBox(height: 10),
            Text('${l.typeName} · ${formatDays(l.days)}', style: text.titleMedium),
            Text(formatLeaveDates(l)),
            if (l.reason != null) ...[
              const SizedBox(height: 4),
              Text('"${l.reason}"', style: text.bodyMedium?.copyWith(fontStyle: FontStyle.italic)),
            ],
            const SizedBox(height: 4),
            if (l.status == 'pending')
              Text(
                l.quota == null
                    ? 'No yearly limit for this type'
                    : 'Balance after approval: ${_n(l.balanceAfter ?? 0)} of ${_n(l.quota!)} days',
                style: text.bodySmall,
              )
            else
              Text(
                [
                  if (l.decidedByName != null) 'By ${l.decidedByName}',
                  if (l.decidedAt != null) formatDay(l.decidedAt!),
                  if (l.decisionNote != null) '"${l.decisionNote}"',
                ].join(' · '),
                style: text.bodySmall,
              ),
            if (l.status == 'pending') ...[
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton.icon(
                      onPressed: _busy ? null : () => _decide(false),
                      icon: Icon(Icons.close, color: scheme.error),
                      label: Text('Reject', style: TextStyle(color: scheme.error)),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: FilledButton.icon(
                      onPressed: _busy ? null : () => _decide(true),
                      icon: const Icon(Icons.check),
                      label: const Text('Approve'),
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  static String _n(double d) => d == d.roundToDouble() ? '${d.toInt()}' : '$d';
}

/// Entry tile for home screens: shows how many requests wait for me.
class TeamApprovalsTile extends ConsumerWidget {
  const TeamApprovalsTile({super.key, required this.onTap});
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final s = ref.watch(teamSummaryProvider).value;
    if (s == null || !s.isManager) return const SizedBox.shrink();
    final scheme = Theme.of(context).colorScheme;
    return Card(
      color: s.pendingTotal > 0 ? scheme.primaryContainer : null,
      child: ListTile(
        leading: Badge(
          isLabelVisible: s.pendingTotal > 0,
          label: Text('${s.pendingTotal}'),
          child: const Icon(Icons.how_to_reg, size: 30),
        ),
        title: const Text('Team approvals'),
        subtitle: Text(
          s.pendingTotal > 0
              ? '${s.pendingTotal} request${s.pendingTotal == 1 ? '' : 's'} waiting for you · team of ${s.teamSize}'
              : 'Nothing pending · team of ${s.teamSize}',
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: onTap,
      ),
    );
  }
}
