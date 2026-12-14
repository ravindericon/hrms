import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';

import '../../self_service/presentation/formatting.dart';
import '../data/leave_models.dart';

/// 24 Nov  or  24 Nov → 27 Nov
String formatLeaveDates(LeaveRequestItem l) {
  String d(DateTime t) => formatDay(t).split(', ').last;
  return l.start == l.end ? formatDay(l.start) : '${d(l.start)} → ${d(l.end)}';
}

String formatDays(double d) => '${d == d.roundToDouble() ? d.toInt() : d} day${d == 1 ? '' : 's'}';

class LeaveStatusChip extends StatelessWidget {
  const LeaveStatusChip(this.status, {super.key});
  final String status;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final (Color bg, Color fg) = switch (status) {
      'approved' => (Brand.successTint, Brand.success),
      'pending' => (Brand.goldTint, const Color(0xFF6B4A00)),
      'rejected' => (scheme.errorContainer, scheme.onErrorContainer),
      _ => (scheme.surfaceContainerHighest, scheme.onSurfaceVariant),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(99)),
      child: Text(
        status[0].toUpperCase() + status.substring(1),
        style: TextStyle(color: fg, fontSize: 12, fontWeight: FontWeight.w600),
      ),
    );
  }
}

/// Icon + colour per leave type (unknown types get a neutral style).
({IconData icon, Color color}) leaveTypeStyle(String code) => switch (code) {
  'casual' => (icon: Icons.beach_access_rounded, color: const Color(0xFFD97706)),
  'sick' => (icon: Icons.medical_services_rounded, color: const Color(0xFFDC2626)),
  'earned' => (icon: Icons.flight_takeoff_rounded, color: const Color(0xFF0078B8)),
  'unpaid' => (icon: Icons.money_off_rounded, color: const Color(0xFF4B5563)),
  'outdoor_duty' => (icon: Icons.directions_walk_rounded, color: const Color(0xFF0F766E)),
  _ => (icon: Icons.event_note_rounded, color: const Color(0xFF6D28D9)),
};

/// Short label for cards: "Casual", "Sick", "Unpaid" ...
String shortLeaveName(String name) =>
    name.replaceAll('Leave Without Pay', 'Unpaid').replaceAll(' Leave', '').replaceAll('Leave ', '');
