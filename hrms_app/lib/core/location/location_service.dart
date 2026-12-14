import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';

class GpsFix {
  const GpsFix({required this.lat, required this.lon, required this.accuracyM, this.isMocked = false});
  final double lat;
  final double lon;
  final double accuracyM;

  /// Android reports fixes from "mock location" apps (and the emulator's injected location) as mocked.
  final bool isMocked;
}

class LocationException implements Exception {
  const LocationException(this.message);
  final String message;
  @override
  String toString() => message;
}

/// Mobile punches must carry GPS (server rejects `gps_missing`, and `gps_accuracy_poor` above
/// `geo_max_accuracy_m`, default 100 m). Kiosks don't need GPS.
class LocationService {
  Future<GpsFix> currentFix({Duration timeout = const Duration(seconds: 20)}) async {
    if (!await Geolocator.isLocationServiceEnabled()) {
      throw const LocationException('Turn on location (GPS) to punch');
    }
    var perm = await Geolocator.checkPermission();
    if (perm == LocationPermission.denied) {
      perm = await Geolocator.requestPermission();
    }
    if (perm == LocationPermission.denied || perm == LocationPermission.deniedForever) {
      throw const LocationException('Location permission is required to punch');
    }
    final pos = await Geolocator.getCurrentPosition(
      locationSettings: LocationSettings(accuracy: LocationAccuracy.high, timeLimit: timeout),
    );
    return GpsFix(lat: pos.latitude, lon: pos.longitude, accuracyM: pos.accuracy, isMocked: pos.isMocked);
  }
}

final locationServiceProvider = Provider<LocationService>((ref) => LocationService());
