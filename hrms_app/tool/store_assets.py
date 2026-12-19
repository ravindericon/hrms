"""Play Store graphics from the app screenshots (test/screens/out) and the brand icon.

    flutter test --update-goldens test/screens/screenshots.dart     # refresh the app screenshots first
    ../backend/.venv/bin/python tool/store_assets.py                # -> store/

Outputs: store/icon_512.png, store/feature_graphic_1024x500.png, store/screenshots/NN_*.png (1080x1920).
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "test/screens/out"
OUT = ROOT / "store"
FONTS = ROOT / "assets/fonts"
INK, INK3, BLUE, GOLD = (20, 24, 31), (30, 38, 51), (0, 153, 230), (247, 180, 24)  # empvanta.com ink, blue, gold

SCREENS = [  # (screenshot, headline, sub-line)
    ("home", "Punch in with your face", "Geo-fenced attendance with live hours worked"),
    ("calendar", "Your month at a glance", "Present, half day, leave and holidays in colour"),
    ("apply_leave", "Apply leave in seconds", "Balances and holidays shown while you apply"),
    ("payslips", "Payslips every month", "Verify your salary before it is credited"),
    ("feed", "Celebrate together", "Birthdays, work anniversaries and announcements"),
    ("documents", "All your documents", "PAN, Aadhaar, UAN and certificates in one place"),
    ("register_1", "Join in minutes", "New employees sign up with their face"),
    ("kyc_detail", "HR approvals on the go", "Verify documents and activate new joiners"),
]


def font(weight: str, size: int):
    return ImageFont.truetype(str(FONTS / f"Inter-{weight}.ttf"), size)


def gradient(w: int, h: int) -> Image.Image:
    g = Image.new("RGB", (w, h))
    px = g.load()
    for y in range(h):
        for x in range(w):
            t = (x / w + y / h) / 2
            px[x, y] = tuple(round(a + (b - a) * t) for a, b in zip(INK, INK3))
    img = g.convert("RGBA")
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(glow)
    r = max(w, h) * 0.45
    d.ellipse([w * 0.9 - r, -r * 0.6, w * 0.9 + r, r * 1.0], fill=BLUE + (90,))
    d.ellipse([-r * 0.5, h - r * 0.6, r * 0.7, h + r * 0.6], fill=GOLD + (40,))
    return Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(max(w, h) * 0.12)))


def rounded(img: Image.Image, r: int) -> Image.Image:
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, img.width - 1, img.height - 1], radius=r, fill=255)
    out = img.convert("RGBA")
    out.putalpha(m)
    return out


def screenshot(src: Path, title: str, sub: str) -> Image.Image:
    W, H = 1080, 1920
    canvas = gradient(W, H)
    d = ImageDraw.Draw(canvas)
    d.text((W / 2, 110), title, font=font("Bold", 68), fill="white", anchor="mm")
    d.text((W / 2, 190), sub, font=font("Medium", 36), fill=(170, 178, 192), anchor="mm")
    shot = Image.open(src).convert("RGB")
    sw = 820
    sh = round(shot.height * sw / shot.width)
    shot = rounded(shot.resize((sw, sh), Image.LANCZOS), 44)
    frame = Image.new("RGBA", (sw + 28, sh + 28), (0, 0, 0, 0))
    ImageDraw.Draw(frame).rounded_rectangle([0, 0, sw + 27, sh + 27], radius=58, fill=(8, 10, 14, 255))
    frame.alpha_composite(shot, (14, 14))
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    x, y = (W - frame.width) // 2, 270
    ImageDraw.Draw(shadow).rounded_rectangle([x + 10, y + 30, x + frame.width - 10, y + frame.height + 30], radius=60,
                                             fill=(0, 0, 0, 140))
    canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(30)))
    canvas.alpha_composite(frame, (x, y))  # the phone runs off the bottom edge, like most store screenshots
    return canvas.convert("RGB")


def feature_graphic(icon: Image.Image) -> Image.Image:
    W, H = 1024, 500
    canvas = gradient(W, H)
    mark = Image.open(ROOT / "assets/branding/mark_raised_512.png").convert("RGBA").resize((150, 150), Image.LANCZOS)
    canvas.alpha_composite(mark, (64, 96))
    wm = Image.open(ROOT / "assets/branding/wordmark_dark_bg.png").convert("RGBA")
    wm = wm.resize((560, round(wm.height * 560 / wm.width)), Image.LANCZOS)
    canvas.alpha_composite(wm, (40, 280))
    home = SHOTS / "home.png"
    if home.exists():  # a slice of the home screen on the right
        s = Image.open(home).convert("RGB")
        s = s.resize((330, round(s.height * 330 / s.width)), Image.LANCZOS).crop((0, 0, 330, 560))
        canvas.alpha_composite(rounded(s, 34), (640, 70))
    return canvas.convert("RGB")


def main():
    (OUT / "screenshots").mkdir(parents=True, exist_ok=True)
    icon = Image.open(ROOT / "assets/branding/icon_1024.png").convert("RGBA")
    icon.resize((512, 512), Image.LANCZOS).convert("RGB").save(OUT / "icon_512.png", optimize=True)
    feature_graphic(icon).save(OUT / "feature_graphic_1024x500.png", optimize=True)
    for i, (name, title, sub) in enumerate(SCREENS, 1):
        src = SHOTS / f"{name}.png"
        if src.exists():
            screenshot(src, title, sub).save(OUT / "screenshots" / f"{i:02d}_{name}.png", optimize=True)
    print("store assets written to", OUT)


if __name__ == "__main__":
    main()
