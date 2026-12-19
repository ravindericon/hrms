"""Generates the app icon + splash assets (Android, iOS) from code, with the EMPvanta brand mark.

    ../backend/.venv/bin/python tool/brand_assets.py      (needs Pillow)

The mark: a rounded navy tile with a green check and a white dot (a person) - drawn here as vectors so every size is
sharp. On dark backgrounds the inverse is used (white tile, green check, navy dot).
Re-run after changing the colours or the mark; it overwrites the generated PNGs only.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "android/app/src/main/res"
IOS = ROOT / "ios/Runner/Assets.xcassets"
OUT = ROOT / "assets/branding"
FONTS = ROOT / "assets/fonts"

NAVY = (19, 35, 91)          # #13235B  brand navy (tile, splash background)
GREEN = (14, 159, 110)       # #0E9F6E  check
LIGHT_GREEN = (52, 211, 153)  # #34D399  "vanta" on dark backgrounds
WHITE = (255, 255, 255)
MUTED = (183, 192, 222)
SS = 4                       # supersampling

# mark geometry in tile units (0..1), measured from the brand sheet
CHECK = [(0.22, 0.51), (0.42, 0.72), (0.78, 0.31)]
CHECK_W = 0.12
DOT = (0.44, 0.35, 0.088)    # centre x, centre y, radius
TILE_RADIUS = 0.22


def _mark(d: ImageDraw.ImageDraw, ox: float, oy: float, t: float, check, dot) -> None:
    """Check + dot for a tile of side `t` whose top-left is (ox, oy)."""
    pts = [(ox + x * t, oy + y * t) for x, y in CHECK]
    w = CHECK_W * t
    d.line(pts, fill=check, width=round(w), joint="curve")
    for x, y in (pts[0], pts[-1]):  # round caps
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=check)
    cx, cy, r = ox + DOT[0] * t, oy + DOT[1] * t, DOT[2] * t
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=dot)


def tile(size: int, variant: str = "navy", radius: float = TILE_RADIUS) -> Image.Image:
    """The full app icon: rounded tile + mark. variant 'navy' (default) or 'white' (for dark backgrounds)."""
    S = size * SS
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bg, dot = (NAVY, WHITE) if variant == "navy" else (WHITE, NAVY)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=S * radius, fill=bg + (255,))
    _mark(d, 0, 0, S, GREEN + (255,), dot + (255,))
    return img.resize((size, size), Image.LANCZOS)


def square(size: int) -> Image.Image:
    """Edge-to-edge navy square with the mark (iOS / Play icons; the store rounds the corners itself)."""
    S = size * SS
    img = Image.new("RGBA", (S, S), NAVY + (255,))
    _mark(ImageDraw.Draw(img), 0, 0, S, GREEN + (255,), WHITE + (255,))
    return img.resize((size, size), Image.LANCZOS)


def glyph(size: int, scale: float, mono: bool = False) -> Image.Image:
    """Mark only (no tile) on a transparent canvas, as if on a tile of side size*scale centred in the canvas."""
    S = size * SS
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    t = S * scale
    o = (S - t) / 2
    colour = WHITE + (255,)
    _mark(ImageDraw.Draw(img), o, o, t, colour if mono else GREEN + (255,), colour)
    return img.resize((size, size), Image.LANCZOS)


def solid(size: int, colour) -> Image.Image:
    return Image.new("RGB", (size, size), colour)


def wordmark(width: int, dark_bg: bool = True) -> Image.Image:
    """'EMPvanta' + 'HRMS · ATTENDANCE MANAGEMENT' line, transparent background."""
    big = ImageFont.truetype(str(FONTS / "Inter-Bold.ttf"), round(width * 0.17))
    thin = ImageFont.truetype(str(FONTS / "Inter-Medium.ttf"), round(width * 0.17))
    small = ImageFont.truetype(str(FONTS / "Inter-SemiBold.ttf"), round(width * 0.036))
    h = round(width * 0.34)
    out = Image.new("RGBA", (width, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    emp_w = d.textlength("EMP", font=big)
    vanta_w = d.textlength("vanta", font=thin)
    x = (width - emp_w - vanta_w) / 2
    d.text((x, 0), "EMP", font=big, fill=WHITE if dark_bg else NAVY)
    d.text((x + emp_w, 0), "vanta", font=thin, fill=LIGHT_GREEN if dark_bg else GREEN)
    # letter-spaced caption, like the brand sheet
    tag, gap = "HRMS · ATTENDANCE MANAGEMENT", width * 0.0065
    total = sum(d.textlength(ch, font=small) for ch in tag) + gap * (len(tag) - 1)
    cx, y = (width - total) / 2, round(width * 0.25)
    for ch in tag:
        d.text((cx, y), ch, font=small, fill=MUTED if dark_bg else (75, 85, 99))
        cx += d.textlength(ch, font=small) + gap
    return out


def splash_logo(size: int) -> Image.Image:
    """Splash for pre-Android-12 and iOS: white tile mark + wordmark, centred on the navy window background."""
    W, H = size, round(size * 1.1)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    t = tile(round(W * 0.36), "white")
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
    save(tile(512, "white"), OUT / "mark_white_512.png")
    save(wordmark(1200), OUT / "wordmark_dark_bg.png")
    save(wordmark(1200, dark_bg=False), OUT / "wordmark_light_bg.png")

    densities = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}
    for name, f in densities.items():
        save(tile(round(48 * f)), RES / f"mipmap-{name}/ic_launcher.png")
        a = round(108 * f)  # adaptive layers: 108dp canvas, ~66dp safe circle
        save(solid(a, NAVY), RES / f"mipmap-{name}/ic_launcher_background.png", rgb=True)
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
