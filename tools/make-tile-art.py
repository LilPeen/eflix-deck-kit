#!/usr/bin/env python3
"""Render the Steam library art for the 'E-Flix Play' and 'Moonlight' tiles (art/play, art/moonlight).
   make-tile-art.py <fonts dir> [<out art dir>]      (needs Pillow)
Fonts dir must hold BebasNeue.ttf and Inter.ttf (variable), both SIL OFL. The E-FLIX wordmark is cut from
art/games/games_logo.png; the Moonlight mark is drawn from moonlight-stream's moonlight.svg geometry (GPLv3).
Output per tile: <name>_p.png 600x900, <name>_w.png 920x430, <name>_hero.png 1920x620, <name>_logo.png, <name>_icon.png 256."""
import math, os, random, sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

FONTS = sys.argv[1]
KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(KIT, 'art')
PINK, CYAN = (255, 45, 85), (40, 225, 255)


def font(name, size, weight=None):
    f = ImageFont.truetype(os.path.join(FONTS, name), size)
    if weight:
        try:
            f.set_variation_by_axes([min(32, max(14, size // 4)), weight])
        except Exception:
            pass
    return f


def blank(w, h, c=(0, 0, 0, 0)):
    return Image.new('RGBA', (w, h), c)


# ---------------- neon ----------------
def ring(mask, width):
    """Outline 'tube' of a filled mask."""
    k = max(3, width | 1)
    return ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(k)), mask.filter(ImageFilter.MinFilter(k)))


def neon(mask, color, tube=7, glow=1.0):
    """Mask (L, white = shape outline or tube) -> RGBA neon light: wide glow, tube in colour, hot core."""
    w, h = mask.size
    out = blank(w, h)
    for rad, a in ((tube * 9, 0.55), (tube * 3.5, 0.75), (tube * 1.2, 0.9)):
        g = mask.filter(ImageFilter.GaussianBlur(rad)).point(lambda v, a=a: min(255, int(v * a * glow * 2.2)))
        out.alpha_composite(Image.merge('RGBA', (*[Image.new('L', (w, h), c) for c in color], g)))
    out.alpha_composite(Image.merge('RGBA', (*[Image.new('L', (w, h), c) for c in color], mask)))
    core = mask.filter(ImageFilter.MinFilter(3)) if tube >= 6 else mask
    hot = tuple(int(c + (255 - c) * 0.72) for c in color)
    out.alpha_composite(Image.merge('RGBA', (*[Image.new('L', (w, h), c) for c in hot],
                                             core.point(lambda v: int(v * 0.85)))))
    return out


def text_mask(txt, f, pad=60, spacing=0):
    d = ImageDraw.Draw(Image.new('L', (1, 1)))
    if spacing:
        widths = [d.textlength(ch, font=f) for ch in txt]
        tw = int(sum(widths) + spacing * (len(txt) - 1))
    else:
        tw = int(d.textlength(txt, font=f))
    asc, desc = f.getmetrics()
    m = Image.new('L', (tw + 2 * pad, asc + desc + 2 * pad))
    dd = ImageDraw.Draw(m)
    if spacing:
        x = pad
        for ch, cw in zip(txt, widths):
            dd.text((x, pad), ch, font=f, fill=255); x += cw + spacing
    else:
        dd.text((pad, pad), txt, font=f, fill=255)
    return m.crop(m.getbbox()[:2] + m.getbbox()[2:]) if False else m


def neon_text(txt, size, color, tube=None, spacing=0):
    f = font('BebasNeue.ttf', size)
    m = text_mask(txt, f, pad=size // 2, spacing=spacing)
    t = tube or max(3, size // 26)
    return trim(neon(ring(m, t), color, tube=t), size // 3)


def trim(im, pad=0):
    bb = im.split()[3].point(lambda v: 255 if v > 6 else 0).getbbox()
    if not bb:
        return im
    return im.crop((max(0, bb[0] - pad), max(0, bb[1] - pad), min(im.width, bb[2] + pad), min(im.height, bb[3] + pad)))


def fit(im, w=None, h=None):
    s = min(w / im.width if w else 9e9, h / im.height if h else 9e9)
    return im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.LANCZOS)


def eflix_word():
    """Pink neon E-FLIX, cut from the E-Flix Games logo (same lettering as every E-Flix tile)."""
    g = Image.open(os.path.join(KIT, 'art/games/games_logo.png')).convert('RGBA')
    c = g.crop((170, 0, 815, 228))
    fade = Image.new('L', c.size, 255)
    d = ImageDraw.Draw(fade)
    for y in range(c.height):
        d.line([(0, y), (c.width, y)], fill=int(255 * min(1, max(0, (c.height - y) / 50))))
    r, g_, b, a = c.split()
    pinkness = ImageChops.subtract(r, b).point(lambda v: min(255, v * 3))   # drop GAMES' cyan glow
    c.putalpha(ImageChops.multiply(ImageChops.multiply(a, fade), pinkness))
    return trim(c, 10)


def paste_c(base, im, cx, cy):
    base.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))


def reflect(base, im, x, y, strength=0.35):
    """Floor reflection under an emblem placed at (x, y)."""
    r = im.transpose(Image.FLIP_TOP_BOTTOM).filter(ImageFilter.GaussianBlur(4))
    fade = Image.new('L', r.size)
    d = ImageDraw.Draw(fade)
    for yy in range(r.height):
        d.line([(0, yy), (r.width, yy)], fill=int(255 * strength * max(0, 1 - yy / (r.height * 0.55))))
    r.putalpha(ImageChops.multiply(r.split()[3], fade))
    base.alpha_composite(r, (int(x), int(y + im.height - im.height * 0.08)))


# ---------------- E-Flix Play ----------------
def play_emblem(size):
    """Neon play button: pink ring, cyan play triangle, a few pixel 'sparks' (retro + play)."""
    S = size * 2
    ringm = Image.new('L', (S, S))
    d = ImageDraw.Draw(ringm)
    pad = S * 0.16
    d.ellipse((pad, pad, S - pad, S - pad), fill=255)
    tube = max(4, S // 70)
    r = ring(ringm, tube)
    tri = Image.new('L', (S, S))
    td = ImageDraw.Draw(tri)
    cx, cy, rr = S * 0.535, S * 0.5, S * 0.2
    pts = [(cx + rr * math.cos(math.radians(a)), cy + rr * math.sin(math.radians(a))) for a in (0, 120, 240)]
    td.polygon(pts, fill=255)
    tri = tri.filter(ImageFilter.GaussianBlur(S / 160)).point(lambda v: 255 if v > 128 else 0)
    out = blank(S, S)
    out.alpha_composite(neon(r, PINK, tube=tube))
    out.alpha_composite(neon(ring(tri, tube), CYAN, tube=tube))
    # inner faint fill so the triangle reads at icon size
    fill = Image.merge('RGBA', (*[Image.new('L', (S, S), c) for c in CYAN], tri.point(lambda v: v // 7)))
    out.alpha_composite(fill)
    return out.resize((size, size), Image.LANCZOS)


def dark_bg(w, h, tint=True, seed=1):
    bg = blank(w, h, (4, 4, 8, 255))
    if tint:
        haze = blank(w, h)
        d = ImageDraw.Draw(haze)
        d.ellipse((-w * 0.3, h * 0.55, w * 0.55, h * 1.5), fill=PINK + (60,))
        d.ellipse((w * 0.45, h * 0.6, w * 1.3, h * 1.6), fill=CYAN + (45,))
        bg.alpha_composite(haze.filter(ImageFilter.GaussianBlur(max(w, h) / 6)))
    # fine grain like the other E-Flix art
    rnd = random.Random(seed)
    g = Image.new('L', (w, h))
    px = g.load()
    for _ in range(w * h // 60):
        px[rnd.randrange(w), rnd.randrange(h)] = rnd.randrange(10, 40)
    bg.alpha_composite(Image.merge('RGBA', (g, g, g, g.point(lambda v: v * 2))))
    return bg


def floor(base, y):
    w, h = base.size
    f = blank(w, h)
    d = ImageDraw.Draw(f)
    for yy in range(int(y), h):
        d.line([(0, yy), (w, yy)], fill=(14, 14, 22, int(170 * min(1, (yy - y) / 40))))
    base.alpha_composite(f)


def make_play(out):
    os.makedirs(out, exist_ok=True)
    word = eflix_word()
    play = neon_text('PLAY', 300, CYAN, spacing=10)

    # logo: E-FLIX over PLAY (transparent)
    pw = fit(play, w=900)
    ew = fit(word, w=int(pw.width * 0.8))
    ov = int(pw.height * 0.22)
    logo = blank(max(pw.width, ew.width) + 40, ew.height + pw.height - ov)
    paste_c(logo, pw, logo.width / 2, ew.height - ov + pw.height / 2)
    paste_c(logo, ew, logo.width / 2, ew.height / 2)
    logo = trim(logo, 6)
    logo.save(os.path.join(out, 'play_logo.png'))

    # capsule 600x900
    p = dark_bg(600, 900, seed=2)
    floor(p, 560)
    em = play_emblem(430)
    reflect(p, em, 300 - 215, 130, 0.3)
    paste_c(p, em, 300, 130 + 215)
    paste_c(p, fit(logo, w=440), 300, 735)
    p.convert('RGB').save(os.path.join(out, 'play_p.png'))

    # wide 920x430
    w = dark_bg(920, 430, seed=3)
    floor(w, 345)
    em = play_emblem(330)
    reflect(w, em, 690 - 165, 30, 0.3)
    paste_c(w, em, 690, 30 + 165)
    paste_c(w, fit(logo, w=440, h=300), 270, 215)
    w.convert('RGB').save(os.path.join(out, 'play_w.png'))

    # hero 1920x620 (no text: Steam lays the logo over its left side)
    hro = dark_bg(1920, 620, seed=4)
    floor(hro, 500)
    em = play_emblem(520)
    reflect(hro, em, 1500 - 260, 0, 0.32)
    paste_c(hro, em, 1500, 260)
    hro.convert('RGB').save(os.path.join(out, 'play_hero.png'))

    # icon 256 (black, emblem)
    ic = blank(256, 256, (6, 6, 10, 255))
    paste_c(ic, play_emblem(300), 128, 128)
    ic.convert('RGB').save(os.path.join(out, 'play_icon.png'))


# ---------------- Moonlight ----------------
ML_GREY, ML_WHITE = (86, 92, 100), (255, 255, 255)


def moon_mark(size, ring_col=ML_GREY, spoke_col=ML_GREY, outer=True):
    """moonlight.svg: grey disc r128, white disc r96, 8 spokes 8 wide (viewBox 256), supersampled."""
    k = 4
    S = size * k
    s = S / 256
    im = blank(S, S)
    d = ImageDraw.Draw(im)
    if outer:
        d.ellipse((0, 0, S - 1, S - 1), fill=ring_col + (255,))
    d.ellipse((32 * s, 32 * s, 224 * s, 224 * s), fill=ML_WHITE + (255,))
    path = [(137.66, 132), (224, 132), (224, 124), (137.66, 124), (198.71, 62.95), (193.05, 57.29), (132, 118.34),
            (132, 32), (124, 32), (124, 118.34), (62.95, 57.29), (57.29, 62.95), (118.34, 124), (32, 124), (32, 132),
            (118.34, 132), (57.29, 193.05), (62.95, 198.71), (124, 137.66), (124, 224), (132, 224), (132, 137.66),
            (193.05, 198.71), (198.71, 193.05), (137.66, 132)]
    d.polygon([(x * s, y * s) for x, y in path], fill=spoke_col + (255,))
    return im.resize((size, size), Image.LANCZOS)


def night_bg(w, h, seed=7, moon=None):
    """Deep blue night sky, stars, soft glow around where the mark sits."""
    bg = blank(w, h)
    d = ImageDraw.Draw(bg)
    top, bot = (6, 10, 26), (24, 36, 66)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bot)) + (255,))
    rnd = random.Random(seed)
    stars = blank(w, h)
    sd = ImageDraw.Draw(stars)
    for _ in range(int(w * h / 2600)):
        x, y = rnd.random() * w, rnd.random() * h
        r = rnd.choice((0.6, 0.8, 1.0, 1.0, 1.4, 1.9))
        a = rnd.randrange(70, 230)
        sd.ellipse((x - r, y - r, x + r, y + r), fill=(220, 230, 255, a))
    bg.alpha_composite(stars.filter(ImageFilter.GaussianBlur(0.4)))
    bg.alpha_composite(stars.filter(ImageFilter.GaussianBlur(2.5)))
    if moon:
        cx, cy, r = moon
        glow = blank(w, h)
        gd = ImageDraw.Draw(glow)
        gd.ellipse((cx - r * 1.5, cy - r * 1.5, cx + r * 1.5, cy + r * 1.5), fill=(150, 185, 255, 90))
        bg.alpha_composite(glow.filter(ImageFilter.GaussianBlur(r * 0.7)))
    # low hills silhouette for depth
    hills = blank(w, h)
    hd = ImageDraw.Draw(hills)
    pts = [(0, h)]
    for i in range(0, w + 40, 40):
        pts.append((i, h * 0.86 - 22 * math.sin(i / w * 5.1 + seed) - 14 * math.sin(i / w * 13 + seed * 2)))
    pts.append((w, h))
    hd.polygon(pts, fill=(5, 8, 18, 255))
    bg.alpha_composite(hills)
    return bg


def shadow(im, r=18, a=150):
    sh = Image.merge('RGBA', (*[Image.new('L', im.size, 0)] * 3, im.split()[3].point(lambda v: v * a // 255)))
    pad = r * 3
    big = blank(im.width + 2 * pad, im.height + 2 * pad)
    big.alpha_composite(sh.filter(ImageFilter.GaussianBlur(0)), (pad, pad + r // 2))
    big = big.filter(ImageFilter.GaussianBlur(r))
    big.alpha_composite(im, (pad, pad))
    return big


def wordmark(txt, size, weight=300, color=(255, 255, 255)):
    f = font('Inter.ttf', size, weight)
    d = ImageDraw.Draw(Image.new('L', (1, 1)))
    tw = int(d.textlength(txt, font=f))
    asc, desc = f.getmetrics()
    m = blank(tw + 20, asc + desc + 20)
    ImageDraw.Draw(m).text((10, 10), txt, font=f, fill=color + (255,))
    return trim(m, 2)


def make_moonlight(out):
    os.makedirs(out, exist_ok=True)
    name = wordmark('Moonlight', 200, 300)
    sub = wordmark('GAME STREAMING', 60, 500, (175, 195, 230))

    # logo: mark + wordmark (transparent)
    mk = moon_mark(260)
    nm = fit(name, h=150)
    logo = blank(mk.width + 50 + nm.width, 280)
    logo.alpha_composite(mk, (0, 10))
    logo.alpha_composite(nm, (mk.width + 50, 140 - nm.height // 2 + 6))
    logo = shadow(trim(logo, 4), 10, 120)
    logo.save(os.path.join(out, 'moonlight_logo.png'))

    # capsule 600x900
    p = night_bg(600, 900, 11, moon=(300, 330, 190))
    paste_c(p, shadow(moon_mark(380), 22, 170), 300, 330)
    paste_c(p, fit(name, w=430), 300, 640)
    paste_c(p, fit(sub, w=300), 300, 722)
    p.convert('RGB').save(os.path.join(out, 'moonlight_p.png'))

    # wide 920x430
    w = night_bg(920, 430, 12, moon=(215, 200, 140))
    paste_c(w, shadow(moon_mark(270), 18, 170), 215, 200)
    nm = fit(name, w=470)
    paste_c(w, nm, 630, 180)
    paste_c(w, fit(sub, w=330), 630, 180 + nm.height / 2 + 42)
    w.convert('RGB').save(os.path.join(out, 'moonlight_w.png'))

    # hero 1920x620
    hro = night_bg(1920, 620, 13, moon=(1480, 290, 230))
    paste_c(hro, shadow(moon_mark(440), 26, 170), 1480, 290)
    hro.convert('RGB').save(os.path.join(out, 'moonlight_hero.png'))

    # icon 256: the official round mark on transparency
    moon_mark(256).save(os.path.join(out, 'moonlight_icon.png'))


if __name__ == '__main__':
    make_play(os.path.join(OUT, 'play'))
    make_moonlight(os.path.join(OUT, 'moonlight'))
    print('ok', OUT)
