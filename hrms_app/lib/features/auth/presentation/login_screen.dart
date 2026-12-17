import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../app/theme.dart';
import '../../../core/network/api_exception.dart';
import '../application/auth_controller.dart';
import '../domain/auth_models.dart';

/// Mobile flavor: email + password -> `POST /auth/login`.
class LoginScreen extends ConsumerStatefulWidget {
  const LoginScreen({super.key});

  @override
  ConsumerState<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends ConsumerState<LoginScreen> {
  final _form = GlobalKey<FormState>();
  final _email = TextEditingController();
  final _password = TextEditingController();
  bool _busy = false;
  bool _showPassword = false;
  String? _error;

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref.read(authControllerProvider.notifier).login(_email.text, _password.text);
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = ref.watch(authControllerProvider);
    final notice = auth is SignedOut ? auth.message : null;
    // While typing, the keyboard takes ~40% of the screen: the header shrinks to its compact form and the whole
    // page scrolls, so the focused field is never covered and nothing overflows.
    final keyboard = MediaQuery.viewInsetsOf(context).bottom > 0;
    return Scaffold(
      backgroundColor: Colors.white,
      body: LayoutBuilder(
        builder: (context, box) => SingleChildScrollView(
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: box.maxHeight),
            child: IntrinsicHeight(
              child: Column(
                children: [
                  // navy brand header
                  SizedBox(
                    height: keyboard ? MediaQuery.paddingOf(context).top + 220 : box.maxHeight * 0.44,
                    child: Stack(
                      children: [
                        Positioned.fill(
                          child: Container(
                            decoration: const BoxDecoration(
                              gradient: LinearGradient(
                                begin: Alignment.topLeft,
                                end: Alignment.bottomRight,
                                colors: [Color(0xFF14181F), Color(0xFF1B2433), Color(0xFF0E2A40)],
                              ),
                            ),
                          ),
                        ),
                        Positioned(top: -80, right: -90, child: _Glow(280, Brand.blue.withValues(alpha: 0.40))),
                        Positioned(bottom: -40, left: -70, child: _Glow(220, Brand.gold.withValues(alpha: 0.22))),
                        Container(
                          width: double.infinity,
                          padding: EdgeInsets.fromLTRB(
                            28,
                            MediaQuery.paddingOf(context).top + (keyboard ? 16 : 24),
                            28,
                            keyboard ? 44 : 52,
                          ),
                          child: Column(
                            mainAxisAlignment: MainAxisAlignment.end,
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Container(
                                width: 56,
                                height: 56,
                                decoration: BoxDecoration(
                                  gradient: const LinearGradient(colors: [Color(0xFF38BDF8), Brand.blueDark]),
                                  borderRadius: BorderRadius.circular(18),
                                  boxShadow: Brand.glowBlue,
                                ),
                                child: Stack(
                                  children: [
                                    const Center(child: Icon(Icons.fingerprint, color: Colors.white, size: 30)),
                                    Positioned(
                                      right: 7,
                                      top: 7,
                                      child: Container(
                                        width: 9,
                                        height: 9,
                                        decoration: const BoxDecoration(color: Brand.gold, shape: BoxShape.circle),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                              SizedBox(height: keyboard ? 12 : 20),
                              Text(
                                'Welcome back',
                                style: TextStyle(
                                  color: Colors.white,
                                  fontSize: keyboard ? 26 : 32,
                                  fontWeight: FontWeight.w800,
                                  letterSpacing: -0.8,
                                ),
                              ),
                              if (!keyboard) ...[
                                const SizedBox(height: 6),
                                RichText(
                                  text: const TextSpan(
                                    style: TextStyle(
                                      fontFamily: 'Inter',
                                      color: Color(0xFFAAB2C0),
                                      fontSize: 15,
                                      height: 1.4,
                                    ),
                                    children: [
                                      TextSpan(text: 'Smart attendance with '),
                                      TextSpan(
                                        text: 'face recognition',
                                        style: TextStyle(color: Brand.gold, fontWeight: FontWeight.w600),
                                      ),
                                      TextSpan(text: ' and geo-fencing.'),
                                    ],
                                  ),
                                ),
                                const SizedBox(height: 18),
                                const Wrap(
                                  spacing: 8,
                                  runSpacing: 8,
                                  children: [
                                    _Feature(Icons.face_retouching_natural, 'Face punch'),
                                    _Feature(Icons.location_on_outlined, 'Geo-fenced'),
                                    _Feature(Icons.cloud_off_outlined, 'Works offline'),
                                  ],
                                ),
                              ],
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                  // white form sheet
                  Expanded(
                    child: Container(
                      transform: Matrix4.translationValues(0, -28, 0),
                      width: double.infinity,
                      decoration: const BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.vertical(top: Radius.circular(32)),
                      ),
                      child: Padding(
                        padding: const EdgeInsets.fromLTRB(24, 28, 24, 24),
                        child: Center(
                          child: ConstrainedBox(
                            constraints: const BoxConstraints(maxWidth: 420),
                            child: Form(
                              key: _form,
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  Text(
                                    'Sign in',
                                    style: Theme.of(context).textTheme.headlineSmall
                                        ?.copyWith(fontWeight: FontWeight.w800),
                                  ),
                                  const SizedBox(height: 4),
                                  const Text(
                                    'Use your work email and password.',
                                    style: TextStyle(color: Brand.inkSoft),
                                  ),
                                  const SizedBox(height: 24),
                                  if (notice != null) ...[_Banner(text: notice), const SizedBox(height: 16)],
                                  TextFormField(
                                    controller: _email,
                                    keyboardType: TextInputType.emailAddress,
                                    autofillHints: const [AutofillHints.email],
                                    decoration: const InputDecoration(
                                      labelText: 'Email',
                                      prefixIcon: Icon(Icons.mail_outline),
                                    ),
                                    validator: (v) => (v == null || !v.contains('@')) ? 'Enter your email' : null,
                                  ),
                                  const SizedBox(height: 16),
                                  TextFormField(
                                    controller: _password,
                                    obscureText: !_showPassword,
                                    autofillHints: const [AutofillHints.password],
                                    decoration: InputDecoration(
                                      labelText: 'Password',
                                      prefixIcon: const Icon(Icons.lock_outline),
                                      suffixIcon: IconButton(
                                        tooltip: _showPassword ? 'Hide password' : 'Show password',
                                        icon: Icon(
                                          _showPassword ? Icons.visibility_off_outlined : Icons.visibility_outlined,
                                        ),
                                        onPressed: () => setState(() => _showPassword = !_showPassword),
                                      ),
                                    ),
                                    validator: (v) => (v == null || v.isEmpty) ? 'Enter your password' : null,
                                    onFieldSubmitted: (_) => _submit(),
                                  ),
                                  if (_error != null) ...[
                                    const SizedBox(height: 16),
                                    Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                                  ],
                                  const SizedBox(height: 28),
                                  DecoratedBox(
                                    decoration: BoxDecoration(
                                      borderRadius: BorderRadius.circular(99),
                                      boxShadow: Brand.glowBlue,
                                    ),
                                    child: FilledButton(
                                      style: FilledButton.styleFrom(
                                        minimumSize: const Size.fromHeight(56),
                                        textStyle: const TextStyle(
                                          fontFamily: 'Inter',
                                          fontSize: 16,
                                          fontWeight: FontWeight.w700,
                                        ),
                                      ),
                                      onPressed: _busy ? null : _submit,
                                      child: _busy
                                          ? const SizedBox(
                                              height: 20,
                                              width: 20,
                                              child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                                            )
                                          : const Text('Sign in'),
                                    ),
                                  ),
                                  const SizedBox(height: 14),
                                  Row(
                                    mainAxisAlignment: MainAxisAlignment.center,
                                    children: [
                                      const Text('New employee?', style: TextStyle(color: Brand.inkSoft)),
                                      TextButton(
                                        onPressed: _busy ? null : () => context.push('/register'),
                                        child: const Text('Create your account'),
                                      ),
                                    ],
                                  ),
                                  const SizedBox(height: 14),
                                  const Row(
                                    mainAxisAlignment: MainAxisAlignment.center,
                                    children: [
                                      Icon(Icons.lock_outline, size: 14, color: Brand.muted),
                                      SizedBox(width: 6),
                                      Flexible(
                                        child: Text(
                                          'Your data is encrypted and stays with your company',
                                          textAlign: TextAlign.center,
                                          style: TextStyle(color: Brand.muted, fontSize: 12),
                                        ),
                                      ),
                                    ],
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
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

class _Banner extends StatelessWidget {
  const _Banner({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(color: Brand.goldTint, borderRadius: BorderRadius.circular(12)),
    child: Text(text),
  );
}

class _Glow extends StatelessWidget {
  const _Glow(this.size, this.color);
  final double size;
  final Color color;

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      shape: BoxShape.circle,
      gradient: RadialGradient(colors: [color, color.withValues(alpha: 0)]),
    ),
  );
}

class _Feature extends StatelessWidget {
  const _Feature(this.icon, this.label);
  final IconData icon;
  final String label;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
    decoration: BoxDecoration(color: Colors.white.withValues(alpha: 0.08), borderRadius: BorderRadius.circular(99)),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 15, color: Brand.gold),
        const SizedBox(width: 6),
        Text(
          label,
          style: const TextStyle(color: Color(0xFFD5DAE3), fontSize: 12.5, fontWeight: FontWeight.w600),
        ),
      ],
    ),
  );
}
