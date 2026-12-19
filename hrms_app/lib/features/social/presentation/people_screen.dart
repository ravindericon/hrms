import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/network/api_exception.dart';
import '../data/social_models.dart';
import '../data/social_repository.dart';

/// Company directory: search by name, code, designation or department; filter by department.
class PeopleScreen extends ConsumerStatefulWidget {
  const PeopleScreen({super.key});

  @override
  ConsumerState<PeopleScreen> createState() => _PeopleScreenState();
}

class _PeopleScreenState extends ConsumerState<PeopleScreen> {
  final _q = TextEditingController();
  Timer? _debounce;
  String? _dept;
  List<PersonCard>? _people;
  List<String> _depts = const [];
  String? _error;

  @override
  void initState() {
    super.initState();
    _search();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _q.dispose();
    super.dispose();
  }

  Future<void> _search() async {
    try {
      final r = await ref.read(socialRepositoryProvider).directory(q: _q.text.trim(), department: _dept);
      if (mounted) {
        setState(() {
          _people = r.people;
          _depts = r.departments;
          _error = null;
        });
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('People')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
            child: TextField(
              controller: _q,
              textInputAction: TextInputAction.search,
              decoration: InputDecoration(
                hintText: 'Search name, team or role',
                prefixIcon: const Icon(Icons.search),
                suffixIcon: _q.text.isEmpty
                    ? null
                    : IconButton(
                        icon: const Icon(Icons.close),
                        onPressed: () {
                          _q.clear();
                          _search();
                        },
                      ),
              ),
              onChanged: (_) {
                setState(() {});
                _debounce?.cancel();
                _debounce = Timer(const Duration(milliseconds: 300), _search);
              },
            ),
          ),
          SizedBox(
            height: 48,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 12),
              children: [
                for (final d in [null, ..._depts])
                  Padding(
                    padding: const EdgeInsets.only(right: 6, top: 6, bottom: 6),
                    child: ChoiceChip(
                      label: Text(d ?? 'Everyone'),
                      selected: _dept == d,
                      onSelected: (_) {
                        setState(() => _dept = d);
                        _search();
                      },
                    ),
                  ),
              ],
            ),
          ),
          Expanded(
            child: _error != null
                ? Center(child: Text(_error!))
                : _people == null
                ? const Center(child: CircularProgressIndicator())
                : _people!.isEmpty
                ? const Center(child: Text('No one found'))
                : RefreshIndicator(
                    onRefresh: _search,
                    child: ListView.separated(
                      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
                      itemCount: _people!.length,
                      separatorBuilder: (_, _) => const SizedBox(height: 6),
                      itemBuilder: (_, i) => PersonTile(_people![i]),
                    ),
                  ),
          ),
        ],
      ),
    );
  }
}

class PersonTile extends StatelessWidget {
  const PersonTile(this.p, {super.key});
  final PersonCard p;

  @override
  Widget build(BuildContext context) => Card(
    margin: EdgeInsets.zero,
    child: ListTile(
      onTap: p.id.isEmpty ? null : () => context.push('/people/${p.id}'),
      leading: CircleAvatar(
        backgroundColor: Brand.blueTint,
        child: Text(
          p.initials,
          style: const TextStyle(color: Brand.blueDark, fontWeight: FontWeight.w700),
        ),
      ),
      title: Text(p.name, style: const TextStyle(fontWeight: FontWeight.w600)),
      subtitle: Text([p.subtitle, p.branch].where((x) => x != null && x.isNotEmpty).join(' · ')),
      trailing: const Icon(Icons.chevron_right),
    ),
  );
}

/// Someone's profile: role, branch, manager, team, contact, birthday, years with us, today's status.
class ProfileScreen extends ConsumerWidget {
  const ProfileScreen({super.key, required this.id});
  final String id;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final p = ref.watch(profileProvider(id));
    return Scaffold(
      appBar: AppBar(title: const Text('Profile')),
      body: switch (p) {
        AsyncData(:final value) => _body(context, value),
        AsyncError(:final error) => Center(child: Text(error is ApiException ? error.message : '$error')),
        _ => const Center(child: CircularProgressIndicator()),
      },
    );
  }

  Widget _body(BuildContext context, Profile p) {
    final text = Theme.of(context).textTheme;
    final (String? todayLabel, Color todayColor) = switch (p.today) {
      'in_office' => ('In office today', Brand.success),
      'left_for_day' => ('Left for the day', Brand.inkSoft),
      'on_leave' => ('On leave today', const Color(0xFF1E40AF)),
      _ => (null, Brand.inkSoft),
    };
    Widget row(IconData icon, String label, String? value, {bool copy = false}) => value == null || value.isEmpty
        ? const SizedBox.shrink()
        : ListTile(
            leading: Icon(icon, color: Brand.inkSoft),
            title: Text(value),
            subtitle: Text(label),
            trailing: copy ? const Icon(Icons.copy_rounded, size: 18, color: Brand.muted) : null,
            onTap: copy
                ? () {
                    Clipboard.setData(ClipboardData(text: value));
                    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Copied $value')));
                  }
                : null,
          );
    return ListView(
      padding: EdgeInsets.zero,
      children: [
        Container(
          margin: const EdgeInsets.fromLTRB(12, 4, 12, 0),
          padding: const EdgeInsets.fromLTRB(20, 24, 20, 24),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(28),
            gradient: const LinearGradient(
              begin: Alignment.topLeft,
              end: Alignment.bottomRight,
              colors: [Color(0xFF14181F), Color(0xFF1B2433), Color(0xFF0E2A40)],
            ),
          ),
          child: Column(
            children: [
              Container(
                padding: const EdgeInsets.all(3),
                decoration: const BoxDecoration(shape: BoxShape.circle, color: Brand.gold),
                child: CircleAvatar(
                  radius: 42,
                  backgroundColor: const Color(0xFF2A3342),
                  child: Text(
                    p.card.initials,
                    style: const TextStyle(color: Colors.white, fontSize: 28, fontWeight: FontWeight.w700),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Text(
                p.card.name,
                style: const TextStyle(color: Colors.white, fontSize: 22, fontWeight: FontWeight.w700),
              ),
              if (p.card.designation != null)
                Text(p.card.designation!, style: const TextStyle(color: Color(0xFFAAB2C0), fontSize: 15)),
              const SizedBox(height: 6),
              Text(
                [p.card.department, p.card.branch, p.card.code].whereType<String>().join(' · '),
                textAlign: TextAlign.center,
                style: const TextStyle(color: Color(0xFFAAB2C0), fontSize: 13),
              ),
              if (todayLabel != null) ...[
                const SizedBox(height: 10),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
                  decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(99)),
                  child: Text(
                    todayLabel,
                    style: TextStyle(color: todayColor, fontWeight: FontWeight.w700, fontSize: 12),
                  ),
                ),
              ],
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Card(
                child: Column(
                  children: [
                    row(Icons.mail_outline, 'Email', p.email, copy: true),
                    row(Icons.phone_outlined, 'Phone', p.phone, copy: true),
                    row(Icons.cake_outlined, 'Birthday', p.birthday),
                    row(
                      Icons.workspace_premium_outlined,
                      'With us',
                      p.yearsWithUs == null
                          ? null
                          : (p.yearsWithUs! < 1
                                ? 'Less than a year'
                                : '${p.yearsWithUs} year${p.yearsWithUs == 1 ? '' : 's'}'),
                    ),
                  ],
                ),
              ),
              if (p.manager != null) ...[
                Padding(
                  padding: const EdgeInsets.fromLTRB(4, 12, 4, 6),
                  child: Text('Reports to', style: text.titleSmall),
                ),
                PersonTile(p.manager!),
              ],
              if (p.team.isNotEmpty) ...[
                Padding(
                  padding: const EdgeInsets.fromLTRB(4, 16, 4, 6),
                  child: Text('Team (${p.team.length})', style: text.titleSmall),
                ),
                for (final t in p.team) Padding(padding: const EdgeInsets.only(bottom: 6), child: PersonTile(t)),
              ],
            ],
          ),
        ),
      ],
    );
  }
}
