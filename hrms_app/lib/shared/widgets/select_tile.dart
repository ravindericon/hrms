import 'package:material_ui/material_ui.dart';

import '../../app/theme.dart';

/// One look for "pick one of these" everywhere in the app: unselected = white card with a light border; selected =
/// solid [color] fill, white text, white icon badge and a check, with a short animation.
class SelectTile extends StatelessWidget {
  const SelectTile({
    super.key,
    required this.selected,
    required this.title,
    required this.onTap,
    this.subtitle,
    this.icon,
    this.color = Brand.blue,
    this.enabled = true,
    this.dense = false,
  });

  final bool selected;
  final String title;
  final String? subtitle;
  final IconData? icon;
  final Color color;
  final VoidCallback onTap;
  final bool enabled;
  final bool dense;

  @override
  Widget build(BuildContext context) {
    final fg = selected ? Colors.white : Brand.ink;
    final sub = selected ? Colors.white.withValues(alpha: 0.85) : Brand.inkSoft;
    return Opacity(
      opacity: enabled ? 1 : 0.5,
      child: AnimatedScale(
        scale: selected ? 1.0 : 0.98,
        duration: const Duration(milliseconds: 160),
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 180),
          curve: Curves.easeOut,
          decoration: BoxDecoration(
            color: selected ? color : Colors.white,
            borderRadius: BorderRadius.circular(18),
            border: Border.all(color: selected ? color : Brand.border, width: selected ? 2 : 1),
            boxShadow: selected
                ? [BoxShadow(color: color.withValues(alpha: 0.35), blurRadius: 16, offset: const Offset(0, 6))]
                : const [BoxShadow(color: Color(0x0A14181F), blurRadius: 8, offset: Offset(0, 2))],
          ),
          child: Material(
            type: MaterialType.transparency,
            child: InkWell(
              borderRadius: BorderRadius.circular(18),
              onTap: enabled ? onTap : null,
              child: Padding(
                padding: EdgeInsets.all(dense ? 10 : 14),
                child: Row(
                  children: [
                    if (icon != null) ...[
                      AnimatedContainer(
                        duration: const Duration(milliseconds: 180),
                        width: dense ? 36 : 42,
                        height: dense ? 36 : 42,
                        decoration: BoxDecoration(
                          color: selected ? Colors.white : color.withValues(alpha: 0.12),
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: Icon(icon, color: color, size: dense ? 20 : 22),
                      ),
                      SizedBox(width: dense ? 10 : 12),
                    ],
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          // text colour fades with the background (never white-on-white mid-animation)
                          AnimatedDefaultTextStyle(
                            duration: const Duration(milliseconds: 180),
                            style: TextStyle(fontFamily: 'Inter', fontSize: 14, color: fg, fontWeight: FontWeight.w700),
                            child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis),
                          ),
                          if (subtitle != null)
                            AnimatedDefaultTextStyle(
                              duration: const Duration(milliseconds: 180),
                              style: TextStyle(fontFamily: 'Inter', color: sub, fontSize: 12.5),
                              child: Text(subtitle!, maxLines: 2, overflow: TextOverflow.ellipsis),
                            ),
                        ],
                      ),
                    ),
                    AnimatedSwitcher(
                      duration: const Duration(milliseconds: 160),
                      transitionBuilder: (c, a) => ScaleTransition(scale: a, child: c),
                      child: selected
                          ? const Icon(Icons.check_circle_rounded, key: ValueKey(1), color: Colors.white, size: 22)
                          : const Icon(Icons.circle_outlined, key: ValueKey(0), color: Brand.border, size: 22),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
