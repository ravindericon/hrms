import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/face/face_capture_screen.dart';
import '../../../core/network/api_exception.dart';
import '../data/self_service_repository.dart';

/// One-time face enrolment by the staff member (online only). Consent first (DPDP Act 2023).
class EnrolScreen extends ConsumerStatefulWidget {
  const EnrolScreen({super.key});

  @override
  ConsumerState<EnrolScreen> createState() => _EnrolScreenState();
}

class _EnrolScreenState extends ConsumerState<EnrolScreen> {
  bool _consent = false;
  bool _busy = false;
  String? _error;

  Future<void> _enrol() async {
    final capture = await FaceCaptureScreen.open(context, title: 'Enrol face');
    if (capture == null || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref.read(selfServiceRepositoryProvider).enrolFace(capture.jpeg, capture.liveness);
      ref.invalidate(myProfileProvider);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Face enrolled')));
      context.pop();
    } on ApiException catch (e) {
      setState(() => _error = e.isNetwork ? 'No internet connection. Enrolment needs to be online.' : e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return Scaffold(
      appBar: AppBar(title: const Text('Enrol your face')),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          const Icon(Icons.face_retouching_natural, size: 96),
          const SizedBox(height: 16),
          Text('Register your face once', style: text.headlineSmall, textAlign: TextAlign.center),
          const SizedBox(height: 16),
          const _Tip(Icons.light_mode, 'Stand in good light, facing the light'),
          const _Tip(Icons.face, 'Remove mask, cap and dark glasses'),
          const _Tip(Icons.visibility, 'Follow the on-screen steps: look, blink, turn your head'),
          const SizedBox(height: 16),
          CheckboxListTile(
            value: _consent,
            onChanged: _busy ? null : (v) => setState(() => _consent = v ?? false),
            controlAffinity: ListTileControlAffinity.leading,
            title: const Text(
              'I agree that my face data is used only to verify my attendance. It is stored encrypted and '
              'deleted when I leave, as per company policy.',
            ),
          ),
          if (_error != null) ...[
            const SizedBox(height: 8),
            Text(
              _error!,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
              textAlign: TextAlign.center,
            ),
          ],
          const SizedBox(height: 16),
          FilledButton.icon(
            onPressed: _consent && !_busy ? _enrol : null,
            icon: _busy
                ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.camera_front),
            label: Text(_busy ? 'Enrolling…' : 'Start face scan'),
          ),
        ],
      ),
    );
  }
}

class _Tip extends StatelessWidget {
  const _Tip(this.icon, this.text);
  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) =>
      ListTile(dense: true, leading: Icon(icon), title: Text(text), contentPadding: EdgeInsets.zero);
}
