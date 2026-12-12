#!/usr/bin/env python3
"""make_hmi.py - the operator pages of the housing yard (Niagara 4.15 Px), offline, on top of the skill's scripts/npx.py.

  px/Site.px      view `SitePlan` of /Yard: the drawn yard. Building (stairs A, B, C, sauna, laundry), two rows of
                  12 parking places (post with a plug, lit warm while heating, time to departure, state colour; the
                  place name opens its Faceplate pop-up), the main entrance and the garage ramp coloured by their
                  melting state with snow marks only while it snows, yard light posts (lamp on / off with its level),
                  the garage with its two zones (colour by air quality, a fan drawn turning while it runs), the
                  entrance gas alarm lamp; weather card, power budget (P max, base, one kW bar per holder, shed ones
                  hatched), alarms.
  px/Outlet.px    ONE pop-up page for every place (Page(fit=True)): relative ords, each /Yard/Outlets/Pxx has
                  `PxView 'Faceplate'` to file:^px/yard/Outlet.px (in Yard.bog, make_outlet.py).
  px/Booking.px   view `Booking` of /Yard: the week calendars of sauna and laundry (apartment per slot, the live
                  slot as text), sauna temperature against its set value, door, heater; machines enabled / running,
                  drying room RH.
  px/Site_v1.px, Site_v2.px, Site_v3.px   the three style versions of the site page (--versions).
  px/preview/*.png                         offline pictures (offline/pxrender.py) with the sample state SAMPLES.

  make_hmi.py [--style v1|v2|v3] [--versions] [--no-preview] [-v]

  --style     the style of all three pages (default v1: plan view on white cards; v2: schematic rows of big tiles;
              v3: the plan at night, dark cards, lit lamps). Outlet and Booking follow the palette of the style.
  --versions  also writes Site_v1..v3.px, their previews and px/preview/site-versions.png side by side.
  -v          prints every button with its screen position.

Every page is checked: overlaps() must give 0 findings, every ord must resolve in Yard.bog (the pop-up on all 24
places). Exit 1 if not. Station paths: file:^px/yard/<Name>.px; deploy (not done here):
  station.sh put px/Site.px px/yard/Site.px ; nia.sh web pxview /Yard SitePlan file:^px/yard/Site.px
  station.sh put px/Booking.px px/yard/Booking.px ; nia.sh web pxview /Yard Booking file:^px/yard/Booking.px
  station.sh put px/Outlet.px px/yard/Outlet.px            (the Faceplate views are in Yard.bog)
The site view is named `SitePlan`, not `Site`: /Yard has a child folder `Site` (the power budget) and a view slot
of the same name would replace it (reference/px.md).
"""
import json
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public repo layout, or beside skill/
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
sys.path.insert(0, os.path.join(HERE, 'offline'))
import npx  # noqa: E402
import nbog  # noqa: E402

YARD = '/Yard'
OUT = os.path.join(HERE, 'px')
PREV = os.path.join(OUT, 'preview')
STATION_DIR = 'px/yard'
SITE_VIEW, BOOK_VIEW = 'SitePlan', 'Booking'
VIEWS = ((SITE_VIEW, 'Site plan'), (BOOK_VIEW, 'Booking'))
EXTRA_VIEWS = {(YARD, v): 'nia.sh web pxview %s %s file:^%s/%s.px' % (YARD, v, STATION_DIR, f)
               for v, f in ((SITE_VIEW, 'Site'), (BOOK_VIEW, 'Booking'))}
OUTLETS = json.load(open(os.path.join(HERE, 'outlets.json')))['outlets']
PLACES = [o['place'] for o in OUTLETS]
APT = {o['place']: o['apartment'] for o in OUTLETS}
BOOK = json.load(open(os.path.join(HERE, 'bookings.json')))
DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
DAYN = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
SAUNA_H = (17, 18, 19, 20, 21)
LAUNDRY_H = (7, 10, 13, 16, 19)
W, H = 1000, 820
OUTLET_PAGE = (560, 780)
POP_POS = (770, 90)                       # on a 1400 x 1050 screen: over the right column of the site page

STYLES = {
    'v1': dict(bg='#f3f4f6', card='white', cstroke='#d5d9dd', ink='#2b2f33', grey='#6b7178', val='#1f5fd0',
               bldg='#dfe3e8', bldg_line='#2b2f33', walk='#e7e9ec', drive='#d9dce0', win='#c9d6e3',
               win_lit='#ffd86b', lamp_on='#ffd23f', lamp_off='#b8bcbf', halo='#ffd23f', barbg='#eceef0'),
    'v2': dict(bg='#eef0f3', card='white', cstroke='#c9ced4', ink='#22272b', grey='#646b72', val='#1a56c4',
               bldg='#dfe3e8', bldg_line='#22272b', walk='#e7e9ec', drive='#d9dce0', win='#c9d6e3',
               win_lit='#ffd86b', lamp_on='#ffd23f', lamp_off='#b8bcbf', halo='#ffd23f', barbg='#eceef0'),
    'v3': dict(bg='#17202b', card='#222e3b', cstroke='#3a4a5c', ink='#e6ebf0', grey='#9aa7b4', val='#8cc0ff',
               bldg='#34404e', bldg_line='#8795a3', walk='#2b3644', drive='#2f3a47', win='#45525f',
               win_lit='#ffcf5a', lamp_on='#ffd23f', lamp_off='#56616c', halo='#ffd23f', barbg='#34404e'),
}
C = dict(STYLES['v1'])
OK, RED, AMBER = '#1e8e3e', '#d93a32', '#c0602a'
LAMP_OFF = '#b8bcbf'
# place tile colours (layers, the last true one wins)
ST_IDLE, ST_HEAT, ST_MAX, ST_NOLOAD, ST_OVL, ST_OFF = '#e3e5e8', '#ffcf8f', '#e3d3f0', '#f7e08a', '#f4b6b2', '#aeb4ba'
WARM, POST = '#ff9d2e', '#5b6670'
# melting zones, garage zones
SN_IDLE, SN_HOLD, SN_MELT, SN_AFTER, SN_CUT, SN_FAULT = ('#c8ccd0', '#f3dcae', '#ff9f4a', '#f6c7a0', '#9cc3ee',
                                                     '#e58a84')
GA_GOOD, GA_ST1, GA_ST2, GA_ALARM, GA_FAULT = '#cfe8d3', '#f7e08a', '#f5b56b', '#f4a09a', '#d9d2ea'
DIM = '#efe2a8'
FAN_RUN = '#1f5fd0'


def set_style(s):
    C.clear()
    C.update(STYLES[s])


def popup_size(page):
    return page[0] + 56, page[1] + 98


def O(s):
    return 'slot:' + s


# ---- small helpers --------------------------------------------------------------------------------------------------
def card(p, x, y, w, h, title=None, size=15):
    p.rect(x, y, w, h, fill=C['card'], stroke=C['cstroke'], pen=1.0)
    p.cards.append((x, y, w, h, title or ''))
    if title:
        p.label(x + 16, y + 10, w - 32, size + 12, title, size=size, bold=True, fg=C['ink'])


def tag(p, x, y, text, w=34, size=10, fg=None, halign='left', h=16, bold=False):
    p.label(x, y + 1, w, h, text, size=size, fg=fg or C['grey'], halign=halign, bold=bold)


def val(p, x, y, ordv, w=62, size=11, fg=None, h=18, bold=True, fmt='%out.value%', halign='left'):
    p.value(x, y, ordv, w=w, h=h, size=size, fg=fg or C['val'], bg=None, halign=halign, bold=bold, fmt=fmt)


def tagval(p, x, y, text, ordv, lw=34, vw=62, fg=None, unit=None, uw=40, size=11):
    tag(p, x, y, text, w=lw)
    val(p, x + lw, y, ordv, w=vw, fg=fg, size=size)
    if unit:
        tag(p, x + lw + vw + 2, y, unit, w=uw)


def row(p, x, y, text, ordv, lw=130, vw=86, fg=None, unit=None, uw=40, size=11, fmt='%out.value%'):
    p.label(x, y + 1, lw, 18, text, size=size, fg=C['ink'])
    val(p, x + lw + 2, y, ordv, w=vw, fg=fg, size=size, fmt=fmt)
    if unit:
        tag(p, x + lw + 4 + vw, y, unit, w=uw, size=9 if size < 11 else 10)


def state(p, x, y, w, ordv, t, f, tfg=RED, ffg=None, size=11, h=18, bold=True):
    p.state(x, y, w, ordv, t, f, true_fg=tfg, false_fg=ffg or C['grey'], size=size, h=h, bold=bold)


def alarm(p, x, y, ordv, text, w=200, size=11):
    p.lamp(x + 6, y + 9, ordv, r=6, true=RED, false=LAMP_OFF)
    p.label(x + 18, y, w - 18, 18, text, size=size, fg=C['ink'])


def shown(ordv, when=True):
    """Binding child: the widget is visible only while the boolean is `when`."""
    return npx.Page.binding('ValueBinding', ordv, [npx.Page.bool_to('visible', 'Boolean', 'true' if when else 'false',
                                                                    'false' if when else 'true')])


def shape(p, tag_, geom, fill=None, stroke=None, pen=1.5, show=None, hide=None, fill_by=None):
    """A shape with optional bindings: show= ord (visible while true), hide= ord (visible while false),
    fill_by=(ord, true colour, false colour)."""
    kids = []
    if fill_by:
        o, t, f = fill_by
        kids.append(npx.Page.binding('ValueBinding', o, [npx.Page.bool_to('fill', 'Brush', t, f)]))
        fill = fill or f
    if show:
        kids.append(shown(show, True))
    if hide:
        kids.append(shown(hide, False))
    return p.el(tag_, {'fill': fill, 'stroke': stroke, 'pen': npx.d(pen), 'geom': geom}, kids)


def line(p, x1, y1, x2, y2, stroke, pen=1.5, show=None, hide=None):
    return shape(p, 'Line', '%s,%s %s,%s' % (npx.d(x1), npx.d(y1), npx.d(x2), npx.d(y2)), stroke=stroke, pen=pen,
                 show=show, hide=hide)


def poly(p, pts, fill=None, stroke=None, pen=1.2, show=None, hide=None, fill_by=None):
    return shape(p, 'Polygon', ''.join('%s,%s ' % (npx.d(x), npx.d(y)) for x, y in pts), fill, stroke, pen, show,
                 hide, fill_by)


def oval(p, cx, cy, r, fill=None, stroke=None, pen=1.2, show=None, hide=None, fill_by=None):
    return shape(p, 'Ellipse', p.layout(cx - r, cy - r, 2 * r, 2 * r), fill, stroke, pen, show, hide, fill_by)


def layers(p, x, y, w, h, base, lay, stroke=None, pen=1.0):
    """A box whose colour follows several booleans: one rect per boolean over the base colour, see-through while
    its boolean is false (the last true one wins)."""
    p.rect(x, y, w, h, fill=base, stroke=stroke or C['grey'], pen=pen)
    for ordv, colour in lay:
        p.rect(x, y, w, h, stroke=stroke or C['grey'], pen=pen, fill_by=(ordv, colour, 'null'))


def hide_edges(p, x, y, w, h, behind):
    """A Bargraph draws a thin outline round its box (seen on 4.15): lines in the colour behind it hide it."""
    for x1, y1, x2, y2 in ((x + 0.5, y - 1, x + 0.5, y + h + 1), (x + w - 0.5, y - 1, x + w - 0.5, y + h + 1),
                           (x - 1, y + 0.5, x + w + 1, y + 0.5), (x - 1, y + h - 0.5, x + w + 1, y + h - 0.5)):
        p.line(x1, y1, x2, y2, stroke=behind, pen=2.5)


def hbar(p, x, y, w, h, ordv, lo, hi, fill, bg=None, behind=None):
    p.el('Bargraph', {'layout': p.layout(x, y, w, h), 'min': npx.d(lo), 'max': npx.d(hi), 'fill': fill,
                      'background': bg or C['barbg'], 'orientation': 'horizontal', 'valueVisible': 'false',
                      'scaleVisible': 'false'},
         [p.binding('ValueBinding', ordv, ['<INumericToNumber name="value"/>'])])
    hide_edges(p, x, y, w, h, behind or C['card'])


def hatch(p, x, y, w, h, ordv, colour='#6b4a2a'):
    """Diagonal lines over a bar, shown only while the boolean (a shed step) is true."""
    k = 0
    while k < w:
        x1, x2 = x + k, min(x + k + h, x + w)
        line(p, x1, y + h, x2, y + h - (x2 - x1), colour, pen=1.5, show=ordv)
        k += 7


# ---- drawn symbols --------------------------------------------------------------------------------------------------
def snowflake(p, cx, cy, r=6, colour='#5b9bd5'):
    """Six-armed snow mark, shown only while IO/Snowing."""
    for dx, dy in ((r, 0), (r * 0.5, r * 0.866), (-r * 0.5, r * 0.866)):
        line(p, cx - dx, cy - dy, cx + dx, cy + dy, colour, pen=1.5, show=O('IO/Snowing/out'))


def lamp(p, cx, cy, grp, r=7, text=None, val_side='right'):
    """A lamp of a lighting group: a circle filled yellow with a halo ring while On, grey while off; dimmed (On and
    the level below full): pale, with a half-filled lower part; with text=: a name and the level."""
    o = O('Light/%s/On/out' % grp)
    dm = O('Light/%s/Dimmed/out' % grp)
    oval(p, cx, cy, r + 4, stroke=C['halo'], pen=2, show=o)
    oval(p, cx, cy, r, stroke=C['bldg_line'], pen=1.2, fill_by=(o, C['lamp_on'], C['lamp_off']))
    oval(p, cx, cy, r, fill=DIM, stroke=C['bldg_line'], pen=1.2, show=dm)
    poly(p, [(cx - r * 0.87, cy + r * 0.5), (cx + r * 0.87, cy + r * 0.5), (cx, cy + r)], fill=C['lamp_on'],
         stroke=C['lamp_on'], pen=1, show=dm)
    if text:
        x = cx + r + 6 if val_side == 'right' else cx - r - 6 - 46
        p.label(x, cy - 15, 46, 14, text, size=8, fg=C['ink'], bold=True)
        val(p, x, cy + 1, O('Light/%s/Level' % grp), w=46, h=14, size=8)


def light_post(p, cx, cy, grp, text=None):
    p.line(cx, cy + 6, cx, cy + 18, stroke=POST, pen=2)
    lamp(p, cx, cy, grp, r=6, text=text)


def fan(p, cx, cy, r, run):
    """Fan: a circle with three blades. Standing: grey blades upright. Running: blue blades turned by 60 degrees
    and two motion marks - the two drawings swap with the boolean, so the fan looks turning only while it runs."""
    import math
    oval(p, cx, cy, r, fill='white', stroke=C['bldg_line'], pen=2)
    for start, colour, sh, hi in ((90, '#9aa0a6', None, run), (150, FAN_RUN, run, None)):
        for k in range(3):
            a = math.radians(start + 120 * k)
            b1, b2 = a - 0.42, a + 0.42
            pts = [(cx, cy), (cx + r * 0.82 * math.cos(b1), cy - r * 0.82 * math.sin(b1)),
                   (cx + r * 0.88 * math.cos(a), cy - r * 0.88 * math.sin(a)),
                   (cx + r * 0.82 * math.cos(b2), cy - r * 0.82 * math.sin(b2))]
            poly(p, pts, fill=colour, stroke=colour, pen=1, show=sh, hide=hi)
    for a0 in (20, 200):                     # motion marks: short arcs outside the circle
        pts = []
        for k in range(6):
            a = math.radians(a0 + 10 * k)
            pts.append((cx + (r + 5) * math.cos(a), cy - (r + 5) * math.sin(a)))
        g = ' '.join('%s%s,%s' % ('M' if i == 0 else 'L', npx.d(x), npx.d(y)) for i, (x, y) in enumerate(pts))
        p.el('Path', {'stroke': FAN_RUN, 'pen': '2.0 capRound', 'geom': g}, [shown(run, True)])
    oval(p, cx, cy, 4, fill=C['bldg_line'], stroke=C['bldg_line'], pen=1)


def plug_post(p, x, y, pid):
    """Post with a socket at (x, y) = top left of a 40 x 56 area: the post's head lit warm while Heat_Out, a plug
    in the engine socket while heating (current flows), the cabin socket warm while Cabin_Out."""
    o = lambda s: O('Outlets/%s/%s' % (pid, s))                                 # noqa: E731
    p.rect(x + 4, y + 8, 9, 46, fill=POST, stroke=C['bldg_line'], pen=1)
    p.rect(x, y, 17, 9, stroke=C['bldg_line'], pen=1, fill_by=(o('Heat_Out/out'), WARM, '#9aa0a6'))
    oval(p, x + 8.5, y + 22, 3, fill='#2b2f33', stroke='#2b2f33', pen=1)
    # the plug in the engine socket: body and cable, drawn only while heating
    shape(p, 'Rect', p.layout(x + 13, y + 18, 9, 8), fill='#2b2f33', stroke='#2b2f33', pen=1, show=o('Heat_Out/out'))
    p.el('Path', {'stroke': '#2b2f33', 'pen': '2.0 capRound',
                  'geom': 'M%s,%s L%s,%s L%s,%s' % tuple(npx.d(v) for v in (x + 22, y + 22, x + 30, y + 22, x + 30, y + 45))},
         [shown(o('Heat_Out/out'))])
    oval(p, x + 8.5, y + 36, 3, stroke=C['bldg_line'], pen=1, fill_by=(o('Cabin_Out/out'), WARM, 'white'))
    car(p, x + 20, y + 44, 22, 12, o('Load_Seen/out'))


def car(p, x, y, w, h, show):
    """A small car (side view), drawn only while the place's current meter sees a load."""
    pts = [(0.0, 0.78), (0.04, 0.5), (0.22, 0.42), (0.36, 0.08), (0.68, 0.08), (0.82, 0.42), (0.97, 0.5), (1.0, 0.78)]
    poly(p, [(x + a * w, y + b * h) for a, b in pts], fill='#7f9fcf', stroke='#2b2f33', pen=1, show=show)
    for cx in (0.24, 0.76):
        oval(p, x + cx * w, y + 0.8 * h, 0.2 * h, fill='#2b2f33', stroke='#2b2f33', pen=1, show=show)


def opt_value(p, x, y, w, h, ordv, has, size=9, fg='#2b2f33', halign='left', none='-', bold=True):
    """A live value shown only while the boolean `has` is true, the word `none` in its place while false."""
    p.el('BoundLabel', {'layout': p.layout(x, y, w, h), 'font': npx.font(size, bold), 'foreground': fg,
                        'halign': halign},
         [p.binding('BoundLabelBinding', ordv, ['<ObjectToString name="text" format="%out.value%"/>'],
                    statusEffect='none'), shown(has, True)])
    p.state(x, y, w, has, '', none, true_fg=fg, false_fg=fg, size=size, h=h, bold=bold, halign=halign)
    p.boxes.pop()                         # exactly where the hidden value is: one of the two shows


def place_tile(p, x, y, pid, w=49, h=112):
    o = lambda s: O('Outlets/%s/%s' % (pid, s))                                 # noqa: E731
    layers(p, x, y, w, h, ST_IDLE, [(o('Heat_Out/out'), ST_HEAT), (o('Max_Note/out'), ST_MAX),
                                    (o('NoLoad_Note/out'), ST_NOLOAD), (o('Ovl_Alm/out'), ST_OVL)])
    p.rect(x, y, w, h, stroke=C['grey'], pen=1.0, fill_by=(o('Enabled/out'), 'null', ST_OFF))
    p.popup(x + 2, y + 3, w - 4, pid, 'station:|slot:%s/Outlets/%s|view:Faceplate' % (YARD, pid),
            title='Place %s, apartment %s' % (pid, APT[pid]), size=popup_size(OUTLET_PAGE), position=POP_POS, h=20)
    plug_post(p, x + 6, y + 28, pid)
    opt_value(p, x + 1, y + 86, w - 2, 13, o('TTD_Min'), o('Has_Dep/out'), size=8, fg='#2b2f33', halign='center')
    p.label(x + 1, y + 98, w - 2, 13, APT[pid], size=8, fg='#6b7178', halign='center')


def snow_zone(p, x, y, w, h, z):
    o = lambda s: O('Snow/%s/%s' % (z, s))                                       # noqa: E731
    lay = [(o('Hold/out'), SN_HOLD), (o('After_Run/out'), SN_AFTER), (o('Melt/out'), SN_MELT),
           (o('Blocked/out'), SN_CUT), (o('Alm_Sensor/out'), SN_FAULT)]
    layers(p, x, y, w, h, SN_IDLE, lay, stroke=C['bldg_line'])


def garage_zone(p, x, y, w, h, z, title):
    o = lambda s: O('Garage/%s/%s' % (z, s))                                     # noqa: E731
    layers(p, x, y, w, h, GA_GOOD, [(o('Stage1/out'), GA_ST1), (o('Stage2/out'), GA_ST2),
                                    (o('Alm_Sensor/out'), GA_FAULT), (o('Alm_Gas/out'), GA_ALARM)], stroke=C['bldg_line'], pen=1.5)
    ink = '#2b2f33'
    p.label(x + 10, y + 6, 150, 18, title, size=11, bold=True, fg=ink)
    fan(p, x + 52, y + 92, 30, o('Fan_Run/out'))
    X = x + 104
    p.value(X, y + 30, o('State_Text'), w=w - 114, h=20, size=12, fg=ink, bg=None, halign='left')
    rows = (('CO', 'CO_ppm', 'ppm'), ('NO2', 'NO2_ppm', 'ppm'), ('fan', 'Fan_Speed', None), ('stage', 'Stage', None),
            ('fan power', 'Fan_kW', None))
    pitch = 21 if h >= 170 else 18
    for i, (t, s, u) in enumerate(rows if h >= 170 else rows[:4]):
        yy = y + 56 + pitch * i
        p.label(X, yy + 1, 64, 16, t, size=10, fg='#4a5056')
        p.value(X + 66, yy, o(s), w=70, h=18, size=11, fg='#1a4fae', bg=None, halign='left')
        if u:
            p.label(X + 140, yy + 1, 30, 16, u, size=10, fg='#4a5056')
    p.state(X + 140, y + 56 + pitch * 3, 60, o('Air_Change/out'), 'air change', '', true_fg='#1a4fae',
            false_fg=ink, size=9, h=18)


# ---- header ---------------------------------------------------------------------------------------------------------
def nav(p, title):
    card(p, 8, 8, 984, 50)
    p.label(20, 16, 260, 30, title, size=16, bold=True, fg=C['ink'])
    p.value(290, 23, O('Clock/Text'), w=220, h=20, size=11, fg=C['ink'], bg=None, halign='left', bold=False)
    for i, (view, text) in enumerate(VIEWS):
        p.link(760 + 116 * i, 20, 108, text, 'station:|slot:%s|view:%s' % (YARD, view))


# ---- right column of the site page (all styles) -----------------------------------------------------------------------
def weather_card(p, X, Y, Wd=300, Hh=246):
    card(p, X, Y, Wd, Hh, 'Weather')
    val(p, X + 12, Y + 40, O('IO/Tout'), w=130, h=34, size=22)
    tag(p, X + 148, Y + 42, 'outdoor', w=60)
    state(p, X + 148, Y + 60, 90, O('IO/Snowing/out'), 'SNOWING', 'no snow', tfg='#1f5fd0', size=10, h=16)
    # a cloud, snowing under it only while it snows
    for cx, cy, r in ((X + 258, Y + 52, 11), (X + 272, Y + 46, 13), (X + 286, Y + 54, 9)):
        oval(p, cx, cy, r, fill='#c9d1da', stroke='#c9d1da', pen=1)
    p.rect(X + 247, Y + 52, 48, 11, fill='#c9d1da', stroke='#c9d1da', pen=1)
    for cx in (X + 256, X + 272, X + 288):
        snowflake(p, cx, Y + 74, r=4)
    rows = (('snowfall', 'IO/Snow_Mmh', 'mm/h'), ('cloud', 'Wx/Cloud', '0 .. 1'), ('daylight', 'IO/Lux', 'lx'),
            ('sunrise', 'Light/Astro/Sunrise_Text', None), ('sunset', 'Light/Astro/Sunset_Text', None),
            ('lead time', 'Outlets/P01/Lead_H', None), ('price', 'Site/Price_Text', None))
    for i, (t, o, u) in enumerate(rows):
        row(p, X + 12, Y + 84 + 21 * i, t, O(o), lw=100, vw=86, unit=u, uw=50)


HOLDERS = (('base', 'Site/Base_kW', None, None),
           ('melting ramp', 'Site/Holders/P_Snow_Ramp_kW', 'Holders/Shed_Snow_Ramp', 'SHED'),
           ('melting entr.', 'Site/Holders/P_Snow_Entr_kW', 'Holders/Shed_Snow_Entr', 'SHED'),
           ('outlets', 'Site/Holders/P_Outlets_kW', 'Holders/Shed_Outlets', 'SHED'),
           ('sauna', 'Site/Holders/P_Sauna_kW', 'Holders/Shed_Sauna', 'SHED'),
           ('drying', 'Site/Holders/P_Dry_Heat_kW', 'Holders/Shed_Dry_Heat', 'SHED'),
           ('EV', 'Site/Holders/P_EV_kW', 'Holders/Shed_EV', 'SHED'), ('  EV at 6 A', None, 'Shed_EV6', '6 A'),
           ('  EV paused', None, 'Shed_EVP', 'PAUSED'),
           ('laundry', 'Site/Holders/P_Laundry_kW', None, None), ('lights', 'Site/Holders/P_Lights_kW', None, None),
           ('garage', 'Site/Holders/P_Garage_kW', None, None))


def power_card(p, X, Y, Wd=300, Hh=394):
    card(p, X, Y, Wd, Hh, 'Power budget')
    val(p, X + 12, Y + 38, O('Site/Main_kW'), w=140, h=32, size=20)
    tag(p, X + 156, Y + 40, 'site now', w=60)
    tagval(p, X + 156, Y + 58, 'P max', O('Site/P_Max_kW'), lw=40, vw=80, fg=RED)
    hbar(p, X + 12, Y + 78, 276, 14, O('Site/Main_kW'), 0, 150, C['val'])
    hbar(p, X + 12, Y + 94, 276, 6, O('Site/P_Max_kW'), 0, 150, RED)
    for k in range(4):
        tag(p, X + 12 + 92 * k - (0 if k == 0 else 40 if k == 3 else 20), Y + 102, '%d' % (50 * k), w=40, size=9,
            halign='left' if k == 0 else 'right' if k == 3 else 'center')
    tag(p, X + 12, Y + 118, 'blue: site power; red bar ends at P max (kW)', w=276, size=9)
    tag(p, X + 172, Y + 136, 'bar 0 .. 40 kW', w=110, size=9)
    for i, (t, o, shed, word) in enumerate(HOLDERS):
        y = Y + 152 + 18 * i
        p.label(X + 12, y, 86, 16, t, size=10, fg=C['ink'])
        bx = X + 166
        if o:
            val(p, X + 100, y, O(o), w=64, h=16, size=10)
            hbar(p, bx, y + 3, 80, 10, O(o), 0, 40, AMBER)
            if shed:
                hatch(p, bx, y + 3, 80, 10, O('Site/%s/out' % shed))
        if shed:
            state(p, X + 250, y, 44, O('Site/%s/out' % shed), word, '', size=8, h=16)
    y = Y + 152 + 18 * len(HOLDERS) + 2
    state(p, X + 12, y, 96, O('Site/Over/out'), 'OVER P MAX', 'under P max', ffg=OK, size=10, h=16)
    tag(p, X + 112, y, 'shed', w=30)
    val(p, X + 142, y, O('Site/N_Shed'), w=46, h=16, size=10)
    tag(p, X + 190, y, 'snow lock', w=60)
    val(p, X + 250, y, O('Site/Snow_Lock_Min'), w=46, h=16, size=10)


ALARMS = (('Site/Alm_Budget', 'Budget'), ('Site/Alm_Meter', 'Meter lost'), ('Site/Price_Note', 'Price stale'),
          ('Garage/Z1/Alm_Gas', 'Gas zone 1'), ('Garage/Z2/Alm_Gas', 'Gas zone 2'), ('Light/Lux/Alm_Lux', 'Lux sensor'),
          ('Snow/Ramp/Alm_Sensor', 'Melt ramp'), ('Snow/Entr/Alm_Sensor', 'Melt entr.'), ('Sauna/Trip', 'Sauna trip'))


def alarm_card(p, X, Y, Wd=300, Hh=92, cols=3):
    card(p, X, Y, Wd, Hh, 'Alarms', size=13)
    cw = (Wd - 24) // cols
    for i, (o, t) in enumerate(ALARMS):
        alarm(p, X + 12 + cw * (i % cols), Y + 38 + 18 * (i // cols), O(o + '/out'), t, w=cw - 2, size=9)


def right_column(p, X=692):
    weather_card(p, X, 64)
    power_card(p, X, 318)
    alarm_card(p, X, 720)


# ==================================================================================================== Site v1 / v3
def legend(p, x, y, items, cw=116):
    for i, (colour, t) in enumerate(items):
        xx = x + cw * i
        p.rect(xx, y + 2, 16, 10, fill=colour, stroke=C['grey'], pen=1)
        p.label(xx + 20, y, cw - 24, 14, t, size=9, fg=C['grey'])


def site_plan(p, night=False):
    card(p, 8, 64, 676, 748, 'Yard plan')
    tag(p, 160, 76, 'places: click the name for its pop-up', w=230, size=9)
    # ---- building: stairs A, B, C, sauna, laundry
    BY, BH = 108, 96
    p.rect(24, BY, 644, BH, fill=C['bldg'], stroke=C['bldg_line'], pen=2)
    for x in (184, 344, 504, 584):
        p.line(x, BY, x, BY + BH, stroke=C['bldg_line'], pen=1.5)
    for k, (x, name) in enumerate(((24, 'Stair A'), (184, 'Stair B'), (344, 'Stair C'))):
        grp = 'Stair' + 'ABC'[k]
        p.label(x + 8, BY + 4, 60, 16, name, size=11, bold=True, fg=C['ink'])
        for wx in (x + 12, x + 32, x + 110, x + 130):          # flats: two floors of windows
            for wy in (BY + 28, BY + 50):
                p.rect(wx, wy, 14, 11, fill=C['win'], stroke=C['bldg_line'], pen=0.8)
        # the stairwell window lit while the stair light is on, the door, its lamp with the level
        p.rect(x + 62, BY + 26, 14, 36, stroke=C['bldg_line'], pen=0.8,
               fill_by=(O('Light/%s/On/out' % grp), C['win_lit'], C['win']))
        p.rect(x + 60, BY + 74, 18, 22, fill='#8a6d55', stroke=C['bldg_line'], pen=1)
        lamp(p, x + 90, BY + 82, grp, r=5, text='light')
    p.label(512, BY + 4, 64, 16, 'Sauna', size=11, bold=True, fg=C['ink'])
    val(p, 512, BY + 24, O('Sauna/Room_T'), w=66, size=11)
    oval(p, 518, BY + 56, 6, stroke=C['bldg_line'], fill_by=(O('Sauna/Heater/out'), WARM, LAMP_OFF))
    tag(p, 528, BY + 48, 'heater', w=46, size=9)
    p.rect(534, BY + 74, 18, 22, fill='#8a6d55', stroke=C['bldg_line'], pen=1)
    p.label(592, BY + 4, 70, 16, 'Laundry', size=11, bold=True, fg=C['ink'])
    state(p, 592, BY + 24, 70, O('Laundry/Live/out'), 'booked', 'free', tfg=C['val'], size=10, h=16)
    val(p, 590, BY + 44, O('Laundry/Dry_RH'), w=44, h=16, size=9)
    tag(p, 636, BY + 44, '%RH', w=28, size=9)
    p.rect(614, BY + 74, 18, 22, fill='#8a6d55', stroke=C['bldg_line'], pen=1)
    # ---- the walk in front: path lights, facade lights, the main entrance (snow melting)
    WY = 204
    p.rect(24, WY, 644, 36, fill=C['walk'], stroke=C['walk'], pen=1)
    snow_zone(p, 180, WY + 2, 172, 32, 'Entr')
    p.label(186, WY + 3, 84, 14, 'Main entrance', size=9, bold=True, fg='#2b2f33')
    p.value(292, WY + 3, O('Snow/Entr/Out_Pct'), w=56, h=14, size=9, fg='#1a4fae', bg=None, halign='right')
    p.value(186, WY + 18, O('Snow/Entr/State_Text'), w=160, h=14, size=9, fg='#2b2f33', bg=None, halign='left')
    for cx in (40, 76, 372, 398, 500, 528):
        snowflake(p, cx, WY + 18, r=6)
    lamp(p, 120, WY + 18, 'Path', r=6, text='path')
    lamp(p, 424, WY + 18, 'Path', r=6)
    lamp(p, 566, WY + 18, 'Facade', r=6, text='facade')
    lamp(p, 652, WY + 18, 'Facade', r=6)
    # ---- the places: row 1 (P01..P12) at the building, the driveway, row 2 (P13..P24)
    R1, DY, R2 = 246, 362, 424
    for i, pid in enumerate(PLACES[:24]):
        place_tile(p, 24 + 53 * (i % 12), R1 if i < 12 else R2, pid)
    p.rect(24, DY, 644, 58, fill=C['drive'], stroke=C['drive'], pen=1)
    posts = ((100, 'YardA', 'yard A'), (226, 'YardA', None), (420, 'YardB', 'yard B'), (546, 'YardB', None))
    for k in range(16):
        p.line(34 + 40 * k, DY + 47, 54 + 40 * k, DY + 47, stroke='white', pen=3)
    for cx, grp, t in posts:
        light_post(p, cx, DY + 18, grp, text=t)
    # ---- the ramp down to the garage, its lights and the gas alarm lamp
    RY = 546
    snow_zone(p, 24, RY, 176, 70, 'Ramp')
    for k in range(5):                                      # the slope
        p.line(150 + 9 * k, RY + 62, 160 + 9 * k, RY + 44, stroke='#8a9096', pen=1)
    p.label(30, RY + 4, 100, 16, 'Garage ramp', size=10, bold=True, fg='#2b2f33')
    p.value(30, RY + 22, O('Snow/Ramp/State_Text'), w=164, h=16, size=10, fg='#2b2f33', bg=None, halign='left')
    p.value(30, RY + 44, O('Snow/Ramp/Out_Pct'), w=50, h=16, size=10, fg='#1a4fae', bg=None, halign='left')
    p.value(84, RY + 44, O('Snow/Ramp/Power_kW'), w=60, h=16, size=10, fg='#1a4fae', bg=None, halign='left')
    for cx in (156, 184):
        snowflake(p, cx, RY + 12, r=6)
    lamp(p, 218, RY + 14, 'GarEnt', r=6)
    tag(p, 230, RY + 6, 'entrance light', w=84, size=9)
    val(p, 230, RY + 22, O('Light/GarEnt/Level'), w=46, h=14, size=8)
    oval(p, 218, RY + 54, 8, stroke=C['bldg_line'], pen=1.5, fill_by=(O('Garage/Lamp/Lamp/out'), RED, LAMP_OFF))
    tag(p, 230, RY + 46, 'gas alarm lamp', w=84, size=9)
    # legend
    for k, items in enumerate((((ST_IDLE, 'place idle'), (ST_HEAT, 'heating'), (ST_NOLOAD, 'no load')),
                               ((ST_OVL, 'overload'), (ST_MAX, 'max on-time'), (ST_OFF, 'disabled')),
                               ((SN_HOLD, 'melt: hold'), (SN_MELT, 'melting'), (SN_AFTER, 'after-run')),
                               ((SN_CUT, 'blocked (cold)'), (SN_FAULT, 'sensor fault'), (GA_GOOD, 'air good')),
                               ((GA_ST1, 'stage 1'), (GA_ST2, 'stage 2'), (GA_ALARM, 'gas alarm')))):
        legend(p, 324, RY + 15 * k, items)
    # ---- garage: two zones
    GY = 628
    garage_zone(p, 24, GY, 320, 176, 'Z1', 'Garage zone 1')
    garage_zone(p, 348, GY, 320, 176, 'Z2', 'Garage zone 2')


def site_v1():
    set_style('v1')
    p = npx.Page(W, H, background=C['bg'])
    nav(p, 'Housing yard')
    site_plan(p)
    right_column(p)
    return p


def site_v3():
    set_style('v3')
    p = npx.Page(W, H, background=C['bg'])
    nav(p, 'Housing yard at night')
    site_plan(p, night=True)
    right_column(p)
    return p


# ==================================================================================================== Site v2
def big_place(p, x, y, pid, w=104, h=84):
    o = lambda s: O('Outlets/%s/%s' % (pid, s))                                 # noqa: E731
    layers(p, x, y, w, h, ST_IDLE, [(o('Heat_Out/out'), ST_HEAT), (o('Max_Note/out'), ST_MAX),
                                    (o('NoLoad_Note/out'), ST_NOLOAD), (o('Ovl_Alm/out'), ST_OVL)])
    p.rect(x, y, w, h, stroke=C['grey'], pen=1.0, fill_by=(o('Enabled/out'), 'null', ST_OFF))
    p.popup(x + 4, y + 4, 50, pid, 'station:|slot:%s/Outlets/%s|view:Faceplate' % (YARD, pid),
            title='Place %s, apartment %s' % (pid, APT[pid]), size=popup_size(OUTLET_PAGE), position=POP_POS, h=22)
    p.label(x + 58, y + 7, 42, 16, APT[pid], size=10, bold=True, fg='#2b2f33', halign='right')
    plug_post(p, x + 6, y + 28, pid)
    opt_value(p, x + 46, y + 32, 56, 16, o('TTD_Min'), o('Has_Dep/out'), size=9, fg='#1a4fae')
    p.value(x + 46, y + 52, o('Kw_Plan'), w=56, h=16, size=9, fg='#2b2f33', bg=None, halign='left')


def site_v2():
    set_style('v2')
    p = npx.Page(W, H, background=C['bg'])
    nav(p, 'Housing yard')
    card(p, 8, 64, 676, 410, 'Parking places')
    tag(p, 200, 76, 'time to departure, planned kW; click a name', w=300, size=9)
    for i, pid in enumerate(PLACES[:24]):
        place_tile_x = 20 + 110 * (i % 6)
        place_tile_y = 104 + 90 * (i // 6)
        big_place(p, place_tile_x, place_tile_y, pid)
    card(p, 8, 482, 336, 132, 'Snow melting')
    for k, (z, t) in enumerate((('Entr', 'Main entrance'), ('Ramp', 'Garage ramp'))):
        x = 20 + 158 * k
        snow_zone(p, x, 516, 150, 90, z)
        p.label(x + 6, 520, 110, 16, t, size=10, bold=True, fg='#2b2f33')
        p.value(x + 6, 540, O('Snow/%s/State_Text' % z), w=138, h=16, size=10, fg='#2b2f33', bg=None, halign='left')
        p.value(x + 6, 562, O('Snow/%s/Out_Pct' % z), w=60, h=16, size=10, fg='#1a4fae', bg=None, halign='left')
        p.value(x + 70, 562, O('Snow/%s/Power_kW' % z), w=74, h=16, size=10, fg='#1a4fae', bg=None, halign='left')
        p.value(x + 6, 584, O('Snow/%s/Slab_T' % z), w=74, h=16, size=10, fg='#2b2f33', bg=None, halign='left')
        snowflake(p, x + 132, 526, r=6)
    card(p, 352, 482, 332, 132, 'Lights')
    groups = (('YardA', 'Yard A'), ('YardB', 'Yard B'), ('Path', 'Path'), ('Facade', 'Facade'),
              ('GarEnt', 'Gar. entr.'), ('StairA', 'Stair A'), ('StairB', 'Stair B'), ('StairC', 'Stair C'))
    for i, (g, t) in enumerate(groups):
        x, y = 364 + 80 * (i % 4), 520 + 46 * (i // 4)
        lamp(p, x + 8, y + 10, g, r=7)
        p.label(x + 20, y, 58, 14, t, size=8, bold=True, fg=C['ink'])
        val(p, x + 20, y + 15, O('Light/%s/Level' % g), w=46, h=14, size=8)
    card(p, 8, 622, 676, 190, 'Garage')
    garage_zone(p, 20, 656, 300, 148, 'Z1', 'Zone 1')
    garage_zone(p, 328, 656, 300, 148, 'Z2', 'Zone 2')
    oval(p, 654, 690, 12, stroke=C['bldg_line'], pen=1.5, fill_by=(O('Garage/Lamp/Lamp/out'), RED, LAMP_OFF))
    tag(p, 636, 708, 'alarm', w=40, size=9, halign='center')
    right_column(p)
    return p


SITES = {'v1': site_v1, 'v2': site_v2, 'v3': site_v3}


# ==================================================================================================== Outlet.px
def outlet_page():
    p = npx.Page(OUTLET_PAGE[0], OUTLET_PAGE[1], background=C['bg'], fit=True)
    card(p, 8, 8, 544, 50)
    val(p, 20, 12, O('Name'), w=310, h=16, size=11, fg=C['grey'])
    val(p, 20, 30, O('State_Text'), w=310, h=22, size=14, fg=C['ink'])
    oval(p, 348, 33, 8, stroke=C['bldg_line'], fill_by=(O('Heat_Out/out'), WARM, LAMP_OFF))
    tag(p, 360, 25, 'heating', w=60)
    oval(p, 440, 33, 8, stroke=C['bldg_line'], fill_by=(O('Cabin_Out/out'), WARM, LAMP_OFF))
    tag(p, 452, 25, 'cabin', w=60)

    card(p, 8, 66, 544, 236, 'Departure per weekday')
    tag(p, 240, 82, 'hour of the day: 7.50 = 07:30; none = no departure', w=300, size=9)
    for i, dn in enumerate(DAYN):
        y = 112 + 26 * i
        o = O('Dep_' + dn)
        p.label(20, y + 3, 40, 18, dn, size=11, bold=True, fg=C['ink'])
        opt_value(p, 64, y + 3, 80, 18, o, O('Has_' + dn + '/out'), size=12, fg=C['val'], none='none')
        p.step(150, y, '-1 h', o, -1.0, w=44, h=22)
        p.step(198, y, '-15', o, -0.25, w=44, h=22)
        p.step(246, y, '+15', o, 0.25, w=44, h=22)
        p.step(294, y, '+1 h', o, 1.0, w=44, h=22)
        p.button(346, y, 56, '07:00', o + '/set', '7', h=22)
        p.button(406, y, 56, 'none', o + '/set', '-1', h=22)

    card(p, 8, 310, 268, 170, 'One-off departure')
    opt_value(p, 20, 348, 90, 20, O('One_Off'), O('Has_One_Off/out'), size=12, fg=C['val'], none='none')
    state(p, 116, 350, 148, O('One_Off_Pending/out'), 'pending', 'none set', tfg=OK, size=10)
    for k, hh in enumerate((6, 7, 8)):
        p.button(20 + 60 * k, 376, 56, '%02d:00' % hh, O('One_Off/set'), str(hh), h=24)
    p.button(200, 376, 64, 'Cancel', O('One_Off/set'), '-1', h=24)
    for k, (t, inc) in enumerate((('-1 h', -1.0), ('-15', -0.25), ('+15', 0.25), ('+1 h', 1.0))):
        p.step(20 + 48 * k, 406, t, O('One_Off'), inc, w=44, h=24)
    tag(p, 20, 438, 'at', w=30)
    opt_value(p, 50, 438, 90, 18, O('One_Off_At'), O('Has_One_Off_At/out'), size=11, fg=C['val'], none='none')
    tag(p, 20, 458, 'replaces the weekday time once', w=244, size=9)

    card(p, 284, 310, 268, 170, 'Cabin, manual, enable')
    for k, (o, t, f, b1, a1, b2, a2) in enumerate((
            ('Cabin_En', 'cabin allowed', 'cabin blocked', 'Allow', 'true', 'Block', 'false'),
            ('Manual_On', 'manual ON', 'manual off', 'Start', 'true', 'Stop', 'false'),
            ('Enabled', 'enabled', 'DISABLED', 'Enable', 'true', 'Disable', 'false'))):
        y = 350 + 30 * k
        state(p, 296, y + 3, 120, O(o + '/out'), t, f, tfg=OK if k != 1 else AMBER,
              ffg=AMBER if k == 2 else C['grey'], size=11)
        p.button(420, y, 62, b1, O(o + '/set'), a1, h=24)
        p.button(486, y, 62, b2, O(o + '/set'), a2, h=24)
    tag(p, 296, 448, 'cabin: last 30 min before departure', w=244, size=9)

    card(p, 8, 488, 268, 196, 'Now')
    p.label(20, 525, 110, 18, 'departs in', size=11, fg=C['ink'])
    opt_value(p, 132, 524, 100, 18, O('TTD_Min'), O('Has_Dep/out'), size=11, fg=C['val'], none='no departure')
    for i, (t, o) in enumerate((('lead time', 'Lead_H'), ('heating from', 'On_At'),
                                ('departure at', 'Dep_At'), ('planned', 'Kw_Plan'), ('on this session', 'Sess_On_S'),
                                ('heated', 'Heated_S'))):
        if o in ('On_At', 'Dep_At'):        # -1 without a departure: the word 'none' instead (Has_Dep)
            p.label(20, 544 + 20 * i + 1, 110, 18, t, size=11, fg=C['ink'])
            opt_value(p, 132, 544 + 20 * i, 100, 18, O(o), O('Has_Dep/out'), size=11, fg=C['val'], none='none')
        else:
            row(p, 20, 544 + 20 * i, t, O(o), lw=110, vw=100)
    state(p, 20, 664, 240, O('Grant/out'), 'feeder: granted', 'feeder: not granted', tfg=OK, size=10, h=16)

    card(p, 284, 488, 268, 196, 'Energy')
    for i, (t, o) in enumerate((('this month', 'E_Month'), ('last month', 'E_Last'), ('total', 'E_Total'))):
        row(p, 296, 524 + 20 * i, t, O(o), lw=100, vw=110)
    state(p, 296, 586, 240, O('Estimated/out'), 'estimated: on-time x 0.6 kW', 'metered', tfg=AMBER, size=10, h=16)
    tag(p, 296, 610, 'per month', w=80, size=9)
    p.value(296, 628, O('Months'), w=244, h=16, size=9, fg=C['ink'], bg=None, halign='left', bold=False)
    row(p, 296, 652, 'current', O('Current_A'), lw=100, vw=70)
    tag(p, 470, 653, '-1 = no meter', w=78, size=8)

    card(p, 8, 692, 544, 80, 'Notes and alarms', size=13)
    p.value(20, 728, O('Note'), w=520, h=16, size=10, fg=C['ink'], bg=None, halign='left', bold=False)
    alarm(p, 20, 750, O('Ovl_Alm/out'), 'overload', w=110, size=10)
    alarm(p, 130, 750, O('NoLoad_Note/out'), 'no load', w=110, size=10)
    alarm(p, 240, 750, O('Max_Note/out'), 'max on-time', w=120, size=10)
    p.button(390, 746, 70, 'Reset', O('Reset/set'), 'true', h=24)
    p.button(466, 746, 74, 'Release', O('Reset/set'), 'false', h=24)
    return p


# ==================================================================================================== Booking.px
def calendar(p, x, y, kind, days, hours, x0, cw, title):
    card(p, x, y, 488, 262, title)
    for j, dn in enumerate(days):
        p.label(x0 + cw * j, y + 40, cw - 4, 16, DAYN[DAYS.index(dn)], size=11, bold=True, fg=C['ink'],
                halign='center')
    for r, hh in enumerate(hours):
        yy = y + 60 + 30 * r
        tag(p, x + 12, yy + 5, '%02d:00' % hh, w=46, size=10)
        for j, dn in enumerate(days):
            xx = x0 + cw * j
            p.rect(xx, yy, cw - 4, 26, fill='white', stroke='#c9ced4', pen=1)
            p.value(xx + 2, yy + 4, O('Book/%s/%s_%02d' % (kind, dn.capitalize(), hh)), w=cw - 8, h=18, size=11,
                    fg='#1a4fae', bg=None, halign='center')
    ly = y + 60 + 30 * len(hours) + 2
    # the live slot: there is no per-slot boolean, so it is marked by its name and apartment in a lit bar
    p.rect(x + 8, ly - 2, 472, 22, fill='#fff3c4', stroke='#e0b84a', pen=1)
    p.label(x + 14, ly + 1, 58, 16, 'live slot', size=9, bold=True, fg='#6b4a00')
    p.value(x + 74, ly + 1, O('Book/Live_%s_Slot' % kind), w=70, h=16, size=11, fg='#2b2f33', bg=None,
            halign='left')
    p.value(x + 148, ly + 1, O('Book/Live_%s_Apt' % kind), w=60, h=16, size=11, fg='#1a4fae', bg=None,
            halign='left')
    p.state(x + 212, ly + 1, 100, O('%s/Live/out' % kind), 'booked now', 'not booked', true_fg=OK,
            false_fg='#6b7178', size=10, h=16)
    if kind == 'Sauna':
        tag(p, x + 12, ly + 24, 'next', w=40, size=9)
        val(p, x + 52, ly + 24, O('Sauna/Next_Apt'), w=60, h=16, size=10)
        tag(p, x + 116, ly + 24, 'in', w=20, size=9)
        val(p, x + 136, ly + 24, O('Sauna/Min_To_Next'), w=70, h=16, size=10)
    state(p, x + 300, ly + 24, 176, O('Book/%s_Book_Bad/out' % kind), 'BOOKING TABLE ERROR', '', size=9, h=16)


def booking_page():
    p = npx.Page(W, H, background=C['bg'])
    nav(p, 'Sauna and laundry')
    calendar(p, 8, 64, 'Sauna', DAYS[:6], SAUNA_H, 76, 68, 'Sauna, 1 h slots')
    calendar(p, 504, 64, 'Laundry', DAYS, LAUNDRY_H, 562, 60, 'Laundry, 3 h slots')

    # ---- sauna
    card(p, 8, 334, 488, 478, 'Sauna')
    val(p, 20, 372, O('Sauna/Room_T'), w=140, h=34, size=24)
    tag(p, 166, 374, 'room', w=40)
    tagval(p, 166, 392, 'set', O('Sauna/Set_T'), lw=30, vw=80, fg=RED)
    for k, (t, inc) in enumerate((('-5', -5.0), ('-1', -1.0), ('+1', 1.0), ('+5', 5.0))):
        p.step(290 + 48 * k, 388, t, O('Sauna/Set_T'), inc, w=44, h=24)
    val(p, 20, 416, O('Sauna/State_Text'), w=456, h=22, size=13, fg=C['ink'])
    # heat-up trend: the history of Sauna/Room_T (Yard_Sauna_Room_T, 60 s), continued live
    p.chart(20, 444, 456, 170, O('Sauna/Room_T'), title='Room temperature')
    states = ((O('Sauna/Door_Open/out'), 'DOOR OPEN', 'door closed', AMBER),
              (O('Sauna/Heater/out'), 'heater ON', 'heater off', WARM),
              (O('Sauna/Budget_Ok/out'), 'budget ok', 'SHED by budget', OK),
              (O('Sauna/Live/out'), 'booked now', 'not booked', OK))
    for i, (o, t, f, c) in enumerate(states):
        state(p, 20, 622 + 20 * i, 200, o, t, f, tfg=c, ffg=RED if 'SHED' in f else C['grey'])
    for i, (t, o) in enumerate((('apartment', 'Sauna/Apt'), ('next', 'Sauna/Next_Apt'),
                                ('next in', 'Sauna/Min_To_Next'), ('last heat-up', 'Sauna/Last_Heat_Min'))):
        row(p, 240, 622 + 20 * i, t, O(o), lw=100, vw=120)
    for i, (o, t) in enumerate((('Sauna/Trip', 'over-temperature trip'), ('Sauna/Sensor_Fault', 'sensor fault'),
                                ('Sauna/No_Start', 'no start'), ('Sauna/Max_On', 'max on-time'))):
        alarm(p, 20 + 240 * (i % 2), 706 + 20 * (i // 2), O(o + '/out'), t, w=220)
    p.button(20, 750, 90, 'Reset', O('Sauna/Reset/set'), 'true', h=24)
    p.button(116, 750, 90, 'Release', O('Sauna/Reset/set'), 'false', h=24)
    tag(p, 220, 754, 'note', w=36)
    p.value(258, 754, O('Book/Sauna_Note'), w=218, h=16, size=10, fg=C['ink'], bg=None, halign='left', bold=False)
    row(p, 20, 784, 'trip at', O('Sauna/Trip_T'), lw=60, vw=100)
    row(p, 240, 784, 'max on', O('Sauna/Max_On_H'), lw=60, vw=100)

    # ---- laundry
    X = 504
    card(p, X, 334, 488, 478, 'Laundry and drying room')
    state(p, X + 12, 372, 130, O('Laundry/Live/out'), 'booked now', 'not booked', tfg=OK)
    tagval(p, X + 150, 372, 'apartment', O('Laundry/Apt'), lw=70, vw=60)
    tagval(p, X + 290, 372, 'ends in', O('Laundry/Min_To_End'), lw=50, vw=80)
    state(p, X + 12, 394, 130, O('Laundry/Auth/out'), 'tag accepted', 'no tag', tfg=OK, size=10)
    tagval(p, X + 150, 394, 'tag', O('Laundry/Tag'), lw=70, vw=100)
    state(p, X + 290, 394, 180, O('Laundry/Book_Open/out'), 'machines open', 'machines locked', tfg=OK, size=10)
    heads = (('machine', 12), ('enabled', 140), ('running', 204), ('finishing', 268), ('current', 340),
             ('energy', 410))
    for t, dx in heads:
        tag(p, X + dx, 426, t, w=64, size=9)
    for i, (m, name) in enumerate((('W1', 'Washer 1'), ('W2', 'Washer 2'), ('D1', 'Tumble dryer'),
                                   ('C1', 'Drying cabinet'))):
        y = 446 + 24 * i
        p.label(X + 12, y + 1, 120, 18, name, size=11, fg=C['ink'])
        p.lamp(X + 160, y + 10, O('Laundry/%s_Enable/out' % m), r=6, true=OK, false=LAMP_OFF)
        p.lamp(X + 224, y + 10, O('Laundry/%s_Run/out' % m), r=6, true=C['val'], false=LAMP_OFF)
        p.lamp(X + 288, y + 10, O('Laundry/%s_Finishing/out' % m), r=6, true=AMBER, false=LAMP_OFF)
        val(p, X + 340, y, O('Laundry/%s_I' % m), w=66)
        val(p, X + 410, y, O('Laundry/%s_kWh' % m), w=70)
    tag(p, X + 12, 546, 'enabled: booked and tag accepted; finishing: the booking ended, the program runs to its end',
        w=464, size=8)
    p.label(X + 12, 572, 200, 20, 'Drying room', size=13, bold=True, fg=C['ink'])
    val(p, X + 12, 598, O('Laundry/Dry_RH'), w=120, h=34, size=24)
    tag(p, X + 136, 610, '%RH', w=40)
    tagval(p, X + 190, 600, 'heater on above', O('Laundry/RH_On'), lw=110, vw=60, unit='%RH', uw=36)
    tagval(p, X + 190, 620, 'off below', O('Laundry/RH_Off'), lw=110, vw=60, unit='%RH', uw=36)
    p.lamp(X + 18, 655, O('Laundry/Dry_Heater_Cmd/out'), r=6, true=WARM, false=LAMP_OFF)
    tag(p, X + 30, 646, 'drying heater', w=100)
    state(p, X + 150, 646, 180, O('Laundry/Dry_Ok/out'), 'budget ok', 'SHED by budget', tfg=OK, ffg=RED, size=10)
    for i, (t, o) in enumerate((('run-on', 'Laundry/Run_On_Min'), ('max drying', 'Laundry/Dry_Max_H'),
                                ('price', 'Laundry/Price'), ('expensive hold', 'Laundry/Price_Max_Min'))):
        row(p, X + 12 + 236 * (i % 2), 676 + 22 * (i // 2), t, O(o), lw=104, vw=110)
    tag(p, X + 12, 726, 'booking note', w=100)
    p.value(X + 12, 744, O('Book/Laundry_Note'), w=464, h=16, size=10, fg=C['ink'], bg=None, halign='left',
            bold=False)
    return p


# ==================================================================================================== ord check
def page_ords(xml_text):
    out = []
    for e in ET.fromstring(xml_text.encode('utf-8')).iter():
        for a in ('ord', 'hyperlink'):
            v = e.get(a)
            if v and v != 'slot:':
                out.append((e.tag, v))
    return out


def has_out(n):
    return n.type is not None and (n.type.startswith('control:') or n.type.startswith('kitControl:'))


def resolve(root, base, ordv, binding=None):
    """None if the ord is there in the bog, else what is missing ('EXTRA': a view the deploy commands make)."""
    view = None
    if ordv.startswith('station:|slot:'):
        parts = ordv.split('|')
        path = parts[1][len('slot:'):]
        view = next((x[len('view:'):] for x in parts[2:] if x.startswith('view:')), None)
    elif ordv.startswith('slot:'):
        path = base + '/' + ordv[len('slot:'):]
    else:
        return 'unknown ord form'
    if binding == 'WbViewBinding':                 # a chart: the point must keep a history
        n = root.find(path)
        ok = n is not None and any((c.type or '').startswith('history:') for c in n.children)
        return None if ok else 'no history extension on %s' % path
    if view is not None:
        n = root.find(path)
        if n is None:
            return 'no component %s' % path
        v = n.get(view)
        if v is not None and v.type == 'baja:PxView':
            return None
        return 'EXTRA' if (path, view) in EXTRA_VIEWS else 'no view %s on %s' % (view, path)
    n = root.find(path)
    if n is not None and n.is_component():
        return None if has_out(n) else 'no out on %s (%s)' % (path, n.type)
    comp_path, last = path.rsplit('/', 1)
    c = root.find(comp_path)
    if c is None or not c.is_component():
        return 'no component %s' % comp_path
    if last == 'out':
        return None if has_out(c) else 'no out on %s (%s)' % (comp_path, c.type)
    if last == 'set':
        ok = c.type in ('control:NumericWritable', 'control:BooleanWritable', 'control:StringWritable')
        return None if ok else 'no action set on %s (%s)' % (comp_path, c.type)
    s = c.get(last)                       # a status property of a Program (the booking slots)
    if s is not None and (s.type or '').startswith('baja:Status'):
        return None
    return 'no slot %s on %s' % (last, comp_path)


def check_ords(root, pages):
    missing, extra, n = [], set(), 0
    for fname, xml_text, bases in pages:
        for binding, o in page_ords(xml_text):
            for base in bases:
                n += 1
                r = resolve(root, base, o, binding)
                if r == 'EXTRA':
                    v = o.split('view:')[1]
                    extra.add('pages link to view %s: made by `%s`' % (v, EXTRA_VIEWS[(YARD, v)]))
                elif r:
                    missing.append('%s [%s] %s: %s' % (fname, base, o, r))
    return missing, sorted(extra), n


# ==================================================================================================== preview samples
def samples():
    """A winter evening for the previews: snowing, the ramp melting, some places heating, one overload, one place
    without load, one disabled, zone 1 ventilating, EV paused by the budget."""
    s = {'slot:Clock/Text': 'Mon 05:42  (model)', 'slot:IO/Tout': '-12.4 °C', 'slot:IO/Snowing': True,
         'slot:IO/Snow_Mmh': '0.80', 'slot:Wx/Cloud': '0.9', 'slot:IO/Lux': '2.0',
         'slot:Light/Astro/Sunrise_Text': '09:14', 'slot:Light/Astro/Sunset_Text': '15:21',
         'slot:Outlets/P01/Lead_H': '1.00 hr', 'slot:Site/Price_Text': 'normal', 'slot:Site/Snow_Lock_Min': '0.0 min',
         'slot:Site/Main_kW': '96.4 kW', 'slot:Site/P_Max_kW': '120.0 kW', 'slot:Site/Base_kW': '20.0 kW',
         'slot:Site/Holders/P_Snow_Ramp_kW': '9.0 kW', 'slot:Site/Holders/P_Snow_Entr_kW': '3.6 kW',
         'slot:Site/Holders/P_Outlets_kW': '14.2 kW', 'slot:Site/Holders/P_Sauna_kW': '0.0 kW',
         'slot:Site/Holders/P_Dry_Heat_kW': '2.0 kW', 'slot:Site/Holders/P_EV_kW': '33.1 kW',
         'slot:Site/Holders/P_Laundry_kW': '4.1 kW', 'slot:Site/Holders/P_Lights_kW': '2.4 kW',
         'slot:Site/Holders/P_Garage_kW': '0.5 kW', 'slot:Site/Shed_EV6': True, 'slot:Site/Holders/Shed_EV': True, 'slot:Site/N_Shed': '1',
         'slot:Snow/Ramp/Melt': True, 'slot:Snow/Entr/Hold': True, 'slot:Snow/Ramp/State_Text': 'MELT', 'slot:Snow/Ramp/Out_Pct': '50 %',
         'slot:Snow/Ramp/Power_kW': '9.0 kW', 'slot:Snow/Entr/State_Text': 'HOLD', 'slot:Snow/Entr/Out_Pct': '60 %',
         'slot:Garage/Z1/Fan_Run': True, 'slot:Garage/Z1/Stage1': True, 'slot:Garage/Z1/State_Text': 'STAGE 1', 'slot:Garage/Z2/State_Text': 'GOOD',
         'slot:Garage/Z1/CO_ppm': '34.20', 'slot:Garage/Z2/CO_ppm': '6.10', 'slot:Garage/Z1/NO2_ppm': '0.31',
         'slot:Garage/Z2/NO2_ppm': '0.08', 'slot:Garage/Z1/Fan_Speed': '50 %', 'slot:Garage/Z2/Fan_Speed': '0 %',
         'slot:Garage/Z1/Stage': '1', 'slot:Garage/Z2/Stage': '0', 'slot:Garage/Z1/Fan_kW': '0.50 kW',
         'slot:Garage/Z2/Fan_kW': '0.00 kW', 'slot:Sauna/Room_T': '24.0 °C', 'slot:Laundry/Dry_RH': '52.0',
         'slot:Light/GarEnt/Level': '100 %'}
    for g, on, lvl in (('YardA', True, '30 %'), ('YardB', True, '30 %'), ('Path', True, '30 %'),
                       ('Facade', True, '100 %'), ('GarEnt', True, '100 %'), ('StairA', False, '0 %'),
                       ('StairB', True, '100 %'), ('StairC', True, '10 %')):
        s['slot:Light/%s/On' % g] = on
        s['slot:Light/%s/Dimmed' % g] = on and lvl not in ('100 %',)
        s['slot:Light/%s/Level' % g] = lvl
    heat = {'P01', 'P03', 'P05', 'P06', 'P08', 'P09', 'P14', 'P16', 'P22'}
    for pid in PLACES:
        o = 'slot:Outlets/%s/' % pid
        s[o + 'Enabled'] = pid != 'P19'
        s[o + 'Heat_Out'] = pid in heat
        s[o + 'TTD_Min'] = '%d.0 min' % (40 + 7 * PLACES.index(pid) % 90) if pid in heat or pid in ('P02', 'P10') \
            else '-1.0 min'
        s[o + 'Kw_Plan'] = '0.60 kW'
        s[o + 'Has_Dep'] = pid in heat or pid in ('P02', 'P10')
        s[o + 'Load_Seen'] = pid in heat and PLACES.index(pid) < 12
    s['slot:Outlets/P01/Cabin_Out'] = True
    s['slot:Outlets/P10/NoLoad_Note'] = True
    s['slot:Outlets/P20/Ovl_Alm'] = True
    # booking
    for kind, tab, hours in (('Sauna', BOOK['sauna'], SAUNA_H), ('Laundry', BOOK['laundry'], LAUNDRY_H)):
        for dn in DAYS:
            for hh in hours:
                s['slot:Book/%s/%s_%02d' % (kind, dn.capitalize(), hh)] = tab.get(dn, {}).get(str(hh)) or ''
    s.update({'slot:Book/Live_Sauna_Slot': 'mon18', 'slot:Book/Live_Sauna_Apt': 'A3', 'slot:Sauna/Live': True,
              'slot:Sauna/Min_To_Next': '0 min', 'slot:Book/Live_Laundry_Slot': '', 'slot:Book/Live_Laundry_Apt': '',
              'slot:Sauna/Room_T': '62.5 °C', 'slot:Sauna/Set_T': '80.0 °C', 'slot:Sauna/Heater': True,
              'slot:Sauna/Budget_Ok': True, 'slot:Sauna/State_Text': 'HEATING UP for A3',
              'slot:Sauna/Apt': 'A3', 'slot:Sauna/Next_Apt': 'A3', 'slot:Book/Sauna_Note': 'ok',
              'slot:Book/Laundry_Note': 'ok', 'slot:Laundry/Dry_Ok': True, 'slot:Laundry/Dry_Heater_Cmd': True,
              'slot:Laundry/Apt': '', 'slot:Laundry/Tag': ''})
    return s


def outlet_samples():
    return {'slot:Name': 'P01  apartment A6  (current meter)', 'slot:Has_Dep': True, 'slot:Current_A': '2.41 A',
            'slot:State_Text': 'HEATING to 07:00', 'slot:Heat_Out': True, 'slot:Cabin_Out': False,
            'slot:Dep_Mon': '7.00 hr', 'slot:Dep_Tue': '7.00 hr', 'slot:Dep_Wed': '7.00 hr', 'slot:Dep_Thu': '7.00 hr',
            'slot:Dep_Fri': '7.00 hr', 'slot:Dep_Sat': '-1.00 hr', 'slot:Dep_Sun': '-1.00 hr',
            'slot:One_Off': '-1.00 hr', 'slot:One_Off_At': '-1.00 hr', 'slot:Cabin_En': True, 'slot:Enabled': True,
            'slot:Grant': True, 'slot:TTD_Min': '78.0 min', 'slot:Lead_H': '2.00 hr', 'slot:On_At': '5.00 hr',
            'slot:Dep_At': '7.00 hr', 'slot:Kw_Plan': '0.60 kW', 'slot:Sess_On_S': '1080 s', 'slot:Heated_S': '1080 s',
            'slot:E_Month': '14.212 kWh', 'slot:E_Last': '41.870 kWh', 'slot:E_Total': '212.405 kWh',
            'slot:Months': '1:41.9 2:38.2 12:14.2', 'slot:Lost_S': '0 s',
            'slot:Note': 'heating since 05:00, lead 2.0 h at -12.4 degC'}


# ==================================================================================================== main
def emit(fname, p, verbose):
    path = os.path.join(OUT, fname)
    p.write(path, check=False)
    f = p.overlaps()
    print('%-14s %4dx%-4d %7d bytes  %3d buttons  %d findings' % (fname, p.w, p.h, os.path.getsize(path),
                                                                    len(p.buttons), len(f)))
    for line_ in f:
        print('    ' + line_)
    if verbose:
        rows = (['%4d %4d  %-10s %s' % (round(x), round(y), t, a) for t, a, x, y in p.buttons] if p.fit
                else p.positions())
        print('\n'.join('    ' + s for s in rows))
    return len(f)


def main(argv):
    style = 'v1'
    if '--style' in argv:
        style = argv[argv.index('--style') + 1]
        assert style in SITES, 'style: v1, v2 or v3'
    preview = '--no-preview' not in argv
    verbose = '-v' in argv
    os.makedirs(OUT, exist_ok=True)
    pages = []                            # (file, page, bases, samples)
    if '--versions' in argv:
        for v in ('v1', 'v2', 'v3'):
            pages.append(('Site_%s.px' % v, SITES[v](), [YARD], samples()))
    site = SITES[style]()
    pages.append(('Site.px', site, [YARD], samples()))
    set_style(style)
    pages.append(('Outlet.px', outlet_page(), ['%s/Outlets/%s' % (YARD, i) for i in PLACES], outlet_samples()))
    set_style(style)
    pages.append(('Booking.px', booking_page(), [YARD], samples()))
    total = sum(emit(f, p, verbose) for f, p, _, _ in pages)
    doc = nbog.parse(os.path.join(HERE, 'Yard.bog'))
    missing, extra, n = check_ords(doc.root, [(f, p.xml(), b) for f, p, b, _ in pages])
    print('ord check: %d ords checked against Yard.bog (pop-up on %d places), %d missing' % (n, len(PLACES),
                                                                                           len(missing)))
    for line_ in missing:
        print('  MISSING ' + line_)
    for line_ in extra:
        print('  note: ' + line_)
    yard = doc.root.find(YARD)
    kids = {c.name for c in yard.children if c.is_component() and c.type != 'baja:PxView'}
    clash = [v for v, _ in VIEWS if v in kids]
    for v in clash:
        print('  CLASH view %s has the name of a component of %s' % (v, YARD))
    if preview:
        import pxrender
        os.makedirs(PREV, exist_ok=True)
        for f, _, _, smp in pages:
            print('preview', os.path.relpath(pxrender.render(os.path.join(OUT, f),
                                                             os.path.join(PREV, f.replace('.px', '.png')), smp), HERE))
        if '--versions' in argv:
            dst = pxrender.side_by_side([os.path.join(PREV, 'Site_%s.png' % v) for v in ('v1', 'v2', 'v3')],
                                        os.path.join(PREV, 'site-versions.png'), scale=0.6,
                                        labels=['v1: plan on cards', 'v2: schematic tiles', 'v3: plan at night'])
            print('preview', os.path.relpath(dst, HERE))
    return 1 if missing or total or clash else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
