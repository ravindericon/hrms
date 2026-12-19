import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/network/api_exception.dart';
import '../data/leave_models.dart';
import '../data/leave_repository.dart';
import 'leave_widgets.dart';

const _mon = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const _wd = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

/// Apply for leave: pick a type (cards with balance), dates, reason. Holidays in the dates aren't counted.
/// Pops `true` when submitted.
class ApplyLeaveScreen extends ConsumerStatefulWidget {
  const ApplyLeaveScreen({super.key});

  @override
  ConsumerState<ApplyLeaveScreen> createState() => _ApplyLeaveScreenState();
}

class _ApplyLeaveScreenState extends ConsumerState<ApplyLeaveScreen> {
  String? _type;
  DateTimeRange? _range;
  final _reason = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  Future<void> _pickDates() async {
    final today = DateTime.now();
    final r = await showDateRangePicker(
      context: context,
      firstDate: today.subtract(const Duration(days: 30)),
      lastDate: today.add(const Duration(days: 365)),
      initialDateRange: _range,
      helpText: 'Select leave dates',
    );
    if (r != null) setState(() => _range = r);
  }

  Future<void> _submit(LeaveBalance t) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(leaveRepositoryProvider)
          .apply(type: t.code, start: _range!.start, end: _range!.end, reason: _reason.text);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Leave request sent')));
      context.pop(true);
    } on ApiException catch (e) {
      setState(() => _error = e.isNetwork ? 'No internet connection. Try again when online.' : e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  static String _n(double d) => d == d.roundToDouble() ? '${d.toInt()}' : '$d';

  @override
  Widget build(BuildContext context) {
    final leave = ref.watch(myLeaveProvider);
    final types = leave.value?.balances ?? const <LeaveBalance>[];
    final t = types.where((b) => b.code == _type).firstOrNull;
    final holidays = ref.watch(myHolidaysProvider).value ?? const <Holiday>[];
    final count = _range == null
        ? (holidays: const <Holiday>[], days: 0.0)
        : leaveDaysExcludingHolidays(holidays, _range!.start, _range!.end);
    final days = count.days;
    final now = DateTime.now();
    final upcoming = ([
      ...holidays.where((h) => !h.date.isBefore(DateTime(now.year, now.month, now.day))),
    ]..sort((a, b) => a.date.compareTo(b.date))).take(3).toList();
    final allHolidays = _range != null && days == 0;
    final over = t != null && t.limited && days > (t.remaining ?? 0);
    final reasonMissing = t != null && t.requiresReason && _reason.text.trim().isEmpty;
    final canSubmit = t != null && _range != null && !over && !allHolidays && !reasonMissing && !_busy;
    final manager = leave.value?.managerName;

    return Scaffold(
      appBar: AppBar(title: const Text('Apply leave')),
      bottomNavigationBar: _BottomBar(
        enabled: canSubmit,
        busy: _busy,
        label: manager == null ? 'Send for approval' : 'Send to ${manager.split(' ').first}',
        hint: t == null
            ? 'Choose a leave type'
            : _range == null
            ? 'Choose your dates'
            : reasonMissing
            ? 'Add a reason'
            : '${t.name} · ${formatDays(days)}',
        onPressed: t == null ? null : () => _submit(t),
      ),
      body: leave.isLoading && types.isEmpty
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
              children: [
                const _Step(1, 'Leave type'),
                GridView.count(
                  crossAxisCount: 2,
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  mainAxisSpacing: 10,
                  crossAxisSpacing: 10,
                  childAspectRatio: 1.9,
                  children: [
                    for (final b in types)
                      _TypeCard(b, selected: b.code == _type, onTap: () => setState(() => _type = b.code)),
                  ],
                ),
                if (t != null && t.description.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(4, 8, 4, 0),
                    child: Text(t.description, style: const TextStyle(color: Brand.inkSoft, fontSize: 13)),
                  ),
                const SizedBox(height: 22),
                const _Step(2, 'Dates'),
                Row(
                  children: [
                    Expanded(child: _DateBox('From', _range?.start, onTap: _pickDates)),
                    const Padding(
                      padding: EdgeInsets.symmetric(horizontal: 8),
                      child: Icon(Icons.arrow_forward_rounded, color: Brand.muted),
                    ),
                    Expanded(child: _DateBox('To', _range?.end, onTap: _pickDates)),
                  ],
                ),
                if (_range != null) ...[
                  const SizedBox(height: 10),
                  _DurationBar(
                    days: days,
                    holidays: count.holidays.length,
                    error: allHolidays
                        ? 'These dates are all holidays - no leave needed'
                        : over
                        ? 'Only ${_n(t.remaining ?? 0)} ${t.name} day(s) left'
                        : null,
                    after: t != null && t.limited && !over ? (t.remaining ?? 0) - days : null,
                  ),
                ],
                if (count.holidays.isNotEmpty || (_range == null && upcoming.isNotEmpty)) ...[
                  const SizedBox(height: 12),
                  _HolidayList(
                    title: count.holidays.isNotEmpty ? 'Holidays in your dates (not counted)' : 'Upcoming holidays',
                    items: count.holidays.isNotEmpty ? count.holidays : upcoming,
                  ),
                ],
                const SizedBox(height: 22),
                _Step(3, t?.requiresReason ?? false ? 'Reason (required)' : 'Reason (optional)'),
                TextField(
                  controller: _reason,
                  maxLength: 256,
                  minLines: 3,
                  maxLines: 5,
                  onChanged: (_) => setState(() {}),
                  decoration: InputDecoration(
                    hintText: t?.code == 'sick'
                        ? 'e.g. Fever, doctor advised rest'
                        : 'e.g. Family function in my hometown',
                  ),
                ),
                if (_error != null)
                  Container(
                    margin: const EdgeInsets.only(top: 4),
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(color: Brand.dangerTint, borderRadius: BorderRadius.circular(14)),
                    child: Row(
                      children: [
                        const Icon(Icons.error_outline, color: Brand.danger),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(_error!, style: const TextStyle(color: Brand.danger)),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
    );
  }
}

class _Step extends StatelessWidget {
  const _Step(this.n, this.title);
  final int n;
  final String title;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(left: 2, bottom: 10),
    child: Row(
      children: [
        Container(
          width: 24,
          height: 24,
          alignment: Alignment.center,
          decoration: const BoxDecoration(color: Brand.ink, shape: BoxShape.circle),
          child: Text(
            '$n',
            style: const TextStyle(color: Colors.white, fontSize: 12, fontWeight: FontWeight.w700),
          ),
        ),
        const SizedBox(width: 10),
        Text(title, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800, letterSpacing: -0.2)),
      ],
    ),
  );
}

class _TypeCard extends StatelessWidget {
  const _TypeCard(this.b, {required this.selected, required this.onTap});
  final LeaveBalance b;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final st = leaveTypeStyle(b.code);
    final none = b.limited && (b.remaining ?? 0) <= 0;
    return Opacity(
      opacity: none ? 0.5 : 1,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 180),
        decoration: BoxDecoration(
          color: selected ? st.color : Colors.white,
          borderRadius: BorderRadius.circular(18),
          border: Border.all(color: selected ? st.color : Brand.border, width: selected ? 2 : 1),
          boxShadow: selected
              ? [BoxShadow(color: st.color.withValues(alpha: 0.35), blurRadius: 14, offset: const Offset(0, 6))]
              : const [BoxShadow(color: Color(0x0A14181F), blurRadius: 8, offset: Offset(0, 2))],
        ),
        child: Material(
          type: MaterialType.transparency,
          child: InkWell(
            borderRadius: BorderRadius.circular(18),
            onTap: none ? null : onTap,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Row(
                children: [
                  Container(
                    width: 40,
                    height: 40,
                    decoration: BoxDecoration(
                      color: selected ? Colors.white : st.color.withValues(alpha: 0.12),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Icon(st.icon, color: st.color, size: 22),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        AnimatedDefaultTextStyle(
                          duration: const Duration(milliseconds: 180),
                          style: TextStyle(
                            fontFamily: 'Inter',
                            fontSize: 14,
                            fontWeight: FontWeight.w700,
                            color: selected ? Colors.white : Brand.ink,
                          ),
                          child: Text(shortLeaveName(b.name), maxLines: 1, overflow: TextOverflow.ellipsis),
                        ),
                        Text(
                          b.limited ? '${_fmt(b.remaining!)} left' : 'No limit',
                          style: TextStyle(
                            color: selected
                                ? Colors.white.withValues(alpha: 0.85)
                                : (none ? Brand.danger : Brand.inkSoft),
                            fontSize: 12.5,
                          ),
                        ),
                      ],
                    ),
                  ),
                  if (selected) const Icon(Icons.check_circle_rounded, color: Colors.white, size: 20),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  static String _fmt(double d) => d == d.roundToDouble() ? '${d.toInt()}' : '$d';
}

class _DateBox extends StatelessWidget {
  const _DateBox(this.label, this.date, {required this.onTap});
  final String label;
  final DateTime? date;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => AnimatedContainer(
    duration: const Duration(milliseconds: 180),
    decoration: BoxDecoration(
      color: date != null ? Brand.blueTint : Colors.white,
      borderRadius: BorderRadius.circular(18),
      border: Border.all(color: date != null ? Brand.blue : Brand.border, width: date != null ? 2 : 1),
    ),
    child: Material(
      type: MaterialType.transparency,
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                label.toUpperCase(),
                style: const TextStyle(
                  fontSize: 11,
                  letterSpacing: 1.1,
                  fontWeight: FontWeight.w700,
                  color: Brand.muted,
                ),
              ),
              const SizedBox(height: 4),
              if (date == null)
                const Row(
                  children: [
                    Icon(Icons.calendar_month_rounded, color: Brand.blue, size: 20),
                    SizedBox(width: 6),
                    Text(
                      'Pick date',
                      style: TextStyle(color: Brand.blue, fontWeight: FontWeight.w700, fontSize: 15),
                    ),
                  ],
                )
              else ...[
                Row(
                  crossAxisAlignment: CrossAxisAlignment.baseline,
                  textBaseline: TextBaseline.alphabetic,
                  children: [
                    Text(
                      '${date!.day}',
                      style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w800, letterSpacing: -0.5),
                    ),
                    const SizedBox(width: 6),
                    Text('${_mon[date!.month - 1]} ${date!.year}', style: const TextStyle(fontWeight: FontWeight.w600)),
                  ],
                ),
                Text(_wd[date!.weekday - 1], style: const TextStyle(color: Brand.inkSoft, fontSize: 12.5)),
              ],
            ],
          ),
        ),
      ),
    ),
  );
}

class _DurationBar extends StatelessWidget {
  const _DurationBar({required this.days, required this.holidays, this.error, this.after});
  final double days;
  final int holidays;
  final String? error;
  final double? after;

  @override
  Widget build(BuildContext context) {
    final bad = error != null;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      decoration: BoxDecoration(
        color: bad ? Brand.dangerTint : Brand.blueTint,
        borderRadius: BorderRadius.circular(16),
      ),
      child: Row(
        children: [
          Icon(bad ? Icons.error_outline_rounded : Icons.timelapse_rounded, color: bad ? Brand.danger : Brand.blueDark),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  bad ? error! : formatDays(days),
                  style: TextStyle(fontWeight: FontWeight.w800, color: bad ? Brand.danger : Brand.ink, fontSize: 15),
                ),
                if (!bad && (holidays > 0 || after != null))
                  Text(
                    [
                      if (holidays > 0) '$holidays holiday${holidays == 1 ? '' : 's'} not counted',
                      if (after != null) '${after! == after!.roundToDouble() ? after!.toInt() : after} left after this',
                    ].join(' · '),
                    style: const TextStyle(color: Brand.inkSoft, fontSize: 12.5),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _HolidayList extends StatelessWidget {
  const _HolidayList({required this.title, required this.items});
  final String title;
  final List<Holiday> items;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.fromLTRB(14, 12, 14, 6),
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(18),
      boxShadow: Brand.softShadow,
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: const TextStyle(fontWeight: FontWeight.w700, color: Brand.inkSoft, fontSize: 13),
        ),
        const SizedBox(height: 8),
        for (final h in items)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Row(
              children: [
                Container(
                  width: 42,
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  decoration: BoxDecoration(color: Brand.goldTint, borderRadius: BorderRadius.circular(10)),
                  child: Column(
                    children: [
                      Text(
                        '${h.date.day}',
                        style: const TextStyle(fontWeight: FontWeight.w800, color: Color(0xFF6B4A00), height: 1.1),
                      ),
                      Text(
                        _mon[h.date.month - 1],
                        style: const TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: Color(0xFF6B4A00)),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(h.name, style: const TextStyle(fontWeight: FontWeight.w600)),
                      Text(_wd[h.date.weekday - 1], style: const TextStyle(color: Brand.inkSoft, fontSize: 12)),
                    ],
                  ),
                ),
              ],
            ),
          ),
      ],
    ),
  );
}

class _BottomBar extends StatelessWidget {
  const _BottomBar({
    required this.enabled,
    required this.busy,
    required this.label,
    required this.hint,
    this.onPressed,
  });
  final bool enabled;
  final bool busy;
  final String label;
  final String hint;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) => Container(
    padding: EdgeInsets.fromLTRB(16, 12, 16, 12 + MediaQuery.paddingOf(context).bottom),
    decoration: const BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      boxShadow: [BoxShadow(color: Color(0x1414181F), blurRadius: 20, offset: Offset(0, -4))],
    ),
    child: Row(
      children: [
        Expanded(
          child: Text(
            hint,
            maxLines: 2,
            style: const TextStyle(fontWeight: FontWeight.w600, color: Brand.inkSoft, fontSize: 13),
          ),
        ),
        const SizedBox(width: 12),
        DecoratedBox(
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(99),
            boxShadow: enabled ? Brand.glowBlue : null,
          ),
          child: FilledButton.icon(
            onPressed: enabled ? onPressed : null,
            style: FilledButton.styleFrom(
              minimumSize: const Size(0, 52),
              padding: const EdgeInsets.symmetric(horizontal: 20),
            ),
            icon: busy
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                  )
                : const Icon(Icons.send_rounded, size: 20),
            label: Text(label),
          ),
        ),
      ],
    ),
  );
}
