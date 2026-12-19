import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/network/api_exception.dart';
import '../../../shared/widgets/select_tile.dart';
import '../../leave/data/leave_repository.dart';
import '../../self_service/presentation/formatting.dart';

/// New regularization request. Can be opened pre-filled from the attendance history (date + kind).
class RegularizeFormScreen extends ConsumerStatefulWidget {
  const RegularizeFormScreen({super.key, this.initialDate, this.initialKind});
  final DateTime? initialDate;
  final String? initialKind;

  @override
  ConsumerState<RegularizeFormScreen> createState() => _RegularizeFormScreenState();
}

class _RegularizeFormScreenState extends ConsumerState<RegularizeFormScreen> {
  static const _kinds = {
    'missed_out': ('Forgot to punch OUT', Icons.logout),
    'missed_in': ('Forgot to punch IN', Icons.login),
    'full_day': ('Forgot both', Icons.event_busy),
  };

  late DateTime _date = widget.initialDate ?? DateTime.now().subtract(const Duration(days: 1));
  late String _kind = widget.initialKind ?? 'missed_out';
  TimeOfDay _in = const TimeOfDay(hour: 9, minute: 0);
  TimeOfDay _out = const TimeOfDay(hour: 18, minute: 0);
  final _reason = TextEditingController();
  bool _busy = false;
  String? _error;

  bool get _needIn => _kind != 'missed_out';
  bool get _needOut => _kind != 'missed_in';

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  static String _hhmm(TimeOfDay t) => '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';

  Future<void> _submit() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(leaveRepositoryProvider)
          .applyRegularization(
            date: _date,
            kind: _kind,
            inTime: _needIn ? _hhmm(_in) : null,
            outTime: _needOut ? _hhmm(_out) : null,
            reason: _reason.text,
          );
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Request sent to your manager')));
      context.pop(true);
    } on ApiException catch (e) {
      setState(() => _error = e.isNetwork ? 'No internet connection. Try again when online.' : e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _timeTile(String label, TimeOfDay value, ValueChanged<TimeOfDay> onPick) => Expanded(
    child: OutlinedButton(
      onPressed: () async {
        final t = await showTimePicker(context: context, initialTime: value, helpText: label);
        if (t != null) onPick(t);
      },
      style: OutlinedButton.styleFrom(
        minimumSize: const Size.fromHeight(60),
        backgroundColor: Brand.blueTint,
        foregroundColor: Brand.blueDark,
        side: const BorderSide(color: Brand.blue, width: 2),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(label, style: Theme.of(context).textTheme.bodySmall),
          Text(
            formatTime(DateTime(2000, 1, 1, value.hour, value.minute)),
            style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
          ),
        ],
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final today = DateTime.now();
    final valid = _reason.text.trim().length >= 5 && !_busy;
    return Scaffold(
      appBar: AppBar(title: const Text('Correct attendance')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text('What happened?', style: Theme.of(context).textTheme.titleSmall),
          const SizedBox(height: 8),
          for (final e in _kinds.entries)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: SelectTile(
                selected: _kind == e.key,
                icon: e.value.$2,
                title: e.value.$1,
                onTap: () => setState(() => _kind = e.key),
              ),
            ),
          const SizedBox(height: 12),
          OutlinedButton.icon(
            onPressed: () async {
              final d = await showDatePicker(
                context: context,
                initialDate: _date,
                firstDate: today.subtract(const Duration(days: 30)),
                lastDate: today,
                helpText: 'Day to correct',
              );
              if (d != null) setState(() => _date = d);
            },
            icon: const Icon(Icons.calendar_today),
            label: Text(formatDay(_date), style: const TextStyle(fontWeight: FontWeight.w700)),
            style: OutlinedButton.styleFrom(
              minimumSize: const Size.fromHeight(52),
              backgroundColor: Brand.blueTint,
              foregroundColor: Brand.blueDark,
              side: const BorderSide(color: Brand.blue, width: 2),
            ),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              if (_needIn) _timeTile('Actual IN time', _in, (t) => setState(() => _in = t)),
              if (_needIn && _needOut) const SizedBox(width: 12),
              if (_needOut) _timeTile('Actual OUT time', _out, (t) => setState(() => _out = t)),
            ],
          ),
          const SizedBox(height: 16),
          TextField(
            controller: _reason,
            maxLength: 256,
            maxLines: 3,
            onChanged: (_) => setState(() {}),
            decoration: const InputDecoration(labelText: 'Reason (required)', hintText: 'e.g. Phone battery was dead'),
          ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ),
          FilledButton.icon(
            onPressed: valid ? _submit : null,
            icon: _busy
                ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.send),
            label: const Text('Send for approval'),
          ),
        ],
      ),
    );
  }
}
