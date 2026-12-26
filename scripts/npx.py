#!/usr/bin/env python3
"""npx.py - write Niagara 4 Px graphics (operator pages) from text, without the Px editor.

Python 3 standard library only. A Px file is XML:

  <px version="1.0" media="workbench:WbPxMedia">
    <import> <module name="baja"/> <module name="bajaui"/> <module name="converters"/> <module name="gx"/>
             <module name="kitPx"/> </import>                    element names are type names of these modules
    <content>
      <ScrollPane>
        <CanvasPane name="content" viewSize="1000.0,800.0" background="#f2f4f7">
          <Label layout="x,y,w,h" text=".." font="bold 14.0pt SansSerif" foreground="#203040" halign="left"/>
          <Rect|Ellipse geom="x,y,w,h" fill=".." stroke=".." pen="2.0"/>      shapes: geometry in canvas units
          <Line geom="x1,y1 x2,y2" stroke=".." pen="6.0"/>   <Polygon geom="x,y x,y x,y " fill=".."/>
          <Path geom="M x,y L x,y L x,y" stroke=".." pen="6.0 capRound"/>
          <BoundLabel layout=".."> <BoundLabelBinding ord="slot:Folder/Point" statusEffect="none">
              <ObjectToString name="text" format="%out.value%"/> </BoundLabelBinding> </BoundLabel>
          <ImageButton layout=".." text="Trip"> <ActionBinding ord="slot:Folder/Point/set"
              widgetEvent="actionPerformed"> <Boolean name="actionArg" value="true"/> </ActionBinding> </ImageButton>

A widget property is animated by a binding child (BoundLabelBinding on a BoundLabel, ValueBinding on anything)
that holds one converter per property, named after the property: ObjectToString name="text",
IBooleanToSimple name="fill|background|text" with a trueValue and a falseValue child (Brush, String).
Ords: `slot:A/B` is relative to the component the Px view sits on (one page serves many copies of a plant),
`station:|slot:/A/B` is absolute. Drawing order is document order: later elements are on top.

Proven on Niagara 4.15 in the Px Viewer of Workbench (labels, the five shapes, bound texts with a format, a
shape filled by a boolean, a label whose text and background follow a boolean, a bar graph, buttons that invoke
`set` with an argument without a question, buttons that step a numeric writable, pipe crossings with one pipe
cut, pictures and two-state symbols of the symbol libraries, animated GIFs): everything this module writes.
Not tried: tabs and includes, the browser side (Hx / HTML5).

Pictures and the symbol libraries (proven):
  - A picture is `<BoundLabel layout=.. image="module://<module>/<path>"/>` (natural size, centred in its box)
    or `<Picture layout=.. image=.. scale="fitRatio"/>` (scaled to the box; scale: none | fit | fitRatio |
    fitWidth | fitHeight). SVG scales cleanly, bitmaps are still good at 2x.
  - A two-state symbol is the same widget with a ValueBinding holding `<IBooleanToSimple name="image">` with
    two `Image` values (picture() and symbol() below).
  - An animated GIF plays in a BoundLabel and in a scaled Picture: a pump of kitPxHvac
    (`equipment/pump<Hot|Warm|Cold|Cool><Left|Right>True.gif`) turns its wheel while its boolean is true and
    stands still with the ...False.gif.
  - Libraries in a standard install: kitPxHvac (small bitmaps, animated pumps and fans, pipe pieces in four
    colours, valves, a plate heat exchanger, sensors), kitPxGraphics (larger 3D bitmaps, pumps animated),
    kitPxN4svg (the newest set, SVG, no animation: a pump shows running by a coloured mark only). Names and
    natural sizes: the palette (`module.palette` in the module's -wb.jar, a BOG: nbog.py parse).
  - A library symbol brings its own pipe stubs or nozzles: lay the drawn pipes to those points and take the
    pipe width and colours from the symbol. Measure them once on a test page (the symbol large, on a grid of
    thin lines) and write the fractions of the box down next to the code that uses them.

  format "%out.value%" on a point gives the number with the point's unit and precision ("58.1 degC");
  no format gives the long form ("58.1 degC {ok} @ 10").
  Bind booleans to the `out` slot (`slot:Folder/Block/out`): that works for points and for blocks that are not
  points (BooleanDelay).

Use:
  import npx
  p = npx.Page(1000, 800, title='Plant')
  p.pipe([(60, 100), (400, 100)], npx.HOT)
  p.pipe([(200, 40), (200, 300)], npx.COLD, cut='white')    # crosses the first: that one is shown cut, this one whole
  p.value(420, 80, 'slot:Loop/Supply')                      # live number with unit
  p.pump(300, 200, 'slot:Loop/PumpRun/out', label='P1')     # green while true, red while false
  p.valve(200, 100, 'slot:Loop/ValveCmd', label='TV1')      # bow tie with its opening in % and a bar
  p.flag(40, 700, 200, 'slot:Loop/HighTemp/out', 'High temperature')   # red while true, grey while false
  p.button(600, 700, 90, 'Trip', 'slot:Sim/Trip/set', 'true')
  p.step(700, 700, '-', 'slot:Sim/Outdoor', -1.0)
  p.write('Plant.px')
  print('\n'.join(p.positions()))                           # where to click each button on the screen

  npx.py --selftest          npx.py example [-o FILE]      a small page with every element
"""

import sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import quoteattr

MODULES = ('baja', 'bajaui', 'bajaux', 'converters', 'gx', 'kitPx', 'workbench')
HOT, WARM, COLD, COOL = '#c8102e', '#e07020', '#1f5fbf', '#4f9fdf'      # pipe colours
ON, OFF, ALARM, IDLE = '#30b040', '#d03030', '#d03030', '#9aa0a6'
INK, PAPER = '#203040', '#f2f4f7'


def d(x):
    """A number the way Px writes it: 10 -> '10.0'."""
    return repr(float(x))


def font(size=11, bold=False, face='SansSerif'):
    return '%s%spt %s' % ('bold ' if bold else '', d(size), face)


def chart_file(path, series, hours=1):
    """Write a chart file for Page.chart(): several series in one chart. series: [(ord, colour), ...] with
    absolute ords of points that have a history extension ('station:|slot:/Plant/TC1/TE1') or of histories
    ('history:^TE1'). Put it into the station with `station.sh put Plant.chart charts/Plant.chart`."""
    import json
    def simple(t, v):
        return {'nm': 'p', 't': t, 'v': v}
    doc = {'version': '.'.join('1000'), 'type': 'webChart', 'settings': {},
           'model': {'series': [{'ord': o, 'chartType': simple('baja:String', 'line'), 'color': simple('gx:Color', c),
                                 'enabled': simple('baja:Boolean', 'true')} for o, c in series]}}
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, indent=1)
    return path


def _cross(a, b, c, e):
    """Point where segment a-b crosses segment c-e strictly inside both (no touching ends), else None."""
    r = (b[0] - a[0], b[1] - a[1])
    q = (e[0] - c[0], e[1] - c[1])
    den = r[0] * q[1] - r[1] * q[0]
    if abs(den) < 1e-9:
        return None
    t = ((c[0] - a[0]) * q[1] - (c[1] - a[1]) * q[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if 0.02 < t < 0.98 and 0.02 < u < 0.98:
        return a[0] + t * r[0], a[1] + t * r[1]
    return None


def _number(a):
    try:
        float(a)
        return True
    except ValueError:
        return False


class Page:
    def __init__(self, width=1000, height=800, title=None, background=PAPER, fit=False):
        self.w, self.h, self.bg = width, height, background
        self.fit = fit                 # True: no scroll pane, the canvas scales to its window (a pop-up page)
        self.items = []
        self._pipes = []               # (points, pen) of the pipes drawn so far, for crossings
        self.buttons = []              # (text, action, x, y of the centre on the canvas) of every button
        self.boxes = []                # (widget, text, x, y, w, h) of texts, values, buttons, bars, charts: overlap check
        self.cards = []                # (x, y, w, h, title) of every card: an element must not stick out of one
        self.clipped = []              # texts too long or too tall for their box: shown cut off
        if title:
            self.label(12, 6, width - 24, 30, title, size=18, bold=True)

    # ---- low level -------------------------------------------------------------------------------------------------
    def el(self, tag, attrs, children=()):
        """Any element: el('Label', {'layout': ..}, ['<child/>']). Attributes with value None are left out."""
        if tag in ('Label', 'BoundLabel', 'ImageButton', 'Bargraph', 'WebWidget') and attrs.get('layout'):
            x, y, w, h = (float(v) for v in attrs['layout'].split(','))
            t = attrs.get('text')
            if tag in ('Label', 'BoundLabel', 'ImageButton'):
                size = float(str(attrs.get('font', '11')).split('pt')[0].split()[-1])
                n = len(t) if (tag != 'BoundLabel' and t) else 7      # a live value: about 7 characters ("58.0 °C")
                need = n * size * 0.62 + (16 if tag == 'ImageButton' else 4)
                if need > w + 3 or size * 1.25 > h + 1:                # the widget cuts what does not fit
                    self.clipped.append('cut off: %s %r at %g,%g is %gx%g, its text needs about %dx%d' % (
                        tag, (t or 'live value')[:24], x, y, w, h, need, size * 1.25))
                if tag != 'ImageButton' and attrs.get('halign', 'left') == 'left':
                    w = min(w, need)                                  # what the text really covers, not its box
            self.boxes.append((tag, t or attrs.get('image') or '', x, y, w, h))
        a = ''.join(' %s=%s' % (k, quoteattr(str(v))) for k, v in attrs.items() if v is not None)
        if not children:
            self.items.append('<%s%s/>' % (tag, a))
        else:
            body = '\n'.join('  ' + line for c in children for line in c.split('\n'))
            self.items.append('<%s%s>\n%s\n</%s>' % (tag, a, body, tag))
        return self

    @staticmethod
    def layout(x, y, w, h):
        return ','.join(d(v) for v in (x, y, w, h))

    @staticmethod
    def bool_to(prop, kind, true, false):
        """Converter: widget property `prop` follows a boolean. kind: Brush | String | Image | Boolean
        (bool_to('visible', 'Boolean', 'false', 'true'): the widget is hidden while the boolean is true)."""
        return ('<IBooleanToSimple name=%s>\n  <%s name="trueValue" value=%s/>\n  <%s name="falseValue" value=%s/>\n'
                '</IBooleanToSimple>' % (quoteattr(prop), kind, quoteattr(true), kind, quoteattr(false)))

    @staticmethod
    def binding(tag, ordv, children=(), **attrs):
        a = ''.join(' %s=%s' % (k, quoteattr(str(v))) for k, v in attrs.items() if v is not None)
        if not children:
            return '<%s ord=%s%s/>' % (tag, quoteattr(ordv), a)
        body = '\n'.join('  ' + line for c in children for line in c.split('\n'))
        return '<%s ord=%s%s>\n%s\n</%s>' % (tag, quoteattr(ordv), a, body, tag)

    # ---- static drawing --------------------------------------------------------------------------------------------
    def label(self, x, y, w, h, text, size=11, bold=False, fg=INK, bg=None, halign='left'):
        return self.el('Label', {'layout': self.layout(x, y, w, h), 'text': text, 'font': font(size, bold),
                                 'foreground': fg, 'background': bg, 'halign': halign})

    def card(self, x, y, w, h, title=None, size=15, fill='white', stroke='#d5d9dd'):
        """A panel: a white box with a thin border and a bold heading, to group a part of the page."""
        self.rect(x, y, w, h, fill=fill, stroke=stroke, pen=1.0)
        self.cards.append((x, y, w, h, title or ''))
        if title:
            self.label(x + 16, y + 10, w - 32, size + 12, title, size=size, bold=True)
        return self

    def rect(self, x, y, w, h, fill=None, stroke=INK, pen=1.5, fill_by=None):
        return self._shape('Rect', self.layout(x, y, w, h), fill, stroke, pen, fill_by)

    def ellipse(self, x, y, w, h, fill=None, stroke=INK, pen=1.5, fill_by=None):
        return self._shape('Ellipse', self.layout(x, y, w, h), fill, stroke, pen, fill_by)

    def line(self, x1, y1, x2, y2, stroke=INK, pen=1.5):
        return self.el('Line', {'stroke': stroke, 'pen': d(pen), 'geom': '%s,%s %s,%s' % (d(x1), d(y1), d(x2), d(y2))})

    def polygon(self, points, fill=None, stroke=INK, pen=1.5, fill_by=None):
        return self._shape('Polygon', ''.join('%s,%s ' % (d(x), d(y)) for x, y in points), fill, stroke, pen, fill_by)

    def pipe(self, points, stroke=HOT, pen=6, cut=None, gap=4):
        """A polyline: [(x, y), (x, y), ...]. Where two pipes cross without being joined, one of them is shown
        cut: draw the pipe that passes on top LAST and give it cut=<the colour behind the pipes> ('white' on a
        card, the page background otherwise). Every pipe drawn before it gets a gap where this one crosses it;
        this one stays whole. Joints (an end of one pipe on the other) are left alone."""
        if cut:
            for (ax, ay), (bx, by) in zip(points, points[1:]):
                for other, open_ in self._pipes:
                    for (cx, cy), (dx, dy) in zip(other, other[1:]):
                        hit = _cross((ax, ay), (bx, by), (cx, cy), (dx, dy))
                        if hit:
                            x, y = hit
                            n = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
                            ux, uy = (bx - ax) / n, (by - ay) / n
                            half = open_ / 2.0 + 1
                            self.el('Line', {'stroke': cut, 'pen': d(pen + 2 * gap),
                                             'geom': '%s,%s %s,%s' % (d(x - ux * half), d(y - uy * half),
                                                                      d(x + ux * half), d(y + uy * half))})
        self._pipes.append((list(points), pen))
        g = ' '.join('%s%s,%s' % ('M' if i == 0 else 'L', d(x), d(y)) for i, (x, y) in enumerate(points))
        return self.el('Path', {'stroke': stroke, 'pen': '%s capRound' % d(pen), 'geom': g})

    def _shape(self, tag, geom, fill, stroke, pen, fill_by):
        """fill_by = (ord of a boolean, colour while true, colour while false)."""
        kids = []
        if fill_by:
            o, t, f = fill_by
            kids.append(self.binding('ValueBinding', o, [self.bool_to('fill', 'Brush', t, f)]))
            fill = fill or f
        return self.el(tag, {'fill': fill, 'stroke': stroke, 'pen': d(pen), 'geom': geom}, kids)

    # ---- live values -----------------------------------------------------------------------------------------------
    def value(self, x, y, ordv, w=110, h=22, fmt='%out.value%', size=12, bold=True, fg=INK, bg='white',
              halign='center', status=False):
        """A live text. fmt is a Niagara format (%out.value% = number with unit); status=True lets the label
        take the colours of the point's status (alarm, fault, overridden)."""
        conv = '<ObjectToString name="text"%s/>' % (' format=%s' % quoteattr(fmt) if fmt else '')
        return self.el('BoundLabel', {'layout': self.layout(x, y, w, h), 'font': font(size, bold), 'foreground': fg,
                                      'background': bg, 'halign': halign},
                       [self.binding('BoundLabelBinding', ordv, [conv], statusEffect=None if status else 'none')])

    def flag(self, x, y, w, ordv, text, false_text=None, h=22, true_bg=ALARM, false_bg=IDLE, size=11):
        """A text field that is red (true_bg) while the boolean is true and grey while it is false."""
        return self.el('BoundLabel', {'layout': self.layout(x, y, w, h), 'font': font(size, True),
                                      'foreground': 'white'},
                       [self.binding('BoundLabelBinding', ordv,
                                     [self.bool_to('background', 'Brush', true_bg, false_bg),
                                      self.bool_to('text', 'String', text, false_text or text)], statusEffect='none')])

    def state(self, x, y, w, ordv, true_text, false_text, true_fg=ALARM, false_fg=ON, h=22, size=12, bold=True,
              halign='left'):
        """A text that changes with a boolean, with its colour: state(.., 'TRIPPED', 'ok')."""
        return self.el('BoundLabel', {'layout': self.layout(x, y, w, h), 'font': font(size, bold), 'halign': halign},
                       [self.binding('BoundLabelBinding', ordv,
                                     [self.bool_to('text', 'String', true_text, false_text),
                                      self.bool_to('foreground', 'Brush', true_fg, false_fg)], statusEffect='none')])

    def picture(self, x, y, w, h, image, scale=None):
        """A picture from a module or the station: 'module://kitPxN4svg/Valves/valve_2way_elec_top.svg',
        'module://kitPxHvac/equipment/heatExchangerPF.gif', 'file:^px/img/logo.png'. The symbol libraries
        (kitPxN4svg, kitPxGraphics, kitPxHvac ...) are folders of such pictures; their palettes give names and
        natural sizes (module.palette inside the module's -wb.jar: nbog.py parse).
        scale=None: a BoundLabel showing the picture at its natural size, centred in the box.
        scale='fit' | 'fitRatio' | 'fitWidth' | 'fitHeight' | 'none': a Picture widget that scales it to the box."""
        if scale:
            return self.el('Picture', {'layout': self.layout(x, y, w, h), 'image': image, 'scale': scale})
        return self.el('BoundLabel', {'layout': self.layout(x, y, w, h), 'image': image})

    def symbol(self, x, y, w, h, ordv, true_image, false_image, scale=None):
        """A library symbol with two pictures, switched by a boolean (a pump running / stopped):
        symbol(.., 'slot:Plant/P1_ON/out', '.../pumps_inline_right_on.svg', '.../pumps_inline_right_off.svg').
        scale as in picture()."""
        b = [self.binding('ValueBinding', ordv, [self.bool_to('image', 'Image', true_image, false_image)])]
        if scale:
            return self.el('Picture', {'layout': self.layout(x, y, w, h), 'scale': scale}, b)
        return self.el('BoundLabel', {'layout': self.layout(x, y, w, h)}, b)

    def lamp(self, cx, cy, ordv, r=10, true=ON, false=OFF):
        return self.ellipse(cx - r, cy - r, 2 * r, 2 * r, fill_by=(ordv, true, false))

    def pump(self, cx, cy, ordv, label=None, r=18, flow='left', true=ON, false=OFF):
        """Pump symbol centred on (cx, cy): a circle filled green / red by a boolean, a triangle in the flow
        direction (left | right | up | down)."""
        self.ellipse(cx - r, cy - r, 2 * r, 2 * r, pen=2, fill_by=(ordv, true, false))
        self.boxes.append(('pump', label or '', cx - r, cy - r, 2 * r, 2 * r))
        k = r * 0.62
        tri = {'left': [(cx - k, cy), (cx + k * 0.6, cy - k), (cx + k * 0.6, cy + k)],
               'right': [(cx + k, cy), (cx - k * 0.6, cy - k), (cx - k * 0.6, cy + k)],
               'up': [(cx, cy - k), (cx - k, cy + k * 0.6), (cx + k, cy + k * 0.6)],
               'down': [(cx, cy + k), (cx - k, cy - k * 0.6), (cx + k, cy - k * 0.6)]}[flow]
        self.polygon(tri, fill='white', pen=1.2)
        if label:
            self.label(cx - 40, cy + r + 2, 80, 18, label, bold=True, halign='center')
        return self

    def valve(self, cx, cy, ordv, label=None, size=16, bar=True, text=True, fill='white'):
        """Control valve centred on (cx, cy) on a horizontal pipe: a bow tie, its opening as a number and,
        with bar=True, as a bar 0..100 % below it. ordv: the valve command point."""
        s = size
        self.boxes.append(('valve', label or '', cx - s, cy - s * 2.0, 2 * s, s * 2.7))
        self.polygon([(cx - s, cy - s * 0.7), (cx - s, cy + s * 0.7), (cx, cy)], fill=fill, pen=2)
        self.polygon([(cx + s, cy - s * 0.7), (cx + s, cy + s * 0.7), (cx, cy)], fill=fill, pen=2)
        self.line(cx, cy, cx, cy - s * 1.3, pen=2)
        self.rect(cx - s * 0.6, cy - s * 2.0, s * 1.2, s * 0.7, fill='white', pen=2)
        if label:
            self.label(cx + s * 0.6 + 6, cy - s * 2.0 - 3, 70, 18, label, bold=True)
        if text:
            self.value(cx - 40, cy + s + 2, ordv, w=80, h=20, size=11)
        if bar:
            self.bar(cx - 40, cy + s + 24, 80, 12, ordv)
        return self

    def bar(self, x, y, w, h, ordv, lo=0, hi=100, fill=ON):
        """A horizontal bar showing a number between lo and hi."""
        return self.el('Bargraph', {'layout': self.layout(x, y, w, h), 'min': d(lo), 'max': d(hi), 'fill': fill,
                                    'background': 'white', 'orientation': 'horizontal', 'valueVisible': 'false',
                                    'scaleVisible': 'false'},
                       [self.binding('ValueBinding', ordv, ['<INumericToNumber name="value"/>'])])

    def chart(self, x, y, w, h, ordv, title=None):
        """A trend chart (the web chart widget). ordv: a point that has a history extension ('slot:TC1/TE1': its
        history, continued live), a history ('history:^TE1'), or a chart file with several series
        ('file:^charts/Plant.chart', written by chart_file())."""
        kids = ['<Boolean name="enabled" f="3" value="true"/>', self.binding('WbViewBinding', ordv),
                '<DisplayVisibility name="titleVisibility" f="3" value="%s"/>' % ('show' if title else 'hide'),
                '<DisplayVisibility name="legendVisibility" f="3" value="responsive"/>']
        if title:
            kids.append('<String name="title" f="3" value=%s/>' % quoteattr(title))
        return self.el('WebWidget', {'layout': self.layout(x, y, w, h), 'js': 'view:webChart:ChartWidget'}, kids)

    # ---- operator actions ------------------------------------------------------------------------------------------
    def button(self, x, y, w, text, action_ord, arg=None, h=26, arg_type=None):
        """A button that invokes an action. action_ord ends in the action: slot:Sim/Trip/set ; arg: its argument
        as text ('true', 'false', '6'). With an argument given the action runs at once, without a question.
        The argument is written typed (<Boolean name="actionArg" value="true"/>, <Double ../>, <String ../>; arg_type
        names the baja type when the guess from the text is wrong): written as a plain text attribute it works in
        Workbench only, in a browser (Hx) the click reloads the page and invokes nothing (proven 4.15)."""
        self.buttons.append((text, action_ord + ('' if arg is None else ' ' + str(arg)), x + w / 2.0, y + h / 2.0))
        kids = ()
        if arg is not None:
            a = str(arg)
            typ = arg_type or ('Boolean' if a in ('true', 'false') else 'Double' if _number(a) else 'String')
            if typ == 'Double' and _number(a):
                a = repr(float(a))
            kids = ('<%s name="actionArg" value=%s/>' % (typ, quoteattr(a)),)
        return self.el('ImageButton', {'layout': self.layout(x, y, w, h), 'text': text},
                       [self.binding('ActionBinding', action_ord, kids, widgetEvent='actionPerformed')])

    def link(self, x, y, w, text, view_ord, h=26):
        """A button that opens another view: link(.., 'Trends', 'station:|slot:/Plant|view:Trends')."""
        self.buttons.append((text, 'opens ' + view_ord, x + w / 2.0, y + h / 2.0))
        return self.el('ImageButton', {'layout': self.layout(x, y, w, h), 'text': text},
                       [self.binding('ValueBinding', 'slot:', hyperlink=view_ord)])

    def popup(self, x, y, w, text, view_ord, title=None, size=(800, 600), position=(100, 100), h=26):
        """A button that opens another view in a window of its own, over the page (the page stays visible and
        live beside it): popup(.., 'Trends', 'station:|slot:/Plant|view:Trends', size=(820, 620)).
        position: of the window on the screen."""
        self.buttons.append((text, 'pops up ' + view_ord, x + w / 2.0, y + h / 2.0))
        return self.el('ImageButton', {'layout': self.layout(x, y, w, h), 'text': text},
                       [self.binding('PopupBinding', view_ord, title=title or text,
                                     position='%s,%s' % (d(position[0]), d(position[1])),
                                     size='%s,%s' % (d(size[0]), d(size[1])))])

    def step(self, x, y, text, point_ord, increment, w=34, h=26):
        """A button that adds `increment` to a numeric writable (its `set` action)."""
        self.buttons.append((text, '%s %+g' % (point_ord, increment), x + w / 2.0, y + h / 2.0))
        return self.el('ImageButton', {'layout': self.layout(x, y, w, h), 'text': text},
                       [self.binding('IncrementSetPointBinding', point_ord, widgetEvent='actionPerformed',
                                     increment=d(increment))])

    def origin(self, view=(366, 135, 1020, 840)):
        """Screen position of the canvas' top left corner: the Px Viewer centres the canvas in its area.
        view = (left, top, width, height) of that area; the default is Workbench maximised on a 1400x1050
        screen with the side bar shown (a 1000x800 canvas then starts at about 376,155). Check it once against
        a screenshot: a canvas larger than the area is scrolled, not centred."""
        vx, vy, vw, vh = view
        return vx + max(0, (vw - self.w) / 2.0), vy + max(0, (vh - self.h) / 2.0)

    def positions(self, view=(366, 135, 1020, 840)):
        """The buttons of the page with the screen position of their centre, for `vm.sh gui 'click x y'`:
        lines 'x y  text  what it does'. Print them from the page's generator."""
        ox, oy = self.origin(view)
        return ['%4d %4d  %-10s %s' % (round(ox + x), round(oy + y), t, a) for t, a, x, y in self.buttons]

    # ---- output ----------------------------------------------------------------------------------------------------
    def xml(self):
        out = ['<?xml version="1.0" encoding="UTF-8"?>', '<!-- Niagara Presentation XML -->',
               '<px version="1.0" media="workbench:WbPxMedia">', '<import>']
        out += ['  <module name="%s"/>' % m for m in MODULES]
        out += ['</import>', '<content>']
        if self.fit:      # the canvas alone: it is scaled into whatever window shows it, never scroll bars
            out += ['<CanvasPane viewSize="%s,%s" scale="fitRatio" background=%s>' % (d(self.w), d(self.h), quoteattr(self.bg))]
            for it in self.items:
                out += ['  ' + line for line in it.split('\n')]
            out += ['</CanvasPane>', '</content>', '</px>', '']
            return '\n'.join(out)
        out += ['<ScrollPane>',
                '  <CanvasPane name="content" viewSize="%s,%s" background=%s>' % (d(self.w), d(self.h), quoteattr(self.bg))]
        for it in self.items:
            out += ['    ' + line for line in it.split('\n')]
        out += ['  </CanvasPane>', '</ScrollPane>', '</content>', '</px>', '']
        return '\n'.join(out)

    def overlaps(self, margin=1.0):
        """Texts, values, buttons, bars and charts that overlap each other or lie on a pipe, and everything that
        is shown cut off: a text longer or taller than its box, an element over the canvas edge or over the edge
        of a card. A list of lines; an operator page should have none. Text widths are estimated from the number
        of characters."""
        out = list(self.clipped)
        bx = self.boxes
        for a in bx:
            if a[2] < -margin or a[3] < -margin or a[2] + a[4] > self.w + margin or a[3] + a[5] > self.h + margin:
                out.append('cut off: %s %r at %g,%g size %gx%g goes over the canvas edge (%gx%g)' % (
                    a[0], a[1][:24], a[2], a[3], a[4], a[5], self.w, self.h))
            for cx, cy, cw, ch, ct in self.cards:
                inside = cx <= a[2] and cy <= a[3] and a[2] + a[4] <= cx + cw and a[3] + a[5] <= cy + ch
                touches = a[2] + a[4] - margin > cx and cx + cw - margin > a[2] and a[3] + a[5] - margin > cy and cy + ch - margin > a[3]
                if touches and not inside:
                    out.append('cut off: %s %r at %g,%g size %gx%g sticks out of card %r (%g,%g %gx%g)' % (
                        a[0], a[1][:24], a[2], a[3], a[4], a[5], ct[:20], cx, cy, cw, ch))
        for i in range(len(bx)):
            a = bx[i]
            for b in bx[i + 1:]:
                if (a[2] + a[4] - margin > b[2] and b[2] + b[4] - margin > a[2] and
                        a[3] + a[5] - margin > b[3] and b[3] + b[5] - margin > a[3]):
                    out.append('overlap: %s %r at %g,%g and %s %r at %g,%g' % (a[0], a[1][:24], a[2], a[3], b[0], b[1][:24], b[2], b[3]))
            for pts, pen in ([] if a[0] in ('pump', 'valve') else self._pipes):
                for (p1x, p1y), (p2x, p2y) in zip(pts, pts[1:]):
                    r = (min(p1x, p2x) - pen / 2.0, min(p1y, p2y) - pen / 2.0,
                         abs(p2x - p1x) + pen, abs(p2y - p1y) + pen)
                    if (a[2] + a[4] - margin > r[0] and r[0] + r[2] - margin > a[2] and
                            a[3] + a[5] - margin > r[1] and r[1] + r[3] - margin > a[3]):
                        out.append('on a pipe: %s %r at %g,%g (pipe %g,%g-%g,%g)' % (a[0], a[1][:24], a[2], a[3], p1x, p1y, p2x, p2y))
                        break
        return out

    def write(self, path, check=True):
        """Write the Px file. check=True prints every overlap and every cut-off element (overlaps()) on stderr:
        fix them before loading."""
        with open(path, 'w', encoding='utf-8') as f:
            f.write(self.xml())
        if check:
            for line in self.overlaps():
                sys.stderr.write('npx: %s\n' % line)
        return path


def example():
    p = Page(640, 360, title='npx example')
    p.pipe([(40, 100), (300, 100)], HOT)
    p.pipe([(300, 180), (40, 180)], COLD)
    p.rect(300, 80, 50, 120, fill='white', pen=2)
    p.line(300, 200, 350, 80)
    p.valve(140, 100, 'slot:ValveCmd', label='TV')
    p.pump(180, 180, 'slot:PumpRun/out', label='P')
    p.label(380, 60, 120, 20, 'Supply')
    p.value(380, 82, 'slot:SupplyTemp')
    p.flag(380, 130, 200, 'slot:HighTemp/out', 'High temperature')
    p.lamp(600, 141, 'slot:HighTemp/out', true=ALARM, false=IDLE)
    p.button(380, 180, 80, 'Trip', 'slot:Trip/set', 'true')
    p.button(470, 180, 80, 'Reset', 'slot:Trip/set', 'false')
    p.step(380, 220, '-', 'slot:Outdoor', -1.0)
    p.step(420, 220, '+', 'slot:Outdoor', 1.0)
    p.value(460, 222, 'slot:Outdoor')
    return p


def selftest():
    ok = fail = 0

    def t(cond, what):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print('FAIL', what)

    x = example().xml()
    root = ET.fromstring(x.encode('utf-8'))
    t(root.tag == 'px' and root.get('media') == 'workbench:WbPxMedia', 'root')
    t([m.get('name') for m in root.find('import')] == list(MODULES), 'imports')
    canvas = root.find('content/ScrollPane/CanvasPane')
    t(canvas is not None and canvas.get('viewSize') == '640.0,360.0', 'canvas size')
    tags = [e.tag for e in canvas]
    for tag in ('Label', 'Path', 'Rect', 'Line', 'Polygon', 'Ellipse', 'BoundLabel', 'Bargraph', 'ImageButton'):
        t(tag in tags, 'has ' + tag)
    b = canvas.find("ImageButton/ActionBinding")
    t(b.get('ord') == 'slot:Trip/set' and b.get('actionArg') is None and b.get('widgetEvent') == 'actionPerformed'
      and b.find("Boolean[@name='actionArg']").get('value') == 'true', 'action button, typed argument')
    s = canvas.find("ImageButton/IncrementSetPointBinding")
    t(s.get('increment') == '-1.0' and s.get('ord') == 'slot:Outdoor', 'step button')
    e = canvas.find("Ellipse/ValueBinding/IBooleanToSimple")
    t(e.get('name') == 'fill' and e.find("Brush[@name='trueValue']").get('value') == ON, 'pump fill by boolean')
    v = canvas.find("BoundLabel/BoundLabelBinding/ObjectToString")
    t(v.get('format') == '%out.value%', 'value format')
    f = [bl for bl in canvas.findall('BoundLabel') if bl.find("BoundLabelBinding/IBooleanToSimple[@name='background']") is not None]
    t(len(f) == 1 and f[0].find("BoundLabelBinding/IBooleanToSimple[@name='text']/String[@name='trueValue']").get('value')
      == 'High temperature', 'flag')
    t(canvas.find('Path').get('geom') == 'M40.0,100.0 L300.0,100.0', 'pipe geometry')
    t(canvas.find('Rect').get('geom') == '300.0,80.0,50.0,120.0', 'rect geometry')
    p = Page(100, 100)
    p.label(0, 0, 10, 10, 'a "quoted" <text> & more')
    t(ET.fromstring(p.xml().encode()).find('content/ScrollPane/CanvasPane/Label').get('text') == 'a "quoted" <text> & more',
      'escaping')
    c = Page(200, 200)
    c.pipe([(10, 100), (190, 100)], HOT, 6)                       # horizontal, drawn first: gets the cut
    c.pipe([(100, 10), (100, 190)], COLD, 6, cut='white')         # vertical on top, crosses it
    c.pipe([(10, 150), (100, 150)], WARM, 6, cut='white')         # ends ON the vertical: a joint, no cut
    cx = c.xml()
    t(cx.count('<Line') == 1 and 'stroke="white"' in cx and 'geom="100.0,96.0 100.0,104.0"' in cx,
      'one pipe cut at a crossing, by a gap along the pipe on top')
    t(cx.index('<Line') < cx.index('stroke="%s"' % COLD), 'the gap is drawn before the pipe on top')
    t(_cross((0, 0), (10, 0), (10, -5), (10, 5)) is None, 'a joint at a pipe end is not a crossing')
    q = Page(100, 100)
    q.picture(0, 0, 40, 40, 'module://kitPxN4svg/Valves/valve_2way_elec_top.svg')
    q.picture(0, 0, 80, 80, 'module://kitPxN4svg/Valves/valve_2way_elec_top.svg', scale='fitRatio')
    q.symbol(0, 0, 82, 50, 'slot:P/out', 'module://kitPxHvac/equipment/pumpHotLeftTrue.gif',
             'module://kitPxHvac/equipment/pumpHotLeftFalse.gif', scale='fitRatio')
    qx = q.xml()
    t('<BoundLabel layout="0.0,0.0,40.0,40.0" image="module://kitPxN4svg' in qx, 'picture at natural size')
    t('<Picture layout="0.0,0.0,80.0,80.0" image=' in qx and 'scale="fitRatio"' in qx, 'picture scaled')
    t('<IBooleanToSimple name="image">' in qx and '<Image name="trueValue"' in qx and qx.count('<Picture') == 2,
      'two-state symbol')
    ET.fromstring(qx.encode('utf-8'))
    q = Page(1000, 800)
    q.button(100, 700, 80, 'Trip', 'slot:Sim/Trip/set', 'true', h=30)
    q.step(200, 700, '-5', 'slot:Sim/Out', -5.0, w=60, h=30)
    t(q.origin() == (376.0, 155.0), 'canvas origin on the 1400x1050 screen')
    t(q.positions()[0].split()[:3] == ['516', '870', 'Trip'] and q.positions()[1].split()[:2] == ['606', '870'],
      'button centres as screen positions')
    o = Page(400, 300)
    o.pipe([(0, 100), (400, 100)], HOT, 8)
    o.label(10, 50, 100, 20, 'Supply')
    o.label(40, 52, 100, 20, 'Clash')
    o.label(10, 95, 60, 20, 'On pipe')
    o.button(200, 200, 80, 'Trip', 'slot:T/set', 'true')
    ov = o.overlaps()
    t(any('overlap' in x and 'Supply' in x for x in ov) and any('on a pipe' in x and 'On pipe' in x for x in ov)
      and not any('Trip' in x for x in ov), 'overlap check finds clashes and texts on pipes, leaves free ones')
    print('selftest: %d ok, %d failed' % (ok, fail))
    return 1 if fail else 0


def main(argv):
    if '--selftest' in argv:
        return selftest()
    if argv[:1] == ['example']:
        x = example().xml()
        if '-o' in argv:
            with open(argv[argv.index('-o') + 1], 'w', encoding='utf-8') as f:
                f.write(x)
        else:
            sys.stdout.write(x)
        return 0
    sys.stdout.write(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
