#!/usr/bin/env python3
"""plot.py (taken from the PLCnext Engineer skill's pidtune example; legend unit added). A trend picture with Pillow only: PV and set value (left axis, % of span), output (right axis, %), one or more
panels side by side. plot(path, panels) with panels = [{"title": str, "t": [...], "pv": [...], "sp": [...],
"out": [...], "note": str}]."""
from PIL import Image, ImageDraw, ImageFont

W, H, M = 620, 380, 56
COL = {"pv": (31, 95, 208), "sp": (30, 142, 62), "out": (242, 157, 12)}


def font(size):
    for f in ("/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def panel(d, x0, p, ylo, yhi, olo=0.0, ohi=100.0):
    f12, f15 = font(12), font(15)
    L, R, T, B = x0 + M, x0 + W - M, 40, H - 46
    d.rectangle([L, T, R, B], outline=(200, 205, 210), fill=(255, 255, 255))
    t = p["t"]
    t0, t1 = t[0], max(t[-1], t[0] + 1)

    def X(v):
        return L + (v - t0) / (t1 - t0) * (R - L)

    def Y(v, lo, hi):
        return B - (min(max(v, lo), hi) - lo) / (hi - lo) * (B - T)
    for i in range(6):
        yv = ylo + (yhi - ylo) * i / 5
        y = Y(yv, ylo, yhi)
        d.line([L, y, R, y], fill=(235, 237, 240))
        d.text((L - 8, y), "%g" % round(yv, 1), font=f12, fill=(80, 84, 90), anchor="rm")
        ov = olo + (ohi - olo) * i / 5
        d.text((R + 8, Y(ov, olo, ohi)), "%g" % round(ov, 1), font=f12, fill=COL["out"], anchor="lm")
    step = 60 if (t1 - t0) <= 900 else 300
    k = 0
    while t0 + k <= t1:                              # seconds from the first sample
        d.line([X(t0 + k), B, X(t0 + k), B + 4], fill=(120, 120, 120))
        d.text((X(t0 + k), B + 6), "%d" % k, font=f12, fill=(80, 84, 90), anchor="ma")
        k += step
    d.text(((L + R) / 2, B + 22), "s", font=f12, fill=(80, 84, 90), anchor="ma")
    for key, lo, hi in (("out", olo, ohi), ("sp", ylo, yhi), ("pv", ylo, yhi)):
        pts = [(X(a), Y(b, lo, hi)) for a, b in zip(t, p[key])]
        if len(pts) > 1:
            d.line(pts, fill=COL[key], width=2)
    d.text((x0 + 14, 10), p["title"], font=f15, fill=(43, 47, 51))
    if p.get("note"):
        d.text((L + 8, T + 6), p["note"], font=f12, fill=(43, 47, 51))
    lx = L + 8
    u = p.get("unit", "%")
    for key, lab in (("pv", "PV " + u), ("sp", "set value " + u), ("out", "output % (right)")):
        d.line([lx, B - 14, lx + 18, B - 14], fill=COL[key], width=3)
        d.text((lx + 22, B - 14), lab, font=f12, fill=(43, 47, 51), anchor="lm")
        lx += 120


def plot(path, panels, ylo=None, yhi=None):
    img = Image.new("RGB", (W * len(panels), H), (243, 244, 246))
    d = ImageDraw.Draw(img)
    allv = [v for p in panels for k in ("pv", "sp") for v in p[k]]
    lo = ylo if ylo is not None else min(allv) - 1
    hi = yhi if yhi is not None else max(allv) + 1
    for i, p in enumerate(panels):
        panel(d, i * W, p, lo, hi)
    img.save(path)
    return path
