#!/usr/bin/env python3
"""E-Flix 'On this Deck' carousel tile (Canvas theme style) from the covers of games on this Deck.
   deckart.py <out.webp> <fonts dir> <cover> [<cover> ...]   (needs Pillow: ~/.local/share/eflix/pylib)"""
import math, sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter

out, fonts, covs = sys.argv[1], sys.argv[2], sys.argv[3:]
S, M, R = 800, 6, 44
W = 1500
wall = Image.new('RGB', (W, W), (12, 14, 22))
cw, ch = 230, 320
i = 0
for row in range(6):
    for col in range(7):
        try:
            im = Image.open(covs[i % len(covs)]).convert('RGB')
        except Exception:
            im = Image.new('RGB', (cw, ch), (30, 34, 48))
        i += 1
        im = im.resize((cw, max(1, int(cw * im.height / im.width))))
        if im.height < ch:                       # short (wide) cover: fill the slot
            im = im.resize((int(im.width * ch / im.height), ch)).crop((0, 0, cw, ch))
        im = im.crop((0, 0, cw, ch))
        wall.paste(im, (col * (cw + 14) - 60 + (row % 2) * 120, row * (ch + 14) - 40))
wall = wall.rotate(-14, resample=Image.BICUBIC)
bg = wall.crop(((W - S) // 2 + 40, (W - S) // 2 - 40, (W + S) // 2 + 40, (W + S) // 2 - 40)).convert('RGBA')
shade = Image.new('RGBA', (S, S))
d = ImageDraw.Draw(shade)
for y in range(S):
    t = max(0, (y - 330) / 470)
    d.line([(0, y), (S, y)], fill=(6, 8, 16, int(25 + 215 * t ** 1.3)))
bg = Image.alpha_composite(bg, shade)
title = ImageFont.truetype(fonts + '/ChangaOne-Italic.ttf', 96)
sub = ImageFont.truetype(fonts + '/Gilroy-Bold.ttf', 62)
txt, ty, iw, gap = 'ON THIS DECK', 566, 84, 14
d = ImageDraw.Draw(bg)
tw = d.textlength(txt, font=title)
x0 = (S - (iw + gap + tw)) / 2
k = 4
ic = Image.new('L', (96 * k, 96 * k))
g = ImageDraw.Draw(ic)
g.rounded_rectangle((0, 18 * k, 96 * k, 74 * k), radius=20 * k, fill=255)
g.rounded_rectangle((26 * k, 26 * k, 70 * k, 58 * k), radius=3 * k, fill=0)
for a, b in ((8, 30), (76, 30)):
    g.ellipse((a * k, b * k, (a + 12) * k, (b + 12) * k), fill=0)
for a, b in ((10, 52), (78, 52)):
    g.ellipse((a * k, b * k, (a + 8) * k, (b + 8) * k), fill=0)
ic = ic.resize((iw, iw), Image.LANCZOS).transform((iw, iw), Image.AFFINE, (1, 0.18, -9, 0, 1, 0), resample=Image.BICUBIC)
sh = Image.new('RGBA', (S, S))
sd = ImageDraw.Draw(sh)
sd.text((x0 + iw + gap + 4, ty + 5), txt, font=title, fill=(0, 0, 0, 170))
sh.paste((0, 0, 0, 170), (int(x0) + 4, ty + 21), ic)
bg = Image.alpha_composite(bg, sh.filter(ImageFilter.GaussianBlur(5)))
d = ImageDraw.Draw(bg)
bg.paste((255, 255, 255, 255), (int(x0), ty + 16), ic)
d.text((x0 + iw + gap, ty), txt, font=title, fill='white')
st = 'COLLECTION'
sw = d.textlength(st, font=sub)
d.text(((S - sw) / 2 + 3, ty + 119), st, font=sub, fill=(0, 0, 0, 150))
d.text(((S - sw) / 2, ty + 116), st, font=sub, fill='white')
mask = Image.new('L', (S * 4, S * 4))
ImageDraw.Draw(mask).rounded_rectangle((M * 4, M * 4, (S - M) * 4, (S - M) * 4), radius=R * 4, fill=255)
bg.putalpha(mask.resize((S, S), Image.LANCZOS))
bg.save(out + '.tmp.webp', quality=92)
import os
os.replace(out + '.tmp.webp', out)
