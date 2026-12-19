"""Generates the app icon + splash assets (Android, iOS) from code, with the Empvanta tick mark in the empvanta.com colours.

    ../backend/.venv/bin/python tool/brand_assets.py      (needs Pillow)

The mark: rounded ink tile, gold tick, blue dot (website colours), drawn as vectors so every size is sharp. On the
ink splash the tile is lifted a shade with a faint outline.
Re-run after changing the colours or the mark; it overwrites the generated PNGs only.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "android/app/src/main/res"
IOS = ROOT / "ios/Runner/Assets.xcassets"
OUT = ROOT / "assets/branding"
FONTS = ROOT / "assets/fonts"

INK = (20, 24, 31)           # #14181F  website --ink (tile, splash background)
INK_RAISED = (35, 43, 56)    # #232B38  tile drawn on an ink background
GOLD = (247, 180, 24)        # #F7B418  website --gold (the tick)
BLUE = (0, 153, 230)         # #0099E6  website --blue (the dot, "HRMS")
WHITE = (255, 255, 255)
MUTED = (170, 178, 192)      # #AAB2C0
SS = 4                       # supersampling

# the tick mark in tile units (0..1), coloured with the website palette
TILE_RADIUS = 0.22
CHECK = [(0.22, 0.51), (0.42, 0.72), (0.78, 0.31)]
CHECK_W = 0.12
DOT = (0.44, 0.35, 0.088)    # centre x, centre y, radius


def _mark(d: ImageDraw.ImageDraw, ox: float, oy: float, t: float, tick=GOLD, dot=BLUE) -> None:
    """Gold tick + blue dot for a tile of side `t` whose top-left is (ox, oy)."""
    pts = [(ox + x * t, oy + y * t) for x, y in CHECK]
    w = CHECK_W * t
    d.line(pts, fill=tick + (255,), width=round(w), joint="curve")
    for x, y in (pts[0], pts[-1]):  # round caps
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=tick + (255,))
    cx, cy, r = ox + DOT[0] * t, oy + DOT[1] * t, DOT[2] * t
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=dot + (255,))


def tile(size: int, variant: str = "ink", radius: float = TILE_RADIUS) -> Image.Image:
    """The full app icon: rounded tile + mark. variant 'ink' (default) or 'raised' (for ink backgrounds)."""
    S = size * SS
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if variant == "ink":
        d.rounded_rectangle([0, 0, S - 1, S - 1], radius=S * radius, fill=INK + (255,))
    else:
        d.rounded_rectangle([0, 0, S - 1, S - 1], radius=S * radius, fill=INK_RAISED + (255,),
                            outline=(62, 70, 84, 255), width=max(SS, round(S / 160)))
    _mark(d, 0, 0, S)
    return img.resize((size, size), Image.LANCZOS)


def square(size: int) -> Image.Image:
    """Edge-to-edge ink square with the mark (iOS / Play icons; the store rounds the corners itself)."""
    S = size * SS
    img = Image.new("RGBA", (S, S), INK + (255,))
    _mark(ImageDraw.Draw(img), 0, 0, S)
    return img.resize((size, size), Image.LANCZOS)


def glyph(size: int, scale: float, mono: bool = False) -> Image.Image:
    """Mark only (no tile) on a transparent canvas, as if on a tile of side size*scale centred in the canvas."""
    S = size * SS
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    t = S * scale
    o = (S - t) / 2
    if mono:
        _mark(ImageDraw.Draw(img), o, o, t, WHITE, WHITE)
    else:
        _mark(ImageDraw.Draw(img), o, o, t)
    return img.resize((size, size), Image.LANCZOS)


def solid(size: int, colour) -> Image.Image:
    return Image.new("RGB", (size, size), colour)


def wordmark(width: int, dark_bg: bool = True) -> Image.Image:
    """'Empvanta HRMS' (HRMS in blue, like the website header) + a letter-spaced tagline, transparent background."""
    big = ImageFont.truetype(str(FONTS / "Inter-ExtraBold.ttf" if (FONTS / "Inter-ExtraBold.ttf").exists()
                                 else FONTS / "Inter-Bold.ttf"), round(width * 0.125))
    small = ImageFont.truetype(str(FONTS / "Inter-SemiBold.ttf"), round(width * 0.034))
    h = round(width * 0.26)
    out = Image.new("RGBA", (width, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    a, b = "Empvanta ", "HRMS"
    aw, bw = d.textlength(a, font=big), d.textlength(b, font=big)
    x = (width - aw - bw) / 2
    d.text((x, 0), a, font=big, fill=WHITE if dark_bg else INK)
    d.text((x + aw, 0), b, font=big, fill=BLUE)
    tag, gap = "SMART ATTENDANCE & HR MANAGEMENT", width * 0.005
    total = sum(d.textlength(ch, font=small) for ch in tag) + gap * (len(tag) - 1)
    cx, y = (width - total) / 2, round(width * 0.185)
    for ch in tag:
        d.text((cx, y), ch, font=small, fill=MUTED if dark_bg else (75, 85, 99))
        cx += d.textlength(ch, font=small) + gap
    return out


def splash_logo(size: int) -> Image.Image:
    """Splash for pre-Android-12 and iOS: raised tile mark + wordmark, centred on the ink window background."""
    W, H = size, round(size * 1.1)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    t = tile(round(W * 0.36), "raised")
    out.alpha_composite(t, ((W - t.width) // 2, round(H * 0.08)))
    wm = wordmark(round(W * 0.92))
    out.alpha_composite(wm, ((W - wm.width) // 2, round(H * 0.08) + t.height + round(H * 0.06)))
    return out


def save(img: Image.Image, path: Path, rgb: bool = False):
    path.parent.mkdir(parents=True, exist_ok=True)
    (img.convert("RGB") if rgb else img).save(path, optimize=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    save(square(1024), OUT / "icon_1024.png", rgb=True)
    save(tile(1024), OUT / "icon_rounded_1024.png")
    save(tile(512, "raised"), OUT / "mark_raised_512.png")
    save(wordmark(1200), OUT / "wordmark_dark_bg.png")
    save(wordmark(1200, dark_bg=False), OUT / "wordmark_light_bg.png")

    densities = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}
    for name, f in densities.items():
        save(tile(round(48 * f)), RES / f"mipmap-{name}/ic_launcher.png")
        a = round(108 * f)  # adaptive layers: 108dp canvas, ~66dp safe circle
        save(solid(a, INK), RES / f"mipmap-{name}/ic_launcher_background.png", rgb=True)
        save(glyph(a, 0.62), RES / f"mipmap-{name}/ic_launcher_foreground.png")
        save(glyph(a, 0.62, mono=True), RES / f"mipmap-{name}/ic_launcher_monochrome.png")
        # Android 12+ splash: 288dp canvas, the system shows the inner 192dp circle on the navy background
        save(glyph(round(288 * f), 0.5), RES / f"drawable-{name}/splash_icon.png")
        save(splash_logo(round(220 * f)), RES / f"drawable-{name}/splash_logo.png")

    for p in (IOS / "AppIcon.appiconset").glob("Icon-App-*.png"):  # iOS: no alpha
        dims, mult = p.stem.replace("Icon-App-", "").split("@")
        px = round(float(dims.split("x")[0]) * int(mult.rstrip("x")))
        save(square(px), p, rgb=True)
    for suffix, f in (("", 1), ("@2x", 2), ("@3x", 3)):
        save(splash_logo(round(220 * f)), IOS / f"LaunchImage.imageset/LaunchImage{suffix}.png")
    print("brand assets written")


if __name__ == "__main__":
    main()
