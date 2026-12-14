/// The backend rejects timestamps without a timezone offset. Dart's `toIso8601String()` on a local
/// DateTime has no offset, so always use this for `captured_at`.
///
/// `2026-03-02T09:30:00.000+05:30`
String toIsoWithOffset(DateTime t) {
  final local = t.toLocal();
  final off = local.timeZoneOffset;
  final sign = off.isNegative ? '-' : '+';
  final h = off.inHours.abs().toString().padLeft(2, '0');
  final m = (off.inMinutes.abs() % 60).toString().padLeft(2, '0');
  return '${local.toIso8601String()}$sign$h:$m';
}
