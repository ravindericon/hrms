import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';
import '../../auth/application/auth_controller.dart';

/// Public pages on the dashboard site (also linked from the Play Store listing).
const privacyPolicyUrl = 'https://hrms-dashboard-3vqx.onrender.com/privacy.html';
const deleteAccountUrl = 'https://hrms-dashboard-3vqx.onrender.com/delete-account.html';

/// Account menu: sign out, privacy policy, and request account deletion (Play Store requirement).
Future<void> showAccountSheet(BuildContext context, WidgetRef ref) => showModalBottomSheet<void>(
  context: context,
  showDragHandle: true,
  builder: (ctx) => SafeArea(
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        ListTile(
          leading: const Icon(Icons.logout_rounded),
          title: const Text('Sign out'),
          onTap: () {
            Navigator.pop(ctx);
            ref.read(authControllerProvider.notifier).signOut();
          },
        ),
        ListTile(
          leading: const Icon(Icons.privacy_tip_outlined),
          title: const Text('Privacy policy'),
          subtitle: const Text(privacyPolicyUrl, maxLines: 1, overflow: TextOverflow.ellipsis),
          trailing: const Icon(Icons.copy_rounded, size: 18),
          onTap: () {
            Clipboard.setData(const ClipboardData(text: privacyPolicyUrl));
            Navigator.pop(ctx);
            ScaffoldMessenger.of(context)
                .showSnackBar(const SnackBar(content: Text('Privacy policy link copied - open it in your browser')));
          },
        ),
        ListTile(
          leading: const Icon(Icons.delete_forever_outlined, color: Brand.danger),
          title: const Text('Delete my account', style: TextStyle(color: Brand.danger)),
          subtitle: const Text('Ask HR to delete your account and personal data'),
          onTap: () {
            Navigator.pop(ctx);
            _confirmDeletion(context, ref);
          },
        ),
        const SizedBox(height: 8),
      ],
    ),
  ),
);

Future<void> _confirmDeletion(BuildContext context, WidgetRef ref) async {
  final reason = TextEditingController();
  final ok = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('Delete your account?'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'HR will delete your login, face template, documents and profile within 30 days. Attendance and salary '
            'records the law requires us to keep are deleted when that period ends.\n\nYou will be signed out now.',
          ),
          const SizedBox(height: 12),
          TextField(
            controller: reason,
            maxLength: 300,
            decoration: const InputDecoration(hintText: 'Reason (optional)'),
          ),
        ],
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
        FilledButton(
          style: FilledButton.styleFrom(backgroundColor: Brand.danger, foregroundColor: Colors.white, minimumSize: const Size(0, 44)),
          onPressed: () => Navigator.pop(ctx, true),
          child: const Text('Request deletion'),
        ),
      ],
    ),
  );
  if (ok != true || !context.mounted) return;
  try {
    final r =
        await ref
                .read(apiClientProvider)
                .post('/me/deletion-request', body: {if (reason.text.trim().isNotEmpty) 'reason': reason.text.trim()})
            as Map<String, dynamic>;
    if (!context.mounted) return;
    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Request sent'),
        content: Text(r['message'] as String? ?? 'HR will process your request.'),
        actions: [FilledButton(onPressed: () => Navigator.pop(ctx), child: const Text('OK'))],
      ),
    );
    await ref.read(authControllerProvider.notifier).signOut();
  } on ApiException catch (e) {
    if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
  }
}
