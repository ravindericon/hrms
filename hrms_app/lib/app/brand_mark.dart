import 'package:material_ui/material_ui.dart';

/// EMPvanta brand colours (logo only; the app UI keeps its own theme).
class BrandLogo {
  static const navy = Color(0xFF13235B);
  static const green = Color(0xFF0E9F6E);
  static const lightGreen = Color(0xFF34D399);
}

/// The EMPvanta mark: rounded tile, green check, dot. [onDark] draws the inverse (white tile, navy dot) for dark
/// backgrounds. Same geometry as tool/brand_assets.py, which makes the launcher icons.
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
    final t = size.width;
    final tile = Paint()..color = onDark ? Colors.white : BrandLogo.navy;
    canvas.drawRRect(RRect.fromRectAndRadius(Offset.zero & size, Radius.circular(t * 0.22)), tile);
    final check = Paint()
      ..color = BrandLogo.green
      ..style = PaintingStyle.stroke
      ..strokeWidth = t * 0.12
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    canvas.drawPath(
      Path()
        ..moveTo(0.22 * t, 0.51 * t)
        ..lineTo(0.42 * t, 0.72 * t)
        ..lineTo(0.78 * t, 0.31 * t),
      check,
    );
    canvas.drawCircle(Offset(0.44 * t, 0.35 * t), 0.088 * t, Paint()..color = onDark ? BrandLogo.navy : Colors.white);
  }

  @override
  bool shouldRepaint(_MarkPainter old) => old.onDark != onDark;
}

/// "EMPvanta" wordmark ("EMP" bold, "vanta" lighter in green).
class BrandWordmark extends StatelessWidget {
  const BrandWordmark({super.key, this.fontSize = 30, this.onDark = true});
  final double fontSize;
  final bool onDark;

  @override
  Widget build(BuildContext context) => RichText(
    text: TextSpan(
      style: TextStyle(fontFamily: 'Inter', fontSize: fontSize, letterSpacing: -0.5, height: 1.1),
      children: [
        TextSpan(
          text: 'EMP',
          style: TextStyle(fontWeight: FontWeight.w800, color: onDark ? Colors.white : BrandLogo.navy),
        ),
        TextSpan(
          text: 'vanta',
          style: TextStyle(fontWeight: FontWeight.w500, color: onDark ? BrandLogo.lightGreen : BrandLogo.green),
        ),
      ],
    ),
  );
}
