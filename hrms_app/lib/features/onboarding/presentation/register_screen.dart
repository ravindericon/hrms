import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/face/face_capture_screen.dart';
import '../../../core/network/api_exception.dart';
import '../../auth/application/auth_controller.dart';
import '../../auth/data/auth_repository.dart';

typedef Branch = ({String id, String code, String name});

final onboardingBranchesProvider = FutureProvider.autoDispose<List<Branch>>(
  (ref) => ref.read(authRepositoryProvider).onboardingBranches(),
);

/// Self-onboarding for a new employee (no login yet): details -> branch + password -> face. On success the account
/// exists (pending HR verification) and the user is signed straight in.
class RegisterScreen extends ConsumerStatefulWidget {
  const RegisterScreen({super.key});

  @override
  ConsumerState<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends ConsumerState<RegisterScreen> {
  static const _titles = ['About you', 'Your workplace', 'Your face'];
  final _forms = [GlobalKey<FormState>(), GlobalKey<FormState>()];
  final _name = TextEditingController();
  final _phone = TextEditingController();
  final _email = TextEditingController();
  final _department = TextEditingController();
  final _designation = TextEditingController();
  final _password = TextEditingController();
  final _confirm = TextEditingController();
  DateTime? _dob;
  String? _branchId;
  FaceCaptureResult? _face;
  int _step = 0;
  bool _busy = false;
  bool _showPassword = false;
  String? _error;

  @override
  void dispose() {
    for (final c in [_name, _phone, _email, _department, _designation, _password, _confirm]) {
      c.dispose();
    }
    super.dispose();
  }

  void _next() {
    setState(() => _error = null);
    if (_step < 2 && !_forms[_step].currentState!.validate()) return;
    if (_step == 1 && _branchId == null) {
      setState(() => _error = 'Pick the branch you work at');
      return;
    }
    if (_step < 2) {
      FocusScope.of(context).unfocus();
      setState(() => _step++);
    } else {
      _submit();
    }
  }

  Future<void> _captureFace() async {
    final res = await FaceCaptureScreen.open(context, title: 'Register your face');
    if (res != null && mounted) setState(() => _face = res);
  }

  Future<void> _submit() async {
    if (_face == null) {
      setState(() => _error = 'Record your face to finish');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref.read(authControllerProvider.notifier).register({
        'name': _name.text.trim(),
        'email': _email.text.trim(),
        'contact_number': _phone.text.trim(),
        'password': _password.text,
        'station_id': _branchId,
        if (_department.text.trim().isNotEmpty) 'department': _department.text.trim(),
        if (_designation.text.trim().isNotEmpty) 'designation': _designation.text.trim(),
        if (_dob != null) 'date_of_birth': _dob!.toIso8601String().substring(0, 10),
        'image_base64': base64Encode(_face!.jpeg),
        'liveness': _face!.liveness,
      });
      // the router takes a signed-in user to home, which shows the "waiting for HR" screen
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _error = e.message);
      // a duplicate email / phone is fixed on step 1; a face problem on this step
      if (e.message.contains('email') || e.message.contains('mobile') || e.message.contains('name')) {
        setState(() => _step = 0);
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _pickDob() async {
    final now = DateTime.now();
    final d = await showDatePicker(
      context: context,
      initialDate: _dob ?? DateTime(now.year - 25),
      firstDate: DateTime(1940),
      lastDate: DateTime(now.year - 18, now.month, now.day),
      helpText: 'Date of birth',
    );
    if (d != null) setState(() => _dob = d);
  }

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: _step == 0 && !_busy,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && _step > 0 && !_busy) setState(() => _step--);
      },
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Create account'),
          leading: IconButton(
            icon: const Icon(Icons.arrow_back),
            onPressed: _busy ? null : () => _step == 0 ? context.go('/login') : setState(() => _step--),
          ),
        ),
        body: Column(
          children: [
            _Progress(step: _step, titles: _titles),
            Expanded(
              child: ListView(
                padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
                children: [
                  if (_error != null) ...[_ErrorBanner(_error!), const SizedBox(height: 12)],
                  switch (_step) {
                    0 => _details(),
                    1 => _workplace(),
                    _ => _faceStep(),
                  },
                ],
              ),
            ),
            _BottomBar(
              step: _step,
              busy: _busy,
              onBack: _step == 0 || _busy ? null : () => setState(() => _step--),
              onNext: _busy ? null : _next,
            ),
          ],
        ),
      ),
    );
  }

  Widget _details() => Form(
    key: _forms[0],
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const _Intro('Tell us who you are. HR will check these details against your ID.'),
        _field(
          _name,
          'Full name (as on Aadhaar)',
          Icons.person_outline,
          caps: TextCapitalization.words,
          validator: (v) => (v == null || v.trim().length < 2 || !RegExp(r"^[A-Za-z][A-Za-z .'-]+$").hasMatch(v.trim()))
              ? 'Enter your full name (letters only)'
              : null,
        ),
        _field(
          _phone,
          'Mobile number',
          Icons.phone_iphone,
          keyboard: TextInputType.phone,
          prefix: '+91 ',
          validator: (v) {
            final d = (v ?? '').replaceAll(RegExp(r'\D'), '');
            return RegExp(r'^[6-9]\d{9}$').hasMatch(d.length == 12 && d.startsWith('91') ? d.substring(2) : d)
                ? null
                : 'Enter a valid 10-digit mobile number';
          },
        ),
        _field(
          _email,
          'Email (your login)',
          Icons.mail_outline,
          keyboard: TextInputType.emailAddress,
          validator: (v) =>
              RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$').hasMatch((v ?? '').trim()) ? null : 'Enter a valid email',
        ),
        Padding(
          padding: const EdgeInsets.only(bottom: 14),
          child: InkWell(
            borderRadius: BorderRadius.circular(16),
            onTap: _pickDob,
            child: InputDecorator(
              decoration: const InputDecoration(
                labelText: 'Date of birth (optional)',
                prefixIcon: Icon(Icons.cake_outlined),
              ),
              child: Text(
                _dob == null
                    ? 'Tap to pick'
                    : '${_dob!.day.toString().padLeft(2, '0')}/'
                          '${_dob!.month.toString().padLeft(2, '0')}/${_dob!.year}',
                style: TextStyle(color: _dob == null ? Brand.muted : Brand.ink),
              ),
            ),
          ),
        ),
      ],
    ),
  );

  Widget _workplace() {
    final branches = ref.watch(onboardingBranchesProvider);
    return Form(
      key: _forms[1],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const _Intro('Pick your branch. Attendance can only be marked near it.'),
          switch (branches) {
            AsyncData(:final value) => Column(
              children: [
                for (final b in value)
                  _BranchTile(branch: b, selected: _branchId == b.id, onTap: () => setState(() => _branchId = b.id)),
              ],
            ),
            AsyncError(:final error) => Column(
              children: [
                Text(error is ApiException ? error.message : 'Could not load branches'),
                TextButton(onPressed: () => ref.invalidate(onboardingBranchesProvider), child: const Text('Try again')),
              ],
            ),
            _ => const Padding(
              padding: EdgeInsets.all(24),
              child: Center(child: CircularProgressIndicator()),
            ),
          },
          const SizedBox(height: 14),
          _field(_department, 'Department (optional)', Icons.apartment_outlined, caps: TextCapitalization.words),
          _field(_designation, 'Designation (optional)', Icons.badge_outlined, caps: TextCapitalization.words),
          const SizedBox(height: 6),
          const Text('Choose a password', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15)),
          const SizedBox(height: 10),
          _field(
            _password,
            'Password',
            Icons.lock_outline,
            obscure: !_showPassword,
            suffix: IconButton(
              icon: Icon(_showPassword ? Icons.visibility_off_outlined : Icons.visibility_outlined),
              onPressed: () => setState(() => _showPassword = !_showPassword),
            ),
            validator: (v) {
              final p = v ?? '';
              if (p.length < 8) return 'At least 8 characters';
              if (!RegExp('[A-Za-z]').hasMatch(p) || !RegExp(r'\d').hasMatch(p)) return 'Use letters and numbers';
              return null;
            },
          ),
          _field(
            _confirm,
            'Confirm password',
            Icons.lock_outline,
            obscure: !_showPassword,
            validator: (v) => v == _password.text ? null : 'Passwords do not match',
          ),
        ],
      ),
    );
  }

  Widget _faceStep() => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      const _Intro('Your face is how you mark attendance. Find good light and remove your mask or sunglasses.'),
      Container(
        padding: const EdgeInsets.all(20),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(Brand.radius),
          boxShadow: Brand.softShadow,
        ),
        child: Column(
          children: [
            if (_face == null)
              Container(
                width: 150,
                height: 150,
                decoration: const BoxDecoration(color: Brand.blueTint, shape: BoxShape.circle),
                child: const Icon(Icons.face_retouching_natural, size: 72, color: Brand.blue),
              )
            else
              Stack(
                children: [
                  ClipOval(child: Image.memory(_face!.jpeg, width: 150, height: 150, fit: BoxFit.cover)),
                  Positioned(
                    right: 4,
                    bottom: 4,
                    child: Container(
                      padding: const EdgeInsets.all(4),
                      decoration: const BoxDecoration(color: Brand.success, shape: BoxShape.circle),
                      child: const Icon(Icons.check, color: Colors.white, size: 22),
                    ),
                  ),
                ],
              ),
            const SizedBox(height: 16),
            Text(
              _face == null ? 'Face not recorded yet' : 'Face recorded',
              style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16),
            ),
            const SizedBox(height: 4),
            Text(
              _face == null
                  ? 'You will be asked to blink and turn your head - this proves it is really you.'
                  : 'Looks good. Tap "Create my account" to finish.',
              textAlign: TextAlign.center,
              style: const TextStyle(color: Brand.inkSoft),
            ),
            const SizedBox(height: 16),
            OutlinedButton.icon(
              onPressed: _busy ? null : _captureFace,
              icon: Icon(_face == null ? Icons.photo_camera_front_outlined : Icons.refresh),
              label: Text(_face == null ? 'Record my face' : 'Retake'),
            ),
          ],
        ),
      ),
      const SizedBox(height: 16),
      const _Note(
        icon: Icons.verified_user_outlined,
        text:
            'After you sign up, upload your Aadhaar or PAN. HR verifies it and activates your account - then you '
            'can mark attendance.',
      ),
      const SizedBox(height: 8),
      const _Note(
        icon: Icons.lock_outline,
        text: 'Your face is stored as an encrypted template, only to check attendance.',
      ),
    ],
  );

  Widget _field(
    TextEditingController c,
    String label,
    IconData icon, {
    TextInputType? keyboard,
    String? prefix,
    bool obscure = false,
    Widget? suffix,
    TextCapitalization caps = TextCapitalization.none,
    String? Function(String?)? validator,
  }) => Padding(
    padding: const EdgeInsets.only(bottom: 14),
    child: TextFormField(
      controller: c,
      keyboardType: keyboard,
      obscureText: obscure,
      textCapitalization: caps,
      decoration: InputDecoration(labelText: label, prefixIcon: Icon(icon), prefixText: prefix, suffixIcon: suffix),
      validator: validator,
    ),
  );
}

class _Progress extends StatelessWidget {
  const _Progress({required this.step, required this.titles});
  final int step;
  final List<String> titles;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            for (var i = 0; i < titles.length; i++) ...[
              Expanded(
                child: AnimatedContainer(
                  duration: const Duration(milliseconds: 250),
                  height: 6,
                  decoration: BoxDecoration(
                    color: i <= step ? Brand.blue : Brand.border,
                    borderRadius: BorderRadius.circular(99),
                  ),
                ),
              ),
              if (i < titles.length - 1) const SizedBox(width: 6),
            ],
          ],
        ),
        const SizedBox(height: 10),
        Text(
          'STEP ${step + 1} OF ${titles.length}',
          style: const TextStyle(color: Brand.muted, fontSize: 11, fontWeight: FontWeight.w700, letterSpacing: 1.1),
        ),
        Text(titles[step], style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
      ],
    ),
  );
}

class _BranchTile extends StatelessWidget {
  const _BranchTile({required this.branch, required this.selected, required this.onTap});
  final Branch branch;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 10),
    child: Material(
      color: selected ? Brand.blueTint : Colors.white,
      borderRadius: BorderRadius.circular(16),
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: onTap,
        child: Container(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: selected ? Brand.blue : Brand.border, width: selected ? 2 : 1),
          ),
          child: Row(
            children: [
              Container(
                width: 42,
                height: 42,
                decoration: BoxDecoration(
                  color: selected ? Brand.blue : Brand.bgSoft,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Icon(Icons.location_city_rounded, color: selected ? Colors.white : Brand.inkSoft),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(branch.name, style: const TextStyle(fontWeight: FontWeight.w700)),
                    Text(branch.code, style: const TextStyle(color: Brand.muted, fontSize: 12)),
                  ],
                ),
              ),
              Icon(
                selected ? Icons.radio_button_checked : Icons.radio_button_off,
                color: selected ? Brand.blue : Brand.muted,
              ),
            ],
          ),
        ),
      ),
    ),
  );
}

class _BottomBar extends StatelessWidget {
  const _BottomBar({required this.step, required this.busy, required this.onBack, required this.onNext});
  final int step;
  final bool busy;
  final VoidCallback? onBack;
  final VoidCallback? onNext;

  @override
  Widget build(BuildContext context) => Container(
    padding: EdgeInsets.fromLTRB(20, 12, 20, 12 + MediaQuery.paddingOf(context).bottom),
    decoration: const BoxDecoration(
      color: Colors.white,
      boxShadow: [BoxShadow(color: Color(0x1414181F), blurRadius: 16, offset: Offset(0, -4))],
    ),
    child: Row(
      children: [
        if (step > 0) ...[OutlinedButton(onPressed: onBack, child: const Text('Back')), const SizedBox(width: 12)],
        Expanded(
          child: FilledButton(
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52)),
            onPressed: onNext,
            child: busy
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                  )
                : Text(step < 2 ? 'Continue' : 'Create my account'),
          ),
        ),
      ],
    ),
  );
}

class _Intro extends StatelessWidget {
  const _Intro(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 16),
    child: Text(text, style: const TextStyle(color: Brand.inkSoft, height: 1.4)),
  );
}

class _Note extends StatelessWidget {
  const _Note({required this.icon, required this.text});
  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Icon(icon, size: 18, color: Brand.blueDark),
      const SizedBox(width: 8),
      Expanded(
        child: Text(text, style: const TextStyle(color: Brand.inkSoft, fontSize: 13, height: 1.35)),
      ),
    ],
  );
}

class _ErrorBanner extends StatelessWidget {
  const _ErrorBanner(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(color: Brand.dangerTint, borderRadius: BorderRadius.circular(14)),
    child: Row(
      children: [
        const Icon(Icons.error_outline, color: Brand.danger, size: 20),
        const SizedBox(width: 8),
        Expanded(
          child: Text(text, style: const TextStyle(color: Color(0xFF8A1F14))),
        ),
      ],
    ),
  );
}
