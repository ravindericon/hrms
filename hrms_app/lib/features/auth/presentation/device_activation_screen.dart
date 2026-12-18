import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/api_exception.dart';
import '../application/auth_controller.dart';
import '../domain/auth_models.dart';

/// Kiosk flavor: paste the device key created in the dashboard (Configuration → Devices).
/// TODO: add QR scanning so installers don't type 46 characters.
class DeviceActivationScreen extends ConsumerStatefulWidget {
  const DeviceActivationScreen({super.key});

  @override
  ConsumerState<DeviceActivationScreen> createState() => _DeviceActivationScreenState();
}

class _DeviceActivationScreenState extends ConsumerState<DeviceActivationScreen> {
  final _key = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _key.dispose();
    super.dispose();
  }

  Future<void> _activate() async {
    final key = _key.text.trim();
    if (!key.startsWith('dk_')) {
      setState(() => _error = 'Device keys start with "dk_"');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref.read(authControllerProvider.notifier).activateDevice(key);
    } on ApiException catch (e) {
      setState(() => _error = e.isUnauthorized ? 'This device key is invalid or disabled' : e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = ref.watch(authControllerProvider);
    final notice = auth is SignedOut ? auth.message : null;
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 520),
            child: Padding(
              padding: const EdgeInsets.all(32),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Icon(Icons.tablet_android, size: 64, color: Theme.of(context).colorScheme.primary),
                  const SizedBox(height: 16),
                  Text(
                    'Activate kiosk',
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.headlineMedium,
                  ),
                  const SizedBox(height: 8),
                  const Text(
                    'Enter the device key from the Empvanta HRMS dashboard (Configuration → Devices). It is shown only once.',
                    textAlign: TextAlign.center,
                  ),
                  if (notice != null) ...[const SizedBox(height: 16), Text(notice, textAlign: TextAlign.center)],
                  const SizedBox(height: 24),
                  TextField(
                    controller: _key,
                    autocorrect: false,
                    enableSuggestions: false,
                    decoration: const InputDecoration(labelText: 'Device key', hintText: 'dk_…'),
                    onSubmitted: (_) => _activate(),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 12),
                    Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                  ],
                  const SizedBox(height: 24),
                  FilledButton(
                    onPressed: _busy ? null : _activate,
                    child: _busy
                        ? const SizedBox(height: 20, width: 20, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Text('Activate'),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
