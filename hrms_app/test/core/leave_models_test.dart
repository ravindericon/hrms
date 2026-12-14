import 'package:flutter_test/flutter_test.dart';
import 'package:hrms_app/features/leave/data/leave_models.dart';

Map<String, dynamic> req(String status, DateTime start) => {
      'id': '1',
      'staff_name': 'Demo',
      'employee_code': 'D1',
      'leave_type': 'casual',
      'leave_type_name': 'Casual Leave',
      'start_date': start.toIso8601String().substring(0, 10),
      'end_date': start.toIso8601String().substring(0, 10),
      'days': 1,
      'status': status,
      'created_at': '2026-11-25T10:00:00+00:00',
    };

void main() {
  final tomorrow = DateTime.now().add(const Duration(days: 1));
  final today = DateTime.now();

  test('cancel allowed while pending, or approved and not started', () {
    expect(LeaveRequestItem.fromJson(req('pending', today)).canCancel, isTrue);
    expect(LeaveRequestItem.fromJson(req('approved', tomorrow)).canCancel, isTrue);
    expect(LeaveRequestItem.fromJson(req('approved', today)).canCancel, isFalse);
    expect(LeaveRequestItem.fromJson(req('rejected', tomorrow)).canCancel, isFalse);
  });

  test('balances: limited vs unlimited types', () {
    final m = MyLeave.fromJson({
      'balances': [
        {'code': 'casual', 'name': 'Casual', 'annual_quota': 12, 'used': 3, 'pending': 1, 'remaining': 8},
        {'code': 'unpaid', 'name': 'Unpaid', 'annual_quota': null, 'used': 0, 'pending': 0, 'remaining': null},
      ],
      'requests': [],
      'manager': {'id': 'm', 'name': 'Operator', 'email': 'op@x.io', 'role': 'Station Operator'},
    });
    expect(m.balances.first.limited, isTrue);
    expect(m.balances.first.remaining, 8);
    expect(m.balances.last.limited, isFalse);
    expect(m.managerName, 'Operator');
  });
}
