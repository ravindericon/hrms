import 'package:flutter_test/flutter_test.dart';
import 'package:hrms_app/features/self_service/data/my_models.dart';

void main() {
  test('closed day totals the finished sessions', () {
    final d = WorkDay.fromJson({
      'date': '2026-11-24',
      'first_in': '2026-11-24T09:00:00',
      'last_out': '2026-11-24T17:30:00',
      'worked_seconds': 8 * 3600 + 30 * 60,
      'sessions': 1,
      'open_since': null,
      'missing_out': false,
    }, null);
    expect(d.isOpen, isFalse);
    expect(d.worked, const Duration(hours: 8, minutes: 30));
  });

  test('open day adds the running session using server time (wrong phone clock)', () {
    final serverNow = DateTime.now().toUtc().add(const Duration(hours: 2)); // phone clock is 2 h behind
    final d = WorkDay.fromJson({
      'date': '2026-11-24',
      'worked_seconds': 3600,
      'sessions': 1,
      'open_since': serverNow.subtract(const Duration(minutes: 30)).toIso8601String(),
      'missing_out': false,
    }, serverNow.toIso8601String());
    expect(d.isOpen, isTrue);
    expect(d.worked.inMinutes, inInclusiveRange(89, 91)); // 1 h closed + 30 min running
  });
}
