import 'package:flutter_test/flutter_test.dart';
import 'package:hrms_app/features/leave/data/leave_models.dart';

void main() {
  final holidays = [
    Holiday(date: DateTime(2026, 12, 25), name: 'Christmas'),
    Holiday(date: DateTime(2027, 1, 26), name: 'Republic Day'),
  ];

  test('leave days exclude holidays inside the range only', () {
    final r = leaveDaysExcludingHolidays(holidays, DateTime(2026, 12, 24), DateTime(2026, 12, 26));
    expect(r.days, 2);
    expect(r.holidays.map((h) => h.name), ['Christmas']);
    expect(leaveDaysExcludingHolidays(holidays, DateTime(2026, 12, 25), DateTime(2026, 12, 25)).days, 0);
    expect(leaveDaysExcludingHolidays(holidays, DateTime(2026, 12, 1), DateTime(2026, 12, 3)).days, 3);
  });

  test('regularization request parses times and day punches', () {
    final r = RegRequest.fromJson({
      'id': 'r1',
      'staff_name': 'Demo',
      'employee_code': 'D1',
      'date': '2026-11-24',
      'kind': 'missed_out',
      'kind_label': 'Forgot to punch OUT',
      'out_time': '19:00',
      'reason': 'phone died',
      'status': 'pending',
      'created_at': '2026-11-25T08:00:00+00:00',
      'day_punches': [
        {'punch_type': 'in', 'time': '09:02'},
      ],
    });
    expect(r.times, 'OUT 19:00');
    expect(r.dayPunches, ['IN 09:02']);
  });
}
