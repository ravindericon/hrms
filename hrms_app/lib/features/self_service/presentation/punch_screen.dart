import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';

import '../../../core/face/face_capture_screen.dart';
import '../../../core/location/location_service.dart';
import '../../../core/network/api_exception.dart';
import '../data/my_models.dart';
import '../data/self_service_repository.dart';
import 'formatting.dart';
import 'location_check.dart';

/// Punch flow: 1) GPS inside the station fence  2) face scan with liveness  3) queue + wait for the server.
class PunchScreen extends ConsumerStatefulWidget {
  const PunchScreen({super.key, required this.punchType});

  /// 'in' | 'out'
  final String punchType;

  @override
  ConsumerState<PunchScreen> createState() => _PunchScreenState();
}

class _PunchScreenState extends ConsumerState<PunchScreen> {
  LocationCheck? _loc;
  String? _locError;
  bool _locating = true;
  bool _submitting = false;
  PunchOutcome? _outcome;
  DateTime? _punchedAt;

  String get _label => 'Punch ${widget.punchType.toUpperCase()}';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _locate());
  }

  Future<MyProfile?> _me() => ref.read(myProfileProvider.future);

  Future<void> _locate() async {
    setState(() {
      _locating = true;
      _locError = null;
    });
    try {
      final me = await _me();
      if (me == null) throw const LocationException('This login is not linked to a staff record');
      final loc = await checkMyLocation(ref.read(locationServiceProvider), me);
      if (mounted) setState(() => _loc = loc);
    } on LocationException catch (e) {
      if (mounted) setState(() => _locError = e.message);
    } catch (e) {
      if (mounted) setState(() => _locError = 'Could not get your location ($e)');
    } finally {
      if (mounted) setState(() => _locating = false);
    }
  }

  Future<void> _scanAndPunch() async {
    final loc = _loc;
    if (loc == null) return;
    final capture = await FaceCaptureScreen.open(context, title: _label);
    if (capture == null || !mounted) return;
    setState(() => _submitting = true);
    try {
      final outcome = await ref
          .read(selfServiceRepositoryProvider)
          .punch(punchType: widget.punchType, jpeg: capture.jpeg, gps: loc.fix, liveness: capture.liveness);
      if (!mounted) return;
      setState(() {
        _outcome = outcome;
        _punchedAt = DateTime.now();
      });
      if (outcome is PunchAccepted || outcome is PunchRejected) ref.invalidate(myProfileProvider);
    } on ApiException catch (e) {
      if (mounted) setState(() => _outcome = PunchFailed(e.message));
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final me = ref.watch(myProfileProvider).value;
    return Scaffold(
      appBar: AppBar(title: Text(_label)),
      body: Padding(
        padding: const EdgeInsets.all(20),
        child: _outcome != null
            ? _OutcomeView(
                outcome: _outcome!,
                punchType: widget.punchType,
                at: _punchedAt!,
                onRetry: () => setState(() => _outcome = null),
              )
            : _submitting
            ? const Center(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [CircularProgressIndicator(), SizedBox(height: 16), Text('Verifying your face…')],
                ),
              )
            : _locationStep(context, me),
      ),
    );
  }

  Widget _locationStep(BuildContext context, MyProfile? me) {
    final scheme = Theme.of(context).colorScheme;
    if (_locating) {
      return const Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [CircularProgressIndicator(), SizedBox(height: 16), Text('Checking your location…')],
        ),
      );
    }
    final loc = _loc;
    final wrongOrder = me != null && me.nextPunch != widget.punchType
        ? (me.onDuty ? 'You are already punched IN. Punch OUT first.' : 'You are not punched IN yet. Punch IN first.')
        : null;
    final block =
        wrongOrder ?? _locError ?? (me == null || loc == null ? 'Location unavailable' : loc.blockReason(me.station));
    final ok = block == null;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 24),
        Icon(ok ? Icons.where_to_vote : Icons.wrong_location, size: 96, color: ok ? Brand.success : scheme.error),
        const SizedBox(height: 16),
        Text(
          !ok
              ? 'Cannot punch from here'
              : loc!.atBranch
              ? 'You are at ${me!.station.name}'
              : 'Outdoor duty - punching away from the office',
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.headlineSmall,
        ),
        const SizedBox(height: 8),
        Text(
          ok
              ? [
                  if (loc!.fence.distanceM != null) '${formatDistance(loc.fence.distanceM!)} from the office',
                  'GPS ±${loc.fix.accuracyM.round()} m',
                ].join(' · ')
              : block,
          textAlign: TextAlign.center,
        ),
        const Spacer(),
        if (ok)
          FilledButton.icon(
            onPressed: _scanAndPunch,
            icon: const Icon(Icons.face),
            label: Text('Scan face & $_label'),
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56)),
          )
        else
          FilledButton.icon(onPressed: _locate, icon: const Icon(Icons.refresh), label: const Text('Check again')),
        const SizedBox(height: 8),
        TextButton(onPressed: () => context.pop(), child: const Text('Cancel')),
      ],
    );
  }
}

class _OutcomeView extends StatelessWidget {
  const _OutcomeView({required this.outcome, required this.punchType, required this.at, required this.onRetry});

  final PunchOutcome outcome;
  final String punchType;
  final DateTime at;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final type = punchType.toUpperCase();
    final (IconData icon, Color color, String title, String body, bool retry) = switch (outcome) {
      PunchAccepted(:final result) => (
        Icons.check_circle,
        Brand.success,
        'Punch $type recorded',
        '${formatTime(at)} · face match ${((result['face_match_score'] as num? ?? 0) * 100).round()}%',
        false,
      ),
      PunchRejected(:final reason) => (
        Icons.cancel,
        scheme.error,
        'Punch $type not accepted',
        describeRejectReason(reason),
        true,
      ),
      PunchFailed(:final message) => (Icons.error, scheme.error, 'Could not punch', message, true),
      PunchQueued() => (
        Icons.cloud_upload,
        Brand.goldDark,
        'Saved - waiting for network',
        'Your punch at ${formatTime(at)} is stored safely on the phone and will be sent automatically.',
        false,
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
        Text(body, textAlign: TextAlign.center, style: Theme.of(context).textTheme.bodyLarge),
        const Spacer(),
        if (retry) ...[
          FilledButton.icon(onPressed: onRetry, icon: const Icon(Icons.refresh), label: const Text('Try again')),
          const SizedBox(height: 8),
        ],
        OutlinedButton(
          onPressed: () => context.pop(),
          style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48)),
          child: const Text('Done'),
        ),
      ],
    );
  }
}
