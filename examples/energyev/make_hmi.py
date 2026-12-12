#!/usr/bin/env python3
"""make_hmi.py - the operator pages of the energy / EV charging site (Niagara 4.15 Px), offline, on top of
the skill's scripts/npx.py.

  px/Site.px      view `Site` of /EnergyEV (the PxView is in EnergyEV.bog): power flow. Grid, PV, building and EV
                  as drawn blocks with large kW values, a busbar between them, a flow bar on each line (import to
                  the right, export to the left), currents per phase against the fuse; the running period's
                  forecast gauge with its limit, today's energy, cost and self-consumption, the site alarms.
  px/CarPark.px   view `CarPark` of /EnergyEV: header card (available current and EV current per phase, EV total,
                  charging / paused / at-risk counts, strategy selector), the car park with one tile per charger
                  (state colour, current bar against 16 A, offer, phases, session energy, time to departure,
                  class, alarm lamp); the charger's name opens its pop-up.
  px/Charger.px   ONE pop-up page for every charger: relative ords, each CHxx folder has `PxView 'Faceplate'` to
                  this file (in EnergyEV.bog), so the page shows the charger it is opened on; two trends (the
                  histories of I1 and Offer_Out, one per charger).
  px/Prices.px    view `Prices` of /EnergyEV: 48 hourly spot prices as bars coloured cheap / normal / expensive
                  (negatives below the axis), the planned EV energy of all chargers per hour as a thin bar beside
                  each price (right scale), a mark under each hour of today with a shed stage, a now bar, the
                  price state, the plan of every charger.
  px/PeakPage.px  view `PeakPage` of /EnergyEV (not `Peak`: that is the folder): forecast gauge with the limit, the shedding ladder as a row of stage
                  tiles with live state and countdown, the month's peak with its time stamp, energy and cost cards.
  px/positions.txt  the buttons of every page with their screen position (Workbench maximised, 1400 x 1050).

  make_hmi.py [-v]   writes the pages, prints the overlap findings of each, checks every ord of every page
                     against EnergyEV.bog (the pop-up against every charger) and exits 1 if one is missing.
                     -v also prints the button positions.

Style: cards with headings, large values, alarm lamps, button rows, simple drawn symbols (pylon, PV panel, house,
charger post and car), flow lines in fixed colours. Canvas 1000 x 820 (fits the viewer without scrolling).
Ords are relative to /EnergyEV (`slot:...`); only page links and pop-ups use `station:|slot:/EnergyEV...`.
The values per hour are slots of Programs: price `Price/Spot/p00`, class booleans `kc00` / `kn00` / `kx00`, planned
EV kWh `Sched/Scheduler/ev00`, shed hour `Peak/PeakLimit/sf00`; every other value is a point or a kitControl block.
"""
import json
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public repo layout, or beside skill/
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
import npx  # noqa: E402
import nbog  # noqa: E402

SITE = '/EnergyEV'
OUT = os.path.join(HERE, 'px')
STATION_DIR = 'px/energyev'
CHARGERS = [c['id'] for c in json.load(open(os.path.join(HERE, 'chargers.json')))['chargers']]
LADDER = json.load(open(os.path.join(HERE, 'site.json')))['ladder']
VIEWS = (('Site', 'Power flow'), ('CarPark', 'Car park'), ('Prices', 'Prices'), ('PeakPage', 'Peak'))
# views a page links to that the deploy commands make (`nia.sh web pxview`), not EnergyEV.bog: reported, not failed
EXTRA_VIEWS = {(SITE, v): 'nia.sh web pxview %s %s file:^%s/%s.px' % (SITE, v, STATION_DIR, v)
               for v in ('CarPark', 'Prices', 'PeakPage')}

DARK, GREY, VAL = '#2b2f33', '#6b7178', '#1f5fd0'
OK, IDLE, LAMP_ON, LAMP_OFF, AMBER = '#1e8e3e', '#c8ccd0', '#d93a32', '#b8bcbf', '#c0602a'
GRID_C, PV_C, BLDG_C, EV_C, EXP_C = '#5b6670', '#e0a100', '#c0602a', '#1f5fd0', '#2e9e5b'   # flow lines
ST_FREE, ST_PLUG, ST_RUN, ST_PAUSE, ST_FAULT = '#e3e5e8', '#d3e2f7', '#bfe5c6', '#f7e08a', '#f4b6b2'
CHEAP, NORMAL, DEAR, PRICE_BAR, EV_BAR = '#2e9e5b', '#c8ccd0', '#d93a32', '#5b7fae', '#6a3d9a'
BG = '#f3f4f6'
W, H = 1000, 820
CHARGER_PAGE = (900, 732)                 # 560 of values, a column of two trends on the right                 # pop-up page (fit=True); window = page + 56 x 98
POP_POS = (420, 110)                      # window position on a 1400 x 1050 screen: over the right part of the tiles


def popup_size(page):
    return page[0] + 56, page[1] + 98


# ---- small helpers --------------------------------------------------------------------------------------------------
def tag(p, x, y, text, w=34, size=10, fg=GREY, halign='left'):
    p.label(x, y + 1, w, 16, text, size=size, fg=fg, halign=halign)


def val(p, x, y, ordv, w=62, size=11, fg=VAL, h=18, bold=True, fmt='%out.value%'):
    p.value(x, y, ordv, w=w, h=h, size=size, fg=fg, bg=None, halign='left', bold=bold, fmt=fmt)


def tagval(p, x, y, text, ordv, lw=34, vw=62, fg=VAL, unit=None, uw=40):
    tag(p, x, y, text, w=lw)
    val(p, x + lw, y, ordv, w=vw, fg=fg)
    if unit:
        tag(p, x + lw + vw + 2, y, unit, w=uw)


def row(p, x, y, text, ordv, lw=130, vw=86, fg=VAL, unit=None, uw=40):
    """One line of a card: name, live value, a unit for points without one (the cost points)."""
    p.label(x, y + 1, lw, 18, text, size=11, fg=DARK)
    val(p, x + lw + 2, y, ordv, w=vw, fg=fg)
    if unit:
        tag(p, x + lw + 4 + vw, y, unit, w=uw)


def tag_opt(p, x, y, text, ordv, has, lw=34, vw=62, fg=VAL, none='none'):
    """Name and live value, the value shown only while the boolean `has` is true; in its place the word `none`
    while it is false (a value of -1 meaning "not set" is never shown as a number)."""
    tag(p, x, y, text, w=lw)
    p.el('BoundLabel', {'layout': p.layout(x + lw, y, vw, 18), 'font': npx.font(11, True), 'foreground': fg,
                        'halign': 'left'},
         [p.binding('BoundLabelBinding', ordv, ['<ObjectToString name="text" format="%out.value%"/>'],
                    statusEffect='none'),
          p.binding('ValueBinding', has, [p.bool_to('visible', 'Boolean', 'true', 'false')])])
    p.state(x + lw, y, vw, has, '', none, true_fg=GREY, false_fg=GREY, size=11, bold=False, h=18)
    p.boxes.pop()                         # the word sits exactly where the hidden value is: one of them shows


def alarm(p, x, y, ordv, text, w=200):
    p.lamp(x + 6, y + 9, ordv, r=6, true=LAMP_ON, false=LAMP_OFF)
    p.label(x + 18, y, w - 18, 18, text, size=11, fg=DARK)


def nav(p, title):
    """Header of the four site pages: title, model time, one button per page."""
    p.card(8, 8, 984, 50)
    p.label(20, 16, 300, 30, title, size=16, bold=True, fg=DARK)
    p.value(330, 23, 'slot:Clock/Time_Text', w=180, h=20, size=11, fg=DARK, bg=None, halign='left', bold=False)
    for i, (view, text) in enumerate(VIEWS):
        p.link(520 + 116 * i, 20, 108, text, 'station:|slot:%s|view:%s' % (SITE, view))


def vbar(p, x, y, w, h, ordv, lo, hi, fill, bg='white', show_by=None, stacked=False):
    """A standing bar (Bargraph, vertical): fills from lo at the bottom up to the value. show_by: a boolean that
    must be true for the bar to show (hides it while false). stacked=True: drawn on purpose exactly over the bar
    before it (only one of them shows at a time), so it is left out of the overlap check."""
    kids = [p.binding('ValueBinding', ordv, ['<INumericToNumber name="value"/>'])]
    if show_by:
        kids.append(p.binding('ValueBinding', show_by, [p.bool_to('visible', 'Boolean', 'true', 'false')]))
    p.el('Bargraph', {'layout': p.layout(x, y, w, h), 'min': npx.d(lo), 'max': npx.d(hi), 'fill': fill,
                         'background': bg, 'orientation': 'vertical', 'valueVisible': 'false',
                         'scaleVisible': 'false'}, kids)
    if stacked:
        p.boxes.pop()
    return p


def hide_edges(p, x, y, w, h, behind='white'):
    """A Bargraph draws a thin outline round its whole box (seen on 4.15): four lines in the colour behind the bar,
    over the box's edge pixels, hide it (they take about 1.5 px off each side of the bar)."""
    for x1, y1, x2, y2 in ((x + 0.5, y - 1, x + 0.5, y + h + 1), (x + w - 0.5, y - 1, x + w - 0.5, y + h + 1),
                           (x - 1, y + 0.5, x + w + 1, y + 0.5), (x - 1, y + h - 0.5, x + w + 1, y + h - 0.5)):
        p.line(x1, y1, x2, y2, stroke=behind, pen=2.5)


def hbar(p, x, y, w, h, ordv, lo, hi, fill, bg='white', stacked=False, behind='white'):
    """A horizontal bar. stacked=True: drawn on purpose exactly over the bar before it (a second layer of the same
    box), so it is left out of the overlap check."""
    p.el('Bargraph', {'layout': p.layout(x, y, w, h), 'min': npx.d(lo), 'max': npx.d(hi), 'fill': fill,
                      'background': bg, 'orientation': 'horizontal', 'valueVisible': 'false', 'scaleVisible': 'false'},
         [p.binding('ValueBinding', ordv, ['<INumericToNumber name="value"/>'])])
    if stacked:
        p.boxes.pop()
    if behind:
        hide_edges(p, x, y, w, h, behind)


def two_way_bar(p, x, y, w, h, ordv, neg, pos, pos_fill, neg_fill):
    """A flow bar with its zero in the middle: positive values grow to the right (0..pos), negative ones to the
    left (0..-neg). The left half is a bar with the colours swapped: white fills from -neg up to the value, the
    coloured background is left between the value and zero."""
    half = w / 2.0
    hbar(p, x, y, half, h, ordv, -neg, 0, 'white', bg=neg_fill)
    hbar(p, x + half, y, half, h, ordv, 0, pos, pos_fill)


def state_rect(p, x, y, w, h, layers, base, stroke=GREY, pen=1.0):
    """A box whose fill follows several booleans: one rect per boolean over the base colour, see-through while
    its boolean is false (the last true one wins)."""
    p.rect(x, y, w, h, fill=base, stroke=stroke, pen=pen)
    for ordv, colour in layers:
        p.rect(x, y, w, h, stroke=stroke, pen=pen, fill_by=(ordv, colour, 'null'))


# ---- drawn symbols --------------------------------------------------------------------------------------------------
def pylon(p, x, y, c=GRID_C):
    """Transmission tower in a 56 x 56 box."""
    for a, b in (((28, 2), (12, 54)), ((28, 2), (44, 54)), ((8, 14), (48, 14)), ((12, 26), (44, 26)),
                 ((22, 14), (38, 26)), ((34, 14), (18, 26)), ((18, 26), (40, 54)), ((38, 26), (16, 54))):
        p.line(x + a[0], y + a[1], x + b[0], y + b[1], stroke=c, pen=2)


def pv_panel(p, x, y):
    p.ellipse(x + 36, y, 18, 18, fill='#f2c94c', stroke='#d9a400', pen=1.2)
    p.polygon([(x + 2, y + 52), (x + 12, y + 22), (x + 50, y + 22), (x + 40, y + 52)], fill='#2f5d8a', stroke=DARK, pen=1.5)
    p.line(x + 7, y + 37, x + 45, y + 37, stroke='#a9c4e0', pen=1)
    p.line(x + 21, y + 52, x + 31, y + 22, stroke='#a9c4e0', pen=1)


def house(p, x, y):
    p.polygon([(x + 2, y + 26), (x + 28, y + 4), (x + 54, y + 26)], fill='#e9d3c4', stroke=DARK, pen=1.5)
    p.rect(x + 8, y + 26, 40, 28, fill='white', stroke=DARK, pen=1.5)
    for wx in (x + 13, x + 35):
        p.rect(wx, y + 31, 9, 8, fill='#d3e2f7', stroke=DARK, pen=1)
    p.rect(x + 24, y + 40, 9, 14, fill='#c8ccd0', stroke=DARK, pen=1)


def car(p, x, y, w, h, fill_by=None, fill=None, stroke=DARK):
    """Side view of a car in a w x h box: body and two wheels."""
    pts = [(0.0, 0.78), (0.04, 0.5), (0.22, 0.42), (0.36, 0.12), (0.68, 0.12), (0.82, 0.42), (0.97, 0.5), (1.0, 0.78)]
    p.polygon([(x + a * w, y + b * h) for a, b in pts], fill=fill, stroke=stroke, pen=1.5, fill_by=fill_by)
    for cx in (0.22, 0.76):
        r = 0.16 * h
        p.ellipse(x + cx * w - r, y + 0.78 * h - r, 2 * r, 2 * r, fill='#444b52' if fill_by is None else None,
                  stroke=stroke, pen=1.2, fill_by=None if fill_by is None else (fill_by[0], '#444b52', 'null'))


def post(p, x, y, h=54, screen_by=None):
    """Charger post: a dark column with a small screen (green while the charger is enabled to charge)."""
    p.rect(x, y, 18, h, fill='#5b6670', stroke=DARK, pen=1.2)
    p.rect(x + 4, y + 6, 10, 9, fill='#9aa0a6', stroke=DARK, pen=1, fill_by=screen_by)
    p.ellipse(x + 5, y + 24, 8, 8, fill='#2b2f33', stroke=DARK, pen=1)


def ev_symbol(p, x, y):
    post(p, x + 2, y + 2, h=50, screen_by=None)
    p.line(x + 20, y + 30, x + 26, y + 40, stroke=DARK, pen=1.5)
    car(p, x + 24, y + 22, 32, 30, fill='#d3e2f7')


def arrow(p, x, y, direction, c):
    k = 7
    pts = {'right': [(x + k, y), (x - k, y - k), (x - k, y + k)], 'left': [(x - k, y), (x + k, y - k), (x + k, y + k)]}
    p.polygon(pts[direction], fill=c, stroke=c, pen=1)


# ==================================================================================================== Site.px
def site_page():
    p = npx.Page(W, H, background=BG)
    nav(p, 'Power flow')

    p.card(8, 64, 648, 748, 'Power now')
    # busbar and the four lines (drawn as pipes: the overlap check keeps texts off them)
    LY1, LY2 = 255, 525
    p.pipe([(196, LY1), (326, LY1)], GRID_C, 6)
    p.pipe([(196, LY2), (326, LY2)], PV_C, 6)
    p.pipe([(338, LY1), (468, LY1)], BLDG_C, 6)
    p.pipe([(338, LY2), (468, LY2)], EV_C, 6)
    p.rect(326, 180, 12, 420, fill=DARK, stroke=DARK, pen=1)
    arrow(p, 312, LY2, 'right', PV_C)
    arrow(p, 456, LY1, 'right', BLDG_C)
    arrow(p, 456, LY2, 'right', EV_C)
    # flow bars above the lines: length = power; the grid's grows to the busbar on import, away from it on export
    tag(p, 204, 210, 'export', w=56, size=9)
    tag(p, 264, 210, 'import', w=56, size=9, halign='right')
    two_way_bar(p, 204, 230, 116, 12, 'slot:IO/Main_kW', 60, 180, GRID_C, EXP_C)
    hbar(p, 204, 500, 116, 12, 'slot:IO/PV_kW', 0, 60, PV_C)
    hbar(p, 346, 230, 116, 12, 'slot:PV/Bldg_kW', 0, 180, BLDG_C)
    hbar(p, 346, 500, 116, 12, 'slot:PV/EV_kW', 0, 140, EV_C)
    for x, y, t in ((204, 264, '-60 .. 180 kW'), (204, 534, '0 .. 60 kW'), (346, 264, '0 .. 180 kW'),
                    (346, 534, '0 .. 140 kW')):
        tag(p, x, y, t, w=116, size=9, halign='center')

    def block(x, y, title, sub, symbol, big, rows):
        p.rect(x, y, 172, 170, fill='#f7f8fa', stroke=DARK, pen=2)
        symbol(p, x + 10, y + 10)
        p.label(x + 76, y + 14, 90, 22, title, size=14, bold=True, fg=DARK)
        tag(p, x + 76, y + 38, sub, w=90, size=9)
        p.value(x + 10, y + 74, big, w=152, h=36, size=24, fg=VAL, bg=None, halign='left')
        for i, r in enumerate(rows):
            r(x + 10, y + 118 + 22 * i)

    block(24, 170, 'Grid', 'import +', pylon, 'slot:IO/Main_kW',
          [lambda x, y: tagval(p, x, y, 'price', 'slot:Price/Cost_Now_c', lw=40, vw=56, unit='c/kWh', uw=50),
           lambda x, y: p.state(x, y, 150, 'slot:Meter/Meter_Lost/out', 'METER LOST', 'meter ok', true_fg=LAMP_ON,
                                false_fg=OK, size=11, h=18)])
    block(24, 440, 'PV', '60 kWp', pv_panel, 'slot:IO/PV_kW',
          [lambda x, y: tagval(p, x, y, 'surplus', 'slot:PV/Surplus_kW', lw=52, vw=70),
           lambda x, y: tagval(p, x, y, 'cars on PV', 'slot:PV/N_PV', lw=70, vw=60)])
    block(468, 170, 'Building', 'without EV', house, 'slot:PV/Bldg_kW',
          [lambda x, y: tagval(p, x, y, 'hot water', 'slot:Loads/HW_T', lw=62, vw=70),
           lambda x, y: tagval(p, x, y, 'stages shed', 'slot:Peak/N_Shed', lw=74, vw=60)])
    block(468, 440, 'EV', '12 chargers', ev_symbol, 'slot:PV/EV_kW',
          [lambda x, y: tagval(p, x, y, 'charging', 'slot:Status/N_Charging', lw=58, vw=60),
           lambda x, y: tagval(p, x, y, 'paused', 'slot:Status/N_Paused', lw=58, vw=60)])

    # currents per phase: main meter against the fuse (bar to 250 A), EV share, what is left for EV
    p.label(24, 630, 300, 20, 'Currents per phase', size=13, bold=True, fg=DARK)
    for x, t in ((24, 'phase'), (80, 'main meter, bar to the 250 A fuse'), (420, 'EV'), (520, 'available')):
        tag(p, x, 656, t, w=(300 if x == 80 else 90))
    for i, ph in enumerate(('L1', 'L2', 'L3')):
        y = 678 + 26 * i
        p.label(24, y + 1, 40, 18, ph, size=11, bold=True, fg=DARK)
        val(p, 80, y, 'slot:IO/Main_' + ph, w=66)
        two_way_bar(p, 156, y + 4, 240, 12, 'slot:IO/Main_' + ph, 50, 250, GRID_C, EXP_C)
        val(p, 420, y, 'slot:Status/EV_' + ph, w=66)
        val(p, 520, y, 'slot:Status/A_' + ph, w=66)
    p.label(24, 760, 620, 16, 'Flow bars: import and consumption grow to the right, export to the left of zero.',
            size=10, fg=GREY)
    p.label(24, 780, 620, 16, 'Budget per phase: setting I_set less the building current (the EV current excluded).',
            size=10, fg=GREY)

    # ---- right column
    X = 664
    p.card(X, 64, 328, 250, 'This period (hourly peak)')
    p.value(X + 12, 100, 'slot:Peak/Fc_kW', w=150, h=34, size=24, fg=VAL, bg=None, halign='left')
    tag(p, X + 168, 102, 'forecast', w=70)
    tagval(p, X + 168, 118, 'limit', 'slot:Peak/Limit_Eff_kW', lw=40, vw=100, fg=DARK)
    hbar(p, X + 12, 146, 300, 18, 'slot:Peak/Fc_kW', 0, 180, VAL, bg='#eceef0')
    hbar(p, X + 12, 166, 300, 8, 'slot:Peak/Limit_Eff_kW', 0, 180, LAMP_ON, bg='#eceef0')
    for k in range(4):
        tag(p, X + 12 + 100 * k - (0 if k == 0 else 40 if k == 3 else 20), 176, '%d' % (60 * k), w=40, size=9,
            halign='left' if k == 0 else 'right' if k == 3 else 'center')
    tag(p, X + 12, 192, 'blue: forecast, red bar ends at the limit (kW)', w=300, size=9)
    for i, (t, o) in enumerate((('energy this period', 'Peak/E_kWh'), ('1 min mean', 'Peak/P1_kW'),
                                ('time left', 'Peak/T_Rem_s'))):
        row(p, X + 12, 214 + 21 * i, t, 'slot:' + o, lw=130, vw=90)
    p.state(X + 12, 280, 300, 'slot:Peak/Over/out', 'OVER: shedding', 'under the limit', true_fg=LAMP_ON, false_fg=OK,
            size=11, h=18)

    p.card(X, 322, 328, 236, 'Today')
    for i, (t, o, u) in enumerate((('consumption', 'KPI/Cons_Day_Wh', None), ('import', 'KPI/MAIN_IMP_Day_Wh', None),
                                   ('export', 'KPI/MAIN_EXP_Day_Wh', None), ('PV', 'KPI/PV_Day_Wh', None),
                                   ('EV', 'KPI/EV_Day_Wh', None), ('cost', 'KPI/Cost_Today_EUR', 'EUR'),
                                   ('self-consumption', 'KPI/Self_Cons_Pct', None),
                                   ('self-sufficiency', 'KPI/Self_Suff_Pct', None))):
        row(p, X + 12, 360 + 23 * i, t, 'slot:' + o, lw=124, vw=110, unit=u, uw=36)

    p.card(X, 566, 328, 246, 'Alarms')
    for i, (o, t) in enumerate((('Alm_Meter', 'Main meter lost: static budget'), ('Alm_Imbalance', 'Phase imbalance'),
                                ('Alm_Peak', 'Peak limit not reachable'), ('Alm_Price', 'Price array not valid'),
                                ('Alm_Tomorrow', "Tomorrow's prices missing"))):
        alarm(p, X + 12, 604 + 21 * i, 'slot:Alarms/%s/out' % o, t, w=300)
    p.label(X + 12, 714, 300, 18, 'Meter registers (roll-over, swap)', size=11, bold=True, fg=DARK)
    for i, m in enumerate(('MAIN_IMP', 'MAIN_EXP', 'PV', 'HVAC', 'LIGHT', 'KITCHEN', 'EV', 'LIFTS')):
        alarm(p, X + 12 + 76 * (i % 4), 738 + 22 * (i // 4), 'slot:Meters/%s_Alm/out' % m,
              m.replace('MAIN_', '').title(), w=74)
    return p


# ==================================================================================================== CarPark.px
TILE_W, TILE_H = 152, 262


def charger_tile(p, x, y, c):
    o = lambda s: 'slot:%s/%s' % (c, s)                                      # noqa: E731
    state_rect(p, x, y, TILE_W, TILE_H, [(o('Plugged/out'), ST_PLUG), (o('Enable_Out/out'), ST_RUN),
                                          (o('Paused/out'), ST_PAUSE), (o('Fault/out'), ST_FAULT),
                                          (o('Comms_Lost/out'), ST_FAULT)], ST_FREE)
    p.popup(x + 6, y + 6, 52, c, 'station:|slot:%s/%s|view:Faceplate' % (SITE, c), title='Charger %s' % c,
            size=popup_size(CHARGER_PAGE), position=POP_POS, h=24)
    tag(p, x + 62, y + 9, 'class', w=34)
    val(p, x + 96, y + 9, o('Class'), w=50, size=10, fg=DARK)
    p.value(x + 6, y + 36, o('State_Text'), w=112, h=20, size=12, fg=DARK, bg=None, halign='left')
    p.lamp(x + 136, y + 46, o('Alm_Fault/out'), r=7, true=LAMP_ON, false=LAMP_OFF)
    p.lamp(x + 136, y + 46, o('Alm_Comms/out'), r=7, true=LAMP_ON, false='null')
    # drawing: the post and the bay's car (filled while a car is plugged in)
    post(p, x + 12, y + 62, h=56, screen_by=(o('Enable_Out/out'), OK, '#9aa0a6'))
    car(p, x + 38, y + 64, 104, 54, fill_by=(o('Plugged/out'), '#9fb8dc', 'null'), stroke='#7d858c')
    # values
    val(p, x + 6, y + 128, o('I1'), w=56)
    hbar(p, x + 66, y + 132, 80, 10, o('I1'), 0, 16, OK, behind=None)   # on a coloured tile: outline kept
    tagval(p, x + 6, y + 148, 'offer', o('Offer_Out'), lw=38, vw=60)
    tagval(p, x + 6, y + 168, 'phases', o('Phases_Text'), lw=46, vw=88)
    tagval(p, x + 6, y + 188, 'session', o('Session_Wh'), lw=48, vw=88)
    tag_opt(p, x + 6, y + 208, 'departs in', o('Dep_Left_h'), o('Has_Dep/out'), lw=64, vw=74)
    p.state(x + 6, y + 228, 66, o('Budget/At_Risk/out'), 'AT RISK', '', true_fg=LAMP_ON, false_fg=DARK, size=10, h=18)
    p.state(x + 76, y + 228, 66, o('Budget/Planned_Now/out'), 'planned', '', true_fg=OK, false_fg=DARK, size=10, h=18)


def carpark_page():
    p = npx.Page(W, H, background=BG)
    nav(p, 'Car park')
    # ---- header: budget and EV current per phase, totals, counts, strategy
    p.card(8, 64, 984, 106)
    for i, ph in enumerate(('L1', 'L2', 'L3')):
        tag(p, 104 + 68 * i, 72, ph, w=60, size=10)
    for j, (t, s) in enumerate((('available', 'Status/A_'), ('EV current', 'Status/EV_'), ('headroom', 'Status/Headroom_'))):
        p.label(20, 91 + 22 * j, 80, 18, t, size=11, fg=DARK)
        for i, ph in enumerate(('L1', 'L2', 'L3')):
            val(p, 104 + 68 * i, 90 + 22 * j, 'slot:' + s + ph, w=64)
    p.value(320, 90, 'slot:Status/Budget_Text', w=160, h=18, size=10, fg=GREY, bg=None, halign='left', bold=False)
    tag(p, 320, 112, 'EV total', w=60)
    p.value(320, 128, 'slot:PV/EV_kW', w=140, h=32, size=22, fg=VAL, bg=None, halign='left')
    for i, (t, o) in enumerate((('charging', 'Status/N_Charging'), ('paused', 'Status/N_Paused'),
                                ('at risk', 'Sched/N_At_Risk'), ('rotation in', 'Status/Slot_Left'))):
        tagval(p, 486, 74 + 22 * i, t, 'slot:' + o, lw=70, vw=80)
    p.label(660, 72, 200, 20, 'Strategy', size=13, bold=True, fg=DARK)
    p.button(660, 100, 104, 'First come', 'slot:Set/Strategy/set', '0')
    p.lamp(778, 113, 'slot:Status/Is_EDF/out', r=6, true=IDLE, false=OK)
    p.button(796, 100, 160, 'Earliest departure', 'slot:Set/Strategy/set', '1')
    p.lamp(970, 113, 'slot:Status/Is_EDF/out', r=6, true=OK, false=IDLE)
    p.value(660, 136, 'slot:Status/Strategy_Text', w=320, h=20, size=11, fg=DARK, bg=None, halign='left', bold=False)

    # ---- the car park: two rows of bays, a driveway between them
    p.card(8, 178, 984, 634, 'Chargers')
    p.rect(24, 484, 952, 38, fill='#d9dce0', stroke='#d9dce0', pen=1)
    for k in range(16):
        p.line(40 + 60 * k, 503, 70 + 60 * k, 503, stroke='white', pen=3)
    for i, c in enumerate(CHARGERS[:12]):
        x = 24 + (TILE_W + 8) * (i % 6)
        y = 218 if i < 6 else 526
        charger_tile(p, x, y, c)
    for i, (colour, t) in enumerate(((ST_FREE, 'available'), (ST_PLUG, 'car waiting / full'), (ST_RUN, 'charging'),
                                     (ST_PAUSE, 'paused'), (ST_FAULT, 'fault / comms lost'))):
        x = 24 + 150 * i
        p.rect(x, 792, 22, 14, fill=colour, stroke=GREY, pen=1)
        p.label(x + 28, 791, 118, 16, t, size=10, fg=GREY)
    p.label(774, 791, 210, 16, 'Click a charger name.', size=10, fg=GREY)
    return p


# ==================================================================================================== Charger.px
def charger_page():
    PW, PH = 560, CHARGER_PAGE[1]             # the values; the trends are right of them
    p = npx.Page(CHARGER_PAGE[0], PH, background=BG, fit=True)
    p.card(8, 8, PW - 16, 44)
    p.value(20, 15, 'slot:Name', w=300, h=30, size=14, fg=DARK, bg=None, halign='left')
    p.value(326, 20, 'slot:State_Text', w=120, h=22, size=12, fg=VAL, bg=None, halign='left')
    tagval(p, 450, 21, 'limit', 'slot:Budget/Cap_Text', lw=36, vw=60, fg=AMBER)

    p.card(8, 60, PW - 16, 172, 'Current')
    tag(p, 20, 96, 'offered', w=60)
    p.value(20, 112, 'slot:Offer_Out', w=130, h=32, size=22, fg=VAL, bg=None, halign='left')
    tagval(p, 20, 150, 'car asks', 'slot:Req_A', lw=62, vw=70)
    tagval(p, 20, 170, 'fuse share', 'slot:Fuse_A', lw=70, vw=70)
    tagval(p, 20, 190, 'own cap', 'slot:Cap_A', lw=62, vw=70)
    p.state(20, 210, 210, 'slot:Ilk_Act/out', 'INTERLOCK: fuse budget cuts', 'interlock: free', true_fg=LAMP_ON,
            false_fg=GREY, size=10, h=18)
    tag(p, 250, 96, 'charger phase, bar to 16 A', w=180)
    tag(p, 448, 96, 'grid phase', w=90)
    for i in range(3):
        y = 118 + 22 * i
        tag(p, 250, y, str(i + 1), w=14, size=11, fg=DARK)
        val(p, 268, y, 'slot:I%d' % (i + 1), w=60)
        hbar(p, 332, y + 3, 100, 12, 'slot:I%d' % (i + 1), 0, 16, OK)
        tag(p, 448, y, 'L%d' % (i + 1), w=22, size=11, fg=DARK)
        val(p, 472, y, 'slot:Grid_L%d' % (i + 1), w=66)
    tagval(p, 250, 188, 'phases in use', 'slot:Phases_Text', lw=96, vw=90)
    p.state(250, 208, 200, 'slot:Enable_Out/out', 'enabled to charge', 'not enabled to charge', true_fg=OK,
            false_fg=GREY, size=11, h=18)

    p.card(8, 240, 268, 166, 'Session')
    for i, (t, o, u) in enumerate((('energy', 'Session_Wh', None), ('estimate', 'Est_Wh', None),
                                   ('cost', 'Budget/Sess_Cost_c', 'c'), ('of it spot', 'Budget/Sess_Spot_c', 'c'),
                                   ('charged', 'Charged_Min', None), ('pauses', 'Pauses', None))):
        row(p, 20, 278 + 20 * i, t, 'slot:' + o, lw=80, vw=110, unit=u, uw=30)

    X2 = 284
    p.card(X2, 240, 268, 166, 'Departure and energy')
    tag_opt(p, X2 + 12, 284, 'departs', 'slot:Departure_h', 'slot:Has_Dep/out', lw=54, vw=64)
    p.step(X2 + 134, 280, '-1', 'slot:Departure_h', -1.0, w=36, h=24)
    p.step(X2 + 174, 280, '+1', 'slot:Departure_h', 1.0, w=36, h=24)
    p.button(X2 + 214, 280, 46, 'none', 'slot:Departure_h/set', '-1', h=24)
    tag(p, X2 + 12, 308, 'hour of the week, Monday 00:00 = 0', w=244, size=9)
    tag_opt(p, X2 + 12, 328, 'left', 'slot:Dep_Left_h', 'slot:Has_Dep/out', lw=54, vw=80)
    tagval(p, X2 + 12, 356, 'wants', 'slot:Req_kWh', lw=54, vw=64)
    p.step(X2 + 134, 352, '-5', 'slot:Req_kWh', -5.0, w=36, h=24)
    p.step(X2 + 174, 352, '+5', 'slot:Req_kWh', 5.0, w=36, h=24)
    p.state(X2 + 12, 384, 244, 'slot:Budget/At_Risk/out', 'AT RISK: charging at once', 'departure reachable',
            true_fg=LAMP_ON, false_fg=OK, size=11, h=18)

    p.card(8, 414, PW - 16, 112, 'Class and PV')
    tagval(p, 20, 454, 'class', 'slot:Class', lw=40, vw=56)
    for i in range(3):
        p.button(120 + 44 * i, 450, 38, str(i + 1), 'slot:Class/set', str(i + 1), h=24)
    tag(p, 256, 454, '1 fleet, 2 normal, 3 surplus or cheap hours only', w=284, size=9)
    tagval(p, 20, 484, 'PV mode', 'slot:Budget/PV_Mode', lw=56, vw=56)
    for i, t in enumerate(('Off', 'Surplus', 'Blend')):
        p.button(136 + 76 * i, 480, 70, t, 'slot:Budget/PV_Mode/set', str(i), h=24)
    tagval(p, 372, 484, 'state', 'slot:Budget/PV_State', lw=36, vw=56)
    tag(p, 20, 506, 'PV state: 0 off, 1 waiting, 2 on surplus, 3 low, 4 planned or cheap, 5 blend', w=520, size=9)

    p.card(8, 534, PW - 16, 80, 'Plan')
    p.value(20, 570, 'slot:Budget/Plan_Text', w=PW - 44, h=16, size=10, fg=DARK, bg=None, halign='left', bold=False)
    p.state(20, 590, 160, 'slot:Budget/Planned_Now/out', 'planned hour now', 'not a planned hour', true_fg=OK,
            false_fg=GREY, size=10, h=16)

    p.card(8, 622, PW - 16, 102, 'Alarms and enable')
    alarm(p, 20, 658, 'slot:Alm_Comms/out', 'Comms lost: failsafe current reserved', w=300)
    alarm(p, 20, 678, 'slot:Alm_Fault/out', 'Charger fault: offer 0 A', w=300)
    tagval(p, 340, 658, 'comms age', 'slot:Comms_Age', lw=70, vw=70)
    p.state(20, 700, 120, 'slot:Enabled/out', 'enabled', 'DISABLED', true_fg=OK, false_fg=AMBER, size=11, h=18)
    p.button(PW - 198, 694, 86, 'Enable', 'slot:Enabled/set', 'true', h=24)
    p.button(PW - 104, 694, 86, 'Disable', 'slot:Enabled/set', 'false', h=24)

    # trends: the points' own histories (history extension `Trend` on I1 and Offer_Out of every charger)
    TX = PW
    p.card(TX, 8, 332, 354, 'Actual current, charger phase 1')
    p.chart(TX + 8, 46, 316, 308, 'slot:I1')
    p.card(TX, 370, 332, 354, 'Offered current')
    p.chart(TX + 8, 408, 316, 308, 'slot:Offer_Out')
    return p


# ==================================================================================================== Prices.px
PX0, PCW = 72, 18                         # first column, column pitch (48 columns)
P_TOP, P_AXIS, P_NEG = 112, 362, 412      # y: top of the 25 c bar, the zero axis, bottom of the -5 c bar
P_HI, P_LO = 25.0, -5.0                   # c/kWh
EV_PER_C = 2                              # right scale: 1 c/kWh of the left scale = 2 kWh of planned EV energy (0..50)


def prices_page():
    p = npx.Page(W, H, background=BG)
    nav(p, 'Spot price')
    p.card(8, 64, 984, 470, 'Spot price c/kWh, today and tomorrow')
    for x, colour, t, lw in ((392, CHEAP, 'cheap', 50), (472, PRICE_BAR, 'normal', 54), (556, DEAR, 'expensive', 70)):
        p.rect(x, 79, 22, 12, fill=colour, stroke=GREY, pen=1)
        tag(p, x + 28, 76, t, w=lw)
    p.rect(664, 76, 5, 16, fill=EV_BAR, stroke=EV_BAR, pen=1)
    tag(p, 676, 76, 'planned EV kWh (right)', w=144)
    p.rect(832, 80, 16, 8, fill=AMBER, stroke=AMBER, pen=1)
    tag(p, 854, 76, 'shed hour', w=70)
    # Bargraphs draw their whole box with an outline: the box is see-through (background "null") and white lines
    # over its edges, drawn after the bars, hide the outline; grid lines and the axis come after them.
    BOT = P_AXIS                                # the axis line (3 px, drawn later) hides both boxes' edges there
    for h in range(48):
        x0 = PX0 + h * PCW
        hh = '%02d' % h
        o = 'slot:Price/Spot/p' + hh
        # the price: three bars in one place, each shown only while the hour has its class (no price: none shows)
        for i, (cls, colour) in enumerate((('kc', CHEAP), ('kn', PRICE_BAR), ('kx', DEAR))):
            vbar(p, x0 + 1, P_TOP, 9, BOT - P_TOP, o, 0, P_HI, colour, bg='null',
                 show_by='slot:Price/Spot/%s%s' % (cls, hh), stacked=i > 0)
        # below the axis (always cheap): colours swapped, white fills from -5 up to the price, green is the price
        vbar(p, x0 + 1, P_AXIS, 9, P_NEG - P_AXIS, o, P_LO, 0, 'white', bg=CHEAP,
             show_by='slot:Price/Spot/kc' + hh)
        # planned EV energy of all chargers in this hour: a bar right beside the price, in front, right scale
        vbar(p, x0 + 10, P_TOP, 8, BOT - P_TOP, 'slot:Sched/Scheduler/ev' + hh, 0, P_HI * EV_PER_C, EV_BAR,
             bg='null')
        hide_edges(p, x0 + 1, P_TOP, 9, P_NEG - P_TOP)          # price box and the negative box below it
        hide_edges(p, x0 + 10, P_TOP, 8, BOT - P_TOP)            # EV box
        # an hour of today with a shed stage: a mark under the axis
        p.rect(x0 + 1, 416, 16, 8, stroke='white', pen=0.5, fill_by=('slot:Peak/PeakLimit/sf' + hh, AMBER, 'null'))
        if h % 3 == 0:
            tag(p, x0 - 6, 428, '%02d' % (h % 24), w=30, size=9, halign='center')
    # scale: grid lines every 5 c (= 10 kWh of planned EV energy on the right), labels on both sides
    per_c = (P_AXIS - P_TOP) / P_HI
    for v in range(-5, 26, 5):
        y = P_AXIS - v * per_c
        if v != 0:
            p.line(PX0 - 4, y, PX0 + 48 * PCW, y, stroke='#e3e5e8', pen=1)
        tag(p, 24, y - 9, '%d' % v, w=40, size=9, halign='right')
        if v >= 0:
            tag(p, PX0 + 48 * PCW + 4, y - 9, '%d' % (v * EV_PER_C), w=40, size=9)
    p.line(PX0 - 4, P_AXIS, PX0 + 48 * PCW, P_AXIS, stroke=DARK, pen=3)
    p.line(PX0 + 24 * PCW, P_TOP - 6, PX0 + 24 * PCW, 446, stroke=GREY, pen=1.5)
    tag(p, 24, 446, 'now', w=40, size=10, fg=DARK)
    hbar(p, PX0, 450, 48 * PCW, 8, 'slot:Clock/Hour', 0, 48, DARK, bg='#e3e5e8')
    tag(p, PX0, 462, 'today', w=120, size=10, fg=DARK)
    tag(p, PX0 + 24 * PCW + 4, 462, 'tomorrow', w=120, size=10, fg=DARK)
    alarm(p, 24, 486, 'slot:Alarms/Alm_Price/out', 'Price array not valid: signals normal, EV at once', w=380)
    alarm(p, 420, 486, 'slot:Alarms/Alm_Tomorrow/out', "Tomorrow's prices missing in the evening", w=330)
    tag(p, 24, 508, 'shed now', w=56, size=10)
    val(p, 80, 507, 'slot:Peak/N_Shed', w=60)
    p.value(150, 508, 'slot:Peak/Peak_Log', w=826, h=16, size=10, fg=GREY, bg=None, halign='left', bold=False)

    # ---- now
    p.card(8, 542, 320, 270, 'Now')
    p.value(20, 578, 'slot:Price/Spot_Now_c', w=110, h=32, size=22, fg=VAL, bg=None, halign='left')
    tag(p, 136, 590, 'c/kWh spot', w=80)
    for i, (t, o, u) in enumerate((('cost now', 'Price/Cost_Now_c', 'c/kWh'),
                                   ('export credit', 'Price/Export_Credit_c', 'c/kWh'),
                                   ('rank of 24', 'Price/Rank', None), ('spread', 'Price/Spread_c', 'c/kWh'),
                                   ('hot water set', 'Price/HW_Set_C', None),
                                   ('cooling offset', 'Price/Cool_Offset_K', None))):
        row(p, 20, 616 + 20 * i, t, 'slot:' + o, lw=104, vw=86, unit=u, uw=50)
    tag(p, 20, 737, 'signal', w=44)
    p.value(64, 736, 'slot:Price/Signal_Text', w=110, h=18, size=11, fg=AMBER, bg=None, halign='left')
    p.value(20, 756, 'slot:Price/Price_Text', w=296, h=16, size=9, fg=GREY, bg=None, halign='left', bold=False)
    tag(p, 20, 783, 'source', w=46)
    p.button(68, 778, 80, 'Bridge', 'slot:Price/Price_Src/set', '0', h=24)
    p.button(154, 778, 110, 'Test profile', 'slot:Price/Price_Src/set', '1', h=24)
    val(p, 270, 782, 'slot:Price/Price_Src', w=50, fg=DARK)

    # ---- the plan of every charger
    p.card(336, 542, 656, 270, 'Planned charging')
    tagval(p, 600, 552, 'planned', 'slot:Sched/N_Planned', lw=54, vw=56)
    tagval(p, 716, 552, 'at risk', 'slot:Sched/N_At_Risk', lw=46, vw=56)
    tagval(p, 824, 552, 'replans', 'slot:Sched/Replans', lw=50, vw=100)
    for i, c in enumerate(CHARGERS[:12]):
        y = 584 + 18 * i
        p.lamp(354, y + 8, 'slot:%s/Budget/Planned_Now/out' % c, r=5, true=OK, false=LAMP_OFF)
        tag(p, 364, y, c, w=40, size=10, fg=DARK)
        p.value(406, y, 'slot:%s/Budget/Plan_Text' % c, w=576, h=16, size=10, fg=DARK, bg=None, halign='left',
                bold=False)
    return p


# ==================================================================================================== Peak.px
def wrap(text, n):
    """Split a text into lines of at most n characters at spaces."""
    lines, cur = [], ''
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > n:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + ' ' + w).strip()
    return lines + ([cur] if cur else [])


def mins(s):
    return '-' if not s else '%g min' % (s / 60.0)


def peak_page():
    p = npx.Page(W, H, background=BG)
    nav(p, 'Peak power')
    # ---- forecast gauge
    p.card(8, 64, 640, 200, 'Forecast of the running period')
    p.value(20, 102, 'slot:Peak/Fc_kW', w=150, h=36, size=24, fg=VAL, bg=None, halign='left')
    tag(p, 176, 106, 'limit', w=40)
    p.value(216, 102, 'slot:Peak/Limit_Eff_kW', w=130, h=28, size=16, fg=LAMP_ON, bg=None, halign='left')
    p.state(380, 102, 256, 'slot:Peak/Over/out', 'OVER: shedding', 'under the limit', true_fg=LAMP_ON, false_fg=OK,
            size=12, h=20)
    p.state(380, 124, 256, 'slot:Peak/Blocked/out', 'last minutes: no decisions', '', true_fg=AMBER, false_fg=GREY,
            size=10, h=18)
    hbar(p, 20, 148, 600, 22, 'slot:Peak/Fc_kW', 0, 180, VAL, bg='#eceef0')
    hbar(p, 20, 172, 600, 8, 'slot:Peak/Limit_Eff_kW', 0, 180, LAMP_ON, bg='#eceef0')
    for k in range(7):
        tag(p, 20 + 100 * k - (0 if k == 0 else 20), 184, '%d' % (30 * k), w=40, size=9,
            halign='left' if k == 0 else 'center')
    tag(p, 560, 200, 'kW', w=60, size=9, halign='right')
    for i, (t, o) in enumerate((('energy this period', 'Peak/E_kWh'), ('previous period', 'Peak/E_Prev_kWh'),
                                ('1 min mean', 'Peak/P1_kW'), ('time left', 'Peak/T_Rem_s'))):
        row(p, 20 + 310 * (i % 2), 214 + 22 * (i // 2), t, 'slot:' + o, lw=124, vw=100)

    # ---- settings
    X = 656
    p.card(X, 64, 336, 200, 'Settings')
    row(p, X + 12, 104, 'limit', 'slot:Peak/Limit_kW', lw=60, vw=86)
    p.step(X + 168, 100, '-5', 'slot:Peak/Limit_kW', -5.0, w=40, h=24)
    p.step(X + 214, 100, '+5', 'slot:Peak/Limit_kW', 5.0, w=40, h=24)
    row(p, X + 12, 136, 'period', 'slot:Peak/Period_min', lw=60, vw=86)
    p.button(X + 168, 132, 72, '60 min', 'slot:Peak/Period_min/set', '60', h=24)
    p.button(X + 246, 132, 72, '15 min', 'slot:Peak/Period_min/set', '15', h=24)
    p.label(X + 12, 169, 150, 18, 'raise to month peak', size=11, fg=DARK)
    p.button(X + 168, 164, 72, 'Raise', 'slot:Peak/Raise_To_Month_Peak/set', 'true', h=24)
    p.button(X + 246, 164, 72, 'Fixed', 'slot:Peak/Raise_To_Month_Peak/set', 'false', h=24)
    p.state(X + 12, 190, 150, 'slot:Peak/Raise_To_Month_Peak/out', 'raised to month peak', 'fixed limit',
            true_fg=AMBER, false_fg=GREY, size=10, h=16)
    tagval(p, X + 12, 214, 'shed at limit -', 'slot:Peak/Shed_Pct', lw=100, vw=60)
    tagval(p, X + 12, 234, 'restore at limit -', 'slot:Peak/Restore_Pct', lw=118, vw=60)
    tagval(p, X + 200, 214, 'after', 'slot:Peak/Shed_S', lw=36, vw=90)
    tagval(p, X + 200, 234, 'after', 'slot:Peak/Restore_S', lw=36, vw=90)

    # ---- the ladder: one tile per stage, shed order left to right, restore right to left
    p.card(8, 272, 984, 254, 'Shedding ladder')
    p.label(220, 282, 400, 20, 'shed from the left, restore from the right', size=10, fg=GREY)
    tagval(p, 700, 282, 'stages shed', 'slot:Peak/N_Shed', lw=76, vw=60)
    TW = 128
    for i, st in enumerate(LADDER[:7]):
        x, y = 24 + (TW + 8) * i, 312
        sid = st['id']
        o = lambda s: 'slot:Peak/Ladder/%s_%s' % (sid, s)                     # noqa: E731
        p.rect(x, y, TW, 184, stroke=GREY, pen=1.0, fill_by=(o('Shed/out'), ST_PAUSE, ST_RUN))
        p.label(x + 8, y + 6, 40, 22, sid, size=15, bold=True, fg=DARK)
        tag(p, x + 52, y + 9, '%g kW' % st['kw'], w=70, size=10, fg=DARK, halign='right')
        for j, line in enumerate(wrap(st['name'], 17)[:2]):
            p.label(x + 8, y + 32 + 16 * j, TW - 16, 16, line, size=10, fg=DARK)
        p.value(x + 8, y + 66, o('Text'), w=TW - 16, h=24, size=15, fg=DARK, bg=None, halign='left')
        tag(p, x + 8, y + 92, 'time left', w=60)
        val(p, x + 8, y + 108, o('Left_s'), w=TW - 16, size=12)
        tag(p, x + 8, y + 130, 'min off %s' % mins(st['min_off_s']), w=TW - 16, size=9)
        tag(p, x + 8, y + 146, 'max off %s' % mins(st['max_off_s']), w=TW - 16, size=9)
        tag(p, x + 8, y + 162, 'min on %s' % mins(st['min_on_s']), w=TW - 16, size=9)
        if i < 6:
            arrow(p, x + TW + 4, y + 92, 'right', GREY)
    alarm(p, 24, 502, 'slot:Alarms/Alm_Peak/out', 'Peak limit not reachable: ladder exhausted, safety loads '
          'stay on', w=520)
    p.label(556, 503, 428, 16, 'Never shed: lifts, emergency lighting, fire and smoke, server room, kitchen',
            size=9, fg=GREY)

    # ---- month's peak, energy, cost
    p.card(8, 534, 320, 278, "Month's peak")
    p.value(20, 572, 'slot:KPI/Month_Peak_kWh', w=160, h=34, size=24, fg=VAL, bg=None, halign='left')
    tag(p, 186, 584, 'highest period', w=120)
    tag(p, 20, 612, 'at', w=20)
    p.value(40, 611, 'slot:KPI/Month_Peak_Time', w=276, h=18, size=11, fg=DARK, bg=None, halign='left')
    tag(p, 20, 636, 'three highest, different days', w=260)
    p.value(20, 654, 'slot:KPI/Top3', w=296, h=16, size=10, fg=DARK, bg=None, halign='left', bold=False)
    for i, (t, o) in enumerate((('mean of the three', 'KPI/Top3_Mean_kWh'), ('import this hour', 'KPI/Import_Hour_kWh'),
                                ('month', 'KPI/Month'), ('raised limit now', 'Peak/Limit_Eff_kW'))):
        row(p, 20, 680 + 22 * i, t, 'slot:' + o, lw=130, vw=100)
    p.label(20, 774, 296, 16, 'Energy of a clock hour = its mean power.', size=10, fg=GREY)

    p.card(336, 534, 320, 278, 'Energy today')
    for i, (t, o) in enumerate((('consumption', 'Cons_Day_Wh'), ('import', 'MAIN_IMP_Day_Wh'),
                                ('export', 'MAIN_EXP_Day_Wh'), ('PV', 'PV_Day_Wh'), ('EV', 'EV_Day_Wh'),
                                ('HVAC', 'HVAC_Day_Wh'), ('lighting', 'LIGHT_Day_Wh'), ('kitchen', 'KITCHEN_Day_Wh'),
                                ('lifts', 'LIFTS_Day_Wh'), ('unmetered', 'Unmetered_Day_Wh'))):
        row(p, 348, 572 + 22 * i, t, 'slot:KPI/' + o, lw=120, vw=120)

    p.card(664, 534, 328, 278, 'Cost and month')
    for i, (t, o, u) in enumerate((('cost this hour', 'Cost_Hour_c', 'c'), ('previous hour', 'Cost_Prev_Hour_c', 'c'),
                                   ('cost today', 'Cost_Today_EUR', 'EUR'), ('cost this month', 'Cost_Month_EUR', 'EUR'),
                                   ('CO2 today', 'CO2_Today_kg', 'kg'), ('self-consumption', 'Self_Cons_Month_Pct', None),
                                   ('self-sufficiency', 'Self_Suff_Month_Pct', None),
                                   ('import month', 'MAIN_IMP_Month_kWh', None), ('PV month', 'PV_Month_kWh', None),
                                   ('EV month', 'EV_Month_kWh', None))):
        row(p, 676, 572 + 22 * i, t, 'slot:KPI/' + o, lw=118, vw=110, unit=u, uw=36)
    return p


# ==================================================================================================== ord check
def page_ords(xml_text):
    """Every ord a page binds (value, action, step, pop-up, link, visibility), with the element that binds it."""
    out = []
    for e in ET.fromstring(xml_text.encode('utf-8')).iter():
        for a in ('ord', 'hyperlink'):
            v = e.get(a)
            if v and v != 'slot:':
                out.append((e.tag, v))
    return out


def has_out(n):
    return n.type is not None and (n.type.startswith('control:') or n.type.startswith('kitControl:'))


def has_history(n):
    return n is not None and any((c.type or '').startswith('history:') for c in n.children)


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
        return None if has_history(root.find(path)) else 'no history extension on %s' % path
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
    if last == 'fire':
        return None if c.type == 'kitControl:OneShot' else 'no action fire on %s (%s)' % (comp_path, c.type)
    s = c.get(last)                       # a status property of a Program (the hourly prices)
    if s is not None and (s.type or '').startswith('baja:Status'):
        return None
    return 'no slot %s on %s' % (last, comp_path)


def check_ords(root, pages):
    """pages: [(file, xml, [base paths])]. Returns (missing lines, extra-view notes, number of ords checked)."""
    missing, extra, n = [], set(), 0      # extra: one note per view the deploy commands make
    for fname, xml_text, bases in pages:
        for binding, o in page_ords(xml_text):
            for base in bases:
                n += 1
                r = resolve(root, base, o, binding)
                if r == 'EXTRA':
                    v = o.split('view:')[1]
                    extra.add('pages link to view %s: made by `%s`' % (v, EXTRA_VIEWS[(SITE, v)]))
                elif r:
                    missing.append('%s [%s] %s: %s' % (fname, base, o, r))
    return missing, sorted(extra), n


def main(argv):
    os.makedirs(OUT, exist_ok=True)
    pages = [('Site.px', site_page(), [SITE]), ('CarPark.px', carpark_page(), [SITE]),
             ('Charger.px', charger_page(), ['%s/%s' % (SITE, c) for c in CHARGERS]),
             ('Prices.px', prices_page(), [SITE]), ('PeakPage.px', peak_page(), [SITE])]
    total, pos = 0, []
    for fname, p, _ in pages:
        path = os.path.join(OUT, fname)
        p.write(path, check=False)
        f = p.overlaps()
        total += len(f)
        print('%-12s %4dx%-4d %7d bytes  %3d buttons  %d findings' % (fname, p.w, p.h, os.path.getsize(path),
                                                                      len(p.buttons), len(f)))
        for line in f:
            print('    ' + line)
        where = ('canvas units: the pop-up scales its canvas into the window' if p.fit
                 else 'screen, Workbench maximised on 1400 x 1050')
        pos += ['%s (%s)' % (fname, where)] + ['  ' + s for s in (
            ['%4d %4d  %-10s %s' % (round(x), round(y), t, a) for t, a, x, y in p.buttons] if p.fit
            else p.positions())]
        if '-v' in argv:
            print('\n'.join('    ' + s for s in pos[-len(p.buttons):]))
    with open(os.path.join(OUT, 'positions.txt'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(pos) + '\n')
    doc = nbog.parse(os.path.join(HERE, 'EnergyEV.bog'))
    missing, extra, n = check_ords(doc.root, [(f, p.xml(), b) for f, p, b in pages])
    print('ord check: %d ords checked against EnergyEV.bog (pop-up on %d chargers), %d missing' % (
        n, len(CHARGERS), len(missing)))
    for line in missing:
        print('  MISSING ' + line)
    for line in extra:
        print('  note: ' + line)
    # a view slot named like a child of the plant folder would replace that child on the station (and its links)
    site = doc.root
    for part in SITE.strip('/').split('/'):
        site = next((c for c in site.children if getattr(c, 'name', None) == part), None)
        if site is None:
            break
    kids = {getattr(c, 'name', None) for c in site.children
            if getattr(c, 'type', None) != 'baja:PxView'} if site is not None else set()
    clash = [v for v, _ in VIEWS if v in kids]
    for v in clash:
        print('  CLASH view %s has the name of a component of %s' % (v, SITE))
    return 1 if missing or total or clash else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
