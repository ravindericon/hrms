import 'dart:math' as math;

/// Client-side copy of `backend/app/geo.py`, used only to warn the user early.
/// The server re-checks the fence on every punch and its answer is final.
///
/// Fence JSON from `GET /stations`:
///   {"type":"circle","center":[lat,lon],"radius_m":150}
///   {"type":"polygon","coordinates":[[lat,lon], ...]}
class FenceCheck {
  const FenceCheck({required this.inside, this.distanceM});
  final bool inside;

  /// Distance to the circle centre; null for polygons.
  final double? distanceM;
}

double haversineM(double lat1, double lon1, double lat2, double lon2) {
  const r = 6371000.0;
  double rad(double d) => d * math.pi / 180;
  final p1 = rad(lat1), p2 = rad(lat2);
  final a =
      math.pow(math.sin((p2 - p1) / 2), 2) + math.cos(p1) * math.cos(p2) * math.pow(math.sin(rad(lon2 - lon1) / 2), 2);
  return 2 * r * math.asin(math.sqrt(a));
}

bool pointInPolygon(double lat, double lon, List<List<double>> pts) {
  var inside = false;
  for (var i = 0; i < pts.length; i++) {
    final y1 = pts[i][0], x1 = pts[i][1];
    final y2 = pts[(i + 1) % pts.length][0], x2 = pts[(i + 1) % pts.length][1];
    if ((y1 > lat) != (y2 > lat) && lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1) {
      inside = !inside;
    }
  }
  return inside;
}

/// A station without a fence cannot validate, so it counts as outside (same as the server).
FenceCheck checkFence(Map<String, dynamic>? fence, double lat, double lon) {
  if (fence == null) return const FenceCheck(inside: false);
  if (fence['type'] == 'circle') {
    final c = (fence['center'] as List).cast<num>();
    final d = haversineM(c[0].toDouble(), c[1].toDouble(), lat, lon);
    return FenceCheck(inside: d <= (fence['radius_m'] as num).toDouble(), distanceM: d);
  }
  final pts = (fence['coordinates'] as List)
      .map((p) => (p as List).map((v) => (v as num).toDouble()).toList())
      .toList();
  return FenceCheck(inside: pointInPolygon(lat, lon, pts));
}
