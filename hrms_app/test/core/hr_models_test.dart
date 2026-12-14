import 'package:flutter_test/flutter_test.dart';
import 'package:hrms_app/features/hr/data/hr_models.dart';

void main() {
  test('rupees uses Indian grouping', () {
    expect(rupees(531983), '₹5,31,983');
    expect(rupees(950), '₹950');
    expect(rupees(12345678), '₹1,23,45,678');
  });

  test('calendar day offers the right regularization', () {
    CalendarDay day(String status, {List<Map<String, dynamic>> punches = const [], bool can = true}) =>
        CalendarDay.fromJson({
          'date': '2026-11-10',
          'status': status,
          'label': status,
          'worked_minutes': 0,
          'late_by_minutes': 0,
          'punches': punches,
          'lop': 1,
          'regularization_pending': false,
          'can_regularize': can,
          'shift': {'name': 'General', 'start_time': '09:30', 'end_time': '18:30'},
        });
    expect(day('missing_punch', punches: [
      {'punch_type': 'in', 'time': '09:30'},
    ]).regularizeKind, 'missed_out');
    expect(day('absent').regularizeKind, 'full_day');
    expect(day('half_day', punches: [
      {'punch_type': 'in', 'time': '09:30'},
      {'punch_type': 'out', 'time': '14:00'},
    ]).regularizeKind, isNull);
    expect(day('absent', can: false).regularizeKind, isNull);
  });

  test('payslip parses money lines', () {
    final p = Payslip.fromJson({
      'id': 'p1',
      'period': '2026-10',
      'period_label': 'October 2026',
      'days_in_month': 31,
      'paid_days': 28,
      'lop_days': 3,
      'attendance': {'present': 20},
      'earnings': [
        {'name': 'Basic', 'full': 15000, 'amount': 13548},
      ],
      'deductions': [
        {'name': 'Provident Fund (12%)', 'amount': 1626},
      ],
      'gross_earnings': 27096,
      'total_deductions': 1826,
      'net_pay': 25270,
      'bank': {'bank_name': 'HDFC Bank', 'account': 'XXXXXX1234'},
      'status': 'generated',
      'credit_date': '2026-11-07',
    });
    expect(p.earnings.first.full, 15000);
    expect(p.net, 25270);
    expect(p.creditDate, DateTime(2026, 11, 7));
  });
}
