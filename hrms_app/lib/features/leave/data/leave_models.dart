import '../../self_service/data/my_models.dart';

/// Leave shapes from `/api/me/leave` (staff) and `/api/team/leave` (managers).
class LeaveBalance {
  const LeaveBalance({
    required this.code,
    required this.name,
    required this.requiresReason,
    required this.description,
    required this.used,
    required this.pending,
    this.quota,
    this.remaining,
  });

  factory LeaveBalance.fromJson(Map<String, dynamic> j) => LeaveBalance(
    code: j['code'] as String,
    name: j['name'] as String,
    requiresReason: (j['requires_reason'] as bool?) ?? false,
    description: (j['description'] as String?) ?? '',
    quota: (j['annual_quota'] as num?)?.toDouble(),
    used: (j['used'] as num? ?? 0).toDouble(),
    pending: (j['pending'] as num? ?? 0).toDouble(),
    remaining: (j['remaining'] as num?)?.toDouble(),
  );

  final String code;
  final String name;
  final bool requiresReason;
  final String description;

  /// Days per year; null = no limit.
  final double? quota;
  final double used;
  final double pending;
  final double? remaining;

  bool get limited => quota != null;
}

class LeaveRequestItem {
  const LeaveRequestItem({
    required this.id,
    required this.staffName,
    required this.employeeCode,
    required this.type,
    required this.typeName,
    required this.start,
    required this.end,
    required this.days,
    required this.status,
    required this.createdAt,
    this.reason,
    this.approverName,
    this.decidedByName,
    this.decidedAt,
    this.decisionNote,
    this.balanceAfter,
    this.quota,
    this.holidaysInRange = const [],
  });

  factory LeaveRequestItem.fromJson(Map<String, dynamic> j) => LeaveRequestItem(
    id: j['id'] as String,
    staffName: (j['staff_name'] as String?) ?? '',
    employeeCode: (j['employee_code'] as String?) ?? '',
    type: j['leave_type'] as String,
    typeName: (j['leave_type_name'] as String?) ?? j['leave_type'] as String,
    start: DateTime.parse(j['start_date'] as String),
    end: DateTime.parse(j['end_date'] as String),
    days: (j['days'] as num).toDouble(),
    status: j['status'] as String,
    createdAt: DateTime.parse(j['created_at'] as String).toLocal(),
    reason: j['reason'] as String?,
    approverName: j['approver_name'] as String?,
    decidedByName: j['decided_by_name'] as String?,
    decidedAt: j['decided_at'] == null ? null : DateTime.parse(j['decided_at'] as String).toLocal(),
    decisionNote: j['decision_note'] as String?,
    balanceAfter: (j['balance_after'] as num?)?.toDouble(),
    quota: (j['quota'] as num?)?.toDouble(),
    holidaysInRange: [
      for (final h in (j['holidays_in_range'] as List? ?? const []))
        Holiday(date: DateTime.parse((h as Map)['date'] as String), name: h['name'] as String),
    ],
  );

  final String id;
  final String staffName;
  final String employeeCode;
  final String type;
  final String typeName;
  final DateTime start;
  final DateTime end;
  final double days;

  /// pending | approved | rejected | cancelled
  final String status;
  final DateTime createdAt;
  final String? reason;
  final String? approverName;
  final String? decidedByName;
  final DateTime? decidedAt;
  final String? decisionNote;

  /// Manager view: balance of this type left if approved (null = no limit).
  final double? balanceAfter;
  final double? quota;

  /// Holidays inside the dates (not counted in [days]).
  final List<Holiday> holidaysInRange;

  bool get canCancel {
    if (status == 'pending') return true;
    final today = DateTime.now();
    return status == 'approved' && start.isAfter(DateTime(today.year, today.month, today.day));
  }
}

class MyLeave {
  const MyLeave({required this.balances, required this.requests, this.manager});

  factory MyLeave.fromJson(Map<String, dynamic> j) => MyLeave(
    balances: (j['balances'] as List).map((e) => LeaveBalance.fromJson(e as Map<String, dynamic>)).toList(),
    requests: (j['requests'] as List).map((e) => LeaveRequestItem.fromJson(e as Map<String, dynamic>)).toList(),
    manager: j['manager'] == null ? null : MyManager.fromJson(j['manager'] as Map<String, dynamic>),
  );

  final List<LeaveBalance> balances;
  final List<LeaveRequestItem> requests;

  /// Reporting manager who approves (null = station supervisors).
  final MyManager? manager;

  String? get managerName => manager?.name;
}

class TeamSummary {
  const TeamSummary({
    required this.isManager,
    required this.teamSize,
    required this.pendingLeave,
    this.pendingRegularization = 0,
  });

  factory TeamSummary.fromJson(Map<String, dynamic> j) => TeamSummary(
    isManager: j['is_manager'] as bool,
    teamSize: (j['team_size'] as num).toInt(),
    pendingLeave: (j['pending_leave'] as num).toInt(),
    pendingRegularization: (j['pending_regularization'] as num? ?? 0).toInt(),
  );

  static const none = TeamSummary(isManager: false, teamSize: 0, pendingLeave: 0);

  final bool isManager;
  final int teamSize;
  final int pendingLeave;
  final int pendingRegularization;

  int get pendingTotal => pendingLeave + pendingRegularization;
}

/// A holiday from the calendar (not counted as a leave day).
class Holiday {
  const Holiday({required this.date, required this.name, this.kind = 'national'});

  factory Holiday.fromJson(Map<String, dynamic> j) => Holiday(
    date: DateTime.parse(j['date'] as String),
    name: j['name'] as String,
    kind: (j['kind'] as String?) ?? 'national',
  );

  final DateTime date;
  final String name;

  /// national | festival | regional | company
  final String kind;

  bool isOn(DateTime d) => date.year == d.year && date.month == d.month && date.day == d.day;
}

/// Holidays inside [start, end] and the leave days left after removing them.
({List<Holiday> holidays, double days}) leaveDaysExcludingHolidays(List<Holiday> all, DateTime start, DateTime end) {
  final s = DateTime(start.year, start.month, start.day), e = DateTime(end.year, end.month, end.day);
  final inRange = all.where((h) => !h.date.isBefore(s) && !h.date.isAfter(e)).toList()
    ..sort((a, b) => a.date.compareTo(b.date));
  final total = e.difference(s).inDays + 1;
  return (holidays: inRange, days: (total - inRange.length).toDouble());
}

/// Attendance regularization request (forgot to punch IN / OUT / both).
class RegRequest {
  const RegRequest({
    required this.id,
    required this.staffName,
    required this.employeeCode,
    required this.date,
    required this.kind,
    required this.kindLabel,
    required this.reason,
    required this.status,
    required this.createdAt,
    this.inTime,
    this.outTime,
    this.approverName,
    this.decidedByName,
    this.decidedAt,
    this.decisionNote,
    this.dayPunches = const [],
  });

  factory RegRequest.fromJson(Map<String, dynamic> j) => RegRequest(
    id: j['id'] as String,
    staffName: (j['staff_name'] as String?) ?? '',
    employeeCode: (j['employee_code'] as String?) ?? '',
    date: DateTime.parse(j['date'] as String),
    kind: j['kind'] as String,
    kindLabel: (j['kind_label'] as String?) ?? j['kind'] as String,
    reason: (j['reason'] as String?) ?? '',
    status: j['status'] as String,
    createdAt: DateTime.parse(j['created_at'] as String).toLocal(),
    inTime: j['in_time'] as String?,
    outTime: j['out_time'] as String?,
    approverName: j['approver_name'] as String?,
    decidedByName: j['decided_by_name'] as String?,
    decidedAt: j['decided_at'] == null ? null : DateTime.parse(j['decided_at'] as String).toLocal(),
    decisionNote: j['decision_note'] as String?,
    dayPunches: [
      for (final p in (j['day_punches'] as List? ?? const []))
        '${((p as Map)['punch_type'] as String).toUpperCase()} ${p['time']}',
    ],
  );

  final String id;
  final String staffName;
  final String employeeCode;
  final DateTime date;

  /// missed_in | missed_out | full_day
  final String kind;
  final String kindLabel;
  final String reason;

  /// pending | approved | rejected | cancelled
  final String status;
  final DateTime createdAt;
  final String? inTime;
  final String? outTime;
  final String? approverName;
  final String? decidedByName;
  final DateTime? decidedAt;
  final String? decisionNote;

  /// Manager view: the day's current punches, e.g. ["IN 09:02"].
  final List<String> dayPunches;

  String get times => [if (inTime != null) 'IN $inTime', if (outTime != null) 'OUT $outTime'].join(' · ');
}
