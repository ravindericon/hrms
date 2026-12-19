import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/network/api_exception.dart';
import '../../self_service/presentation/formatting.dart';
import '../data/hr_models.dart';
import '../data/hr_repository.dart';

({String text, Color color}) slipStatus(String s) => switch (s) {
  'generated' => (text: 'Please verify', color: Brand.goldDark),
  'verified' => (text: 'Verified by you', color: Brand.blueDark),
  'query' => (text: 'Query raised - on hold', color: Brand.danger),
  'paid' => (text: 'Credited', color: Brand.success),
  _ => (text: s, color: Brand.inkSoft),
};

/// My salary slips, newest first. Generated on the 1st; verify before the credit date.
class PayslipsScreen extends ConsumerWidget {
  const PayslipsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final data = ref.watch(myPayslipsProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Salary slips')),
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(myPayslipsProvider.future),
        child: switch (data) {
          AsyncData(value: final m?) => ListView(
            padding: const EdgeInsets.all(16),
            children: [
              if (m.monthlyGross != null)
                Container(
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    gradient: Brand.heroGradient,
                    borderRadius: BorderRadius.circular(Brand.radius),
                  ),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Text(
                              'MONTHLY GROSS',
                              style: TextStyle(color: Color(0xFFAAB2C0), fontSize: 11, letterSpacing: 1.2),
                            ),
                            Text(
                              rupees(m.monthlyGross!),
                              style: const TextStyle(color: Colors.white, fontSize: 24, fontWeight: FontWeight.w700),
                            ),
                          ],
                        ),
                      ),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: [
                          const Text(
                            'ANNUAL CTC',
                            style: TextStyle(color: Color(0xFFAAB2C0), fontSize: 11, letterSpacing: 1.2),
                          ),
                          Text(
                            rupees(m.monthlyGross! * 12),
                            style: const TextStyle(color: Brand.gold, fontSize: 16, fontWeight: FontWeight.w700),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              const SizedBox(height: 12),
              const Text(
                'Payslips are generated on the 1st of every month. Check yours and tap Verify, or raise a '
                'query before the salary is credited.',
                style: TextStyle(color: Brand.inkSoft, fontSize: 13),
              ),
              const SizedBox(height: 8),
              if (m.payslips.isEmpty)
                const Padding(
                  padding: EdgeInsets.all(32),
                  child: Center(child: Text('No salary slips yet')),
                ),
              for (final p in m.payslips)
                Card(
                  child: ListTile(
                    onTap: () => context.push('/payslips/${p.id}'),
                    leading: CircleAvatar(
                      backgroundColor: Brand.blueTint,
                      child: Text(
                        p.periodLabel.substring(0, 3),
                        style: const TextStyle(color: Brand.blueDark, fontSize: 12),
                      ),
                    ),
                    title: Text(p.periodLabel, style: const TextStyle(fontWeight: FontWeight.w600)),
                    subtitle: Text(slipStatus(p.status).text, style: TextStyle(color: slipStatus(p.status).color)),
                    trailing: Text(rupees(p.net), style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
                  ),
                ),
            ],
          ),
          AsyncData() => ListView(
            children: const [
              SizedBox(height: 120),
              Center(child: Text('Payslips are unavailable')),
            ],
          ),
          AsyncError(:final error) => ListView(
            children: [
              const SizedBox(height: 120),
              Center(child: Text('$error')),
            ],
          ),
          _ => const Center(child: CircularProgressIndicator()),
        },
      ),
    );
  }
}

class PayslipDetailScreen extends ConsumerStatefulWidget {
  const PayslipDetailScreen({super.key, required this.id});
  final String id;

  @override
  ConsumerState<PayslipDetailScreen> createState() => _PayslipDetailScreenState();
}

class _PayslipDetailScreenState extends ConsumerState<PayslipDetailScreen> {
  bool _busy = false;

  Future<void> _act(Future<void> Function() fn, String done) async {
    setState(() => _busy = true);
    try {
      await fn();
      ref.invalidate(myPayslipsProvider);
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(done)));
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _query(Payslip p) async {
    final c = TextEditingController();
    final text = await showDialog<String>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setS) => AlertDialog(
          title: const Text('Something wrong?'),
          content: TextField(
            controller: c,
            autofocus: true,
            maxLines: 4,
            onChanged: (_) => setS(() {}),
            decoration: const InputDecoration(hintText: 'e.g. My leave on 14th was approved but counted as absent'),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
            FilledButton(
              onPressed: c.text.trim().length < 5 ? null : () => Navigator.pop(ctx, c.text.trim()),
              child: const Text('Send to HR'),
            ),
          ],
        ),
      ),
    );
    if (text == null) return;
    await _act(() => ref.read(hrRepositoryProvider).queryPayslip(p.id, text), 'Query sent - HR will reply');
  }

  @override
  Widget build(BuildContext context) {
    final m = ref.watch(myPayslipsProvider).value;
    final p = m?.payslips.where((x) => x.id == widget.id).firstOrNull;
    if (p == null) {
      return Scaffold(
        appBar: AppBar(),
        body: const Center(child: CircularProgressIndicator()),
      );
    }
    final st = slipStatus(p.status);
    final text = Theme.of(context).textTheme;
    Widget line(String name, double amount, {bool bold = false, Color? color, String? sub}) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(name, style: TextStyle(fontWeight: bold ? FontWeight.w700 : FontWeight.w400)),
                if (sub != null) Text(sub, style: text.bodySmall),
              ],
            ),
          ),
          Text(
            rupees(amount),
            style: TextStyle(fontWeight: bold ? FontWeight.w700 : FontWeight.w500, color: color),
          ),
        ],
      ),
    );
    final a = p.attendance;
    return Scaffold(
      appBar: AppBar(
        title: Text(p.periodLabel),
        actions: [
          IconButton(
            tooltip: 'Download PDF',
            icon: const Icon(Icons.picture_as_pdf_outlined),
            onPressed: _busy
                ? null
                : () => _act(
                    () => ref.read(hrRepositoryProvider).openFile('/payslips/${p.id}/pdf', 'payslip-${p.period}.pdf'),
                    'Opening PDF',
                  ),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Container(
            padding: const EdgeInsets.all(18),
            decoration: BoxDecoration(gradient: Brand.heroGradient, borderRadius: BorderRadius.circular(Brand.radius)),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('NET PAY', style: TextStyle(color: Color(0xFFAAB2C0), fontSize: 11, letterSpacing: 1.2)),
                Text(
                  rupees(p.net),
                  style: const TextStyle(color: Colors.white, fontSize: 32, fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 6),
                Text(
                  '${p.bank['bank_name'] ?? ''} ${p.bank['account'] ?? ''}'
                  '${p.creditDate != null ? ' · credit on ${formatDay(p.creditDate!)}' : ''}',
                  style: const TextStyle(color: Color(0xFFAAB2C0)),
                ),
                const SizedBox(height: 8),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                  decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(99)),
                  child: Text(
                    st.text,
                    style: TextStyle(color: st.color, fontWeight: FontWeight.w700, fontSize: 12),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Attendance', style: text.titleSmall),
                  const SizedBox(height: 6),
                  Text(
                    'Paid days ${p.paidDays} of ${p.daysInMonth}'.replaceAll('.0 ', ' '),
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                  if (p.lopDays > 0)
                    Text(
                      'Loss of pay: ${p.lopDays} day(s)'.replaceAll('.0 ', ' '),
                      style: const TextStyle(color: Brand.danger),
                    ),
                  const SizedBox(height: 4),
                  Text(
                    'Present ${a['present'] ?? 0} · Half day ${a['half_day'] ?? 0} · Absent ${a['absent'] ?? 0} · '
                    'Missing punch ${a['missing_punch'] ?? 0} · Leave ${a['leave'] ?? 0} · Holidays ${a['holiday'] ?? 0} · '
                    'Weekly off ${a['weekly_off'] ?? 0} · Worked ${a['worked_hours'] ?? 0} h',
                    style: text.bodySmall,
                  ),
                ],
              ),
            ),
          ),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Earnings', style: text.titleSmall),
                  for (final e in p.earnings)
                    line(
                      e.name,
                      e.amount,
                      sub: e.full != null && e.full != e.amount ? 'Full month ${rupees(e.full!)}' : null,
                    ),
                  const Divider(),
                  line('Gross earnings', p.gross, bold: true),
                  const SizedBox(height: 10),
                  Text('Deductions', style: text.titleSmall),
                  for (final d in p.deductions) line(d.name, d.amount, color: Brand.danger),
                  const Divider(),
                  line('Total deductions', p.totalDeductions, bold: true, color: Brand.danger),
                  const Divider(),
                  line('Net pay', p.net, bold: true, color: Brand.success),
                ],
              ),
            ),
          ),
          if (p.queryText != null)
            Card(
              color: Brand.goldTint,
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Your query', style: text.titleSmall),
                    Text(p.queryText!),
                    if (p.queryReply != null) ...[
                      const SizedBox(height: 8),
                      Text('HR replied', style: text.titleSmall),
                      Text(p.queryReply!),
                    ],
                  ],
                ),
              ),
            ),
          const SizedBox(height: 12),
          if (p.status == 'generated') ...[
            FilledButton.icon(
              onPressed: _busy
                  ? null
                  : () => _act(() => ref.read(hrRepositoryProvider).verifyPayslip(p.id), 'Thanks - payslip verified'),
              icon: const Icon(Icons.verified),
              label: const Text('Looks correct - verify'),
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: _busy ? null : () => _query(p),
              icon: const Icon(Icons.help_outline),
              label: const Text('Raise a query'),
            ),
          ] else if (p.status == 'verified')
            OutlinedButton.icon(
              onPressed: _busy ? null : () => _query(p),
              icon: const Icon(Icons.help_outline),
              label: const Text('Raise a query'),
            ),
        ],
      ),
    );
  }
}
