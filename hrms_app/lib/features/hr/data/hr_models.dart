// Shapes for the attendance calendar (`/me/calendar`), documents (`/me/documents`) and payslips (`/me/payslips`).

class CalendarPunch {
  const CalendarPunch({required this.type, required this.time, this.regularized = false});
  factory CalendarPunch.fromJson(Map<String, dynamic> j) => CalendarPunch(
    type: j['punch_type'] as String,
    time: j['time'] as String,
    regularized: (j['regularized'] as bool?) ?? false,
  );
  final String type;
  final String time;
  final bool regularized;
}

class CalendarDay {
  const CalendarDay({
    required this.date,
    required this.status,
    required this.label,
    required this.workedMinutes,
    required this.lateByMinutes,
    required this.punches,
    required this.lop,
    required this.regularizationPending,
    required this.canRegularize,
    required this.shiftName,
    required this.shiftTime,
    this.firstIn,
    this.lastOut,
    this.holiday,
    this.leaveType,
  });

  factory CalendarDay.fromJson(Map<String, dynamic> j) {
    final sh = (j['shift'] as Map?) ?? const {};
    return CalendarDay(
      date: DateTime.parse(j['date'] as String),
      status: j['status'] as String,
      label: (j['label'] as String?) ?? '',
      workedMinutes: (j['worked_minutes'] as num? ?? 0).toInt(),
      lateByMinutes: (j['late_by_minutes'] as num? ?? 0).toInt(),
      punches: [for (final p in (j['punches'] as List? ?? const [])) CalendarPunch.fromJson(p as Map<String, dynamic>)],
      lop: (j['lop'] as num? ?? 0).toDouble(),
      regularizationPending: (j['regularization_pending'] as bool?) ?? false,
      canRegularize: (j['can_regularize'] as bool?) ?? false,
      shiftName: (sh['name'] as String?) ?? '',
      shiftTime: '${sh['start_time'] ?? ''} - ${sh['end_time'] ?? ''}',
      firstIn: j['first_in'] as String?,
      lastOut: j['last_out'] as String?,
      holiday: j['holiday'] as String?,
      leaveType: j['leave_type'] as String?,
    );
  }

  final DateTime date;

  /// present | half_day | absent | missing_punch | leave | holiday | weekly_off | in_progress | upcoming | not_marked | not_joined
  final String status;
  final String label;
  final int workedMinutes;
  final int lateByMinutes;
  final List<CalendarPunch> punches;
  final double lop;
  final bool regularizationPending;
  final bool canRegularize;
  final String shiftName;
  final String shiftTime;
  final String? firstIn;
  final String? lastOut;
  final String? holiday;
  final String? leaveType;

  /// Which regularization fits this day (null = none): no punches -> both, IN without OUT -> OUT.
  String? get regularizeKind {
    if (!canRegularize) return null;
    if (status == 'missing_punch') return 'missed_out';
    if (status == 'absent' && punches.isEmpty) return 'full_day';
    return null;
  }
}

class MonthCalendar {
  const MonthCalendar({required this.month, required this.days, required this.summary, required this.shiftName});

  factory MonthCalendar.fromJson(Map<String, dynamic> j) => MonthCalendar(
    month: j['month'] as String,
    days: [for (final d in (j['days'] as List)) CalendarDay.fromJson(d as Map<String, dynamic>)],
    summary: {for (final e in (j['summary'] as Map).entries) e.key as String: (e.value as num).toDouble()},
    shiftName: ((j['shift'] as Map?)?['name'] as String?) ?? '',
  );

  final String month;
  final List<CalendarDay> days;
  final Map<String, double> summary;
  final String shiftName;

  int count(String k) => (summary[k] ?? 0).toInt();
}

class DocField {
  const DocField(this.key, this.label);
  final String key;
  final String label;
}

class DocType {
  const DocType({
    required this.code,
    required this.label,
    required this.hasNumber,
    required this.fileRequired,
    required this.multiple,
    required this.fields,
    this.numberLabel,
  });

  factory DocType.fromJson(Map<String, dynamic> j) => DocType(
    code: j['code'] as String,
    label: j['label'] as String,
    hasNumber: j['has_number'] as bool,
    numberLabel: j['number_label'] as String?,
    fileRequired: j['file_required'] as bool,
    multiple: j['multiple'] as bool,
    fields: [for (final f in (j['fields'] as List)) DocField((f as Map)['key'] as String, f['label'] as String)],
  );

  final String code;
  final String label;
  final bool hasNumber;
  final String? numberLabel;
  final bool fileRequired;
  final bool multiple;
  final List<DocField> fields;
}

class EmpDocument {
  const EmpDocument({
    required this.id,
    required this.type,
    required this.label,
    required this.status,
    required this.details,
    required this.hasFile,
    required this.uploadedVia,
    this.number,
    this.fileName,
    this.rejectReason,
  });

  factory EmpDocument.fromJson(Map<String, dynamic> j) => EmpDocument(
    id: j['id'] as String,
    type: j['doc_type'] as String,
    label: j['label'] as String,
    status: j['status'] as String,
    details: {for (final e in ((j['details'] as Map?) ?? const {}).entries) e.key as String: '${e.value}'},
    hasFile: (j['has_file'] as bool?) ?? false,
    uploadedVia: (j['uploaded_via'] as String?) ?? 'app',
    number: j['doc_number'] as String?,
    fileName: j['file_name'] as String?,
    rejectReason: j['reject_reason'] as String?,
  );

  final String id;
  final String type;
  final String label;

  /// pending | verified | rejected
  final String status;
  final Map<String, String> details;
  final bool hasFile;
  final String uploadedVia;
  final String? number;
  final String? fileName;
  final String? rejectReason;

  String get title => type == 'degree' && details['degree'] != null ? details['degree']! : label;
}

class MoneyLine {
  const MoneyLine(this.name, this.amount, [this.full]);
  final String name;
  final double amount;
  final double? full;
}

class Payslip {
  const Payslip({
    required this.id,
    required this.period,
    required this.periodLabel,
    required this.daysInMonth,
    required this.paidDays,
    required this.lopDays,
    required this.attendance,
    required this.earnings,
    required this.deductions,
    required this.gross,
    required this.totalDeductions,
    required this.net,
    required this.bank,
    required this.status,
    this.creditDate,
    this.queryText,
    this.queryReply,
  });

  factory Payslip.fromJson(Map<String, dynamic> j) => Payslip(
    id: j['id'] as String,
    period: j['period'] as String,
    periodLabel: j['period_label'] as String,
    daysInMonth: (j['days_in_month'] as num).toInt(),
    paidDays: (j['paid_days'] as num).toDouble(),
    lopDays: (j['lop_days'] as num).toDouble(),
    attendance: {for (final e in ((j['attendance'] as Map?) ?? const {}).entries) e.key as String: e.value as num},
    earnings: [
      for (final e in (j['earnings'] as List))
        MoneyLine((e as Map)['name'] as String, (e['amount'] as num).toDouble(), (e['full'] as num?)?.toDouble()),
    ],
    deductions: [
      for (final e in (j['deductions'] as List))
        MoneyLine((e as Map)['name'] as String, (e['amount'] as num).toDouble()),
    ],
    gross: (j['gross_earnings'] as num).toDouble(),
    totalDeductions: (j['total_deductions'] as num).toDouble(),
    net: (j['net_pay'] as num).toDouble(),
    bank: {for (final e in ((j['bank'] as Map?) ?? const {}).entries) e.key as String: '${e.value ?? ''}'},
    status: j['status'] as String,
    creditDate: j['credit_date'] == null ? null : DateTime.parse(j['credit_date'] as String),
    queryText: j['query_text'] as String?,
    queryReply: j['query_reply'] as String?,
  );

  final String id;
  final String period;
  final String periodLabel;
  final int daysInMonth;
  final double paidDays;
  final double lopDays;
  final Map<String, num> attendance;
  final List<MoneyLine> earnings;
  final List<MoneyLine> deductions;
  final double gross;
  final double totalDeductions;
  final double net;
  final Map<String, String> bank;

  /// generated | verified | query | paid
  final String status;
  final DateTime? creditDate;
  final String? queryText;
  final String? queryReply;
}

class MyPayslips {
  const MyPayslips({required this.payslips, required this.toVerify, this.monthlyGross});

  factory MyPayslips.fromJson(Map<String, dynamic> j) => MyPayslips(
    payslips: [for (final p in (j['payslips'] as List)) Payslip.fromJson(p as Map<String, dynamic>)],
    toVerify: [for (final p in (j['to_verify'] as List)) Payslip.fromJson(p as Map<String, dynamic>)],
    monthlyGross: ((j['salary'] as Map?)?['monthly_gross'] as num?)?.toDouble(),
  );

  final List<Payslip> payslips;
  final List<Payslip> toVerify;
  final double? monthlyGross;
}

/// ₹1,23,456 (Indian grouping)
String rupees(double v) {
  final n = v.round().abs().toString();
  String out;
  if (n.length <= 3) {
    out = n;
  } else {
    final last3 = n.substring(n.length - 3);
    var rest = n.substring(0, n.length - 3);
    final parts = <String>[];
    while (rest.length > 2) {
      parts.insert(0, rest.substring(rest.length - 2));
      rest = rest.substring(0, rest.length - 2);
    }
    if (rest.isNotEmpty) parts.insert(0, rest);
    out = '${parts.join(',')},$last3';
  }
  return '${v < 0 ? '-' : ''}₹$out';
}
