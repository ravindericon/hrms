/// Shapes returned by the staff self-service API (`/api/me`).
class MyStation {
  const MyStation({required this.id, required this.code, required this.name, required this.address, this.geoFence});

  factory MyStation.fromJson(Map<String, dynamic> j) => MyStation(
    id: j['id'] as String,
    code: j['code'] as String,
    name: j['name'] as String,
    address: (j['address'] as String?) ?? '',
    geoFence: j['geo_fence'] as Map<String, dynamic>?,
  );

  final String id;
  final String code;
  final String name;
  final String address;

  /// {"type":"circle","center":[lat,lon],"radius_m":150} or {"type":"polygon","coordinates":[[lat,lon],...]}
  final Map<String, dynamic>? geoFence;

  double? get radiusM => (geoFence?['radius_m'] as num?)?.toDouble();
}

class MyProfile {
  const MyProfile({
    required this.staffId,
    required this.name,
    required this.employeeCode,
    required this.status,
    required this.hasFace,
    required this.station,
    required this.maxAccuracyM,
    required this.nextPunch,
    this.lastPunch,
    this.today,
    this.manager,
    this.shiftName = 'General',
    this.shiftStart = '09:30',
    this.shiftEnd = '18:30',
    this.fullDayMinutes = 540,
    this.outdoorDutyToday = false,
  });

  factory MyProfile.fromJson(Map<String, dynamic> j) {
    final s = j['staff'] as Map<String, dynamic>;
    final last = j['last_accepted_punch'] as Map<String, dynamic>?;
    return MyProfile(
      staffId: s['id'] as String,
      name: s['name'] as String,
      employeeCode: s['employee_code'] as String,
      status: s['status'] as String,
      hasFace: s['has_face_template'] as bool,
      station: MyStation.fromJson(j['station'] as Map<String, dynamic>),
      maxAccuracyM: ((j['rules'] as Map?)?['geo_max_accuracy_m'] as num?)?.toDouble() ?? 100,
      lastPunch: last == null ? null : MyPunch.fromJson(last),
      nextPunch: (j['next_punch'] as String?) ?? 'in',
      today: j['today'] == null
          ? null
          : WorkDay.fromJson(j['today'] as Map<String, dynamic>, j['server_time'] as String?),
      manager: j['manager'] == null ? null : MyManager.fromJson(j['manager'] as Map<String, dynamic>),
      shiftName: ((j['shift'] as Map?)?['name'] as String?) ?? 'General',
      shiftStart: ((j['shift'] as Map?)?['start_time'] as String?) ?? '09:30',
      shiftEnd: ((j['shift'] as Map?)?['end_time'] as String?) ?? '18:30',
      fullDayMinutes: ((j['shift'] as Map?)?['full_day_minutes'] as num?)?.toInt() ?? 540,
      outdoorDutyToday: (j['outdoor_duty_today'] as bool?) ?? false,
    );
  }

  final String staffId;
  final String name;
  final String employeeCode;

  /// active | pending_kyc | inactive | blacklisted
  final String status;
  final bool hasFace;
  final MyStation station;
  final double maxAccuracyM;
  final MyPunch? lastPunch;

  bool get isActive => status == 'active';

  /// The only punch the server will accept next: 'in' when off duty, 'out' while on duty (IN/OUT alternate).
  final String nextPunch;

  bool get onDuty => nextPunch == 'out';

  /// Today's worked time (null = no punches today).
  final WorkDay? today;

  /// Reporting manager (approves leave); null = station supervisors.
  final MyManager? manager;

  /// My shift today (for the home ring: target = full-day hours).
  final String shiftName;
  final String shiftStart;
  final String shiftEnd;
  final int fullDayMinutes;

  /// Approved outdoor duty today: the server accepts punches away from the branch (GPS still recorded).
  final bool outdoorDutyToday;
}

class MyManager {
  const MyManager({required this.id, required this.name, required this.email, required this.role, this.phone});

  factory MyManager.fromJson(Map<String, dynamic> j) => MyManager(
    id: j['id'] as String,
    name: j['name'] as String,
    email: (j['email'] as String?) ?? '',
    role: (j['role'] as String?) ?? '',
    phone: j['phone'] as String?,
  );

  final String id;
  final String name;
  final String email;
  final String role;
  final String? phone;

  String get initials {
    final parts = name.trim().split(RegExp(r'\s+')).where((p) => p.isNotEmpty).toList();
    if (parts.isEmpty) return '?';
    return (parts.first[0] + (parts.length > 1 ? parts.last[0] : '')).toUpperCase();
  }
}

/// Time worked on one day: finished IN->OUT pairs plus, while on duty, the running session.
class WorkDay {
  WorkDay({
    required this.date,
    required this.workedSeconds,
    required this.sessions,
    required this.missingOut,
    this.firstIn,
    this.lastOut,
    this.openSince,
    this._clockSkew = Duration.zero,
  });

  /// [serverTime] (from the same response) corrects the running timer for a wrong phone clock.
  factory WorkDay.fromJson(Map<String, dynamic> j, String? serverTime) {
    final server = serverTime == null ? null : DateTime.parse(serverTime);
    return WorkDay(
      date: DateTime.parse(j['date'] as String),
      firstIn: j['first_in'] == null ? null : DateTime.parse(j['first_in'] as String),
      lastOut: j['last_out'] == null ? null : DateTime.parse(j['last_out'] as String),
      workedSeconds: (j['worked_seconds'] as num).toInt(),
      sessions: (j['sessions'] as num).toInt(),
      openSince: j['open_since'] == null ? null : DateTime.parse(j['open_since'] as String),
      missingOut: (j['missing_out'] as bool?) ?? false,
      clockSkew: server == null ? Duration.zero : server.difference(DateTime.now()),
    );
  }

  final DateTime date;

  /// Station-local wall-clock times.
  final DateTime? firstIn;
  final DateTime? lastOut;
  final int workedSeconds;
  final int sessions;

  /// UTC start of the session still running (on duty), else null.
  final DateTime? openSince;

  /// An IN that never got an OUT (time for it is not counted).
  final bool missingOut;
  final Duration _clockSkew;

  bool get isOpen => openSince != null;

  /// Total including the running session, as of now.
  Duration get worked {
    var d = Duration(seconds: workedSeconds);
    final open = openSince;
    if (open != null) {
      final running = DateTime.now().add(_clockSkew).difference(open);
      if (!running.isNegative) d += running;
    }
    return d;
  }
}

class MyHistory {
  const MyHistory({required this.items, required this.days});

  factory MyHistory.fromJson(Map<String, dynamic> j) {
    final server = j['server_time'] as String?;
    return MyHistory(
      items: (j['items'] as List).map((e) => MyPunch.fromJson(e as Map<String, dynamic>)).toList(),
      days: (j['days'] as List? ?? const []).map((e) => WorkDay.fromJson(e as Map<String, dynamic>, server)).toList(),
    );
  }

  final List<MyPunch> items;
  final List<WorkDay> days;

  WorkDay? dayOf(DateTime localTime) => days
      .where((d) => d.date.year == localTime.year && d.date.month == localTime.month && d.date.day == localTime.day)
      .firstOrNull;

  Duration get totalWorked => days.fold(Duration.zero, (a, d) => a + d.worked);
  int get daysPresent => days.where((d) => d.sessions > 0 || d.isOpen).length;
}

class MyPunch {
  const MyPunch({
    required this.id,
    required this.punchType,
    required this.capturedAtLocal,
    required this.status,
    this.rejectReason,
    this.faceScore,
    this.distanceM,
    this.isOffline = false,
    this.shiftName,
    this.regularized = false,
  });

  factory MyPunch.fromJson(Map<String, dynamic> j) => MyPunch(
    id: j['id'] as String,
    punchType: j['punch_type'] as String,
    capturedAtLocal: DateTime.parse(j['captured_at_local'] as String),
    status: j['status'] as String,
    rejectReason: j['reject_reason'] as String?,
    faceScore: (j['face_match_score'] as num?)?.toDouble(),
    distanceM: (j['geo_distance_m'] as num?)?.toDouble(),
    isOffline: (j['is_offline_captured'] as bool?) ?? false,
    shiftName: j['shift_name'] as String?,
    regularized: (j['regularized'] as bool?) ?? false,
  );

  final String id;
  final String punchType;

  /// Station-local wall-clock time (no offset), as the server stores it.
  final DateTime capturedAtLocal;
  final String status;
  final String? rejectReason;
  final double? faceScore;
  final double? distanceM;
  final bool isOffline;
  final String? shiftName;

  /// Added by an approved regularization request (not a face punch).
  final bool regularized;
}

/// Human text for server reject reasons.
String describeRejectReason(String? reason) => switch (reason) {
  null => '',
  'face_mismatch' => 'Face did not match your enrolled face',
  'no_face_template' => 'Your face is not enrolled yet',
  'outside_geofence' => 'You were outside the office area',
  'gps_missing' => 'Location was missing',
  'gps_accuracy_poor' => 'GPS signal was too weak',
  'mock_location' => 'A fake (mock) location was detected',
  'staff_pending_kyc' => 'Your account is waiting for supervisor approval',
  'staff_inactive' => 'Your account is inactive',
  'staff_blacklisted' => 'Your account is blocked',
  final other => other.replaceAll('_', ' '),
};

/// A spot check (audit attendance) addressed to me.
class MyAudit {
  MyAudit({
    required this.id,
    required this.triggeredAt,
    required this.respondBy,
    required this.status,
    required this.secondsLeft,
    this.note,
    this.faceScore,
  }) : fetchedAt = DateTime.now();

  factory MyAudit.fromJson(Map<String, dynamic> j) => MyAudit(
    id: j['id'] as String,
    triggeredAt: DateTime.parse(j['triggered_at'] as String).toLocal(),
    respondBy: DateTime.parse(j['respond_by'] as String).toLocal(),
    status: j['status'] as String,
    secondsLeft: (j['seconds_left'] as num?)?.toInt() ?? 0,
    note: j['note'] as String?,
    faceScore: (j['face_match_score'] as num?)?.toDouble(),
  );

  final String id;
  final DateTime triggeredAt;
  final DateTime respondBy;

  /// pending | verified | non_compliant | timed_out
  final String status;

  /// Server-computed at fetch time (immune to a wrong phone clock).
  final int secondsLeft;
  final DateTime fetchedAt;
  final String? note;
  final double? faceScore;

  /// Countdown based on the server's answer, ticking on the local monotonic-ish clock.
  Duration get remaining {
    final left = Duration(seconds: secondsLeft) - DateTime.now().difference(fetchedAt);
    return left.isNegative ? Duration.zero : left;
  }
}

class MyAudits {
  const MyAudits({required this.pending, required this.recent});

  factory MyAudits.fromJson(Map<String, dynamic> j) => MyAudits(
    pending: (j['pending'] as List).map((e) => MyAudit.fromJson(e as Map<String, dynamic>)).toList(),
    recent: (j['recent'] as List).map((e) => MyAudit.fromJson(e as Map<String, dynamic>)).toList(),
  );

  final List<MyAudit> pending;
  final List<MyAudit> recent;
}

String describeAuditStatus(String status) => switch (status) {
  'verified' => 'Verified',
  'non_compliant' => 'Face did not match',
  'timed_out' => 'Missed - answered too late',
  'pending' => 'Waiting for your response',
  final other => other.replaceAll('_', ' '),
};
