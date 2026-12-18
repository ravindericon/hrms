import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../hr/data/hr_repository.dart';
import '../../self_service/data/my_models.dart';
import '../../self_service/data/self_service_repository.dart';
import '../../self_service/presentation/account_sheet.dart';

/// Home for a self-registered employee until HR activates them: what is done, what is left (upload an ID document),
/// and HR's verification. Pull down (or tap Check status) to see if they've been activated.
class PendingApprovalScreen extends ConsumerWidget {
  const PendingApprovalScreen({super.key, required this.me});
  final MyProfile me;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final docs = ref.watch(myDocumentsProvider);
    final uploaded = docs.value?.docs ?? const [];
    final hasDoc = uploaded.isNotEmpty;
    final rejected = uploaded.where((d) => d.status == 'rejected').toList();
    final firstName = me.name.split(' ').first;

    Future<void> refresh() async {
      ref.invalidate(myDocumentsProvider);
      final _ = await ref.refresh(myProfileProvider.future);
    }

    return Scaffold(
      backgroundColor: Brand.bgSoft,
      body: RefreshIndicator(
        onRefresh: refresh,
        child: ListView(
          padding: EdgeInsets.zero,
          children: [
            Container(
              padding: EdgeInsets.fromLTRB(22, MediaQuery.paddingOf(context).top + 16, 12, 30),
              decoration: const BoxDecoration(
                gradient: Brand.heroGradient,
                borderRadius: BorderRadius.vertical(bottom: Radius.circular(28)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      const Spacer(),
                      IconButton(
                        tooltip: 'Account',
                        icon: const Icon(Icons.manage_accounts_rounded, color: Color(0xFFAAB2C0)),
                        onPressed: () => showAccountSheet(context, ref),
                      ),
                    ],
                  ),
                  Text(
                    'Welcome aboard, $firstName!',
                    style: const TextStyle(color: Colors.white, fontSize: 26, fontWeight: FontWeight.w800),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Employee ID ${me.employeeCode}  ·  ${me.station.name}',
                    style: const TextStyle(color: Color(0xFFAAB2C0)),
                  ),
                  const SizedBox(height: 16),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                    decoration: BoxDecoration(color: Brand.gold, borderRadius: BorderRadius.circular(99)),
                    child: const Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(Icons.hourglass_top_rounded, size: 16, color: Brand.ink),
                        SizedBox(width: 6),
                        Text(
                          'Waiting for HR verification',
                          style: TextStyle(color: Brand.ink, fontWeight: FontWeight.w700, fontSize: 13),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.all(20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Text('Your joining checklist', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
                  const SizedBox(height: 12),
                  const _Step(done: true, title: 'Account created', subtitle: 'You can sign in with your email'),
                  _Step(
                    done: me.hasFace,
                    title: 'Face registered',
                    subtitle: me.hasFace ? 'Used to mark your attendance' : 'Ask HR to register your face',
                  ),
                  _Step(
                    done: hasDoc && rejected.isEmpty,
                    warn: rejected.isNotEmpty,
                    title: 'Upload your ID documents',
                    subtitle: rejected.isNotEmpty
                        ? '${rejected.first.label} was rejected${rejected.first.rejectReason != null ? ': ${rejected.first.rejectReason}' : ''} - upload it again'
                        : hasDoc
                        ? '${uploaded.length} document(s) uploaded'
                        : 'Aadhaar, PAN, UAN and certificates',
                    action: FilledButton.tonalIcon(
                      onPressed: () async {
                        await context.push('/documents');
                        ref.invalidate(myDocumentsProvider);
                      },
                      icon: const Icon(Icons.upload_file_rounded, size: 18),
                      label: Text(hasDoc ? 'Manage documents' : 'Upload now'),
                    ),
                  ),
                  _Step(
                    done: false,
                    last: true,
                    title: 'HR verifies and activates you',
                    subtitle: hasDoc
                        ? 'HR is checking your documents - usually within 1 working day'
                        : 'Starts once you upload a document',
                  ),
                  const SizedBox(height: 20),
                  OutlinedButton.icon(
                    onPressed: refresh,
                    icon: const Icon(Icons.refresh),
                    label: const Text('Check status'),
                  ),
                  const SizedBox(height: 12),
                  const Text(
                    'Once you are activated, this screen changes to your home and you can mark attendance, apply '
                    'leave and see your payslips.',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: Brand.inkSoft, fontSize: 13, height: 1.4),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Step extends StatelessWidget {
  const _Step({
    required this.done,
    required this.title,
    required this.subtitle,
    this.warn = false,
    this.last = false,
    this.action,
  });
  final bool done;
  final bool warn;
  final bool last;
  final String title;
  final String subtitle;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final color = done ? Brand.success : (warn ? Brand.danger : Brand.muted);
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Column(
            children: [
              Container(
                width: 30,
                height: 30,
                decoration: BoxDecoration(
                  color: done ? Brand.success : Colors.white,
                  shape: BoxShape.circle,
                  border: Border.all(color: color, width: 2),
                ),
                child: Icon(
                  done ? Icons.check : (warn ? Icons.priority_high : Icons.more_horiz),
                  size: 16,
                  color: done ? Colors.white : color,
                ),
              ),
              if (!last) Expanded(child: Container(width: 2, color: done ? Brand.success : Brand.border)),
            ],
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Padding(
              padding: const EdgeInsets.only(bottom: 22, top: 4),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(title, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15)),
                  const SizedBox(height: 2),
                  Text(subtitle, style: TextStyle(color: warn ? Brand.danger : Brand.inkSoft, fontSize: 13)),
                  if (action != null) ...[const SizedBox(height: 10), action!],
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
