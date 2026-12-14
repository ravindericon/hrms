import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';
import '../../auth/application/auth_controller.dart';
import '../../auth/domain/auth_models.dart';
import 'leave_models.dart';

/// Leave is online-only (unlike punches): the answer (balance, overlap, approval) matters at once.
class LeaveRepository {
  LeaveRepository(this._ref);
  final Ref _ref;

  ApiClient get _api => _ref.read(apiClientProvider);

  static String _d(DateTime d) => '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

  // ---- staff
  Future<MyLeave> myLeave() async => MyLeave.fromJson(await _api.get('/me/leave') as Map<String, dynamic>);

  Future<LeaveRequestItem> apply({
    required String type,
    required DateTime start,
    required DateTime end,
    String? reason,
  }) async => LeaveRequestItem.fromJson(
    await _api.post(
      '/me/leave',
      body: {
        'leave_type': type,
        'start_date': _d(start),
        'end_date': _d(end),
        'reason': (reason == null || reason.trim().isEmpty) ? null : reason.trim(),
      },
    ) as Map<String, dynamic>,
  );

  Future<void> cancel(String id) => _api.post('/me/leave/$id/cancel');

  // ---- manager
  Future<TeamSummary> teamSummary() async =>
      TeamSummary.fromJson(await _api.get('/team/summary') as Map<String, dynamic>);

  Future<List<LeaveRequestItem>> teamLeave({required bool pending}) async {
    final j = await _api.get('/team/leave', query: {'status': pending ? 'pending' : 'decided'}) as List;
    return j.map((e) => LeaveRequestItem.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<void> decide(String id, {required bool approve, String? note}) =>
      _api.post('/team/leave/$id/decide', body: {'status': approve ? 'approved' : 'rejected', 'reason': note});

  // ---- holidays
  Future<List<Holiday>> myHolidays() async =>
      (await _api.get('/me/holidays') as List).map((e) => Holiday.fromJson(e as Map<String, dynamic>)).toList();

  // ---- regularization (staff)
  Future<List<RegRequest>> myRegularizations() async {
    final j = await _api.get('/me/regularizations') as Map<String, dynamic>;
    return (j['requests'] as List).map((e) => RegRequest.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<RegRequest> applyRegularization({
    required DateTime date,
    required String kind,
    String? inTime,
    String? outTime,
    required String reason,
  }) async =>
      RegRequest.fromJson(await _api.post('/me/regularizations', body: {
        'date': _d(date),
        'kind': kind,
        'in_time': inTime,
        'out_time': outTime,
        'reason': reason.trim(),
      }) as Map<String, dynamic>);

  Future<void> cancelRegularization(String id) => _api.post('/me/regularizations/$id/cancel');

  // ---- regularization (manager)
  Future<List<RegRequest>> teamRegularizations({required bool pending}) async {
    final j = await _api.get('/team/regularizations', query: {'status': pending ? 'pending' : 'decided'}) as List;
    return j.map((e) => RegRequest.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<void> decideRegularization(String id, {required bool approve, String? note}) => _api
      .post('/team/regularizations/$id/decide', body: {'status': approve ? 'approved' : 'rejected', 'reason': note});
}

final leaveRepositoryProvider = Provider<LeaveRepository>(LeaveRepository.new);

final myLeaveProvider = FutureProvider.autoDispose<MyLeave>((ref) => ref.read(leaveRepositoryProvider).myLeave());

/// Am I someone's reporting manager? (any login). Offline / error -> treated as "no".
final teamSummaryProvider = FutureProvider<TeamSummary>((ref) async {
  if (ref.watch(authControllerProvider) is! UserSession) return TeamSummary.none;
  try {
    return await ref.read(leaveRepositoryProvider).teamSummary();
  } on ApiException {
    return TeamSummary.none;
  }
});

final teamLeaveProvider = FutureProvider.autoDispose.family<List<LeaveRequestItem>, bool>(
  (ref, pending) => ref.read(leaveRepositoryProvider).teamLeave(pending: pending),
);

/// Holidays for my region (this year + next). Cached for the session; empty when offline.
final myHolidaysProvider = FutureProvider<List<Holiday>>((ref) async {
  if (ref.watch(authControllerProvider) is! UserSession) return const [];
  try {
    return await ref.read(leaveRepositoryProvider).myHolidays();
  } on ApiException {
    return const [];
  }
});

final myRegularizationsProvider = FutureProvider.autoDispose<List<RegRequest>>(
  (ref) => ref.read(leaveRepositoryProvider).myRegularizations(),
);

final teamRegularizationsProvider = FutureProvider.autoDispose.family<List<RegRequest>, bool>(
  (ref, pending) => ref.read(leaveRepositoryProvider).teamRegularizations(pending: pending),
);
