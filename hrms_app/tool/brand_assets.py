"""Generates the app icon + splash assets (Android, iOS) from code, in the app's brand colours.

    ../backend/.venv/bin/python tool/brand_assets.py      (needs Pillow)

Re-run after changing the colours or the glyph; it overwrites the generated PNGs only.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "android/app/src/main/res"
IOS = ROOT / "ios/Runner/Assets.xcassets"
OUT = ROOT / "assets/branding"

INK = (20, 24, 31)          # #14181F
INK2 = (27, 36, 51)         # #1B2433
INK3 = (14, 42, 64)         # #0E2A40
BLUE = (0, 153, 230)        # #0099E6
SKY = (56, 189, 248)        # #38BDF8
GOLD = (247, 180, 24)       # #F7B418
WHITE = (255, 255, 255)
SS = 4                      # supersampling


def lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def background(size: int) -> Image.Image:
    """Diagonal navy gradient with a blue glow top-right and a faint gold glow bottom-left (login header look)."""
    small = 256
    g = Image.new("RGB", (small, small))
    px = g.load()
    for y in range(small):
        for x in range(small):
            t = (x + y) / (2 * (small - 1))
            px[x, y] = lerp(INK, INK2, t * 2) if t < 0.5 else lerp(INK2, INK3, (t - 0.5) * 2)
    img = g.resize((size, size), Image.BICUBIC).convert("RGBA")
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(glow)
    r = size * 0.55
    d.ellipse([size * 0.95 - r, size * 0.02 - r, size * 0.95 + r, size * 0.02 + r], fill=BLUE + (120,))
    r2 = size * 0.42
    d.ellipse([size * 0.02 - r2, size * 1.0 - r2, size * 0.02 + r2, size * 1.0 + r2], fill=GOLD + (45,))
    glow = glow.filter(ImageFilter.GaussianBlur(size * 0.16))
    return Image.alpha_composite(img, glow)


def glyph(size: int, scale: float, mono: bool = False) -> Image.Image:
    """Face-scan mark: white scan corners, a sky-blue person, a gold 'verified' badge. Transparent canvas."""
    S = size * SS
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = S / 2
    box = S * 0.50 * scale            # scan frame side
    w = max(2, round(S * 0.042 * scale))
    arm = box * 0.26
    rad = box * 0.12
    x0, y0, x1, y1 = c - box / 2, c - box / 2, c + box / 2, c + box / 2
    white = WHITE + (255,)
    for (cx, cy, sx, sy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        # rounded corner: arc + two straight arms
        # PIL strokes arcs inward from the box edge; grow the box by half a stroke so the arc lines up with the arms
        ax0, ax1 = sorted((cx, cx + sx * 2 * rad))
        ay0, ay1 = sorted((cy, cy + sy * 2 * rad))
        ax0, ay0, ax1, ay1 = ax0 - w / 2, ay0 - w / 2, ax1 + w / 2, ay1 + w / 2
        start = {(1, 1): 180, (-1, 1): 270, (1, -1): 90, (-1, -1): 0}[(sx, sy)]
        d.arc([ax0, ay0, ax1, ay1], start, start + 90, fill=white, width=w)
        d.line([(cx + sx * rad, cy), (cx + sx * arm, cy)], fill=white, width=w)
        d.line([(cx, cy + sy * rad), (cx, cy + sy * arm)], fill=white, width=w)
        for p in ((cx + sx * arm, cy), (cx, cy + sy * arm)):  # round caps
            d.ellipse([p[0] - w / 2, p[1] - w / 2, p[0] + w / 2, p[1] + w / 2], fill=white)
    # person
    person = white if mono else SKY + (255,)
    hr = box * 0.15
    hy = c - box * 0.10
    d.ellipse([c - hr, hy - hr, c + hr, hy + hr], fill=person)
    sw, sh = box * 0.30, box * 0.20
    top = hy + hr + box * 0.06
    d.pieslice([c - sw, top, c + sw, top + 2 * sh], 180, 360, fill=person)
    # verified badge
    br = box * 0.10
    bx, by = c + box * 0.20, c + box * 0.17
    if not mono:
        d.ellipse([bx - br - w * 0.8, by - br - w * 0.8, bx + br + w * 0.8, by + br + w * 0.8], fill=INK + (255,))
    d.ellipse([bx - br, by - br, bx + br, by + br], fill=white if mono else GOLD + (255,))
    tick = INK + (255,) if not mono else (0, 0, 0, 0)
    tw = max(2, round(w * 0.7))
    pts = [(bx - br * 0.45, by + br * 0.02), (bx - br * 0.1, by + br * 0.38), (bx + br * 0.5, by - br * 0.35)]
    if mono:  # cut the tick out of the badge
        m = Image.new("L", (S, S), 0)
        ImageDraw.Draw(m).line(pts, fill=255, width=tw, joint="curve")
        img.putalpha(Image.eval(Image.composite(Image.new("L", (S, S), 0), img.getchannel("A"), m), lambda v: v))
    else:
        d.line(pts, fill=tick, width=tw, joint="curve")
    return img.resize((size, size), Image.LANCZOS)


def rounded(img: Image.Image, radius_frac: float) -> Image.Image:
    S = img.size[0] * SS
    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, S - 1, S - 1], radius=S * radius_frac, fill=255)
    out = img.copy()
    out.putalpha(m.resize(img.size, Image.LANCZOS))
    return out


def full_icon(size: int) -> Image.Image:
    return Image.alpha_composite(background(size), glyph(size, 1.25))


def wordmark_logo(size: int) -> Image.Image:
    """Splash logo for pre-Android-12 and iOS: icon tile + 'Empvanta HRMS' + tagline, on transparent."""
    W, H = size, round(size * 1.25)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    tile = rounded(full_icon(round(W * 0.46)), 0.26)
    out.alpha_composite(tile, ((W - tile.width) // 2, round(H * 0.08)))
    fonts = ROOT / "assets/fonts"
    d = ImageDraw.Draw(out)
    big = ImageFont.truetype(str(fonts / "Inter-Bold.ttf"), round(W * 0.105))
    small = ImageFont.truetype(str(fonts / "Inter-Medium.ttf"), round(W * 0.052))
    ty = round(H * 0.08) + tile.height + round(H * 0.05)
    d.text((W / 2, ty), "Empvanta HRMS", font=big, fill=WHITE, anchor="mt")
    d.text((W / 2, ty + round(W * 0.21)), "Attendance  ·  Leave  ·  Payroll", font=small, fill=(170, 178, 192), anchor="mt")
    return out


def save(img: Image.Image, path: Path, rgb: bool = False):
    path.parent.mkdir(parents=True, exist_ok=True)
    (img.convert("RGB") if rgb else img).save(path, optimize=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    save(full_icon(1024), OUT / "icon_1024.png", rgb=True)
    save(rounded(full_icon(1024), 0.22), OUT / "icon_rounded_1024.png")

    densities = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}
    for name, f in densities.items():
        legacy = round(48 * f)
        save(rounded(full_icon(legacy), 0.22), RES / f"mipmap-{name}/ic_launcher.png")
        a = round(108 * f)  # adaptive layers: 108dp, visible inner ~72dp
        save(background(a), RES / f"mipmap-{name}/ic_launcher_background.png", rgb=True)
        save(glyph(a, 0.92), RES / f"mipmap-{name}/ic_launcher_foreground.png")
        save(glyph(a, 0.92, mono=True), RES / f"mipmap-{name}/ic_launcher_monochrome.png")
        # Android 12+ splash icon: 288dp canvas, shown inside a 192dp circle
        s = round(288 * f)
        save(glyph(s, 0.95), RES / f"drawable-{name}/splash_icon.png")
        # pre-12 splash logo (centered bitmap on the navy window background)
        save(wordmark_logo(round(200 * f)), RES / f"drawable-{name}/splash_logo.png")

    # iOS app icons (no alpha allowed)
    icon = full_icon(1024)
    for p in (IOS / "AppIcon.appiconset").glob("Icon-App-*.png"):
        dims, mult = p.stem.replace("Icon-App-", "").split("@")
        px = round(float(dims.split("x")[0]) * int(mult.rstrip("x")))
        save(icon.resize((px, px), Image.LANCZOS), p, rgb=True)
    # iOS launch image (storyboard centres it on a navy background)
    for suffix, f in (("", 1), ("@2x", 2), ("@3x", 3)):
        save(wordmark_logo(round(200 * f)), IOS / f"LaunchImage.imageset/LaunchImage{suffix}.png")
    print("brand assets written")


if __name__ == "__main__":
    main()
