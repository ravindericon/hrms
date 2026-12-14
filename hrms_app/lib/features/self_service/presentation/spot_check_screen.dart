import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';

import '../../../core/face/face_capture_screen.dart';
import '../../../core/network/api_exception.dart';
import '../data/my_models.dart';
import '../data/self_service_repository.dart';
import '../data/spot_check_watcher.dart';
import 'formatting.dart';

/// Full-screen spot-check alert: countdown to the deadline, then a face scan.
class SpotCheckScreen extends ConsumerStatefulWidget {
  const SpotCheckScreen({super.key, required this.auditId});
  final String auditId;

  @override
  ConsumerState<SpotCheckScreen> createState() => _SpotCheckScreenState();
}

class _SpotCheckScreenState extends ConsumerState<SpotCheckScreen> {
  Timer? _tick;
  bool _submitting = false;
  PunchOutcome? _outcome;

  @override
  void initState() {
    super.initState();
    _tick = Timer.periodic(const Duration(seconds: 1), (_) => setState(() {}));
    HapticFeedback.heavyImpact();
    SystemSound.play(SystemSoundType.alert);
  }

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  Future<void> _verify(MyAudit audit) async {
    final capture = await FaceCaptureScreen.open(context, title: 'Spot check');
    if (capture == null || !mounted) return;
    setState(() => _submitting = true);
    try {
      final outcome = await ref
          .read(selfServiceRepositoryProvider)
          .respondAudit(auditId: audit.id, jpeg: capture.jpeg, liveness: capture.liveness);
      if (!mounted) return;
      setState(() => _outcome = outcome);
      unawaited(ref.read(spotCheckWatcherProvider.notifier).refresh());
    } on ApiException catch (e) {
      if (mounted) setState(() => _outcome = PunchFailed(e.message));
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final audits = ref.watch(spotCheckWatcherProvider).value;
    final audit = [...?audits?.pending, ...?audits?.recent].where((a) => a.id == widget.auditId).firstOrNull;
    final scheme = Theme.of(context).colorScheme;

    Widget body;
    if (_outcome != null) {
      body = _Outcome(outcome: _outcome!);
    } else if (_submitting) {
      body = const Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [CircularProgressIndicator(), SizedBox(height: 16), Text('Verifying your face…')],
        ),
      );
    } else if (audit == null) {
      body = const Center(child: CircularProgressIndicator());
    } else if (audit.status != 'pending') {
      body = _Outcome(
        outcome: audit.status == 'verified'
            ? PunchAccepted({'face_match_score': audit.faceScore})
            : PunchRejected(audit.status, const {}),
      );
    } else {
      final left = audit.remaining;
      final expired = left == Duration.zero;
      final mm = left.inMinutes.toString().padLeft(2, '0');
      final ss = (left.inSeconds % 60).toString().padLeft(2, '0');
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const SizedBox(height: 24),
          Icon(Icons.notification_important, size: 96, color: scheme.error),
          const SizedBox(height: 12),
          Text('Spot check', textAlign: TextAlign.center, style: Theme.of(context).textTheme.headlineMedium),
          const SizedBox(height: 8),
          Text(
            'Your supervisor asked you to confirm you are on duty. Scan your face before the time runs out.',
            textAlign: TextAlign.center,
            style: Theme.of(context).textTheme.bodyLarge,
          ),
          const SizedBox(height: 32),
          Text(
            expired ? 'Time is up' : '$mm:$ss',
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 64,
              fontWeight: FontWeight.bold,
              fontFeatures: const [FontFeature.tabularFigures()],
              color: left.inMinutes < 2 ? scheme.error : scheme.primary,
            ),
          ),
          Text('Respond by ${formatTime(audit.respondBy)}', textAlign: TextAlign.center),
          if (audit.note != null) ...[
            const SizedBox(height: 8),
            Text('Note: ${audit.note}', textAlign: TextAlign.center),
          ],
          const Spacer(),
          FilledButton.icon(
            onPressed: expired ? null : () => _verify(audit),
            icon: const Icon(Icons.face),
            label: const Text('Verify my face now'),
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(60)),
          ),
          const SizedBox(height: 8),
          TextButton(onPressed: () => context.pop(), child: const Text('Later')),
        ],
      );
    }
    return Scaffold(
      appBar: AppBar(
        title: const Text('Spot check'),
        automaticallyImplyLeading: false,
        actions: [IconButton(icon: const Icon(Icons.close), onPressed: () => context.pop())],
      ),
      body: Padding(padding: const EdgeInsets.all(20), child: body),
    );
  }
}

class _Outcome extends StatelessWidget {
  const _Outcome({required this.outcome});
  final PunchOutcome outcome;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final (IconData icon, Color color, String title, String text) = switch (outcome) {
      PunchAccepted(:final result) => (
        Icons.verified,
        Brand.success,
        'Verified',
        result['face_match_score'] == null
            ? 'Thank you.'
            : 'Face match ${((result['face_match_score'] as num) * 100).round()}%. Thank you.',
      ),
      PunchRejected(:final reason) => (
        Icons.cancel,
        scheme.error,
        describeAuditStatus(reason ?? ''),
        'Your supervisor will see this result.',
      ),
      PunchFailed(:final message) => (Icons.error, scheme.error, 'Could not send', message),
      PunchQueued() => (
        Icons.cloud_upload,
        Brand.goldDark,
        'Saved - waiting for network',
        'Your answer is stored with the time you scanned and will be sent automatically.',
      ),
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 40),
        Icon(icon, size: 112, color: color),
        const SizedBox(height: 16),
        Text(title, textAlign: TextAlign.center, style: Theme.of(context).textTheme.headlineSmall),
        const SizedBox(height: 8),
        Text(text, textAlign: TextAlign.center),
        const Spacer(),
        OutlinedButton(
          onPressed: () => context.pop(),
          style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48)),
          child: const Text('Done'),
        ),
      ],
    );
  }
}
