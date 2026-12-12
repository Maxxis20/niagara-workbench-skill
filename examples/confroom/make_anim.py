#!/usr/bin/env python3
"""make_anim.py - animated GIFs for the floor plan, drawn with PIL.

Method and traps: the skill's reference/px.md, "Motion": every GIF at the exact size it is shown
(Picture scale="none"), one shared palette with a transparent key colour and disposal=2, seamless loops (marks shift
a whole period over the frames), blinking as 10 frames of 100 ms with each frame differing by one pixel (PIL merges
identical frames). A boolean swaps the running GIF and a still one (npx symbol()).

  duct(...)     air marks drifting along a duct strip, horizontal or vertical
  pulse(...)    the person figure pulsing green (occupied) / still grey
  wave(...)     a small heating (red) or cooling (blue) wave drifting sideways
  frame(...)    a red outline blinking around a room in alarm (transparent inside)

Used by make_hmi.py; the files go to anim/ and into the station as px/confroom/<name>.gif (apply.sh).
"""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'anim')
PREFIX = 'file:^px/confroom/'
MADE = []
KEY = (255, 0, 255)                     # becomes transparent
SS = 4


def _save(name, frames, ms):
    os.makedirs(OUT, exist_ok=True)
    base = Image.new('RGB', (frames[0].width * len(frames), frames[0].height), KEY)
    for i, f in enumerate(frames):
        base.paste(f.convert('RGB'), (i * f.width, 0))
    pq = base.quantize(colors=64, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    qs = [f.convert('RGB').quantize(palette=pq, dither=Image.Dither.NONE) for f in frames]
    pal = pq.getpalette()
    dist = [sum((pal[3 * i + k] - KEY[k]) ** 2 for k in range(3)) for i in range(len(pal) // 3)]
    kw = {'transparency': dist.index(min(dist))}
    path = os.path.join(OUT, name + '.gif')
    if len(qs) == 1:
        qs[0].save(path, **kw)
    else:
        qs[0].save(path, save_all=True, append_images=qs[1:], duration=ms, loop=0, disposal=2, optimize=False, **kw)
    if name + '.gif' not in MADE:
        MADE.append(name + '.gif')
    return PREFIX + name + '.gif'


def _ten(frames):
    """Each frame differs by one pixel of its outline (else PIL merges identical frames, adding their durations)."""
    out = []
    for i, f in enumerate(frames):
        g = f.copy()
        x, y = 6 + 2 * i, 1
        g.putpixel((x, y), tuple(int(v * 0.8) for v in g.getpixel((x, y))[:3]))
        out.append(g)
    return out


def duct(name, w, h, colour, direction, n=8, ms=100):
    """Marks drifting along a strip w x h; direction right | left | down | up; n frames of ms over one 24 px period
    (n=8: 3 px a frame, 30 px/s; n=24: 1 px a frame, 10 px/s). Returns (running, still)."""
    period = 24
    vertical = direction in ('down', 'up')
    sign = 1 if direction in ('right', 'down') else -1
    frames = []
    for k in range(n):
        im = Image.new('RGB', (w, h), KEY)
        d = ImageDraw.Draw(im)
        shift = sign * k * period // n
        length, across = (h, w) if vertical else (w, h)
        for (c, off) in ((across * 0.3, 0), (across * 0.7, period // 2)):
            for a0 in range(-period * 2, length + period, period):
                a = a0 + off + shift
                if vertical:
                    d.rectangle([c - 1, a, c + 1, a + 7], fill=colour)
                else:
                    d.rectangle([a, c - 1, a + 7, c + 1], fill=colour)
        frames.append(im)
    return _save(name, frames, ms), _save(name + '_off', [Image.new('RGB', (w, h), KEY)], 100)


def _person(w, h, fill, edge):
    S = SS
    im = Image.new('RGB', (w * S, h * S), KEY)
    d = ImageDraw.Draw(im)
    cx = w * S / 2
    d.ellipse([cx - 5 * S, 1 * S, cx + 5 * S, 11 * S], fill=fill, outline=edge, width=S)
    d.polygon([(cx - 9 * S, (h - 1) * S), (cx - 9 * S, 18 * S), (cx - 5 * S, 14 * S), (cx + 5 * S, 14 * S),
               (cx + 9 * S, 18 * S), (cx + 9 * S, (h - 1) * S)], fill=fill, outline=edge)
    small = im.resize((w, h), Image.NEAREST)
    return small


def pulse(name, w, h, light, dark, still, edge):
    """The person figure: green, brightening and darkening over 1 s while occupied; grey and still while not."""
    cols = []
    for i in range(10):
        t = abs(i - 5) / 5.0                      # 1 .. 0 .. 1
        cols.append(tuple(int(dark[k] + (light[k] - dark[k]) * t) for k in range(3)))
    on = _save(name, [_person(w, h, c, edge) for c in cols], 100)      # every frame a different green
    return on, _save(name + '_off', [_person(w, h, still, edge)], 100)


def _hex(c):
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def wave(name, w, h, colour):
    """A small sine wave drifting right (heat / cold from a radiator): 8 frames, period 12 px."""
    import math
    period, n = 12, 8
    frames = []
    for k in range(n):
        im = Image.new('RGB', (w, h), KEY)
        d = ImageDraw.Draw(im)
        pts = [(x, h / 2 + (h / 2 - 2) * math.sin(2 * math.pi * (x - k * period / n) / period)) for x in range(w)]
        d.line(pts, fill=colour, width=2)
        frames.append(im)
    return _save(name, frames, 100), _save(name + '_off', [Image.new('RGB', (w, h), KEY)], 100)


def frame(name, w, h, colour, off_colour, pen=4):
    """A rectangle outline w x h blinking 0.5 s red, 0.5 s grey (transparent inside); still: transparent."""
    def rect(c):
        im = Image.new('RGB', (w, h), KEY)
        ImageDraw.Draw(im).rectangle([0, 0, w - 1, h - 1], outline=c, width=pen)
        return im
    on = _save(name, _ten([rect(_hex(colour))] * 5 + [rect(_hex(off_colour))] * 5), 100)
    return on, _save(name + '_off', [Image.new('RGB', (w, h), KEY)], 100)


def damper(name, w, h, along, open_fill, shut_fill, edge):
    """A VAV damper: a box across the duct with a blade line. along = 'v' (vertical
    duct) or 'h'. <name>_open: blade along the duct, green; <name>_shut: blade across, grey. One frame each."""
    def pic(fill, blade_along):
        im = Image.new('RGB', (w * SS, h * SS), KEY)
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, w * SS - 1, h * SS - 1], fill=_hex(fill), outline=_hex(edge), width=SS)
        cx, cy = w * SS / 2, h * SS / 2
        vert = (along == 'v') == blade_along               # blade drawn vertically?
        if vert:
            d.line([(cx, 2 * SS), (cx, h * SS - 2 * SS)], fill=_hex(edge), width=2 * SS)
        else:
            d.line([(2 * SS, cy), (w * SS - 2 * SS, cy)], fill=_hex(edge), width=2 * SS)
        d.ellipse([cx - 2 * SS, cy - 2 * SS, cx + 2 * SS, cy + 2 * SS], fill=_hex(edge))
        return im.resize((w, h), Image.LANCZOS)
    return _save(name + '_open', [pic(open_fill, True)], 100), _save(name + '_shut', [pic(shut_fill, False)], 100)
