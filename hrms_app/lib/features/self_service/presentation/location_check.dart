import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/location/geo_fence.dart';
import '../../../core/location/location_service.dart';
import '../data/my_models.dart';

/// A GPS fix checked against the staff member's station fence (client-side preview; the server decides).
class LocationCheck {
  const LocationCheck({
    required this.fix,
    required this.fence,
    required this.maxAccuracyM,
    required this.hasFence,
    this.outdoorDuty = false,
  });

  final GpsFix fix;
  final FenceCheck fence;
  final double maxAccuracyM;
  final bool hasFence;

  /// On approved outdoor duty today: the branch area is not required (GPS accuracy and mock checks still are).
  final bool outdoorDuty;

  bool get accuracyOk => fix.accuracyM <= maxAccuracyM;
  bool get atBranch => hasFence && fence.inside;
  bool get canPunch => (outdoorDuty || atBranch) && accuracyOk && !fix.isMocked;

  /// Why a punch is blocked, or null when it can go ahead.
  String? blockReason(MyStation station) {
    if (fix.isMocked) return 'A fake (mock) location app is active. Turn it off to punch.';
    if (!accuracyOk) return 'GPS signal is weak (±${fix.accuracyM.round()} m). Move to an open area and retry.';
    if (outdoorDuty) return null;
    if (!hasFence) return '${station.name} has no attendance area set up yet. Contact your supervisor.';
    if (fix.isMocked) return 'A fake (mock) location app is active. Turn it off to punch.';
    if (!accuracyOk) return 'GPS signal is weak (±${fix.accuracyM.round()} m). Move to an open area and retry.';
    if (!fence.inside) {
      final d = fence.distanceM;
      final r = station.radiusM;
      return d == null
          ? 'You are outside the ${station.name} area.'
          : 'You are ${_fmt(d)} from ${station.name}. Come within ${_fmt(r ?? 0)} to punch.';
    }
    return null;
  }

  static String _fmt(double m) => m < 1000 ? '${m.round()} m' : '${(m / 1000).toStringAsFixed(1)} km';
}

Future<LocationCheck> checkMyLocation(LocationService location, MyProfile me) async {
  final fix = await location.currentFix();
  final fence = me.station.geoFence;
  return LocationCheck(
    fix: fix,
    fence: checkFence(fence, fix.lat, fix.lon),
    maxAccuracyM: me.maxAccuracyM,
    hasFence: fence != null,
    outdoorDuty: me.outdoorDutyToday,
  );
}

/// Current location vs. the fence. `ref.invalidate(myLocationProvider)` to re-check.
final myLocationProvider = FutureProvider.autoDispose.family<LocationCheck, MyProfile>(
  (ref, me) => checkMyLocation(ref.read(locationServiceProvider), me),
);
