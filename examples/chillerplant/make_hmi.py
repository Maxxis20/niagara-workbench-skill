#!/usr/bin/env python3
"""make_hmi.py - the operator pages of the chiller plant (Niagara 4.15 Px), offline, on top of the skill's scripts/npx.py.

  px/Plant.px     view `Plant` of /ChillerPlant (the PxView is in ChillerPlant.bog): the schematic (dry cooler DC01
                  on the roof, glycol loop with P21, three-way valve V01, plate exchanger HX01, chillers CH01 / CH02
                  with their primary pumps, buffer tank TK01 with its 4 layers, secondary pumps P11 / P12, the
                  consumers as one block), the mode banner, chilled water, KPI and alarm cards, plant Auto / Off,
                  fault reset, a link to the operator page and a pop-up per unit to its faceplate.
  px/Pump.px      ONE faceplate for the five pumps (relative ords; every pump folder has `PxView 'Faceplate'`).
  px/Chiller.px   ONE faceplate for both chillers (the same way).
  px/Operator.px  the operator's settings on /ChillerPlant (view `Operator`, in ChillerPlant.bog).
  px/Trend.px     pop-up of /ChillerPlant (view `Trend`, made by `nia.sh web pxview`): supply, set value and
                  outdoor in one chart (px/Temps.chart), stage and free-cooling mode in a second (px/Stage.chart),
                  the load in a third; points with the history extension `Trend`.

  make_hmi.py [-v]   writes the four files, prints the overlap findings of each, checks every ord of every page
                     against ChillerPlant.bog (the faceplates against every instance) and exits 1 if one is
                     missing. -v also prints the button positions.

Style: cards with headings, large values, alarm lamps, button rows, simple drawn symbols
(pump = circle with triangle, valve = bow tie, exchanger = rectangle with a diagonal, chiller = plain box, tank =
column of 4 layers with their temperatures), orthogonal pipes, one pipe cut at a crossing, supply / return /
glycol in fixed colours. Canvas 1000 x 820 as the confroom floor page (fits the viewer without scrolling).
"""
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public repo layout, or beside skill/
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
import npx  # noqa: E402
import nbog  # noqa: E402

PLANT = '/ChillerPlant'
PUMPS = ('P01', 'P02', 'P11', 'P12', 'P21')
CHILLERS = ('CH01', 'CH02')
OUT = os.path.join(HERE, 'px')
# views a page links to that the station commands below create, not (yet) ChillerPlant.bog: reported, not failed
EXTRA_VIEWS = {(PLANT, 'Trend'): 'nia.sh web pxview /ChillerPlant Trend file:^px/chillerplant/Trend.px'}
TREND_PAGE = (960, 720)
CHARTS = {  # chart file in px/ -> station path, series (points with a history extension)
    'Temps.chart': ('charts/chillerplant/Temps.chart', [('IO/TT01', '#1f5fbf'), ('Seq/CHW_SP', '#1e8e3e'),
                                                         ('IO/TT21', '#e07020')]),
    'Stage.chart': ('charts/chillerplant/Stage.chart', [('Status/Stage', '#1f5fbf'), ('Status/Mode', '#8e44ad')])}

DARK, GREY, VAL = '#2b2f33', '#6b7178', '#1f5fd0'
OK, IDLE, LAMP_ON, LAMP_OFF, AMBER = '#1e8e3e', '#c8ccd0', '#d93a32', '#b8bcbf', '#c0602a'
SUP, RET, GLY = '#1f5fbf', '#e07020', '#8e44ad'          # chilled water supply, return, glycol
CH_OFF, CH_RUN, CH_LOCK, CH_FAULT = '#e3e5e8', '#bfe5c6', '#f7e08a', '#f4b6b2'
TANK = ('#f6d2c0', '#ecdde4', '#dde3f2', '#c9dcf5')       # top (warm) .. bottom (cold): fixed bands
BG = '#f3f4f6'
W, H = 1000, 820
PUMP_PAGE, CHILLER_PAGE = (440, 600), (460, 700)        # pop-up pages (fit=True); window = page + 56 x 98
POP_POS = (870, 96)                                     # window position on a 1400 x 1050 screen: over the cards, the schematic stays visible


def popup_size(page):
    return page[0] + 56, page[1] + 98


# ---- small helpers --------------------------------------------------------------------------------------------------
def tag(p, x, y, text, w=34, size=10, fg=GREY):
    p.label(x, y + 1, w, 16, text, size=size, fg=fg)


def val(p, x, y, ordv, w=62, size=11, fg=VAL, h=18, bold=True):
    p.value(x, y, ordv, w=w, h=h, size=size, fg=fg, bg=None, halign='left', bold=bold)


def tagval(p, x, y, text, ordv, lw=34, vw=62, fg=VAL):
    tag(p, x, y, text, w=lw)
    val(p, x + lw, y, ordv, w=vw, fg=fg)


def row(p, x, y, text, ordv, lw=130, vw=86, fg=VAL):
    p.label(x, y + 1, lw, 18, text, size=11, fg=DARK)
    val(p, x + lw + 2, y, ordv, w=vw, fg=fg)


def alarm(p, x, y, ordv, text, w=200):
    p.lamp(x + 6, y + 9, ordv, r=6, true=LAMP_ON, false=LAMP_OFF)
    p.label(x + 18, y, w - 18, 18, text, size=11, fg=DARK)


def valve3(p, cx, cy, s=13):
    """Three-way valve on a horizontal pipe, the third port (bypass) down: three triangles meeting in the centre,
    stem and actuator up."""
    p.boxes.append(('valve', 'V01', cx - s, cy - 2.0 * s, 2 * s, 3.0 * s))
    p.polygon([(cx - s, cy - s * 0.7), (cx - s, cy + s * 0.7), (cx, cy)], fill='white', pen=2)
    p.polygon([(cx + s, cy - s * 0.7), (cx + s, cy + s * 0.7), (cx, cy)], fill='white', pen=2)
    p.polygon([(cx - s * 0.7, cy + s), (cx + s * 0.7, cy + s), (cx, cy)], fill='white', pen=2)
    p.line(cx, cy, cx, cy - s * 1.3, pen=2)
    p.rect(cx - s * 0.6, cy - s * 2.0, s * 1.2, s * 0.7, fill='white', pen=2)


def selector(p, x, y, base, rows, w=64, gap=36):
    """Buttons `set n` on one numeric writable, a lamp beside each bound to an Equal block (pumps, chillers)."""
    for i, (text, v, eq) in enumerate(rows):
        bx = x + (w + gap) * i
        p.button(bx, y, w, text, base + '/set', str(v), h=26)
        if eq:
            p.lamp(bx + w + 12, y + 13, eq, r=6, true=OK, false=IDLE)


def unit_popup(p, x, y, unit, w=44, h=22):
    page = CHILLER_PAGE if unit.startswith('CH') else PUMP_PAGE
    p.popup(x, y, w, unit, 'station:|slot:%s/%s|view:Faceplate' % (PLANT, unit), title='%s faceplate' % unit,
            size=popup_size(page), position=POP_POS, h=h)


# ==================================================================================================== Plant.px
def plant_page():
    p = npx.Page(W, H, background=BG)
    # ---- header: plant on / off, fault reset, operator page
    p.card(8, 8, 984, 50)
    p.label(20, 16, 180, 30, 'Chiller plant', size=16, bold=True, fg=DARK)
    p.label(206, 23, 40, 18, 'plant', size=11, fg=GREY)
    p.state(246, 22, 60, 'slot:Set/Plant_Auto/out', 'AUTO', 'OFF', true_fg=OK, false_fg=LAMP_ON, size=12, h=20)
    p.button(312, 20, 60, 'Auto', 'slot:Set/Plant_Auto/set', 'true')
    p.button(378, 20, 60, 'Off', 'slot:Set/Plant_Auto/set', 'false')
    p.value(450, 23, 'slot:Status/Step_Text', w=160, h=20, size=11, fg=DARK, bg=None, halign='left', bold=False)
    p.popup(620, 20, 70, 'Trends', 'station:|slot:%s|view:Trend' % PLANT, title='Chiller plant trends',
            size=popup_size(TREND_PAGE), position=(300, 90))
    p.button(700, 20, 104, 'Fault reset', 'slot:Set/Fault_Reset/fire')
    p.link(814, 20, 166, 'Operator page', 'station:|slot:%s|view:Operator' % PLANT)

    # ---- mode banner: FREE COOLING / PARTIAL / MECHANICAL / OFF / FROST TRIP, why, since when, stage, lead
    p.card(8, 64, 984, 56)
    p.value(20, 74, 'slot:Status/Banner', w=210, h=36, size=20, fg=VAL, bg=None, halign='left')
    p.value(236, 83, 'slot:Status/Reason_Text', w=330, h=20, size=11, fg=DARK, bg=None, halign='left', bold=False)
    tagval(p, 574, 83, 'in mode', 'slot:Status/Mode_Time_H', lw=50, vw=74, fg=DARK)
    tagval(p, 708, 83, 'stage', 'slot:Status/Stage', lw=40, vw=52, fg=DARK)
    tagval(p, 806, 83, 'lead CH0', 'slot:Status/Lead', lw=58, vw=52, fg=DARK)
    p.state(918, 84, 66, 'slot:Status/Frost/out', 'FROST', '', true_fg=LAMP_ON, false_fg='#ffffff', size=11, h=18)

    # ---- schematic (y of the drawing plan + DY)
    DY = 16
    p.card(8, 128, 736, 684, 'Plant')
    y = lambda v: v + DY                                                     # noqa: E731
    pt = lambda pts: [(a, b + DY) for a, b in pts]                           # noqa: E731
    # pipes first: glycol, primary, secondary, return; crossings: the pipe drawn last with cut='white' stays whole
    p.pipe(pt([(200, 195), (455, 195), (455, 290)]), GLY)                    # DC01 -> P21 -> V01 -> HX01
    p.pipe(pt([(380, 195), (380, 260)]), GLY)                                # V01 bypass port
    p.pipe(pt([(425, 290), (425, 260), (56, 260), (56, 640), (90, 640)]), GLY)   # HX01 / bypass -> condensers
    p.pipe(pt([(56, 490), (90, 490)]), GLY)
    p.pipe(pt([(90, 590), (28, 590), (28, 195), (40, 195)]), GLY, cut='white')   # condensers -> DC01
    p.pipe(pt([(90, 440), (28, 440)]), GLY, cut='white')
    p.pipe(pt([(350, 440), (300, 440), (300, 590), (230, 590)]), RET)       # tank top -> P02 -> CH02
    p.pipe(pt([(300, 440), (230, 440)]), RET)                               # -> P01 -> CH01
    p.pipe(pt([(230, 490), (330, 490), (330, 640), (230, 640)]), SUP, cut='white')   # chillers -> tank bottom
    p.pipe(pt([(330, 585), (350, 585)]), SUP)
    p.pipe(pt([(410, 585), (430, 585)]), SUP)                               # tank bottom -> secondary pumps
    p.pipe(pt([(430, 585), (430, 540), (510, 540), (510, 585)]), SUP)
    p.pipe(pt([(430, 585), (430, 630), (510, 630), (510, 585)]), SUP)
    p.pipe(pt([(510, 585), (620, 585)]), SUP)                               # supply to the consumers
    p.pipe(pt([(680, 470), (680, 350), (470, 350)]), RET)                   # return -> HX01
    p.pipe(pt([(410, 350), (380, 350), (380, 420)]), RET)                   # HX01 -> tank top

    # DC01 on the roof: 4 fans (filled while the fans run), outdoor temperature, fan speed
    p.label(40, y(152), 170, 16, 'DC01 dry cooler (roof)', size=11, bold=True, fg=DARK)
    p.rect(40, y(170), 160, 50, fill='#eef1f4', stroke=DARK, pen=2)
    for fx in (60, 100, 140, 180):
        p.ellipse(fx - 13, y(195) - 13, 26, 26, pen=1.5, fill_by=('slot:FC/Fans_On/out', '#9fd8b0', 'white'))
        p.line(fx - 9, y(195) - 9, fx + 9, y(195) + 9, pen=1.2)
        p.line(fx - 9, y(195) + 9, fx + 9, y(195) - 9, pen=1.2)
    tagval(p, 44, y(226), 'fans', 'slot:FC/Fans_Act', lw=36, vw=60)
    tagval(p, 214, y(151), 'outdoor TT21', 'slot:IO/TT21', lw=80, vw=62)
    tagval(p, 206, y(203), 'TT11', 'slot:IO/TT11', lw=34, vw=56)
    p.pump(320, y(195), 'slot:P21/Run_Fb/out', r=13, flow='right')
    unit_popup(p, 298, y(214), 'P21')
    p.lamp(350, y(225), 'slot:P21/Alm_Fault/out', r=5, true=LAMP_ON, false=LAMP_OFF)
    valve3(p, 380, y(195))
    tag(p, 396, y(151), 'V01', w=34, size=11, fg=DARK)
    val(p, 396, y(168), 'slot:FC/V01_Act', w=54)
    tagval(p, 64, y(268), 'TT12', 'slot:IO/TT12', lw=34, vw=58)

    # HX01: water side in the return before the tank, glycol side from V01
    p.rect(410, y(290), 60, 80, fill='white', stroke=DARK, pen=2)
    p.line(410, y(370), 470, y(290), pen=1.5)
    p.label(476, y(294), 40, 16, 'HX01', size=11, bold=True, fg=DARK)
    val(p, 476, y(312), 'slot:KPI/Q_HX', w=62)
    tagval(p, 560, y(326), 'TT02', 'slot:IO/TT02', lw=34, vw=62)
    tagval(p, 386, y(384), 'TT03', 'slot:IO/TT03', lw=34, vw=58)

    # chillers: box filled by state (grey off, green running, yellow locked out by the operator, red fault latched)
    for name, cy0, kw in (('CH01', 420, 60), ('CH02', 570, 120)):
        o = lambda s: 'slot:%s/%s' % (name, s)                               # noqa: E731
        p.rect(90, y(cy0), 140, 90, stroke=DARK, pen=2, fill_by=(o('Running/out'), CH_RUN, CH_OFF))
        p.rect(90, y(cy0), 140, 90, stroke=DARK, pen=2, fill_by=(o('Lockout/out'), CH_LOCK, 'null'))
        p.rect(90, y(cy0), 140, 90, stroke=DARK, pen=2, fill_by=(o('Lock_Out/out'), CH_FAULT, 'null'))
        unit_popup(p, 96, y(cy0 + 4), name, w=56)
        p.label(158, y(cy0 + 6), 66, 16, '%d kW' % kw, size=11, bold=True, fg=DARK)
        p.value(96, y(cy0 + 30), o('State_Text'), w=128, h=18, size=11, fg=DARK, bg=None, halign='left')
        val(p, 96, y(cy0 + 52), o('Load'), w=52)
        p.bar(152, y(cy0 + 56), 72, 10, o('Load'), fill=OK)
    for name, cy in (('P01', 440), ('P02', 590)):
        p.pump(265, y(cy), 'slot:%s/Run_Fb/out' % name, r=13, flow='left')
        unit_popup(p, 243, y(cy - 38), name)
        p.lamp(294, y(cy - 27), 'slot:%s/Alm_Fault/out' % name, r=5, true=LAMP_ON, false=LAMP_OFF)

    # TK01: 4 layers with their temperatures (model points: the tank has no sensors of its own)
    for i, (sl, c) in enumerate(zip(('T_Top', 'T_L2', 'T_L3', 'T_Bot'), TANK)):
        p.rect(350, y(420 + 45 * i), 60, 45, fill=c, stroke=DARK, pen=1.5)
        p.value(353, y(433 + 45 * i), 'slot:Model/' + sl, w=54, h=18, size=10, fg=DARK, bg=None, halign='center')
    p.rect(350, y(420), 60, 180, stroke=DARK, pen=2)
    p.label(345, y(606), 70, 16, 'TK01', size=11, bold=True, fg=DARK, halign='center')

    # secondary pumps with their speed
    for name, cy, by in (('P11', 540, 500), ('P12', 630, 648)):
        p.pump(470, y(cy), 'slot:%s/Run_Fb/out' % name, r=13, flow='right')
        unit_popup(p, 420, y(by), name)
        val(p, 468, y(by + 2), 'slot:%s/Speed_Out' % name, w=50)
        p.lamp(527, y(by + 11), 'slot:%s/Alm_Fault/out' % name, r=5, true=LAMP_ON, false=LAMP_OFF)
    tagval(p, 518, y(538), 'set', 'slot:Seq/CHW_SP', lw=34, vw=62)
    tagval(p, 518, y(560), 'TT01', 'slot:IO/TT01', lw=34, vw=62)
    tagval(p, 518, y(594), 'FT01', 'slot:IO/FT01', lw=34, vw=62)

    # consumers: one block
    p.rect(620, y(470), 116, 150, fill='#f7f8fa', stroke=DARK, pen=2)
    p.label(626, y(476), 104, 18, 'Consumers', size=11, bold=True, fg=DARK)
    tag(p, 626, y(496), 'largest valve', w=104)
    p.value(626, y(514), 'slot:Cons/V_Max', w=104, h=22, size=14, fg=VAL, bg=None, halign='left')
    for i, (t, o) in enumerate((('requests', 'Status/Requests'), ('dp', 'IO/PDT01'), ('dp set', 'Seq/DP_SP'))):
        tagval(p, 626, y(542 + 22 * i), t, 'slot:' + o, lw=52, vw=54)

    # legend
    for i, (c, t) in enumerate(((SUP, 'chilled water supply'), (RET, 'chilled water return'), (GLY, 'glycol'))):
        x = 24 + 190 * i
        p.line(x, 766, x + 30, 766, stroke=c, pen=6)
        p.label(x + 38, 758, 140, 16, t, size=10, fg=GREY)
    p.ellipse(596, 760, 12, 12, fill=OK, pen=1)
    p.label(612, 758, 120, 16, 'pump running', size=10, fg=GREY)
    for i, (c, t) in enumerate(((CH_OFF, 'chiller off'), (CH_RUN, 'running'), (CH_LOCK, 'locked out'),
                                (CH_FAULT, 'fault (reset)'))):
        x = 24 + 150 * i
        p.rect(x, 784, 22, 14, fill=c, stroke=DARK, pen=1)
        p.label(x + 28, 783, 118, 16, t, size=10, fg=GREY)
    p.label(616, 783, 124, 16, 'Click a unit name.', size=10, fg=GREY)

    # ---- right column: chilled water, KPIs, alarms
    X = 752
    p.card(X, 128, 240, 150, 'Chilled water')
    p.value(X + 12, 166, 'slot:IO/TT01', w=120, h=34, size=24, fg=VAL, bg=None, halign='left')
    tagval(p, X + 136, 176, 'set', 'slot:Seq/CHW_SP', lw=28, vw=64, fg=DARK)
    row(p, X + 12, 206, 'return TT02', 'slot:IO/TT02', lw=128, vw=84)
    row(p, X + 12, 228, 'dp PDT01', 'slot:IO/PDT01', lw=128, vw=84)
    row(p, X + 12, 250, 'reset R', 'slot:Status/R', lw=128, vw=84)

    p.card(X, 286, 240, 208, 'Energy')
    for i, (t, o) in enumerate((('cooling', 'Q_Cool'), ('electric', 'E_Total'), ('COP now', 'COP_Now'),
                                ('COP today', 'COP_Today'), ('free cooling today', 'FC_Share'),
                                ('free cooling hours', 'FC_Hours'), ('  of them today', 'FC_Hours_Today'),
                                ('saved today', 'Saved_kWh'))):
        row(p, X + 12, 324 + 21 * i, t, 'slot:KPI/' + o, lw=130, vw=84)

    p.card(X, 502, 240, 310, 'Alarms')
    for i, (o, t) in enumerate((('Alm_NoChiller', 'No chiller available'), ('Alm_Frost', 'HX01 frost trip'),
                                ('Alm_SupHigh', 'Supply high for 20 min'), ('Alm_StepFail', 'Start-up step failed'),
                                ('Alm_PumpCo', 'Sec. pump fault, standby on'), ('Alm_Glycol', 'Glycol below -16 °C'),
                                ('Alm_Valves', 'Valve signal fault'), ('Alm_ChgFail', 'Pump changeover failed'),
                                ('Alm_ExeFail', 'Pump exercise failed'))):
        alarm(p, X + 12, 540 + 19 * i, 'slot:Alarms/' + o, t, w=216)
    p.label(X + 12, 716, 216, 18, 'Sensor faults', size=11, bold=True, fg=DARK)
    for i, s in enumerate(('TT01', 'TT02', 'TT03', 'TT11', 'TT12', 'TT21', 'FT01', 'PDT01')):
        alarm(p, X + 12 + 54 * (i % 4), 738 + 20 * (i // 4), 'slot:Alarms/Alm_' + s, s, w=54)
    p.label(X + 12, 784, 216, 16, 'Unit alarms: on their faceplates.', size=10, fg=GREY)
    return p


# ==================================================================================================== Pump.px
def pump_page():
    PW, PH = PUMP_PAGE
    p = npx.Page(PW, PH, background=BG, fit=True)
    p.card(8, 8, PW - 16, 40)
    p.value(20, 14, 'slot:Name', w=260, h=28, size=14, fg=DARK, bg=None, halign='left')
    p.value(286, 18, 'slot:State_Text', w=140, h=20, size=12, fg=VAL, bg=None, halign='left')

    p.card(8, 56, PW - 16, 80, 'Mode')
    selector(p, 22, 96, 'slot:HOA', (('Auto', 2, 'slot:Is_Auto/out'), ('Hand', 1, 'slot:Is_Hand/out'),
                                     ('Off', 0, 'slot:Is_Off/out')), w=64, gap=34)
    p.state(316, 100, 108, 'slot:Auto_Cmd/out', 'auto: run', 'auto: stop', true_fg=OK, false_fg=GREY, size=11, h=18)

    p.card(8, 144, PW - 16, 104, 'Running')
    for i, (t, o, tt, ft) in enumerate((('feedback', 'Run_Fb', 'running', 'stopped'), ('command', 'Cmd_Out', 'on', 'off'),
                                        ('available', 'Available', 'yes', 'no'))):
        p.label(22, 182 + 20 * i, 80, 18, t, size=11, fg=DARK)
        p.state(104, 182 + 20 * i, 96, 'slot:%s/out' % o, tt, ft, true_fg=OK, false_fg=GREY, size=11, h=18)
    p.label(222, 182, 50, 18, 'flow', size=11, fg=DARK)
    val(p, 272, 181, 'slot:Flow', w=80)
    p.state(222, 202, 200, 'slot:Flow_Proven/out', 'flow proven', 'flow not proven', true_fg=OK, false_fg=GREY,
            size=11, h=18)

    p.card(8, 256, PW - 16, 128, 'Speed')
    p.value(22, 292, 'slot:Speed_Out', w=110, h=32, size=22, fg=VAL, bg=None, halign='left')
    p.label(140, 302, 120, 18, 'to the drive', size=11, fg=GREY)
    p.label(22, 334, 76, 18, 'hand speed', size=11, fg=DARK)
    val(p, 98, 333, 'slot:Hand_Speed', w=58, fg=DARK)
    for i, st in enumerate((-10, -5, 5, 10)):
        p.step(162 + 66 * i, 330, '%+d' % st, 'slot:Hand_Speed', float(st), w=56, h=26)
    p.label(22, 362, PW - 44, 16, 'Constant-speed pumps (P01, P02, P21) run at 100 % when on.', size=10, fg=GREY)

    p.card(8, 392, PW - 16, 80, 'Counters')
    for i, (t, o) in enumerate((('run hours', 'Run_Hours'), ('starts', 'Starts'), ('idle', 'Idle_H'),
                                ('service at', 'Service_H'))):
        x, yy = 22 + 210 * (i % 2), 428 + 20 * (i // 2)
        p.label(x, yy + 1, 80, 18, t, size=11, fg=DARK)
        val(p, x + 82, yy, 'slot:' + o, w=110)

    p.card(8, 480, PW - 16, 112, 'Alarms and interlock')
    alarm(p, 22, 516, 'slot:Alm_Fault/out', 'Fault: fail to start or drive trip', w=280)
    alarm(p, 22, 536, 'slot:Alm_Service/out', 'Service hours due', w=280)
    p.state(22, 560, 300, 'slot:Ilk_Act/out', 'INTERLOCK: no run until reset', 'interlock: free', true_fg=LAMP_ON,
            false_fg=GREY, size=11, h=18)
    p.button(PW - 112, 556, 90, 'Reset', 'slot:Reset_Pulse/fire')
    return p


# ==================================================================================================== Chiller.px
def chiller_page():
    CW, CH = CHILLER_PAGE
    p = npx.Page(CW, CH, background=BG, fit=True)
    p.card(8, 8, CW - 16, 40)
    p.value(20, 14, 'slot:Name', w=250, h=28, size=14, fg=DARK, bg=None, halign='left')
    p.value(276, 18, 'slot:State_Text', w=170, h=20, size=12, fg=VAL, bg=None, halign='left')

    p.card(8, 56, CW - 16, 112, 'Mode')
    selector(p, 22, 96, 'slot:HOA', (('Auto', 2, 'slot:Is_Auto/out'), ('Hand', 1, 'slot:Is_Hand/out'),
                                     ('Off', 0, 'slot:Is_Off/out')), w=64, gap=34)
    p.button(22, 132, 90, 'Lock out', 'slot:Lockout/set', 'true')
    p.button(120, 132, 90, 'Release', 'slot:Lockout/set', 'false')
    p.state(222, 136, 120, 'slot:Lockout/out', 'LOCKED OUT', 'not locked out', true_fg=AMBER, false_fg=GREY, size=11,
            h=18)

    p.card(8, 176, CW - 16, 104, 'State')
    p.label(22, 214, 70, 18, 'waits on', size=11, fg=DARK)
    p.value(92, 213, 'slot:Wait_Text', w=CW - 116, h=20, size=12, fg=AMBER, bg=None, halign='left')
    for i, (t, o, tt, ft) in enumerate((('enable', 'Enable', 'on', 'off'), ('running', 'Running', 'yes', 'no'),
                                        ('available', 'Available', 'yes', 'no'))):
        x = 22 + 144 * i
        p.label(x, 244, 64, 18, t, size=11, fg=DARK)
        p.state(x + 64, 244, 70, 'slot:%s/out' % o, tt, ft, true_fg=OK, false_fg=GREY, size=11, h=18)

    p.card(8, 288, (CW - 24) // 2, 132, 'Load')
    p.value(22, 324, 'slot:Load', w=110, h=32, size=22, fg=VAL, bg=None, halign='left')
    p.bar(22, 362, 190, 10, 'slot:Load', fill=OK)
    tagval(p, 22, 378, 'cooling', 'slot:Q', lw=60, vw=80)
    tagval(p, 22, 398, 'flow', 'slot:Flow', lw=60, vw=80)
    X2 = 16 + (CW - 24) // 2
    p.card(X2, 288, (CW - 24) // 2, 132, 'Leaving water')
    p.value(X2 + 14, 324, 'slot:T_Leave', w=120, h=32, size=22, fg=VAL, bg=None, halign='left')
    tagval(p, X2 + 14, 362, 'set', 'slot:LWT_SP', lw=60, vw=80)
    tagval(p, X2 + 14, 382, 'entering', 'slot:T_Enter', lw=60, vw=80)

    p.card(8, 428, CW - 16, 80, 'Timers and counters')
    for i, (t, o) in enumerate((('run hours', 'Run_Hours'), ('starts', 'Starts'), ('min run left', 'Min_Run_Left'),
                                ('min off left', 'Min_Off_Left'))):
        x, yy = 22 + 220 * (i % 2), 464 + 20 * (i // 2)
        p.label(x, yy + 1, 90, 18, t, size=11, fg=DARK)
        val(p, x + 92, yy, 'slot:' + o, w=110)

    p.card(8, 516, CW - 16, 176, 'Alarms and interlock')
    for i, (o, t) in enumerate((('Alm_Fault', 'Chiller fault'), ('Alm_FailStart', 'Fail to start'),
                                ('Alm_NoFlow', 'No flow while running'), ('Alm_Service', 'Service hours due'))):
        alarm(p, 22 + 216 * (i % 2), 554 + 20 * (i // 2), 'slot:%s/out' % o, t, w=200)
    p.lamp(28, 607, 'slot:Evap_OK/out', r=6, true=OK, false=LAMP_ON)
    p.label(40, 598, 190, 18, 'evaporator flow (own pump)', size=11, fg=DARK)
    p.lamp(244, 607, 'slot:Gly_OK/out', r=6, true=OK, false=LAMP_ON)
    p.label(256, 598, 180, 18, 'glycol flow (P21)', size=11, fg=DARK)
    p.state(22, 624, 300, 'slot:Ilk_Act/out', 'INTERLOCK: enable held off', 'interlock: free', true_fg=LAMP_ON,
            false_fg=GREY, size=11, h=18)
    p.label(22, 652, 300, 18, 'Reset clears a latched fault.', size=10, fg=GREY)
    p.button(CW - 112, 648, 90, 'Reset', 'slot:Reset_Pulse/fire')
    return p


# ==================================================================================================== Operator.px
def setrow(p, x, y, text, sl, st):
    """One operator value: name, live value, - and + step buttons (the point's `set` with increment)."""
    o = 'slot:Set/' + sl
    p.label(x + 14, y + 5, 140, 18, text, size=11, fg=DARK)
    val(p, x + 156, y + 4, o, w=68, fg=VAL)
    p.step(x + 228, y, '-%g' % st, o, -st, w=42, h=26)
    p.step(x + 272, y, '+%g' % st, o, st, w=42, h=26)


def set_card(p, x, y, title, rows, w=320):
    h = 44 + 30 * len(rows) + 4
    p.card(x, y, w, h, title)
    for i, r in enumerate(rows):
        setrow(p, x, y + 42 + 30 * i, *r)
    return y + h + 8


def operator_page():
    p = npx.Page(W, H, background=BG)
    p.card(8, 8, 984, 50)
    p.label(20, 16, 400, 30, 'Chiller plant: operator settings', size=16, bold=True, fg=DARK)
    p.value(440, 21, 'slot:Status/Banner', w=200, h=24, size=14, fg=VAL, bg=None, halign='left')
    p.link(814, 20, 166, 'Plant schematic', 'station:|slot:%s|view:Plant' % PLANT)
    C1, C2, C3 = 8, 340, 672
    yy = set_card(p, C1, 64, 'Reset limits', (('CHW set value min', 'CHW_Min', 0.5), ('CHW set value max', 'CHW_Max', 0.5),
                                              ('dp set value min', 'DP_Min', 5), ('dp set value max', 'DP_Max', 5)))
    # live values of the reset beside the limits
    p.card(C1, yy, 320, 52)
    for i, (t, o) in enumerate((('CHW', 'slot:Seq/CHW_SP'), ('dp', 'slot:Seq/DP_SP'), ('R', 'slot:Status/R'))):
        tagval(p, C1 + 14 + 100 * i, yy + 17, t, o, lw=30, vw=64, fg=DARK)
    yy += 60
    yy = set_card(p, C1, yy, 'Trim and respond', (('R at start', 'TR_Start', 5), ('frozen after start', 'TR_Freeze', 60),
                                                  ('interval', 'TR_Interval', 60), ('requests ignored', 'TR_Ignore', 1),
                                                  ('trim', 'TR_Trim', 0.5), ('respond per request', 'TR_Respond', 0.5),
                                                  ('respond max', 'TR_MaxResp', 1)))
    set_card(p, C1, yy, 'Demand', (('on: valve above', 'Dem_On_Pct', 1), ('on: delay', 'Dem_On_Delay', 30),
                                   ('off: valves below', 'Dem_Off_Pct', 1), ('off: delay', 'Dem_Off_Delay', 60)))

    yy = set_card(p, C2, 64, 'Free cooling modes', (
        ('partial in: return -', 'Part_In', 0.5), ('back: return -', 'Part_Out', 0.5),
        ('full in: set value -', 'Full_In', 0.5), ('mode delay', 'Mode_Delay', 60), ('min time in mode', 'Mode_Min', 300),
        ('fall back: SP +', 'Fall_K', 0.5), ('fall back delay', 'Fall_Delay', 60),
        ('no full free for', 'Block_Time', 600), ('unless OAT fell by', 'Block_Fall', 0.5)))
    set_card(p, C2, yy, 'Timers', (('stage up delay', 'Up_Delay', 60), ('fast stage up delay', 'Fast_Delay', 60),
                                   ('stage down delay', 'Down_Delay', 60), ('min between stages', 'Stage_Gap', 60),
                                   ('start step timeout', 'Step_Timeout', 10), ('P21 and fans run-on', 'P21_RunOn', 30),
                                   ('secondary run-on', 'Sec_RunOn', 30)))

    # plant on / off, free cooling, fault reset
    p.card(C3, 64, 320, 152, 'Plant')
    p.label(C3 + 14, 106, 90, 18, 'plant', size=11, fg=DARK)
    p.state(C3 + 104, 106, 60, 'slot:Set/Plant_Auto/out', 'AUTO', 'OFF', true_fg=OK, false_fg=LAMP_ON, size=11, h=18)
    p.button(C3 + 172, 102, 64, 'Auto', 'slot:Set/Plant_Auto/set', 'true')
    p.button(C3 + 242, 102, 64, 'Off', 'slot:Set/Plant_Auto/set', 'false')
    p.label(C3 + 14, 140, 90, 18, 'free cooling', size=11, fg=DARK)
    p.state(C3 + 104, 140, 66, 'slot:Set/FC_Enable/out', 'enabled', 'disabled', true_fg=OK, false_fg=AMBER, size=11, h=18)
    p.button(C3 + 172, 136, 64, 'Enable', 'slot:Set/FC_Enable/set', 'true')
    p.button(C3 + 242, 136, 64, 'Disable', 'slot:Set/FC_Enable/set', 'false')
    p.label(C3 + 14, 176, 150, 18, 'latched faults', size=11, fg=DARK)
    p.button(C3 + 172, 172, 134, 'Fault reset', 'slot:Set/Fault_Reset/fire')

    # lead chiller: Auto / CH01 / CH02 on Set/Lead_Sel, rotation
    p.card(C3, 224, 320, 164, 'Lead chiller')
    for i, (t, v) in enumerate((('Auto', 0), ('CH01', 1), ('CH02', 2))):
        p.button(C3 + 14 + 70 * i, 264, 64, t, 'slot:Set/Lead_Sel/set', str(v))
    tagval(p, C3 + 228, 268, 'set', 'slot:Status/Lead_Sel_Text', lw=28, vw=52, fg=DARK)
    tagval(p, C3 + 14, 296, 'lead now CH0', 'slot:Status/Lead', lw=84, vw=52, fg=VAL)
    setrow(p, C3, 318, 'rotate at h more', 'Rot_Thr', 10)
    setrow(p, C3, 350, 'rotation hour', 'Rot_Hour', 1)

    # duty secondary pump: Auto / P11 / P12 on Set/Duty_Sel, weekly changeover, exercise
    p.card(C3, 396, 320, 228, 'Secondary pumps')
    for i, (t, v) in enumerate((('Auto', 0), ('P11', 1), ('P12', 2))):
        p.button(C3 + 14 + 70 * i, 436, 64, t, 'slot:Set/Duty_Sel/set', str(v))
    tagval(p, C3 + 228, 440, 'set', 'slot:Status/Duty_Sel_Text', lw=28, vw=52, fg=DARK)
    tagval(p, C3 + 14, 468, 'duty now P1', 'slot:Sec/Duty', lw=84, vw=52, fg=VAL)
    p.label(C3 + 160, 469, 150, 16, 'days: 0 Mon .. 6 Sun', size=10, fg=GREY)
    setrow(p, C3, 490, 'changeover day', 'Chg_Day', 1)
    setrow(p, C3, 522, 'changeover hour', 'Chg_Hour', 1)
    setrow(p, C3, 554, 'exercise day', 'Exe_Day', 1)
    setrow(p, C3, 586, 'exercise hour', 'Exe_Hour', 1)

    p.card(C3, 632, 320, 180, 'Requests from consumers')
    setrow(p, C3, 674, 'request above', 'Req_Hi', 1)
    setrow(p, C3, 706, 'release below', 'Req_Lo', 1)
    tagval(p, C3 + 14, 744, 'requests now', 'slot:Status/Requests', lw=96, vw=52, fg=VAL)
    p.label(C3 + 14, 772, 292, 16, 'Values are kept over a new apply.', size=10, fg=GREY)
    return p


# ==================================================================================================== Trend.px
def trend_page():
    TW, TH = TREND_PAGE
    p = npx.Page(TW, TH, background=BG, fit=True)
    for fname, (_, series) in CHARTS.items():
        npx.chart_file(os.path.join(OUT, fname), [('station:|slot:%s/%s' % (PLANT, o), c) for o, c in series])
    p.card(8, 8, TW - 16, 352, 'Supply TT01, set value CHW_SP, outdoor TT21')
    p.chart(16, 46, TW - 32, 306, 'file:^' + CHARTS['Temps.chart'][0])
    HW = (TW - 24) // 2
    p.card(8, 368, HW, TH - 376, 'Stage and mode (0 mech., 1 partial, 2 free)')
    p.chart(16, 406, HW - 16, TH - 422, 'file:^' + CHARTS['Stage.chart'][0])
    p.card(16 + HW, 368, HW, TH - 376, 'Cooling load (model)')
    p.chart(24 + HW, 406, HW - 16, TH - 422, 'slot:Model/Load_Tot')
    return p


# ==================================================================================================== ord check
def page_ords(xml_text):
    """Every ord a page binds (value, action, step, pop-up, link, chart), with the element that binds it."""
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


def resolve(root, base, binding, ordv):
    """None if the ord is there in the bog, else what is missing."""
    view = None
    if ordv.startswith('file:^charts/'):                 # a chart file: every series a point with a history
        local = next((k for k, (sp, _) in CHARTS.items() if 'file:^' + sp == ordv), None)
        if local is None:
            return 'chart file not made here'
        bad = [o for o, _ in CHARTS[local][1] if not has_history(root.find(PLANT + '/' + o))]
        return None if not bad else 'no history extension on %s' % ', '.join(bad)
    if binding == 'WbViewBinding' and ordv.startswith('slot:'):
        n = root.find(base + '/' + ordv[len('slot:'):])
        return None if has_history(n) else 'no history extension on %s' % ordv
    if ordv.startswith('station:|slot:'):
        parts = ordv.split('|')
        path = parts[1][len('slot:'):]
        view = next((x[len('view:'):] for x in parts[2:] if x.startswith('view:')), None)
    elif ordv.startswith('slot:'):
        path = base + '/' + ordv[len('slot:'):]
    else:
        return 'unknown ord form'
    if view is not None:
        n = root.find(path)
        if n is None:
            return 'no component %s' % path
        v = n.get(view)
        if v is not None and v.type == 'baja:PxView':
            return None
        if (path, view) in EXTRA_VIEWS:
            return 'EXTRA'
        return 'no view %s on %s' % (view, path)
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
    return 'no slot %s on %s' % (last, comp_path)


def check_ords(root, pages):
    """pages: [(file, xml, [base paths])]. Returns (missing lines, extra-view notes, number of ords checked)."""
    missing, extra, n = [], set(), 0
    for fname, xml_text, bases in pages:
        for binding, o in page_ords(xml_text):
            for base in bases:
                n += 1
                r = resolve(root, base, binding, o)
                if r == 'EXTRA':
                    extra.add('%s: %s -> view made by `%s`, not in ChillerPlant.bog' % (fname, o, EXTRA_VIEWS[
                        next(k for k in EXTRA_VIEWS if o.endswith('view:' + k[1]))]))
                elif r:
                    missing.append('%s [%s] %s: %s' % (fname, base, o, r))
    return missing, sorted(extra), n


def main(argv):
    os.makedirs(OUT, exist_ok=True)
    pages = [('Plant.px', plant_page(), [PLANT]), ('Pump.px', pump_page(), ['%s/%s' % (PLANT, u) for u in PUMPS]),
             ('Chiller.px', chiller_page(), ['%s/%s' % (PLANT, u) for u in CHILLERS]),
             ('Operator.px', operator_page(), [PLANT]), ('Trend.px', trend_page(), [PLANT])]
    total = 0
    for fname, p, _ in pages:
        path = os.path.join(OUT, fname)
        p.write(path, check=False)
        f = p.overlaps()
        total += len(f)
        print('%-12s %4dx%-4d %6d bytes  %2d buttons  %d findings' % (fname, p.w, p.h, os.path.getsize(path),
                                                                     len(p.buttons), len(f)))
        for line in f:
            print('    ' + line)
        if '-v' in argv:
            print('\n'.join('    ' + s for s in p.positions()))
    doc = nbog.parse(os.path.join(HERE, 'ChillerPlant.bog'))
    missing, extra, n = check_ords(doc.root, [(f, p.xml(), b) for f, p, b in pages])
    print('ord check: %d ords checked against ChillerPlant.bog (faceplates on %s), %d missing' % (
        n, ' '.join(PUMPS + CHILLERS), len(missing)))
    for line in missing:
        print('  MISSING ' + line)
    for line in extra:
        print('  note: ' + line)
    return 1 if missing else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
