import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/network/api_exception.dart';
import '../../hr/data/hr_models.dart';
import '../../hr/data/hr_repository.dart';
import '../data/kyc_repository.dart';

String _ago(DateTime? d) {
  if (d == null) return '';
  final days = DateTime.now().difference(d).inDays;
  return days == 0 ? 'today' : (days == 1 ? 'yesterday' : '$days days ago');
}

String _initials(String name) =>
    name.trim().split(RegExp(r'\s+')).take(2).map((p) => p.isEmpty ? '' : p[0].toUpperCase()).join();

/// Home tile for HR: new joiners waiting for document checks. Hidden for logins without `kyc.verify`.
class NewJoinersTile extends ConsumerWidget {
  const NewJoinersTile({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final list = ref.watch(pendingJoinersProvider).value;
    if (list == null) return const SizedBox.shrink();
    final n = list.length;
    return Card(
      color: n > 0 ? Brand.goldTint : null,
      child: ListTile(
        leading: Badge(isLabelVisible: n > 0, label: Text('$n'), child: const Icon(Icons.badge_outlined, size: 30)),
        title: const Text('New joiners - KYC'),
        subtitle: Text(n > 0 ? '$n waiting for document check & activation' : 'No one waiting'),
        trailing: const Icon(Icons.chevron_right),
        onTap: () async {
          await context.push('/kyc');
          ref.invalidate(pendingJoinersProvider);
        },
      ),
    );
  }
}

class NewJoinersScreen extends ConsumerWidget {
  const NewJoinersScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final data = ref.watch(pendingJoinersProvider);
    final stations = ref.watch(stationNamesProvider).value ?? const {};
    return Scaffold(
      appBar: AppBar(title: const Text('New joiners')),
      body: RefreshIndicator(
        onRefresh: () async {
          final _ = await ref.refresh(pendingJoinersProvider.future);
        },
        child: switch (data) {
          AsyncData(value: final list?) when list.isEmpty => ListView(
            children: const [
              SizedBox(height: 120),
              Icon(Icons.verified_rounded, size: 64, color: Brand.success),
              SizedBox(height: 12),
              Center(
                child: Text('Everyone is verified', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
              ),
              SizedBox(height: 4),
              Center(
                child: Text('People who sign up in the app appear here', style: TextStyle(color: Brand.inkSoft)),
              ),
            ],
          ),
          AsyncData(value: final list?) => ListView.builder(
            padding: const EdgeInsets.all(16),
            itemCount: list.length,
            itemBuilder: (context, i) {
              final j = list[i];
              final docs = j.documents.length;
              return Card(
                child: ListTile(
                  contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
                  leading: CircleAvatar(
                    backgroundColor: Brand.blueTint,
                    child: Text(
                      _initials(j.name),
                      style: const TextStyle(color: Brand.blueDark, fontWeight: FontWeight.w700),
                    ),
                  ),
                  title: Text(j.name, style: const TextStyle(fontWeight: FontWeight.w700)),
                  subtitle: Text(
                    '${j.code} · ${stations[j.stationId] ?? 'Branch'}\n'
                    '${j.selfRegistered ? 'Signed up in app' : 'Added by HR'} ${_ago(j.createdAt)}'
                    '${docs > 0 ? ' · $docs document${docs == 1 ? '' : 's'}' : ' · no documents yet'}',
                  ),
                  isThreeLine: true,
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () async {
                    await context.push('/kyc/${j.id}');
                    ref.invalidate(pendingJoinersProvider);
                  },
                ),
              );
            },
          ),
          AsyncData() => ListView(
            children: const [
              SizedBox(height: 120),
              Center(child: Text('Only HR can verify new joiners')),
            ],
          ),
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
}

class JoinerDetailScreen extends ConsumerStatefulWidget {
  const JoinerDetailScreen({super.key, required this.id});
  final String id;

  @override
  ConsumerState<JoinerDetailScreen> createState() => _JoinerDetailScreenState();
}

class _JoinerDetailScreenState extends ConsumerState<JoinerDetailScreen> {
  bool _busy = false;

  Future<bool> _run(Future<void> Function() fn, String done) async {
    setState(() => _busy = true);
    try {
      await fn();
      ref.invalidate(joinerProvider(widget.id));
      ref.invalidate(pendingJoinersProvider);
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(done)));
      return true;
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
      return false;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<String?> _askReason(String title, String hint, String action) {
    final c = TextEditingController();
    return showDialog<String>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setS) => AlertDialog(
          title: Text(title),
          content: TextField(
            controller: c,
            autofocus: true,
            maxLines: 3,
            onChanged: (_) => setS(() {}),
            decoration: InputDecoration(hintText: hint),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: Brand.danger, foregroundColor: Colors.white),
              onPressed: c.text.trim().length < 5 ? null : () => Navigator.pop(ctx, c.text.trim()),
              child: Text(action),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _reject(EmpDocument d) async {
    final reason = await _askReason('Reject ${d.label}?', 'e.g. Photo is blurred - name not readable', 'Reject');
    if (reason == null) return;
    await _run(
      () => ref.read(kycRepositoryProvider).verifyDocument(d.id, ok: false, reason: reason),
      '${d.label} rejected - the employee is asked to upload it again',
    );
  }

  Future<void> _decline(Joiner j) async {
    final reason = await _askReason('Decline ${j.name}?', 'e.g. Not an employee of this branch', 'Decline');
    if (reason == null) return;
    if (await _run(() => ref.read(kycRepositoryProvider).decline(j.id, reason), 'Registration declined') && mounted) {
      context.pop();
    }
  }

  @override
  Widget build(BuildContext context) {
    final data = ref.watch(joinerProvider(widget.id));
    final stations = ref.watch(stationNamesProvider).value ?? const {};
    return Scaffold(
      appBar: AppBar(title: const Text('Verify joiner')),
      body: switch (data) {
        AsyncData(:final value) => _body(value, stations[value.stationId]),
        AsyncError(:final error) => Center(child: Text(error is ApiException ? error.message : '$error')),
        _ => const Center(child: CircularProgressIndicator()),
      },
      bottomNavigationBar: switch (data) {
        AsyncData(:final value) when value.status == 'pending_kyc' => _actions(value),
        _ => null,
      },
    );
  }

  Widget _body(Joiner j, String? station) {
    final f = j.fields;
    return RefreshIndicator(
      onRefresh: () async {
        final _ = await ref.refresh(joinerProvider(widget.id).future);
      },
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Container(
            padding: const EdgeInsets.all(18),
            decoration: BoxDecoration(gradient: Brand.heroGradient, borderRadius: BorderRadius.circular(Brand.radius)),
            child: Row(
              children: [
                CircleAvatar(
                  radius: 28,
                  backgroundColor: Brand.blue,
                  child: Text(
                    _initials(j.name),
                    style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 20),
                  ),
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        j.name,
                        style: const TextStyle(color: Colors.white, fontSize: 20, fontWeight: FontWeight.w800),
                      ),
                      Text('${j.code} · ${station ?? 'Branch'}', style: const TextStyle(color: Color(0xFFAAB2C0))),
                      const SizedBox(height: 6),
                      _Pill(
                        j.status == 'pending_kyc' ? 'Waiting for KYC' : j.status,
                        j.status == 'active' ? Brand.success : Brand.gold,
                      ),
                    ],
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
                children: [
                  _Row(Icons.phone_iphone, 'Mobile', '+91 ${j.phone}'),
                  if (j.email != null) _Row(Icons.mail_outline, 'Login email', j.email!),
                  if (f['date_of_birth'] != null) _Row(Icons.cake_outlined, 'Date of birth', f['date_of_birth']!),
                  if (f['department'] != null) _Row(Icons.apartment_outlined, 'Department', f['department']!),
                  if (f['designation'] != null) _Row(Icons.badge_outlined, 'Designation', f['designation']!),
                  _Row(
                    Icons.how_to_reg_outlined,
                    'Registered',
                    '${j.selfRegistered ? 'Self sign-up in app' : 'Added by HR'} · ${_ago(j.createdAt)}',
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 8),
          const Text('Checklist', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
          const SizedBox(height: 6),
          _Check(
            j.hasFace,
            'Face registered',
            j.hasFace ? 'Can mark attendance once active' : 'Face must be registered first',
          ),
          _Check(j.documents.isNotEmpty, 'Documents uploaded', '${j.documents.length} uploaded'),
          _Check(j.hasVerifiedDoc, 'At least one document verified', 'Check a document below and tap Verify'),
          const SizedBox(height: 12),
          const Text('Documents', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
          const SizedBox(height: 6),
          if (j.documents.isEmpty)
            const Card(
              child: Padding(
                padding: EdgeInsets.all(16),
                child: Text(
                  'No documents yet. The employee uploads them from the app (Documents).',
                  style: TextStyle(color: Brand.inkSoft),
                ),
              ),
            ),
          for (final d in j.documents)
            _DocCard(
              doc: d,
              busy: _busy,
              onVerify: () =>
                  _run(() => ref.read(kycRepositoryProvider).verifyDocument(d.id, ok: true), '${d.label} verified'),
              onReject: () => _reject(d),
              onOpen: () => _run(
                () => ref.read(hrRepositoryProvider).openFile('/documents/${d.id}/file', d.fileName ?? 'document'),
                'Opening ${d.label}',
              ),
            ),
          const SizedBox(height: 80),
        ],
      ),
    );
  }

  Widget _actions(Joiner j) => SafeArea(
    child: Container(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
      decoration: const BoxDecoration(
        color: Colors.white,
        boxShadow: [BoxShadow(color: Color(0x1414181F), blurRadius: 16, offset: Offset(0, -4))],
      ),
      child: Row(
        children: [
          OutlinedButton(onPressed: _busy ? null : () => _decline(j), child: const Text('Decline')),
          const SizedBox(width: 12),
          Expanded(
            child: FilledButton.icon(
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(50), backgroundColor: Brand.success),
              onPressed: _busy || !j.canActivate
                  ? null
                  : () async {
                      if (await _run(() => ref.read(kycRepositoryProvider).activate(j.id), '${j.name} is now active') &&
                          mounted) {
                        context.pop();
                      }
                    },
              icon: const Icon(Icons.verified_user),
              label: Text(j.canActivate ? 'Activate ${j.name.split(' ').first}' : 'Verify a document first'),
            ),
          ),
        ],
      ),
    ),
  );
}

class _DocCard extends StatelessWidget {
  const _DocCard({
    required this.doc,
    required this.busy,
    required this.onVerify,
    required this.onReject,
    required this.onOpen,
  });
  final EmpDocument doc;
  final bool busy;
  final VoidCallback onVerify;
  final VoidCallback onReject;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final (Color c, String label) = switch (doc.status) {
      'verified' => (Brand.success, 'Verified'),
      'rejected' => (Brand.danger, 'Rejected'),
      _ => (Brand.goldDark, 'To check'),
    };
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.description_outlined, color: Brand.blueDark),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(doc.label, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15)),
                ),
                _Pill(label, c),
              ],
            ),
            if (doc.number != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text('Number: ${doc.number}', style: const TextStyle(color: Brand.inkSoft)),
              ),
            for (final e in doc.details.entries)
              Text(
                '${e.key.replaceAll('_', ' ')}: ${e.value}',
                style: const TextStyle(color: Brand.inkSoft, fontSize: 13),
              ),
            if (doc.rejectReason != null)
              Text('Reason: ${doc.rejectReason}', style: const TextStyle(color: Brand.danger, fontSize: 13)),
            const SizedBox(height: 10),
            Row(
              children: [
                if (doc.hasFile)
                  TextButton.icon(
                    onPressed: busy ? null : onOpen,
                    icon: const Icon(Icons.open_in_new, size: 18),
                    label: const Text('View file'),
                  ),
                const Spacer(),
                if (doc.status != 'rejected')
                  TextButton(
                    style: TextButton.styleFrom(foregroundColor: Brand.danger),
                    onPressed: busy ? null : onReject,
                    child: const Text('Reject'),
                  ),
                if (doc.status != 'verified')
                  FilledButton.tonal(
                    style: FilledButton.styleFrom(minimumSize: const Size(96, 40)),
                    onPressed: busy ? null : onVerify,
                    child: const Text('Verify'),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _Row extends StatelessWidget {
  const _Row(this.icon, this.label, this.value);
  final IconData icon;
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 5),
    child: Row(
      children: [
        Icon(icon, size: 18, color: Brand.inkSoft),
        const SizedBox(width: 10),
        SizedBox(
          width: 100,
          child: Text(label, style: const TextStyle(color: Brand.inkSoft)),
        ),
        Expanded(
          child: Text(value, style: const TextStyle(fontWeight: FontWeight.w600)),
        ),
      ],
    ),
  );
}

class _Check extends StatelessWidget {
  const _Check(this.done, this.title, this.subtitle);
  final bool done;
  final String title;
  final String subtitle;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 4),
    child: Row(
      children: [
        Icon(
          done ? Icons.check_circle_rounded : Icons.radio_button_unchecked,
          color: done ? Brand.success : Brand.muted,
        ),
        const SizedBox(width: 10),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title, style: const TextStyle(fontWeight: FontWeight.w600)),
              if (!done) Text(subtitle, style: const TextStyle(color: Brand.inkSoft, fontSize: 12.5)),
            ],
          ),
        ),
      ],
    ),
  );
}

class _Pill extends StatelessWidget {
  const _Pill(this.text, this.color);
  final String text;
  final Color color;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
    decoration: BoxDecoration(color: color.withValues(alpha: 0.15), borderRadius: BorderRadius.circular(99)),
    child: Text(
      text,
      style: TextStyle(color: color, fontWeight: FontWeight.w700, fontSize: 12),
    ),
  );
}
