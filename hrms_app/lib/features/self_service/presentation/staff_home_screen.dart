import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/location/location_service.dart';
import '../../../core/sync/sync_providers.dart';
import '../../auth/application/auth_controller.dart';
import '../../hr/data/hr_models.dart';
import '../../hr/data/hr_repository.dart';
import '../../leave/data/leave_repository.dart';
import '../../kyc/data/kyc_repository.dart';
import '../../kyc/presentation/kyc_screens.dart';
import '../../leave/presentation/team_leave_screen.dart';
import '../data/my_models.dart';
import '../data/self_service_repository.dart';
import '../data/spot_check_watcher.dart';
import 'formatting.dart';
import 'location_check.dart';
import 'manager_card.dart';

/// Home for a staff login: header with today's time + the one punch allowed next, location check,
/// spot checks, quick actions, my manager, team approvals (if I manage anyone).
class StaffHomeScreen extends ConsumerWidget {
  const StaffHomeScreen({super.key, required this.me});

  final MyProfile me;

  /// Spot checks already opened automatically in this app run (open each one only once).
  static final _autoOpened = <String>{};

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final scheme = Theme.of(context).colorScheme;
    // A new spot check pops up full screen as soon as a poll finds it.
    ref.listen(spotCheckWatcherProvider, (_, next) {
      for (final a in next.value?.pending ?? const <MyAudit>[]) {
        if (_autoOpened.add(a.id) && a.remaining > Duration.zero) {
          context.push('/spot-check/${a.id}');
          break;
        }
      }
    });
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: SystemUiOverlayStyle.light, // white status-bar icons over the navy header
      child: Scaffold(
        body: RefreshIndicator(
          onRefresh: () async {
            ref.invalidate(myLocationProvider(me));
            ref.invalidate(myProfileProvider);
            ref.invalidate(teamSummaryProvider);
            ref.invalidate(pendingJoinersProvider);
            await ref.read(spotCheckWatcherProvider.notifier).refresh();
            await ref.read(myProfileProvider.future);
          },
          child: ListView(
            padding: EdgeInsets.zero,
            children: [
              _Header(me: me),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (!me.hasFace)
                      _Banner(
                        icon: Icons.face_retouching_natural,
                        tint: Brand.goldTint,
                        iconColor: Brand.goldDark,
                        title: 'Enrol your face',
                        body: 'Register your face once before you can mark attendance.',
                        action: FilledButton(onPressed: () => context.push('/enrol'), child: const Text('Enrol now')),
                      )
                    else if (!me.isActive)
                      _Banner(
                        icon: Icons.hourglass_top,
                        tint: Brand.goldTint,
                        iconColor: Brand.goldDark,
                        title: me.status == 'pending_kyc' ? 'Waiting for approval' : 'Account ${me.status}',
                        body: me.status == 'pending_kyc'
                            ? 'Your face is enrolled. Your supervisor must approve your account before punches are accepted.'
                            : 'Contact your supervisor.',
                      ),
                    const _SpotCheckSection(),
                    if (me.hasFace) _MonthStats(me: me),
                    _LocationCard(me: me),
                    const _PayslipBanner(),
                    const SizedBox(height: 8),
                    const _SectionTitle('Quick actions'),
                    Container(
                      padding: const EdgeInsets.fromLTRB(8, 14, 8, 6),
                      decoration: BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.circular(Brand.radius),
                        boxShadow: Brand.softShadow,
                      ),
                      child: GridView.count(
                        crossAxisCount: 3,
                        shrinkWrap: true,
                        padding: EdgeInsets.zero,
                        physics: const NeverScrollableScrollPhysics(),
                        childAspectRatio: 1.08,
                        children: [
                          _ActionTile(
                            icon: Icons.calendar_month_rounded,
                            label: 'Attendance',
                            colors: const [Color(0xFF38BDF8), Color(0xFF0078B8)],
                            onTap: () => context.push('/calendar'),
                          ),
                          _ActionTile(
                            icon: Icons.beach_access_rounded,
                            label: 'Leave',
                            colors: const [Color(0xFFFBBF24), Color(0xFFD97706)],
                            onTap: () => context.push('/leave'),
                          ),
                          _ActionTile(
                            icon: Icons.edit_calendar_rounded,
                            label: 'Regularize',
                            colors: const [Color(0xFFA78BFA), Color(0xFF6D28D9)],
                            onTap: () => context.push('/regularize'),
                          ),
                          _ActionTile(
                            icon: Icons.payments_rounded,
                            label: 'Payslips',
                            colors: const [Color(0xFF4ADE80), Color(0xFF15803D)],
                            onTap: () => context.push('/payslips'),
                          ),
                          _ActionTile(
                            icon: Icons.folder_shared_rounded,
                            label: 'Documents',
                            colors: const [Color(0xFFF472B6), Color(0xFFBE185D)],
                            onTap: () => context.push('/documents'),
                          ),
                          _ActionTile(
                            icon: Icons.celebration_rounded,
                            label: 'Holidays',
                            colors: const [Color(0xFF2DD4BF), Color(0xFF0F766E)],
                            onTap: () => context.push('/holidays'),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 12),
                    TeamApprovalsTile(
                      onTap: () async {
                        await context.push('/team/leave');
                        ref.invalidate(teamSummaryProvider);
                      },
                    ),
                    const NewJoinersTile(),
                    const SizedBox(height: 16),
                    const _SectionTitle('My manager'),
                    ManagerCard(manager: me.manager),
                    const SizedBox(height: 8),
                    Center(
                      child: Text(
                        'Powered by face recognition · ${me.station.code}',
                        style: TextStyle(color: scheme.onSurfaceVariant, fontSize: 12),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Navy header: who I am, sync state, a ring showing today's hours vs. the shift target, and the one punch allowed next.
class _Header extends ConsumerStatefulWidget {
  const _Header({required this.me});
  final MyProfile me;

  @override
  ConsumerState<_Header> createState() => _HeaderState();
}

class _HeaderState extends ConsumerState<_Header> {
  Timer? _tick;

  @override
  void initState() {
    super.initState();
    _tick = Timer.periodic(const Duration(seconds: 1), (_) {
      if (widget.me.today?.isOpen ?? false) setState(() {});
    });
  }

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  String get _greeting {
    final h = DateTime.now().hour;
    return h < 12 ? 'Good morning' : (h < 17 ? 'Good afternoon' : 'Good evening');
  }

  @override
  Widget build(BuildContext context) {
    final me = widget.me;
    final t = me.today;
    final worked = t?.worked ?? Duration.zero;
    final progress = (worked.inMinutes / me.fullDayMinutes).clamp(0.0, 1.0);
    final hh = worked.inHours.toString().padLeft(2, '0');
    final mm = (worked.inMinutes % 60).toString().padLeft(2, '0');
    final ss = (worked.inSeconds % 60).toString().padLeft(2, '0');
    final onDuty = me.onDuty;
    final pending = ref.watch(pendingCountProvider).value ?? 0;
    final syncing = ref.watch(syncControllerProvider).running;
    const muted = Color(0xFFAAB2C0);

    return ClipRRect(
      borderRadius: const BorderRadius.vertical(bottom: Radius.circular(32)),
      child: Container(
        decoration: const BoxDecoration(
          gradient: LinearGradient(
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
            colors: [Color(0xFF14181F), Color(0xFF1B2433), Color(0xFF0E2A40)],
          ),
        ),
        child: Stack(
          children: [
            // soft brand glows
            Positioned(top: -90, right: -70, child: _Glow(240, Brand.blue.withValues(alpha: 0.35))),
            Positioned(bottom: -80, left: -60, child: _Glow(200, Brand.gold.withValues(alpha: 0.18))),
            Padding(
              padding: EdgeInsets.fromLTRB(20, MediaQuery.paddingOf(context).top + 12, 12, 24),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Container(
                        padding: const EdgeInsets.all(2.5),
                        decoration: const BoxDecoration(
                          shape: BoxShape.circle,
                          gradient: LinearGradient(colors: [Brand.gold, Color(0xFFFF8A3D)]),
                        ),
                        child: CircleAvatar(
                          radius: 23,
                          backgroundColor: const Color(0xFF233046),
                          child: Text(
                            me.name.isEmpty ? '?' : me.name[0].toUpperCase(),
                            style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 19),
                          ),
                        ),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('$_greeting 👋', style: const TextStyle(color: muted, fontSize: 13)),
                            Text(
                              me.name,
                              style: const TextStyle(
                                color: Colors.white,
                                fontSize: 20,
                                fontWeight: FontWeight.w800,
                                letterSpacing: -0.3,
                              ),
                              overflow: TextOverflow.ellipsis,
                            ),
                          ],
                        ),
                      ),
                      _HeaderIcon(
                        tooltip: pending > 0 ? '$pending queued' : 'Sync status',
                        onTap: () => context.push('/sync'),
                        child: Badge(
                          isLabelVisible: pending > 0,
                          label: Text('$pending'),
                          child: Icon(syncing ? Icons.sync : Icons.cloud_done_outlined, color: Colors.white, size: 21),
                        ),
                      ),
                      const SizedBox(width: 8),
                      _HeaderIcon(
                        tooltip: 'Sign out',
                        onTap: () => ref.read(authControllerProvider.notifier).signOut(),
                        child: const Icon(Icons.logout_rounded, color: Colors.white, size: 21),
                      ),
                      const SizedBox(width: 8),
                    ],
                  ),
                  const SizedBox(height: 10),
                  Wrap(
                    spacing: 8,
                    runSpacing: 6,
                    children: [
                      _InfoChip(Icons.badge_outlined, me.employeeCode),
                      _InfoChip(Icons.location_on_outlined, me.station.name),
                    ],
                  ),
                  if (me.hasFace) ...[
                    const SizedBox(height: 22),
                    Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: Row(
                        children: [
                          SizedBox(
                            width: 118,
                            height: 118,
                            child: Stack(
                              fit: StackFit.expand,
                              children: [
                                CircularProgressIndicator(
                                  value: progress,
                                  strokeWidth: 10,
                                  strokeCap: StrokeCap.round,
                                  backgroundColor: Colors.white.withValues(alpha: 0.10),
                                  color: onDuty ? Brand.gold : Brand.blue,
                                ),
                                Center(
                                  child: Column(
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      Text(
                                        '$hh:$mm',
                                        style: const TextStyle(
                                          color: Colors.white,
                                          fontSize: 26,
                                          fontWeight: FontWeight.w800,
                                          letterSpacing: -0.5,
                                          fontFeatures: [FontFeature.tabularFigures()],
                                        ),
                                      ),
                                      Text(
                                        t?.isOpen ?? false
                                            ? ':$ss  of ${me.fullDayMinutes ~/ 60}h'
                                            : 'of ${me.fullDayMinutes ~/ 60}h',
                                        style: const TextStyle(color: muted, fontSize: 12),
                                      ),
                                    ],
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(width: 18),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                _StatusPill(onDuty: onDuty),
                                const SizedBox(height: 12),
                                _HeaderFact('Shift', '${me.shiftName} · ${me.shiftStart}–${me.shiftEnd}'),
                                const SizedBox(height: 8),
                                _HeaderFact(
                                  'Today',
                                  t == null
                                      ? 'No punches yet'
                                      : [
                                          if (t.firstIn != null) 'In ${formatTime(t.firstIn!)}',
                                          if (!t.isOpen && t.lastOut != null && !onDuty)
                                            'Out ${formatTime(t.lastOut!)}',
                                        ].join(' · '),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                    if (t?.missingOut ?? false)
                      const Padding(
                        padding: EdgeInsets.only(top: 10),
                        child: Text(
                          'An earlier IN has no OUT - that time is not counted.',
                          style: TextStyle(color: Brand.gold, fontSize: 12),
                        ),
                      ),
                    const SizedBox(height: 22),
                    Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(99),
                          boxShadow: onDuty ? Brand.glowGold : Brand.glowBlue,
                        ),
                        child: SizedBox(
                          width: double.infinity,
                          height: 60,
                          child: FilledButton.icon(
                            onPressed: () => context.push('/punch?type=${me.nextPunch}'),
                            style: FilledButton.styleFrom(
                              backgroundColor: onDuty ? Brand.gold : Brand.blue,
                              foregroundColor: onDuty ? Brand.ink : Colors.white,
                              textStyle: const TextStyle(
                                fontFamily: 'Inter',
                                fontSize: 18,
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                            icon: Icon(onDuty ? Icons.logout_rounded : Icons.fingerprint, size: 28),
                            label: Text(onDuty ? 'Punch OUT' : 'Punch IN'),
                          ),
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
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

class _HeaderIcon extends StatelessWidget {
  const _HeaderIcon({required this.child, required this.onTap, required this.tooltip});
  final Widget child;
  final VoidCallback onTap;
  final String tooltip;

  @override
  Widget build(BuildContext context) => Tooltip(
    message: tooltip,
    child: Material(
      color: Colors.white.withValues(alpha: 0.10),
      shape: const CircleBorder(),
      child: InkWell(
        customBorder: const CircleBorder(),
        onTap: onTap,
        child: Padding(padding: const EdgeInsets.all(10), child: child),
      ),
    ),
  );
}

class _InfoChip extends StatelessWidget {
  const _InfoChip(this.icon, this.text);
  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
    decoration: BoxDecoration(color: Colors.white.withValues(alpha: 0.08), borderRadius: BorderRadius.circular(99)),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 14, color: const Color(0xFFAAB2C0)),
        const SizedBox(width: 5),
        Text(
          text,
          style: const TextStyle(color: Color(0xFFD5DAE3), fontSize: 12.5, fontWeight: FontWeight.w500),
        ),
      ],
    ),
  );
}

class _HeaderFact extends StatelessWidget {
  const _HeaderFact(this.label, this.value);
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(
        label.toUpperCase(),
        style: const TextStyle(
          color: Color(0xFF8792A5),
          fontSize: 10.5,
          letterSpacing: 1.1,
          fontWeight: FontWeight.w600,
        ),
      ),
      Text(
        value,
        style: const TextStyle(color: Colors.white, fontSize: 14, fontWeight: FontWeight.w600),
      ),
    ],
  );
}

class _StatusPill extends StatelessWidget {
  const _StatusPill({required this.onDuty});
  final bool onDuty;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
    decoration: BoxDecoration(
      color: onDuty ? const Color(0x3316A34A) : const Color(0x33AAB2C0),
      borderRadius: BorderRadius.circular(99),
    ),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(Icons.circle, size: 8, color: onDuty ? const Color(0xFF4ADE80) : const Color(0xFFAAB2C0)),
        const SizedBox(width: 6),
        Text(
          onDuty ? 'On duty' : 'Off duty',
          style: TextStyle(
            color: onDuty ? const Color(0xFF4ADE80) : const Color(0xFFD1D5DB),
            fontWeight: FontWeight.w700,
            fontSize: 12,
          ),
        ),
      ],
    ),
  );
}

class _SectionTitle extends StatelessWidget {
  const _SectionTitle(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(left: 4, bottom: 10, top: 6),
    child: Text(
      text,
      style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w800, letterSpacing: -0.2),
    ),
  );
}

/// Round gradient icon + label (quick actions grid).
class _ActionTile extends StatelessWidget {
  const _ActionTile({required this.icon, required this.label, required this.colors, required this.onTap});
  final IconData icon;
  final String label;
  final List<Color> colors;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => InkWell(
    borderRadius: BorderRadius.circular(16),
    onTap: onTap,
    child: Column(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        Container(
          width: 52,
          height: 52,
          decoration: BoxDecoration(
            gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: colors),
            borderRadius: BorderRadius.circular(16),
            boxShadow: [
              BoxShadow(color: colors.last.withValues(alpha: 0.35), blurRadius: 12, offset: const Offset(0, 6)),
            ],
          ),
          child: Icon(icon, color: Colors.white, size: 26),
        ),
        const SizedBox(height: 8),
        Text(
          label,
          style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
      ],
    ),
  );
}

/// "This month" row: days present, leave left, next holiday.
class _MonthStats extends ConsumerWidget {
  const _MonthStats({required this.me});
  final MyProfile me;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final now = DateTime.now();
    final month = '${now.year}-${now.month.toString().padLeft(2, '0')}';
    final cal = ref.watch(myCalendarProvider(month)).value;
    final leave = ref.watch(myLeaveProvider).value;
    final holidays = ref.watch(myHolidaysProvider).value ?? const [];
    final today = DateTime(now.year, now.month, now.day);
    final next = ([
      ...holidays.where((h) => !h.date.isBefore(today)),
    ]..sort((a, b) => a.date.compareTo(b.date))).firstOrNull;
    final leftDays = leave?.balances.where((b) => b.limited).fold<double>(0, (a, b) => a + (b.remaining ?? 0));
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Row(
        children: [
          _StatCard(
            icon: Icons.check_circle_rounded,
            color: Brand.success,
            value: cal == null ? '–' : '${cal.count('present')}',
            label: 'Present in ${months[now.month - 1]}',
            onTap: () => context.push('/calendar'),
          ),
          const SizedBox(width: 10),
          _StatCard(
            icon: Icons.beach_access_rounded,
            color: Brand.goldDark,
            value: leftDays == null
                ? '–'
                : (leftDays == leftDays.roundToDouble() ? '${leftDays.toInt()}' : '$leftDays'),
            label: 'Leave days left',
            onTap: () => context.push('/leave'),
          ),
          const SizedBox(width: 10),
          _StatCard(
            icon: Icons.celebration_rounded,
            color: const Color(0xFF0D9488),
            value: next == null ? '–' : '${next.date.day} ${months[next.date.month - 1]}',
            label: next?.name ?? 'Next holiday',
            onTap: () => context.push('/holidays'),
          ),
        ],
      ),
    );
  }
}

class _StatCard extends StatelessWidget {
  const _StatCard({
    required this.icon,
    required this.color,
    required this.value,
    required this.label,
    required this.onTap,
  });
  final IconData icon;
  final Color color;
  final String value;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Expanded(
    child: Material(
      color: Colors.white,
      borderRadius: BorderRadius.circular(Brand.radius),
      shadowColor: const Color(0x1A14181F),
      elevation: 1.5,
      child: InkWell(
        borderRadius: BorderRadius.circular(Brand.radius),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 12, 10, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(icon, color: color, size: 22),
              const SizedBox(height: 8),
              Text(
                value,
                style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800, letterSpacing: -0.4),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
              Text(
                label,
                style: const TextStyle(fontSize: 11.5, color: Brand.inkSoft),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
            ],
          ),
        ),
      ),
    ),
  );
}

class _LocationCard extends ConsumerWidget {
  const _LocationCard({required this.me});
  final MyProfile me;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final loc = ref.watch(myLocationProvider(me));
    final (IconData icon, Color color, Color tint, String title, String sub) = switch (loc) {
      AsyncData(:final value) when value.canPunch && value.outdoorDuty && !value.atBranch => (
        Icons.directions_walk_rounded,
        const Color(0xFF0F766E),
        const Color(0xFFE0F2F1),
        'On outdoor duty today',
        'You can punch from where you are · GPS ±${value.fix.accuracyM.round()} m (location is recorded)',
      ),
      AsyncData(:final value) when value.canPunch => (
        Icons.where_to_vote_rounded,
        Brand.success,
        Brand.successTint,
        'You are at ${me.station.name}',
        value.fence.distanceM == null
            ? 'GPS ±${value.fix.accuracyM.round()} m'
            : '${formatDistance(value.fence.distanceM!)} from the office · GPS ±${value.fix.accuracyM.round()} m',
      ),
      AsyncData(:final value) => (
        Icons.wrong_location_rounded,
        Brand.danger,
        Brand.dangerTint,
        'Outside the office area',
        value.blockReason(me.station) ?? '',
      ),
      AsyncError(:final error) => (
        Icons.location_disabled_rounded,
        Brand.danger,
        Brand.dangerTint,
        'Location unavailable',
        error is LocationException ? error.message : '$error',
      ),
      _ => (Icons.my_location_rounded, Brand.blue, Brand.blueTint, 'Checking your location…', me.station.address),
    };
    return Card(
      child: ListTile(
        contentPadding: const EdgeInsets.fromLTRB(12, 6, 4, 6),
        leading: Container(
          padding: const EdgeInsets.all(8),
          decoration: BoxDecoration(color: tint, borderRadius: BorderRadius.circular(10)),
          child: Icon(icon, color: color),
        ),
        title: Text(title, style: Theme.of(context).textTheme.titleSmall),
        subtitle: Text(sub),
        trailing: IconButton(
          tooltip: 'Check again',
          icon: const Icon(Icons.refresh_rounded),
          onPressed: () => ref.invalidate(myLocationProvider(me)),
        ),
      ),
    );
  }
}

class _Banner extends StatelessWidget {
  const _Banner({
    required this.icon,
    required this.tint,
    required this.iconColor,
    required this.title,
    required this.body,
    this.action,
  });
  final IconData icon;
  final Color tint;
  final Color iconColor;
  final String title;
  final String body;
  final Widget? action;

  @override
  Widget build(BuildContext context) => Card(
    color: tint,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(Brand.radius),
      side: BorderSide(color: iconColor.withValues(alpha: 0.3)),
    ),
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, color: iconColor),
              const SizedBox(width: 8),
              Text(title, style: Theme.of(context).textTheme.titleMedium?.copyWith(color: Brand.ink)),
            ],
          ),
          const SizedBox(height: 8),
          Text(body, style: const TextStyle(color: Brand.ink)),
          if (action != null) ...[const SizedBox(height: 12), action!],
        ],
      ),
    ),
  );
}

/// Open spot checks (red banner with countdown) and the last few results.
class _SpotCheckSection extends ConsumerStatefulWidget {
  const _SpotCheckSection();

  @override
  ConsumerState<_SpotCheckSection> createState() => _SpotCheckSectionState();
}

class _SpotCheckSectionState extends ConsumerState<_SpotCheckSection> {
  Timer? _tick;

  @override
  void initState() {
    super.initState();
    // Re-render every second only while a countdown is showing.
    _tick = Timer.periodic(const Duration(seconds: 1), (_) {
      if ((ref.read(spotCheckWatcherProvider).value?.pending ?? const []).isNotEmpty) setState(() {});
    });
  }

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final audits = ref.watch(spotCheckWatcherProvider).value;
    if (audits == null) return const SizedBox.shrink();
    final open = audits.pending.where((a) => a.remaining > Duration.zero).toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final a in open)
          Card(
            color: Brand.danger,
            child: ListTile(
              leading: const Icon(Icons.notification_important_rounded, color: Colors.white, size: 30),
              title: const Text(
                'Spot check - respond now',
                style: TextStyle(color: Colors.white, fontWeight: FontWeight.w700),
              ),
              subtitle: Text(
                '${a.remaining.inMinutes}:${(a.remaining.inSeconds % 60).toString().padLeft(2, '0')} left',
                style: const TextStyle(color: Colors.white),
              ),
              trailing: FilledButton(
                style: FilledButton.styleFrom(
                  backgroundColor: Colors.white,
                  foregroundColor: Brand.danger,
                  minimumSize: const Size(80, 40),
                ),
                onPressed: () => context.push('/spot-check/${a.id}'),
                child: const Text('Verify'),
              ),
            ),
          ),
        if (audits.recent.isNotEmpty)
          Card(
            clipBehavior: Clip.antiAlias,
            child: ExpansionTile(
              shape: const Border(),
              leading: const Icon(Icons.fact_check_outlined),
              title: const Text('Recent spot checks'),
              children: [
                for (final a in audits.recent.take(5))
                  ListTile(
                    dense: true,
                    leading: Icon(
                      a.status == 'verified' ? Icons.check_circle : Icons.cancel,
                      color: a.status == 'verified' ? Brand.success : Brand.danger,
                    ),
                    title: Text(describeAuditStatus(a.status)),
                    subtitle: Text('${formatDay(a.triggeredAt)} at ${formatTime(a.triggeredAt)}'),
                  ),
              ],
            ),
          ),
      ],
    );
  }
}

/// Gold reminder when a new salary slip waits for my verification (generated on the 1st, credited on the 7th).
class _PayslipBanner extends ConsumerWidget {
  const _PayslipBanner();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final p = ref.watch(myPayslipsProvider).value?.toVerify.firstOrNull;
    if (p == null) return const SizedBox.shrink();
    return Card(
      color: Brand.goldTint,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(Brand.radius),
        side: const BorderSide(color: Brand.gold),
      ),
      child: ListTile(
        leading: const Icon(Icons.receipt_long, color: Brand.goldDark, size: 30),
        title: Text('${p.periodLabel} salary slip is ready', style: const TextStyle(fontWeight: FontWeight.w700)),
        subtitle: Text(
          'Net ${rupees(p.net)} · please verify'
          '${p.creditDate != null ? ' before ${formatDay(p.creditDate!)}' : ''}',
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => context.push('/payslips/${p.id}'),
      ),
    );
  }
}
