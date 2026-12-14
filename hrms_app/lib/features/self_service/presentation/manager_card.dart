import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../data/my_models.dart';

/// My reporting manager (who approves my leave). Also used on the leave screen.
class ManagerCard extends StatelessWidget {
  const ManagerCard({super.key, required this.manager, this.compact = false});
  final MyManager? manager;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final m = manager;
    final text = Theme.of(context).textTheme;
    if (m == null) {
      return Card(
        margin: EdgeInsets.zero,
        child: ListTile(
          leading: const CircleAvatar(
            backgroundColor: Brand.bgSoft,
            child: Icon(Icons.person_off_outlined, color: Brand.muted),
          ),
          title: const Text('No manager assigned'),
          subtitle: const Text('Your branch admin approves your leave.'),
        ),
      );
    }
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                CircleAvatar(
                  radius: 24,
                  backgroundColor: Brand.blueTint,
                  child: Text(
                    m.initials,
                    style: const TextStyle(color: Brand.blueDark, fontWeight: FontWeight.w700),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(m.name, style: text.titleMedium),
                      Text(m.role, style: text.bodySmall?.copyWith(color: Brand.inkSoft)),
                    ],
                  ),
                ),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                  decoration: BoxDecoration(color: Brand.goldTint, borderRadius: BorderRadius.circular(99)),
                  child: const Text(
                    'Approves leave',
                    style: TextStyle(color: Color(0xFF6B4A00), fontSize: 11, fontWeight: FontWeight.w600),
                  ),
                ),
              ],
            ),
            if (!compact) ...[
              const SizedBox(height: 10),
              const Divider(),
              _ContactRow(icon: Icons.mail_outline, value: m.email),
              if (m.phone != null) _ContactRow(icon: Icons.phone_outlined, value: m.phone!),
            ],
          ],
        ),
      ),
    );
  }
}

class _ContactRow extends StatelessWidget {
  const _ContactRow({required this.icon, required this.value});
  final IconData icon;
  final String value;

  @override
  Widget build(BuildContext context) => InkWell(
    borderRadius: BorderRadius.circular(8),
    onTap: () {
      Clipboard.setData(ClipboardData(text: value));
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Copied $value')));
    },
    child: Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        children: [
          Icon(icon, size: 18, color: Brand.inkSoft),
          const SizedBox(width: 10),
          Expanded(child: Text(value)),
          const Icon(Icons.copy_rounded, size: 16, color: Brand.muted),
        ],
      ),
    ),
  );
}
