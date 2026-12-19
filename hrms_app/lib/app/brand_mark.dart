import 'package:material_ui/material_ui.dart';

/// Empvanta brand colours, exactly as on empvanta.com (favicon + CSS variables).
class BrandLogo {
  static const ink = Color(0xFF14181F); // tile, splash, dark surfaces
  static const inkRaised = Color(0xFF232B38); // tile drawn on an ink background
  static const gold = Color(0xFFF7B418); // the "H"
  static const blue = Color(0xFF0099E6); // the dot, "HRMS"
  static const muted = Color(0xFFAAB2C0); // tagline on ink
}

/// The Empvanta mark from the website favicon: rounded ink tile, gold "H", blue dot. [onDark] lifts the tile a shade
/// (with a faint outline) so it still reads on an ink background. Same geometry as tool/brand_assets.py.
class BrandMark extends StatelessWidget {
  const BrandMark({super.key, this.size = 56, this.onDark = false});
  final double size;
  final bool onDark;

  @override
  Widget build(BuildContext context) => SizedBox.square(
    dimension: size,
    child: CustomPaint(painter: _MarkPainter(onDark)),
  );
}

class _MarkPainter extends CustomPainter {
  _MarkPainter(this.onDark);
  final bool onDark;

  @override
  void paint(Canvas canvas, Size size) {
    final u = size.width / 64; // favicon viewBox is 64 x 64
    final tile = RRect.fromRectAndRadius(Offset.zero & size, Radius.circular(14 * u));
    canvas.drawRRect(tile, Paint()..color = onDark ? BrandLogo.inkRaised : BrandLogo.ink);
    if (onDark) {
      canvas.drawRRect(
        tile.deflate(0.5),
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1
          ..color = Colors.white.withValues(alpha: 0.12),
      );
    }
    // "H": M16 46V18h6.5v11.2H33V18h6.5v28H33V34.8H22.5V46Z
    final h = Path()
      ..moveTo(16 * u, 46 * u)
      ..lineTo(16 * u, 18 * u)
      ..lineTo(22.5 * u, 18 * u)
      ..lineTo(22.5 * u, 29.2 * u)
      ..lineTo(33 * u, 29.2 * u)
      ..lineTo(33 * u, 18 * u)
      ..lineTo(39.5 * u, 18 * u)
      ..lineTo(39.5 * u, 46 * u)
      ..lineTo(33 * u, 46 * u)
      ..lineTo(33 * u, 34.8 * u)
      ..lineTo(22.5 * u, 34.8 * u)
      ..lineTo(22.5 * u, 46 * u)
      ..close();
    canvas.drawPath(h, Paint()..color = BrandLogo.gold);
    canvas.drawCircle(Offset(46 * u, 22 * u), 4.5 * u, Paint()..color = BrandLogo.blue);
  }

  @override
  bool shouldRepaint(_MarkPainter old) => old.onDark != onDark;
}

/// "Empvanta HRMS" wordmark as on the website header: bold "Empvanta", "HRMS" in brand blue.
class BrandWordmark extends StatelessWidget {
  const BrandWordmark({super.key, this.fontSize = 30, this.onDark = true});
  final double fontSize;
  final bool onDark;

  @override
  Widget build(BuildContext context) => RichText(
    text: TextSpan(
      style: TextStyle(fontFamily: 'Inter', fontSize: fontSize, fontWeight: FontWeight.w800, letterSpacing: -0.3, height: 1.1),
      children: [
        TextSpan(text: 'Empvanta ', style: TextStyle(color: onDark ? Colors.white : BrandLogo.ink)),
        const TextSpan(text: 'HRMS', style: TextStyle(color: BrandLogo.blue)),
      ],
    ),
  );
}
