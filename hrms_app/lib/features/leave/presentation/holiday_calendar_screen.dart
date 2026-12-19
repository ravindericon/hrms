import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../data/leave_models.dart';
import '../data/leave_repository.dart';

const _months = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];
const _mon = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
const _wd = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

/// Holiday calendar for my region: next holiday highlighted, then month by month.
class HolidayCalendarScreen extends ConsumerWidget {
  const HolidayCalendarScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final holidays = ref.watch(myHolidaysProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Holiday calendar')),
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(myHolidaysProvider.future),
        child: switch (holidays) {
          AsyncData(:final value) when value.isEmpty => ListView(
            children: const [
              SizedBox(height: 120),
              Center(child: Text('No holidays published yet')),
            ],
          ),
          AsyncData(:final value) => _list(context, value),
          AsyncError() => ListView(
            children: const [
              SizedBox(height: 120),
              Center(child: Text('Could not load holidays')),
            ],
          ),
          _ => const Center(child: CircularProgressIndicator()),
        },
      ),
    );
  }

  Widget _list(BuildContext context, List<Holiday> all) {
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final sorted = [...all]..sort((a, b) => a.date.compareTo(b.date));
    final next = sorted.where((h) => !h.date.isBefore(today)).firstOrNull;
    final rows = <Widget>[];
    if (next != null) rows.add(_NextHoliday(next, today));
    String? month;
    for (final h in sorted) {
      final m = '${_months[h.date.month - 1]} ${h.date.year}';
      if (m != month) {
        month = m;
        rows.add(
          Padding(
            padding: const EdgeInsets.fromLTRB(4, 18, 4, 6),
            child: Text(m, style: Theme.of(context).textTheme.titleSmall?.copyWith(color: Brand.inkSoft)),
          ),
        );
      }
      rows.add(_HolidayRow(h, past: h.date.isBefore(today)));
    }
    final upcoming = sorted.where((h) => !h.date.isBefore(today)).length;
    rows.add(
      Padding(
        padding: const EdgeInsets.all(16),
        child: Text(
          '$upcoming upcoming · holidays are not counted as leave days',
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.bodySmall,
        ),
      ),
    );
    return ListView(padding: const EdgeInsets.all(16), children: rows);
  }
}

class _NextHoliday extends StatelessWidget {
  const _NextHoliday(this.h, this.today);
  final Holiday h;
  final DateTime today;

  @override
  Widget build(BuildContext context) {
    final days = h.date.difference(today).inDays;
    final when = days == 0 ? 'Today' : (days == 1 ? 'Tomorrow' : 'In $days days');
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(gradient: Brand.heroGradient, borderRadius: BorderRadius.circular(Brand.radius)),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'NEXT HOLIDAY',
                  style: TextStyle(
                    color: Color(0xFFAAB2C0),
                    fontSize: 11,
                    letterSpacing: 1.2,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  h.name,
                  style: const TextStyle(color: Colors.white, fontSize: 20, fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 2),
                Text(
                  '${_wd[h.date.weekday - 1]}, ${h.date.day} ${_months[h.date.month - 1]}',
                  style: const TextStyle(color: Color(0xFFAAB2C0)),
                ),
              ],
            ),
          ),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(color: Brand.gold, borderRadius: BorderRadius.circular(99)),
            child: Text(
              when,
              style: const TextStyle(color: Brand.ink, fontWeight: FontWeight.w700),
            ),
          ),
        ],
      ),
    );
  }
}

class _HolidayRow extends StatelessWidget {
  const _HolidayRow(this.h, {required this.past});
  final Holiday h;
  final bool past;

  @override
  Widget build(BuildContext context) {
    final (Color c, Color tint) = switch (h.kind) {
      'national' => (Brand.blueDark, Brand.blueTint),
      'festival' => (const Color(0xFF6B4A00), Brand.goldTint),
      'company' => (Brand.success, Brand.successTint),
      _ => (Brand.inkSoft, Brand.bgSoft),
    };
    return Opacity(
      opacity: past ? 0.5 : 1,
      child: Card(
        child: Padding(
          padding: const EdgeInsets.all(10),
          child: Row(
            children: [
              Container(
                width: 52,
                padding: const EdgeInsets.symmetric(vertical: 6),
                decoration: BoxDecoration(color: tint, borderRadius: BorderRadius.circular(10)),
                child: Column(
                  children: [
                    Text(
                      '${h.date.day}',
                      style: TextStyle(color: c, fontSize: 20, fontWeight: FontWeight.w700, height: 1.1),
                    ),
                    Text(
                      _mon[h.date.month - 1],
                      style: TextStyle(color: c, fontSize: 11, fontWeight: FontWeight.w600),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(h.name, style: Theme.of(context).textTheme.titleSmall),
                    Text(_wd[h.date.weekday - 1], style: Theme.of(context).textTheme.bodySmall),
                  ],
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                decoration: BoxDecoration(color: tint, borderRadius: BorderRadius.circular(99)),
                child: Text(
                  h.kind[0].toUpperCase() + h.kind.substring(1),
                  style: TextStyle(color: c, fontSize: 11, fontWeight: FontWeight.w600),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Compact chips listing holidays (apply-leave form, leave cards).
class HolidayChips extends StatelessWidget {
  const HolidayChips(this.holidays, {super.key});
  final List<Holiday> holidays;

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 6,
    runSpacing: 6,
    children: [
      for (final h in holidays)
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
          decoration: BoxDecoration(color: Brand.goldTint, borderRadius: BorderRadius.circular(99)),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.celebration_outlined, size: 14, color: Color(0xFF6B4A00)),
              const SizedBox(width: 4),
              Text(
                '${h.name} · ${h.date.day} ${_mon[h.date.month - 1].substring(0, 1)}${_mon[h.date.month - 1].substring(1).toLowerCase()}',
                style: const TextStyle(color: Color(0xFF6B4A00), fontSize: 12, fontWeight: FontWeight.w600),
              ),
            ],
          ),
        ),
    ],
  );
}
