import 'package:flutter_test/flutter_test.dart';
import 'package:hrms_app/core/location/geo_fence.dart';
import 'package:hrms_app/core/network/api_exception.dart';
import 'package:hrms_app/core/time/iso_time.dart';

void main() {
  group('toIsoWithOffset', () {
    test('always ends with a ±HH:MM offset', () {
      final s = toIsoWithOffset(DateTime(2026, 3, 2, 9, 30));
      expect(RegExp(r'^2026-03-02T09:30:00\.000[+-]\d{2}:\d{2}$').hasMatch(s), isTrue, reason: s);
    });

    test('round-trips to the same instant', () {
      final t = DateTime.utc(2026, 3, 2, 4, 0);
      expect(DateTime.parse(toIsoWithOffset(t)).toUtc(), t);
    });
  });

  group('geo fence (mirrors backend/app/geo.py)', () {
    const circle = {
      'type': 'circle',
      'center': [28.62, 77.38],
      'radius_m': 150,
    };

    test('circle inside and outside', () {
      expect(checkFence(circle, 28.6205, 77.3805).inside, isTrue);
      expect(checkFence(circle, 28.63, 77.38).inside, isFalse); // ~1.1 km north
    });

    test('polygon', () {
      final square = {
        'type': 'polygon',
        'coordinates': [
          [28.0, 77.0],
          [28.0, 77.1],
          [28.1, 77.1],
          [28.1, 77.0],
        ],
      };
      expect(checkFence(square, 28.05, 77.05).inside, isTrue);
      expect(checkFence(square, 28.2, 77.05).inside, isFalse);
    });

    test('no fence means outside', () => expect(checkFence(null, 28.62, 77.38).inside, isFalse));
  });

  group('ApiException.parseDetail', () {
    test('string detail', () => expect(ApiException.parseDetail({'detail': 'Invalid credentials'}, 401), 'Invalid credentials'));

    test('FastAPI validation list', () {
      final body = {
        'detail': [
          {
            'loc': ['body', 'captured_at'],
            'msg': 'must include a timezone offset',
          },
        ],
      };
      expect(ApiException.parseDetail(body, 422), 'captured_at: must include a timezone offset');
    });

    test('retry rules', () {
      expect(const ApiException('x').isRetryable, isTrue);
      expect(const ApiException('x', statusCode: 503).isRetryable, isTrue);
      expect(const ApiException('x', statusCode: 422).isRetryable, isFalse);
      expect(const ApiException('x', statusCode: 409).isRetryable, isFalse);
    });
  });
}
