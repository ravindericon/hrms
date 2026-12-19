import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../self_service/presentation/formatting.dart';
import '../data/hr_models.dart';
import '../data/hr_repository.dart';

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

/// Colours per day status. Half day is drawn split (half green / half white).
({Color bg, Color fg, Color? border}) dayStyle(String status) => switch (status) {
  'present' => (bg: Brand.success, fg: Colors.white, border: null),
  'absent' => (bg: Brand.danger, fg: Colors.white, border: null),
  'missing_punch' => (bg: const Color(0xFFFDE2C4), fg: const Color(0xFF8A3B00), border: Brand.danger),
  'leave' => (bg: const Color(0xFFDBEAFE), fg: const Color(0xFF1E40AF), border: null),
  'holiday' => (bg: Brand.goldTint, fg: const Color(0xFF6B4A00), border: Brand.gold),
  'weekly_off' => (bg: const Color(0xFFE5E7EB), fg: Brand.inkSoft, border: null),
  'in_progress' => (bg: Brand.successTint, fg: Brand.success, border: Brand.success),
  'half_day' => (bg: Colors.white, fg: Brand.ink, border: Brand.ink),
  _ => (bg: Colors.transparent, fg: Brand.inkSoft, border: null),
};

String _mm(int m) => m == 0 ? '-' : '${m ~/ 60}h ${(m % 60).toString().padLeft(2, '0')}m';

/// Month calendar of my attendance: green present, red absent, split half day, leave, holidays, weekly offs.
class AttendanceCalendarScreen extends ConsumerStatefulWidget {
  const AttendanceCalendarScreen({super.key});

  @override
  ConsumerState<AttendanceCalendarScreen> createState() => _AttendanceCalendarScreenState();
}

class _AttendanceCalendarScreenState extends ConsumerState<AttendanceCalendarScreen> {
  late DateTime _month = DateTime(DateTime.now().year, DateTime.now().month);
  DateTime? _picked;

  String get _key => '${_month.year}-${_month.month.toString().padLeft(2, '0')}';

  void _go(int delta) => setState(() => _month = DateTime(_month.year, _month.month + delta));

  @override
  Widget build(BuildContext context) {
    final cal = ref.watch(myCalendarProvider(_key));
    final isCurrent = _month.year == DateTime.now().year && _month.month == DateTime.now().month;
    return Scaffold(
      appBar: AppBar(
        title: const Text('My attendance'),
        actions: [
          IconButton(
            tooltip: 'Punch list',
            icon: const Icon(Icons.list_alt),
            onPressed: () => context.push('/history'),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(myCalendarProvider(_key).future),
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Row(
              children: [
                IconButton(onPressed: () => _go(-1), icon: const Icon(Icons.chevron_left)),
                Expanded(
                  child: Text(
                    '${_months[_month.month - 1]} ${_month.year}',
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                ),
                IconButton(onPressed: isCurrent ? null : () => _go(1), icon: const Icon(Icons.chevron_right)),
              ],
            ),
            const SizedBox(height: 8),
            switch (cal) {
              AsyncData(:final value) => _content(context, value),
              AsyncError(:final error) => Padding(
                padding: const EdgeInsets.all(32),
                child: Center(child: Text('$error')),
              ),
              _ => const Padding(
                padding: EdgeInsets.all(48),
                child: Center(child: CircularProgressIndicator()),
              ),
            },
          ],
        ),
      ),
    );
  }

  Widget _content(BuildContext context, MonthCalendar c) {
    final lead = (DateTime(_month.year, _month.month, 1).weekday + 6) % 7; // Monday first
    final cells = <Widget>[
      for (final d in ['M', 'T', 'W', 'T', 'F', 'S', 'S'])
        Center(
          child: Text(
            d,
            style: const TextStyle(fontWeight: FontWeight.w600, color: Brand.inkSoft),
          ),
        ),
      for (var i = 0; i < lead; i++) const SizedBox.shrink(),
      for (final d in c.days) _DayCell(d, selected: _picked == d.date, onTap: () => _showDay(context, d)),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _Summary(c),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(10),
            child: GridView.count(
              crossAxisCount: 7,
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              mainAxisSpacing: 6,
              crossAxisSpacing: 6,
              childAspectRatio: 0.82,
              children: cells,
            ),
          ),
        ),
        const SizedBox(height: 8),
        const _Legend(),
        const SizedBox(height: 8),
        Text(
          'Shift: ${c.shiftName}. Full day = complete your shift hours (even if you came late); '
          'half day = at least half of them. Tap a day for punches or to regularize.',
          style: Theme.of(context).textTheme.bodySmall,
        ),
      ],
    );
  }

  void _showDay(BuildContext context, CalendarDay d) {
    if (d.status == 'upcoming') return;
    setState(() => _picked = d.date);
    final style = dayStyle(d.status);
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(child: Text(formatDay(d.date), style: Theme.of(ctx).textTheme.titleLarge)),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                    decoration: BoxDecoration(
                      color: d.status == 'half_day' ? Brand.goldTint : style.bg,
                      borderRadius: BorderRadius.circular(99),
                    ),
                    child: Text(
                      d.label.isEmpty ? d.status : d.label,
                      style: TextStyle(
                        color: d.status == 'half_day' ? Brand.ink : style.fg,
                        fontWeight: FontWeight.w700,
                        fontSize: 12,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 4),
              Text('${d.shiftName} · ${d.shiftTime}', style: Theme.of(ctx).textTheme.bodySmall),
              if (d.holiday != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text('🎉 ${d.holiday}')),
              if (d.leaveType != null)
                Padding(padding: const EdgeInsets.only(top: 8), child: Text('On ${d.leaveType} leave')),
              const SizedBox(height: 12),
              Row(
                children: [
                  _Fact('First IN', d.firstIn ?? '-'),
                  _Fact('Last OUT', d.lastOut ?? '-'),
                  _Fact('Worked', _mm(d.workedMinutes)),
                ],
              ),
              if (d.lateByMinutes > 0)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(
                    'Late by ${d.lateByMinutes} min${d.status == 'present' ? ' - hours completed, counted as present' : ''}',
                    style: const TextStyle(color: Color(0xFF8A3B00)),
                  ),
                ),
              if (d.punches.isNotEmpty) ...[
                const SizedBox(height: 12),
                Text('Punches', style: Theme.of(ctx).textTheme.titleSmall),
                for (final p in d.punches)
                  ListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    leading: Icon(
                      p.type == 'in' ? Icons.login : Icons.logout,
                      color: p.type == 'in' ? Brand.success : Brand.blueDark,
                    ),
                    title: Text('${p.type.toUpperCase()}  ${p.time}'),
                    trailing: p.regularized ? const Chip(label: Text('regularized')) : null,
                  ),
              ],
              if (d.lop > 0)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(
                    'Salary impact: ${d.lop == 0.5 ? 'half day' : '1 day'} loss of pay',
                    style: const TextStyle(color: Brand.danger, fontWeight: FontWeight.w600),
                  ),
                ),
              if (d.regularizationPending)
                const Padding(
                  padding: EdgeInsets.only(top: 12),
                  child: Text('A correction request for this day is waiting for your manager.'),
                ),
              if (d.regularizeKind != null) ...[
                const SizedBox(height: 16),
                FilledButton.icon(
                  onPressed: () {
                    Navigator.pop(ctx);
                    final iso = d.date.toIso8601String().substring(0, 10);
                    context.push('/regularize/new?date=$iso&kind=${d.regularizeKind}').then((_) {
                      ref.invalidate(myCalendarProvider(_key));
                    });
                  },
                  icon: const Icon(Icons.edit_calendar),
                  label: Text(d.regularizeKind == 'missed_out' ? 'Regularize: add my OUT time' : 'Regularize this day'),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class _DayCell extends StatelessWidget {
  const _DayCell(this.d, {required this.onTap, this.selected = false});
  final CalendarDay d;
  final VoidCallback onTap;

  /// The day the user tapped last: a thick dark ring + lift, on top of the status colour.
  final bool selected;

  @override
  Widget build(BuildContext context) {
    final s = dayStyle(d.status);
    final now = DateTime.now();
    final today = d.date.year == now.year && d.date.month == now.month && d.date.day == now.day;
    final half = d.status == 'half_day';
    return InkWell(
      borderRadius: BorderRadius.circular(10),
      onTap: onTap,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 160),
        transform: Matrix4.diagonal3Values(selected ? 1.08 : 1, selected ? 1.08 : 1, 1),
        transformAlignment: Alignment.center,
        decoration: BoxDecoration(
          boxShadow: selected
              ? const [BoxShadow(color: Color(0x5514181F), blurRadius: 10, offset: Offset(0, 4))]
              : null,
          color: half ? null : s.bg,
          gradient: half
              ? const LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [Brand.success, Brand.success, Colors.white, Colors.white],
                  stops: [0, 0.5, 0.5, 1],
                )
              : null,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(
            color: selected ? Brand.ink : (today ? Brand.blue : (s.border ?? Colors.transparent)),
            width: selected ? 3 : (today ? 2.5 : 1.2),
          ),
        ),
        child: Stack(
          children: [
            Center(
              child: Text(
                '${d.date.day}',
                style: TextStyle(
                  color: half ? Brand.ink : s.fg,
                  fontWeight: FontWeight.w700,
                  fontSize: 15,
                  shadows: half ? const [Shadow(color: Colors.white, blurRadius: 3)] : null,
                ),
              ),
            ),
            if (d.lateByMinutes > 0 && d.status != 'absent')
              const Positioned(right: 4, top: 4, child: Icon(Icons.circle, size: 7, color: Brand.gold)),
            if (d.regularizationPending)
              const Positioned(left: 3, bottom: 2, child: Icon(Icons.hourglass_top, size: 11, color: Brand.ink)),
          ],
        ),
      ),
    );
  }
}

class _Summary extends StatelessWidget {
  const _Summary(this.c);
  final MonthCalendar c;

  @override
  Widget build(BuildContext context) {
    final worked = (c.summary['worked_minutes'] ?? 0).toInt();
    Widget chip(String label, int n, Color color) => Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(color: color.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(99)),
      child: Text(
        '$label $n',
        style: TextStyle(color: color, fontWeight: FontWeight.w700, fontSize: 12),
      ),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Container(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(gradient: Brand.heroGradient, borderRadius: BorderRadius.circular(Brand.radius)),
          child: Row(
            children: [
              _HeroStat('Worked', _mm(worked)),
              _HeroStat('Paid days', '${c.summary['paid_days'] ?? 0}'.replaceAll('.0', '')),
              _HeroStat('Loss of pay', '${c.summary['lop_days'] ?? 0}'.replaceAll('.0', ''), gold: true),
            ],
          ),
        ),
        const SizedBox(height: 10),
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            chip('Present', c.count('present'), Brand.success),
            chip('Late', c.count('late'), const Color(0xFFB7791F)),
            chip('Half day', c.count('half_day'), Brand.ink),
            chip('Absent', c.count('absent'), Brand.danger),
            if (c.count('missing_punch') > 0) chip('Missing punch', c.count('missing_punch'), const Color(0xFF8A3B00)),
            chip('Leave', c.count('leave'), const Color(0xFF1E40AF)),
            chip('Holiday', c.count('holiday'), const Color(0xFF6B4A00)),
          ],
        ),
      ],
    );
  }
}

class _HeroStat extends StatelessWidget {
  const _HeroStat(this.label, this.value, {this.gold = false});
  final String label;
  final String value;
  final bool gold;

  @override
  Widget build(BuildContext context) => Expanded(
    child: Column(
      children: [
        Text(
          value,
          style: TextStyle(color: gold ? Brand.gold : Colors.white, fontSize: 20, fontWeight: FontWeight.w700),
        ),
        Text(label, style: const TextStyle(color: Color(0xFFAAB2C0), fontSize: 12)),
      ],
    ),
  );
}

class _Fact extends StatelessWidget {
  const _Fact(this.label, this.value);
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Expanded(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: Theme.of(context).textTheme.bodySmall),
        Text(value, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
      ],
    ),
  );
}

class _Legend extends StatelessWidget {
  const _Legend();

  @override
  Widget build(BuildContext context) {
    Widget item(String label, String status) {
      final s = dayStyle(status);
      final half = status == 'half_day';
      return Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 14,
            height: 14,
            decoration: BoxDecoration(
              color: half ? null : s.bg,
              gradient: half
                  ? const LinearGradient(
                      begin: Alignment.topLeft,
                      end: Alignment.bottomRight,
                      colors: [Brand.success, Brand.success, Colors.white, Colors.white],
                      stops: [0, 0.5, 0.5, 1],
                    )
                  : null,
              borderRadius: BorderRadius.circular(4),
              border: Border.all(color: s.border ?? Colors.transparent),
            ),
          ),
          const SizedBox(width: 4),
          Text(label, style: const TextStyle(fontSize: 12)),
        ],
      );
    }

    return Wrap(
      spacing: 12,
      runSpacing: 6,
      children: [
        item('Present', 'present'),
        item('Half day', 'half_day'),
        item('Absent', 'absent'),
        item('Missing punch', 'missing_punch'),
        item('Leave', 'leave'),
        item('Holiday', 'holiday'),
        item('Weekly off', 'weekly_off'),
        const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.circle, size: 8, color: Brand.gold),
            SizedBox(width: 4),
            Text('Late', style: TextStyle(fontSize: 12)),
          ],
        ),
      ],
    );
  }
}
