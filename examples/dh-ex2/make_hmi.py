#!/usr/bin/env python3
"""make_hmi.py - operator page of DH-ex2 for Niagara: DH-ex2.px, a view of the folder /DH.

The same look as the operator pages of the sister benches (PLCnext, EBO): white cards, the two loops as a
schematic with large live values, alarms as lamps with their names, the plant model's controls with buttons.
Shared district heating mains on the left; where a supply branch crosses the return main, the main is shown cut.
Hot water exchanger: hot water leaves at the top, the circulation return with P1 enters at mid-height, cold
water enters at the bottom. Ords are relative to /DH.

  make_hmi.py          DH-ex2.px      valve, exchanger and pump drawn
  make_hmi.py --svg    DH-ex2-svg.px  the same page with symbols of the kitPxN4svg library (Tridium's SVG set):
                                      the pipes are laid to the symbols' connection points
  make_hmi.py --lib    DH-ex2-lib.px  the same page with the animated symbols of the kitPxHvac library: pumps whose
                                      wheel turns while they run, valve and plate heat exchanger of the same
                                      family, the pipes laid to the symbols' nozzles
  make_hmi.py --folder NAME   the page for a copy in the folder NAME (make_program.py NAME): the trend pop-ups
                              open that folder's views (the other ords are relative to the folder anyway)
Prints the centre of every button in canvas coordinates (screen = canvas + the viewer's origin).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public repo layout, or beside skill/
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
import npx  # noqa: E402

RED, BLUE, DARK, GREY, VAL = '#d9534f', '#3b7dd8', '#2b2f33', '#6b7178', '#1f5fd0'
WARM = '#e8973a'                     # circulation return
LAMP_OFF, LAMP_ON, OK = '#b8bcbf', '#d93a32', '#1e8e3e'
LIB = '--lib' in sys.argv
FOLDER = sys.argv[sys.argv.index('--folder') + 1] if '--folder' in sys.argv else 'DH'
SVG = '--svg' in sys.argv
HV = 'module://kitPxHvac/'
NS = 'module://kitPxN4svg/'
# kitPxN4svg symbols: natural size and where a horizontal pipe meets them, as fractions of the picture's box
# (measured on screen). Valve_2way_elec_top 40x40: pipe axis at 0.615 of the height. HeatExchanger_Plate 57x55:
# two ports on each side at 0.263 and 0.626 of the height, the right ones end at 0.95 of the width.
# pumps_inline_right 40x62: pipe axis at 0.866 of the height, the motor stands above the pipe.
PEN = 10 if SVG else 12 if LIB else 8  # pipe width: the SVG symbols' own pipe stubs are 10 wide at natural size
# kitPxHvac symbols (bitmaps; the pump's GIF is animated while it runs), drawn at K times their natural size.
# Measured on screen, as fractions of the picture's box:
#   equipment/pump<Hot|Warm|Cold|Cool><Left|Right><True|False>.gif 41x25: pipe stub left, axis at 0.31 of the
#     height; pipe stub right, axis at 0.69 (9.5 px lower at natural size); stubs about 6 px thick, in the colour
#     of the name. valves/globeValve2Way.gif 25x50: pipe axis at 0.615 of the height, body between 0.2 and 0.8
#     of the width, actuator above. equipment/heatExchangerPF.gif 60x80: four nozzles, the top two stand up
#     (x 0.223 and 0.622 of the width, their tops at 0.16 of the height), the bottom two point sideways
#     (axis at 0.854 of the height, ends at 0.04 and 0.83 of the width).
K = 2.0
if LIB:
    RED, WARM, BLUE = '#d62323', '#d67d23', '#1a40e0'      # the library's own pipe colours
W, H = 1000, 800
OX = 8                               # left edge of the loops' card
XS, XR = OX + 34, OX + 62            # x of the district heating supply main and of the return main
XE, WE = (OX + 200, 110) if SVG else (OX + 215, 60)      # heat exchanger: left edge, width
XEND = OX + 540                      # right end of the house-side pipes
p = npx.Page(W, H, background='#f3f4f6')
BUTTONS = {}


def loop(y0, title, tv, te, sp, pump, pump_name, dhw=False):
    """One exchanger loop: district heat on the left with the control valve, the house side on the right.
    Heating: supply at the top, return with the pump P2 at the bottom. Hot water (dhw): hot water leaves at
    the top, the circulation return with the pump P1 enters the exchanger at mid-height, cold water enters
    at the bottom."""
    ys = y0 + (120 if SVG and dhw else 100)          # centre line of the supply pipe
    if SVG:
        he = 360 if dhw else 300                     # picture height; its ports fix the bottom pipe
        yr = ys + round((0.626 - 0.263) * he)
    else:
        yr = y0 + (250 if dhw else 210)              # of the bottom pipe (heating return / cold water)
    ym = (ys + yr) / 2                               # hot water: the circulation return
    p.label(OX + 90, y0, 320, 28, title, size=15, bold=True, fg=DARK)
    # branches from the mains: the return branch joins the return main; the supply branch crosses the return
    # main, which is shown cut there (cut= on the pipe that stays whole)
    p.pipe([(XR, yr), (XE + 4, yr)], BLUE, PEN)
    p.pipe([(XS, ys), (XE + 4, ys)], RED, PEN, cut='white')
    xv = OX + (138 if SVG else 146)
    if SVG:
        p.picture(xv - 20, ys - 0.615 * 40, 40, 40, NS + 'Valves/valve_2way_elec_top.svg')
    elif LIB:
        p.picture(xv - 12, ys - 40, 25, 50, HV + 'valves/globeValve2Way.gif')
    else:
        p.valve(xv, ys, tv, size=18, bar=False, text=False, fill='#9fd8b0')
    p.label(xv - 46, ys + 20, 40, 24, tv.split('/')[-1][:3], size=13, bold=True, fg=DARK)
    p.value(xv - 4, ys + 20, tv, w=70, h=24, size=13, fg=VAL, bg=None, halign='left')
    xh = XE + (0.93 * WE if SVG else WE)             # where the house-side pipes leave the exchanger
    p.pipe([(xh, ys), (XEND, ys)], RED, PEN)
    p.pipe([(xh, yr), (XEND, yr)], BLUE, PEN)
    py = yr
    if dhw:
        p.pipe([(xh, ym), (XEND, ym)], WARM, PEN)
        py = ym
    if SVG:
        p.picture(XE, ys - 0.263 * he, WE, he, NS + 'HeatExchangers/HeatExchanger_Plate.svg', scale='fit')
    elif LIB:
        p.picture(XE, (ys + yr) / 2 - 40, 60, 80, HV + 'equipment/heatExchangerPF.gif')
    else:
        p.rect(XE, ys - 30, WE, yr - ys + 60, fill='#e9ecef', stroke=DARK, pen=2)          # heat exchanger
        p.line(XE, yr + 30, XE + WE, ys - 30, stroke=DARK, pen=2)
    xt = XE + WE + 16
    p.label(xt, ys - 52, 56, 30, te.split('/')[-1].replace('_IN', ''), size=14, bold=True, fg=DARK)
    p.value(xt + 56, ys - 62, te, w=170, h=46, size=26, fg=VAL, bg=None, halign='left')
    p.label(xt, ys + 14, 40, 24, 'set', size=12, fg=GREY)
    p.value(xt + 40, ys + 14, sp, w=100, h=24, size=13, fg=DARK, bg=None, halign='left')
    if dhw:
        p.label(xt, ym + 10, 170, 20, 'circulation return', size=10, fg=GREY)
        p.label(xt, yr + 10, 170, 20, 'cold water', size=10, fg=GREY)
        p.label(XEND - 70, ys - 30, 70, 20, 'hot water', size=10, fg=GREY, halign='right')
    else:
        p.label(xt, yr + 10 if SVG else yr - 34, 130, 20, 'heating return', size=10, fg=GREY)
    px = XEND - ((34 if SVG else 70) if dhw else 130)
    if SVG:
        p.symbol(px - 20, py - 0.866 * 62, 40, 62, pump,
                 NS + 'Pumps/Pumps_Inline/pumps_inline_right/pumps_inline_right_on.svg',
                 NS + 'Pumps/Pumps_Inline/pumps_inline_right/pumps_inline_right_off.svg')
        p.lamp(px - 32, py - 24, pump, r=6, true=npx.ON, false=npx.OFF)      # the symbol's own on/off is faint
        p.label(px - 44, py + 10, 40, 24, pump_name, size=13, bold=True, fg=DARK, halign='center')
        return ys, yr
    if LIB:
        p.symbol(px - 20, py - 13, 41, 25, pump, HV + 'equipment/pumpLeftTrue.gif', HV + 'equipment/pumpLeftFalse.gif')
    else:
        p.pump(px, py, pump, r=20 if dhw else 22, flow='left')
    p.label(px + 28, py + 10, 40, 24, pump_name, size=13, bold=True, fg=DARK)
    return ys, yr


def loop_lib(y0, title, tv, te, sp, pump, pump_name, dhw=False):
    """The same loop with kitPxHvac symbols. The plate exchanger's top nozzles stand up, so the hot pipes come to
    it from above; its bottom nozzles point sideways, the bottom pipes run straight into them. The pump's two
    stubs are at different heights, so the pipe steps down by the difference on its right."""
    ys = y0 + 100
    xe, we, he = OX + 215, 60 * K, 80 * K
    top = ys + 14                                    # exchanger: top edge of its box
    yr = top + 0.854 * he                            # bottom pipe (heating return / cold water): the nozzles' axis
    ym = top + he / 2                                # hot water: circulation return, into the side at mid-height
    tl, tr = xe + 0.223 * we, xe + 0.622 * we        # the two top nozzles
    ny_top = top + 0.17 * he
    p.label(OX + 90, y0, 320, 28, title, size=15, bold=True, fg=DARK)
    p.pipe([(XR, yr), (xe + 0.06 * we, yr)], BLUE, PEN)                        # district return, from the nozzle
    p.pipe([(XS, ys), (tl, ys), (tl, ny_top)], RED, PEN, cut='white')          # district supply, into the nozzle
    xv = OX + 146
    p.picture(xv - 12.5 * K, ys - 0.615 * 50 * K, 25 * K, 50 * K, HV + 'valves/globeValve2Way.gif', scale='fitRatio')
    p.label(xv - 46, ys + 20, 40, 24, tv.split('/')[-1][:3], size=13, bold=True, fg=DARK)
    p.value(xv - 4, ys + 20, tv, w=64, h=24, size=13, fg=VAL, bg=None, halign='left')
    p.pipe([(tr, ny_top), (tr, ys), (XEND, ys)], RED, PEN)                     # house side, hot
    pw, ph = 41 * K, 25 * K
    px0 = XEND - (112 if dhw else 180)               # left edge of the pump's picture
    py = ym if dhw else yr                           # the pipe the pump sits on (axis of its left stub)
    step = (0.69 - 0.31) * ph                        # its right stub is this much lower
    xb = xe + 0.82 * we                              # end of the bottom right nozzle
    if dhw:
        p.pipe([(xe + 0.9 * we, ym), (px0 + 4, ym)], WARM, PEN)
        p.pipe([(px0 + pw - 4, ym + step), (XEND, ym + step)], WARM, PEN)
        p.pipe([(xb, yr), (XEND, yr)], BLUE, PEN)                              # cold water, into the bottom nozzle
    else:
        p.pipe([(xb, yr), (px0 + 4, yr)], BLUE, PEN)
        p.pipe([(px0 + pw - 4, yr + step), (XEND, yr + step)], BLUE, PEN)
    p.picture(xe, top, we, he, HV + 'equipment/heatExchangerPF.gif', scale='fitRatio')
    kind = 'Warm' if dhw else 'Cold'
    p.symbol(px0, py - 0.31 * ph, pw, ph, pump, HV + 'equipment/pump%sLeftTrue.gif' % kind,
             HV + 'equipment/pump%sLeftFalse.gif' % kind, scale='fitRatio')
    p.label(px0, py - 0.31 * ph - 26, pw - 16, 22, pump_name, size=13, bold=True, fg=DARK, halign='center')
    p.lamp(px0 + pw - 10, py - 0.31 * ph - 14, pump, r=6, true=npx.ON, false=npx.OFF)
    xt = xe + we + 16
    p.label(xt, ys - 52, 56, 30, te.split('/')[-1].replace('_IN', ''), size=14, bold=True, fg=DARK)
    p.value(xt + 56, ys - 62, te, w=150, h=46, size=26, fg=VAL, bg=None, halign='left')
    p.label(xt, ys + 14, 40, 24, 'set', size=12, fg=GREY)
    p.value(xt + 40, ys + 14, sp, w=100, h=24, size=13, fg=DARK, bg=None, halign='left')
    if dhw:
        p.label(xt, ym + 12, 110, 20, 'circulation return', size=10, fg=GREY)
        p.label(xt, yr + 12, 170, 20, 'cold water', size=10, fg=GREY)
        p.label(XEND - 70, ys - 30, 70, 20, 'hot water', size=10, fg=GREY, halign='right')
    else:
        p.label(px0 + pw + 8, yr + step + 12, 100, 20, 'heating return', size=10, fg=GREY)
    return ys, yr


if LIB:
    loop = loop_lib

# ---- left card: the two loops on shared district heating mains ---------------------------------------------------
p.card(OX, 8, 560, H - 16)
p.label(OX + 16, 16, 520, 34, 'DH-ex2  district heating substation', size=18, bold=True, fg=DARK)
Y1, Y2 = (66, 462) if SVG else (66, 436)
BOTTOM = Y2 + (100 + 14 + 0.854 * 80 * K + 50 if LIB else 210 + 56)   # the mains go on below the last branch (to the street)
p.label(OX + 8, Y1 + 34, 100, 18, 'district heating', size=9, fg=GREY)
p.pipe([(XS, Y1 + 60), (XS, BOTTOM)], RED, PEN)
p.pipe([(XR, Y1 + 60), (XR, BOTTOM)], BLUE, PEN)
p.label(XS - 30, BOTTOM + 8, 48, 18, 'supply', size=9, fg=RED, halign='center')
p.label(XR - 10, BOTTOM + 8, 48, 18, 'return', size=9, fg=BLUE, halign='center')
loop(Y1, 'Domestic hot water TC1', 'slot:TC1_DHW/TV1_OUT', 'slot:TC1_DHW/TE1_IN', 'slot:Set/DHW_SP',
     'slot:Plant/P1_ON/out', 'P1', dhw=True)
loop(Y2, 'Heating TC2', 'slot:TC2_HEAT/TV2_OUT', 'slot:TC2_HEAT/TE2A_IN', 'slot:TC2_HEAT/HEAT_SP',
     'slot:Plant/P2_ON/out', 'P2')
p.label(OX + 300, Y2 + 4, 100, 24, 'outdoor TE2B', size=11, fg=GREY)
p.value(OX + 398, Y2 + 2, 'slot:OUTDOOR/TE2B_IN', w=84, h=24, size=13, fg=VAL, bg=None, halign='left')
p.state(OX + 484, Y2 + 4, 70, 'slot:TC2_HEAT/SUMMER/out', 'SUMMER', '', true_fg='#f29d0c', false_fg='#ffffff', size=11)

# ---- right card: alarms --------------------------------------------------------------------------------------------
RX, RW = 576, 416
p.card(RX, 8, RW, 250, 'Alarms')
rows = [('slot:OUTDOOR/TE2B_FAULT/out', 'TE2B outdoor sensor'), ('slot:TC1_DHW/TE1_FAULT/out', 'TE1 hot water sensor'),
        ('slot:TC2_HEAT/TE2A_FAULT/out', 'TE2A heating sensor'), ('slot:ALARM/ALARM_SUM/out', 'COMMON ALARM'),
        ('slot:TC1_DHW/DHW_TEMP_ALM/out', 'Hot water temperature'), ('slot:TC2_HEAT/HEAT_TEMP_ALM/out', 'Heating temperature'),
        ('slot:Sim/P1_TRIP/out', 'Pump P1 motor protection'), ('slot:Sim/P2_TRIP/out', 'Pump P2 motor protection')]
for n, (o, text) in enumerate(rows):
    x, y = RX + 16 + 200 * (n // 4), 60 + 46 * (n % 4)
    p.lamp(x + 10, y + 12, o, r=10, true=LAMP_ON, false=LAMP_OFF)
    p.label(x + 30, y, 168, 24, text, size=11, bold=(n == 3), fg=DARK)

# ---- right card: the plant model's operator ------------------------------------------------------------------------
PY = 266
p.card(RX, PY, RW, H - PY - 8, 'Plant model (test)')


def row(n, text):
    y = PY + 64 + 64 * n
    p.label(RX + 16, y + 8, 140, 24, text, size=11, fg=DARK)
    return y


def btn(name, x, y, text, w=72, **kw):
    if 'step' in kw:
        p.step(x, y, text, kw['ord'], kw['step'], w=w, h=40)
    else:
        p.button(x, y, w, text, kw['ord'], kw['arg'], h=40)
    BUTTONS[name] = (x + w / 2, y + 20)


BX = RX + RW - 16 - 72 - 8 - 72                  # two buttons of 72
B3 = RX + RW - 16 - 3 * 52 - 2 * 8               # three buttons of 52
y = row(0, 'Outdoor temperature')
p.value(RX + 160, y + 5, 'slot:Sim/SIM_TOUT', w=64, h=30, size=13, fg=VAL, bg=None, halign='left')
btn('outdoor -1', BX, y, '-1', ord='slot:Sim/SIM_TOUT', step=-1.0)
btn('outdoor +1', BX + 80, y, '+1', ord='slot:Sim/SIM_TOUT', step=1.0)
y = row(1, 'Hot water tapping')
p.value(RX + 160, y + 5, 'slot:Sim/SIM_TAP', w=64, h=30, size=13, fg=VAL, bg=None, halign='left')
for i, v in enumerate((0, 6, 12)):
    btn('tapping %d' % v, B3 + 60 * i, y, str(v), w=52, ord='slot:Sim/SIM_TAP/set', arg='%d.0' % v)
for n, pu in ((2, 'P1'), (3, 'P2')):
    y = row(n, pu + ' motor protection')
    p.state(RX + 164, y + 8, 76, 'slot:Sim/%s_TRIP/out' % pu, 'TRIPPED', 'ok', true_fg=LAMP_ON, false_fg=OK, size=12)
    btn(pu + ' trip', BX, y, 'Trip', ord='slot:Sim/%s_TRIP/set' % pu, arg='true')
    btn(pu + ' reset', BX + 80, y, 'Reset', ord='slot:Sim/%s_TRIP/set' % pu, arg='false')
p.label(RX + 16, H - 46, 110, 20, 'Outdoor, filtered', size=10, fg=GREY)
p.value(RX + 126, H - 47, 'slot:OUTDOOR/TE2B_F', w=80, h=22, size=10, bold=False, fg=GREY, bg=None, halign='left')
p.label(RX + 16, H - 76, RW - 32, 20, 'Pumps: green = running, red = stopped or tripped.', size=10, fg=GREY)
# trends: one pop-up window per loop, placed over the OTHER loop, so the loop under test, the alarms and the
# plant model's buttons stay in view. Positions are on the screen (Workbench maximised, 1400x1050).
p.popup(OX + 400, Y1 - 2, 124, 'Trend', 'station:|slot:/%s|view:TrendDHW' % FOLDER, title='Trend: domestic hot water TC1',
        size=(584, 428), position=(376, 540), h=28)
p.popup(OX + 400, Y2 - 34, 124, 'Trend', 'station:|slot:/%s|view:TrendHeat' % FOLDER, title='Trend: heating TC2',
        size=(584, 428), position=(376, 150), h=28)

out = os.path.join(HERE, ('%s-svg.px' if SVG else '%s-lib.px' if LIB else '%s.px') % ('DH-ex2' if FOLDER == 'DH' else FOLDER))
p.write(out)
print('wrote', out)
print('\n'.join(p.positions()))              # screen position of every button (Workbench maximised, 1400x1050)
