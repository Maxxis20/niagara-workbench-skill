#!/usr/bin/env python3
"""pxrender.py - a rough offline picture of a Niagara Px page (PIL), close enough to judge a layout before it goes to
the station: cards, shapes, labels, bound values as placeholder text, buttons, bars, the state a set of sample values
gives (fills, texts and visibility that follow a boolean).

  pxrender.py OUTDIR page.px [page.px ...] [--samples samples.json]

  import pxrender; pxrender.render('px/Site.px', 'px/preview/Site.png', samples={'slot:IO/Snowing': True, ...})

samples: {ord: value}. An ord bound with '/out' is looked up with and without it. A boolean drives the
IBooleanToSimple converters (fill, stroke, background, foreground, text, visible); a number or string is the text of
an ObjectToString (the renderer does not know the units: give the sample as the station would show it, '-6.0 °C').
Ords not in samples: booleans false, texts a guess from the point name ('12.3').
Not drawn like the viewer: fonts (Arial for Java's SansSerif), the button bevel, charts (a grey box), pictures
(a dashed box). Text is clipped to its widget box, as the viewer does: a cut-off text shows cut off here too.
"""
import json
import os
import sys
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont

SS = 2                                    # supersampling factor
FONT_DIR = '/System/Library/Fonts/Supplemental'
_fonts = {}


def font(spec):
    try:
        size = float(spec.split('pt')[0].split()[-1])
        bold = 'bold' in spec
    except Exception:
        size, bold = 11.0, False
    key = (size, bold)
    if key not in _fonts:
        try:
            _fonts[key] = ImageFont.truetype(os.path.join(FONT_DIR, 'Arial Bold.ttf' if bold else 'Arial.ttf'),
                                             int(round(size * 1.05 * SS)))
        except Exception:
            _fonts[key] = ImageFont.load_default()
    return _fonts[key]


def colour(c):
    if not c or c == 'null':
        return None
    return c


def guess(ordv):
    """Placeholder text for a bound value the samples do not give."""
    n = ordv.split('/')[-1].lower()
    for k, t in (('_text', 'TEXT'), ('_kw', '3.2 kW'), ('kwh', '12.4 kWh'), ('_pct', '40 %'), ('_min', '25 min'),
                 ('_h', '7.00 hr'), ('_s', '30 s'), ('_t', '21.0 °C'), ('_c', '-2.0 °C'), ('ppm', '12.00'),
                 ('_a', '4.20 A'), ('_i', '4.20 A'), ('rh', '48.0'), ('level', '100 %')):
        if n.endswith(k):
            return t
    return '12.3'


class State:
    def __init__(self, samples):
        self.s = samples or {}

    def get(self, ordv, default=None):
        for k in (ordv, ordv[:-4] if ordv.endswith('/out') else ordv + '/out'):
            if k in self.s:
                return self.s[k]
        return default

    def bool(self, ordv):
        return bool(self.get(ordv, False))


def converters(e, st):
    """{property: value} that the bindings of element e give for the sample state."""
    out = {}
    for b in e:
        o = b.get('ord')
        if o is None:
            continue
        for c in b:
            if c.tag == 'IBooleanToSimple':
                v = c.find("*[@name='%s']" % ('trueValue' if st.bool(o) else 'falseValue'))
                if v is not None:
                    out[c.get('name')] = v.get('value')
            elif c.tag == 'ObjectToString':
                v = st.get(o)
                out['text'] = str(v) if v is not None and not isinstance(v, bool) else guess(o)
            elif c.tag == 'INumericToNumber':
                v = st.get(o)
                try:
                    out['value'] = float(str(v).split()[0])
                except Exception:
                    out['value'] = None
    return out


def floats(s):
    return [float(v) for v in s.replace(',', ' ').split()]


def render(src, dst, samples=None):
    st = State(samples)
    root = ET.parse(src).getroot()
    cp = root.find('.//CanvasPane')
    w, h = [int(float(v)) for v in cp.get('viewSize').split(',')]
    im = Image.new('RGB', (w * SS, h * SS), cp.get('background') or '#f2f4f7')
    d = ImageDraw.Draw(im)
    S = lambda v: v * SS                                                    # noqa: E731

    def text_in_box(x, y, bw, bh, txt, f, fg, halign):
        if not txt:
            return
        layer = Image.new('RGBA', (max(1, int(S(bw))), max(1, int(S(bh)))), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        tw = ld.textlength(txt, font=f)
        asc, desc = f.getmetrics()
        tx = (S(bw) - tw) / 2 if halign == 'center' else (S(bw) - tw - S(2) if halign == 'right' else S(1))
        ty = (S(bh) - (asc + desc)) / 2
        ld.text((tx, ty), txt, fill=fg, font=f)
        im.paste(layer, (int(S(x)), int(S(y))), layer)

    for e in cp:
        t = e.tag
        cv = converters(e, st)
        if cv.get('visible') == 'false':
            continue
        fill = colour(cv.get('fill', e.get('fill')))
        stroke = colour(cv.get('stroke', e.get('stroke')))
        try:
            pen = max(1, int(round(float((e.get('pen') or '1').split()[0]) * SS)))
        except ValueError:
            pen = SS
        g = e.get('geom') or ''
        if t in ('Rect', 'Ellipse'):
            x, y, ww, hh = floats(g)
            box = [S(x), S(y), S(x + ww), S(y + hh)]
            (d.rectangle if t == 'Rect' else d.ellipse)(box, fill=fill, outline=stroke, width=pen if stroke else 0)
        elif t == 'Line':
            x1, y1, x2, y2 = floats(g)
            d.line([S(x1), S(y1), S(x2), S(y2)], fill=stroke or '#203040', width=pen)
        elif t == 'Polygon':
            v = floats(g)
            pts = [(S(v[i]), S(v[i + 1])) for i in range(0, len(v) - 1, 2)]
            d.polygon(pts, fill=fill, outline=stroke, width=pen if stroke else 0)
        elif t == 'Path':
            pts = [tuple(S(float(c)) for c in q[1:].split(',')) for q in g.split()]
            d.line(pts, fill=stroke or '#203040', width=pen, joint='curve')
            r = pen / 2.0
            for px, py in (pts[0], pts[-1]):
                d.ellipse([px - r, py - r, px + r, py + r], fill=stroke or '#203040')
        elif t in ('Label', 'BoundLabel', 'ImageButton', 'Bargraph', 'WebWidget', 'Picture'):
            x, y, ww, hh = floats(e.get('layout'))
            box = [S(x), S(y), S(x + ww) - 1, S(y + hh) - 1]
            if t == 'Bargraph':
                bg = colour(e.get('background'))
                if bg:
                    d.rectangle(box, fill=bg)
                lo, hi = float(e.get('min', 0)), float(e.get('max', 100))
                v = cv.get('value')
                frac = 0.45 if v is None else max(0.0, min(1.0, (v - lo) / (hi - lo or 1)))
                fc = colour(e.get('fill'))
                if fc and frac > 0:
                    if e.get('orientation') == 'vertical':
                        d.rectangle([box[0], box[3] - (box[3] - box[1]) * frac, box[2], box[3]], fill=fc)
                    else:
                        d.rectangle([box[0], box[1], box[0] + (box[2] - box[0]) * frac, box[3]], fill=fc)
                d.rectangle(box, outline='#8a9096', width=1)
                continue
            if t == 'WebWidget':
                d.rectangle(box, fill='#ffffff', outline='#9aa0a6', width=SS)
                text_in_box(x, y, ww, 20, 'chart', font('10.0pt'), '#6b7178', 'center')
                continue
            if t == 'Picture' or (t == 'BoundLabel' and e.get('image')):
                d.rectangle(box, outline='#9aa0a6', width=1)
                continue
            if t == 'ImageButton':
                d.rectangle(box, fill='#e3e4e6', outline='#8f959b', width=SS)
                d.line([box[0] + SS, box[1] + SS, box[2] - SS, box[1] + SS], fill='#f7f7f8', width=SS)
                d.line([box[0] + SS, box[3] - SS, box[2] - SS, box[3] - SS], fill='#b9bdc1', width=SS)
            bg = colour(cv.get('background', e.get('background')))
            if bg and t != 'ImageButton':
                d.rectangle(box, fill=bg)
            txt = cv.get('text', e.get('text'))
            f = font(e.get('font') or ('bold 11.0pt' if t == 'ImageButton' else '11.0pt'))
            if t == 'ImageButton' and not e.get('font'):
                f = font('bold 11.0pt')
            fg = colour(cv.get('foreground', e.get('foreground'))) or '#203040'
            halign = 'center' if t == 'ImageButton' else (e.get('halign') or 'left')
            text_in_box(x, y, ww, hh, txt, f, fg, halign)
    im = im.resize((w, h), Image.LANCZOS)
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    im.save(dst)
    return dst


def side_by_side(paths, dst, gap=16, scale=0.5, labels=None, bg='#d0d4d8'):
    """One picture of several previews next to each other (scaled), each with its label above it."""
    ims = [Image.open(p) for p in paths]
    ims = [i.resize((int(i.width * scale), int(i.height * scale)), Image.LANCZOS) for i in ims]
    head = 30
    out = Image.new('RGB', (sum(i.width for i in ims) + gap * (len(ims) + 1), max(i.height for i in ims) + head + gap),
                    bg)
    d = ImageDraw.Draw(out)
    f = ImageFont.truetype(os.path.join(FONT_DIR, 'Arial Bold.ttf'), 18)
    x = gap
    for i, im in enumerate(ims):
        d.text((x, 6), (labels or [os.path.basename(p) for p in paths])[i], fill='#203040', font=f)
        out.paste(im, (x, head))
        x += im.width + gap
    out.save(dst)
    return dst


def main(argv):
    samples = None
    if '--samples' in argv:
        i = argv.index('--samples')
        samples = json.load(open(argv[i + 1]))
        argv = argv[:i] + argv[i + 2:]
    if len(argv) < 2:
        sys.stdout.write(__doc__)
        return 2
    for s in argv[1:]:
        print(render(s, os.path.join(argv[0], os.path.basename(s).replace('.px', '.png')), samples))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
