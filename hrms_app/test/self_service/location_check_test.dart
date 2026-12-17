import 'package:flutter_test/flutter_test.dart';
import 'package:hrms_app/core/location/geo_fence.dart';
import 'package:hrms_app/core/location/location_service.dart';
import 'package:hrms_app/features/self_service/data/my_models.dart';
import 'package:hrms_app/features/self_service/presentation/location_check.dart';

void main() {
  const station = MyStation(id: 's', code: 'HQ', name: 'Head Office', address: '', geoFence: {'radius_m': 200});
  LocationCheck check({bool inside = false, double acc = 10, bool mocked = false, bool outdoor = false}) => LocationCheck(
    fix: GpsFix(lat: 28.7, lon: 77.1, accuracyM: acc, isMocked: mocked),
    fence: FenceCheck(inside: inside, distanceM: inside ? 20 : 5200),
    maxAccuracyM: 100,
    hasFence: true,
    outdoorDuty: outdoor,
  );

  test('outside the branch is blocked on a normal day', () {
    final c = check();
    expect(c.canPunch, isFalse);
    expect(c.blockReason(station), contains('5.2 km from Head Office'));
  });

  test('approved outdoor duty allows punching away from the branch', () {
    final c = check(outdoor: true);
    expect(c.canPunch, isTrue);
    expect(c.atBranch, isFalse);
    expect(c.blockReason(station), isNull);
  });

  test('outdoor duty still needs good GPS and no mock location', () {
    expect(check(outdoor: true, acc: 500).canPunch, isFalse);
    expect(check(outdoor: true, acc: 500).blockReason(station), contains('GPS signal is weak'));
    expect(check(outdoor: true, mocked: true).canPunch, isFalse);
  });
}
