import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';

import '../../../core/network/api_exception.dart';
import '../data/my_models.dart';
import '../data/self_service_repository.dart';
import 'formatting.dart';

/// Last 30 days of my punches, grouped by day, with the time worked each day.
class HistoryScreen extends ConsumerStatefulWidget {
  const HistoryScreen({super.key});

  @override
  ConsumerState<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends ConsumerState<HistoryScreen> {
  Timer? _tick;

  @override
  void initState() {
    super.initState();
    // keep today's running total fresh while on duty
    _tick = Timer.periodic(const Duration(seconds: 30), (_) {
      if (ref.read(myHistoryProvider).value?.days.any((d) => d.isOpen) ?? false) setState(() {});
    });
  }

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final history = ref.watch(myHistoryProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('My attendance')),
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(myHistoryProvider.future),
        child: switch (history) {
          AsyncData(:final value) when value.items.isEmpty => ListView(
            children: const [
              SizedBox(height: 120),
              Center(child: Text('No punches in the last 30 days')),
            ],
          ),
          AsyncData(:final value) => _list(context, value),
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

  Widget _list(BuildContext context, MyHistory h) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final rows = <Widget>[
      Card(
        margin: const EdgeInsets.all(16),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            children: [
              _Stat(label: 'Last 30 days', value: formatDuration(h.totalWorked)),
              _Stat(label: 'Days present', value: '${h.daysPresent}'),
              _Stat(
                label: 'Average / day',
                value: h.daysPresent == 0 ? '-' : formatDuration(h.totalWorked ~/ h.daysPresent),
              ),
            ],
          ),
        ),
      ),
    ];
    String? day;
    for (final p in h.items) {
      final d = formatDay(p.capturedAtLocal);
      if (d != day) {
        day = d;
        final wd = h.dayOf(p.capturedAtLocal);
        rows.add(
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
            child: Row(
              children: [
                Expanded(child: Text(d, style: text.titleSmall)),
                if (wd != null && wd.isOpen) ...[
                  const Icon(Icons.circle, size: 10, color: Brand.success),
                  const SizedBox(width: 4),
                  Text('on duty · ', style: text.bodySmall),
                ],
                if (wd != null && wd.missingOut)
                  Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: ActionChip(
                      visualDensity: VisualDensity.compact,
                      avatar: Icon(Icons.edit_calendar, size: 16, color: scheme.error),
                      label: Text('OUT missing · Fix', style: text.bodySmall?.copyWith(color: scheme.error)),
                      onPressed: () {
                        final d = wd.date;
                        final iso =
                            '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';
                        context.push('/regularize/new?date=$iso&kind=missed_out');
                      },
                    ),
                  ),
                Text(
                  wd == null ? '' : 'Total ${formatDuration(wd.worked)}',
                  style: text.titleSmall?.copyWith(color: scheme.primary),
                ),
              ],
            ),
          ),
        );
      }
      final ok = p.status == 'accepted';
      rows.add(
        ListTile(
          leading: Icon(p.punchType == 'in' ? Icons.login : Icons.logout, color: ok ? Brand.success : Brand.danger),
          title: Text('${p.punchType.toUpperCase()} · ${formatTime(p.capturedAtLocal)}'),
          subtitle: Text(
            ok
                ? [
                    if (p.shiftName != null) p.shiftName!,
                    if (p.distanceM != null) '${formatDistance(p.distanceM!)} from office',
                    if (p.isOffline) 'captured offline',
                    if (p.regularized) 'regularized (approved correction)',
                  ].join(' · ')
                : describeRejectReason(p.rejectReason),
          ),
          trailing: ok ? null : const Chip(label: Text('Rejected')),
        ),
      );
    }
    rows.add(const SizedBox(height: 24));
    return ListView(children: rows);
  }
}

class _Stat extends StatelessWidget {
  const _Stat({required this.label, required this.value});
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Expanded(
    child: Column(
      children: [
        Text(value, style: Theme.of(context).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.bold)),
        Text(label, style: Theme.of(context).textTheme.bodySmall, textAlign: TextAlign.center),
      ],
    ),
  );
}
