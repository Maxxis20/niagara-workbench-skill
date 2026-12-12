#!/usr/bin/env python3
"""make_hmi.py - the floor plan page and the shared room pop-up of the conference room floor.

  Floor1.px   view `Plan` of /Floor1: the drawn floor (rooms from rooms.json `plan`, corridors, core), each room
              filled by its temperature band (too cold blue, comfortable green, too warm orange) and outlined green
              while occupied, with its name button (opens the room's pop-up), temperature, CO2, mode, comfort word,
              an occupancy figure and an alarm word; a side card with the floor aggregates and AHU01's supply air.
  Room.px     ONE pop-up page for every room: its ords are relative (`slot:IO/T`), and every room folder has its
              own view slot `Room` pointing at this file, so the page shows the room it is opened on.

  make_hmi.py [rooms.json]  -> Floor1.px, Room.px; prints the button positions of the floor page
  load: apply.sh puts both to file:^px/confroom/ (the view slots come with Floor1.bog)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public repo layout, or beside skill/
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
import npx  # noqa: E402
sys.path.insert(0, HERE)
import make_anim as AN  # noqa: E402

DARK, GREY, VAL = '#2b2f33', '#6b7178', '#1f5fd0'
OK, IDLE, LAMP_ON, LAMP_OFF = '#1e8e3e', '#c8ccd0', '#d93a32', '#b8bcbf'
COLD, COMF, WARM = '#cfe1f7', '#dcefdc', '#f8dcc0'      # room fills by temperature band
OCC_EDGE, FREE_EDGE = '#1e8e3e', '#9aa3ab'
POP = (680, 790)                                         # pop-up page; window = page + 64 x 98
POP_WIN = (POP[0] + 56, POP[1] + 98)                    # canvas at 1:1 or a bit less (see below)
POP_POS = (640, 96)
POP_BG = '#f5f6f6'                                       # Workbench's view panel (measured on a screenshot)


def load_cfg(path=None):
    with open(path or os.path.join(HERE, 'rooms.json')) as f:
        return json.load(f)


def outline(p, x, y, w, h, ordv, true, false, pen=3.0):
    """A rectangle outline whose colour follows a boolean (a ValueBinding on `stroke`)."""
    p.el('Rect', {'fill': 'null', 'stroke': false, 'pen': npx.d(pen), 'geom': p.layout(x, y, w, h)},
         [p.binding('ValueBinding', ordv, [p.bool_to('stroke', 'Brush', true, false)])])


def person(p, cx, cy, ordv):
    """A small figure: head and shoulders, green while the room is occupied, grey while not."""
    p.ellipse(cx - 5, cy - 14, 10, 10, stroke=DARK, pen=1.0, fill_by=(ordv, OK, IDLE))
    p.polygon([(cx - 9, cy + 9), (cx - 9, cy + 2), (cx - 5, cy - 2), (cx + 5, cy - 2), (cx + 9, cy + 2), (cx + 9, cy + 9)],
              stroke=DARK, pen=1.0, fill_by=(ordv, OK, IDLE))


def floor_page(cfg):
    W, H = 1000, 820
    p = npx.Page(W, H, background='#f3f4f6')
    fl = cfg['floor']
    # ---- header
    p.card(8, 8, 984, 56)
    p.label(24, 18, 330, 30, cfg['title'], size=16, bold=True, fg=DARK)
    p.label(380, 22, 120, 20, 'Building schedule', size=11, fg=GREY)
    p.state(500, 21, 90, 'slot:Schedules/Building/out', 'in use', 'closed', true_fg=OK, false_fg=GREY, size=12)
    p.label(620, 22, 110, 20, 'Outdoor (model)', size=11, fg=GREY)
    p.value(730, 21, 'slot:SIM/OT', w=70, h=22, size=12, fg=VAL, bg=None, halign='left')
    p.step(806, 19, '-5', 'slot:SIM/OT', -5.0, w=40, h=26)
    p.step(850, 19, '+5', 'slot:SIM/OT', 5.0, w=40, h=26)

    # ---- plan
    p.card(8, 72, 736, 740, 'Floor plan')
    BX0, BY0, BX1, BY1 = 24, 120, 728, 792
    p.rect(BX0, BY0, BX1 - BX0, BY1 - BY0, fill='#eceef1', stroke=DARK, pen=3)       # corridors: the floor itself
    p.rect(204, 356, 344, 200, fill='#d3d7dc', stroke=GREY, pen=1.5)                  # core
    for i in range(1, 6):                                                              # stairs hatch
        p.line(214 + 12 * i, 366, 214 + 12 * i, 420, stroke=GREY, pen=1)
    p.rect(214, 366, 84, 54, stroke=GREY, pen=1)
    p.rect(470, 366, 68, 54, stroke=GREY, pen=1)                                       # lifts
    p.line(470, 366, 538, 420, stroke=GREY, pen=1)
    p.line(470, 420, 538, 366, stroke=GREY, pen=1)
    p.label(306, 426, 140, 18, 'core', size=12, bold=True, fg=GREY, halign='center')
    p.label(266, 448, 220, 18, 'stairs, lifts, WC, shafts', size=11, fg=GREY, halign='center')
    p.rect(588, 356, 140, 200, fill='#f7f3ea', stroke=GREY, pen=1.5)                  # lounge, no room control
    p.label(598, 446, 120, 18, 'lounge', size=11, fg=GREY, halign='center')
    # supply duct from AHU01: enters at the west wall, along the north corridor, a riser in the west corridor, along
    # the south corridor; air marks run while AHU01 runs (drawn before the rooms and texts)
    run = 'slot:AhuReset/AHU_Run/out'
    for nm, (dx, dy, dw, dh), dr in (('duct_n', (16, 334, 712, 12), 'right'), ('duct_r', (178, 346, 12, 214), 'down'),
                                     ('duct_s', (178, 560, 550, 12), 'right')):
        p.rect(dx, dy, dw, dh, fill=SUP_FILL, stroke=SUP_EDGE, pen=1)
    for nm, (dx, dy, dw, dh), dr in (('duct_n', (17, 335, 710, 10), 'right'), ('duct_r', (179, 347, 10, 212), 'down'),
                                     ('duct_s', (190, 561, 537, 10), 'right')):
        anim(p, dx, dy, dw, dh, run, AN.duct(nm, dw, dh, AIR, dr, n=24))       # 1 px a frame: 10 px/s
    p.polygon([(4, 333), (4, 347), (15, 340)], fill=SUP_EDGE, stroke=SUP_EDGE, pen=1)
    p.label(30, 317, 200, 16, 'supply air duct from AHU01', size=11, fg=GREY)
    p.label(380, 317, 80, 16, 'corridor', size=11, fg=GREY, halign='center')
    p.label(424, 577, 62, 16, 'corridor', size=11, fg=GREY, halign='center')
    for r in cfg['rooms']:
        room_box(p, r)
    # ---- floor card
    SX, SW = 752, 240
    nr = len(cfg['rooms'])
    p.card(SX, 72, SW, 740, 'Floor 1')
    y = 110
    for x, t in ((SX + 72, 'avg'), (SX + 126, 'min'), (SX + 180, 'max')):
        p.label(x, y, 50, 16, t, size=11, fg=GREY)
    for i, (q, t) in enumerate((('T', 'Temp.'), ('CO2', 'CO2'), ('RH', 'RH'))):
        yy = y + 20 + 22 * i
        p.label(SX + 12, yy, 58, 18, t, size=11, fg=DARK)
        for x, k in ((SX + 72, 'Avg'), (SX + 126, 'Min'), (SX + 180, 'Max')):
            p.value(x, yy, 'slot:Agg/%s_%s' % (q, k), w=54, h=18, size=11, fg=VAL, bg=None, halign='left')
    y = 202                                              # how many rooms count (A1)
    p.label(SX + 12, y, 70, 18, 'counted', size=11, fg=GREY)
    for i, q in enumerate(('T', 'CO2', 'RH')):
        p.value(SX + 72 + 54 * i, y, 'slot:Agg/%s_Sensors_OK' % q, w=54, h=18, size=11, fg=DARK, bg=None, halign='left')
    p.label(SX + 12, y + 18, SW - 24, 18, 'of %d rooms (faulted: left out)' % nr, size=11, fg=GREY)
    y = 244
    rows = (('Occupied rooms', 'slot:Agg/Occupied'), ('Rooms in alarm', 'slot:Agg/Rooms_In_Alarm'),
            ('Floor airflow', 'slot:Agg/Flow_Total'), ('Airflow set values', 'slot:Agg/Flow_SP_Total'),
            ('Rogue zones', 'slot:Agg/Rogue_N'))
    for i, (t, o) in enumerate(rows):
        p.label(SX + 12, y + 24 * i, 130, 18, t, size=11, fg=DARK)
        p.value(SX + 150, y + 24 * i, o, w=80, h=20, size=12, fg=VAL, bg=None, halign='left')
    p.value(SX + 12, y + 120, 'slot:Use/Rogue_Name_%s' % cfg['rooms'][0]['name'], w=SW - 24, h=18, size=11,
            fg=LAMP_ON, bg=None, halign='left')       # the first rogue room's name (empty if none)
    p.label(SX + 12, y + 140, SW - 24, 18, '= the 8 VAV boxes, measured', size=11, fg=GREY)
    y = 406
    p.label(SX + 12, y, SW - 24, 20, 'Supply air from AHU01', size=12, bold=True, fg=DARK)
    p.value(SX + 12, y + 22, 'station:|slot:/AHU01/Inputs/TE2', w=110, h=30, size=20, fg=VAL, bg=None, halign='left')
    p.label(SX + 126, y + 28, 30, 18, 'set', size=11, fg=GREY)
    p.value(SX + 156, y + 27, 'station:|slot:/AHU01/ST/Active_SP', w=70, h=18, size=11, fg=DARK, bg=None, halign='left')
    p.link(SX + 12, y + 58, 110, 'AHU01 page', 'station:|slot:/AHU01|view:Overview')
    p.state(SX + 130, y + 62, 96, 'station:|slot:/AHU01/Operation/Run/out', 'running', 'STOPPED', true_fg=OK,
            false_fg=LAMP_ON, size=11, h=20)
    p.state(SX + 12, y + 88, SW - 24, 'slot:Use/After_Hours_Run/out', 'AFTER HOURS: rooms in use', '',
            true_fg='#c0602a', false_fg='#ffffff', size=11, h=18)
    for i, (t, o) in enumerate((('Duct pressure set', 'slot:AhuReset/P_Reset_SP'),
                                ('AHU01 PE1', 'station:|slot:/AHU01/Inputs/PE1'),
                                ('Most open damper', 'slot:Agg/Damper_Max'))):
        p.label(SX + 12, y + 112 + 22 * i, 150, 18, t, size=11, fg=DARK)
        p.value(SX + 162, y + 111 + 22 * i, o, w=70, h=20, size=12, fg=VAL, bg=None, halign='left')
    # legend
    y = 594
    p.label(SX + 12, y, SW - 24, 20, 'Legend', size=12, bold=True, fg=DARK)
    for i, (c, t) in enumerate(((COLD, 'below heating set value'), (COMF, 'comfortable'), (WARM, 'above cooling set value'))):
        p.rect(SX + 14, y + 26 + 22 * i, 22, 16, fill=c, stroke=GREY, pen=1)
        p.label(SX + 44, y + 25 + 22 * i, SW - 56, 18, t, size=11, fg=DARK)
    p.rect(SX + 14, y + 92, 22, 16, fill='white', stroke=OCC_EDGE, pen=3)
    p.label(SX + 44, y + 91, SW - 56, 18, 'occupied (PIR)', size=11, fg=DARK)
    for i, (wd, t) in enumerate((('FORCED', 'mode set by hand'), ('MANUAL', 'valve set by hand'),
                                 ('INTERLOCK', 'other valve is open'), ('GUARD', 'condensation risk'),
                                 ('ROGUE', 'out of duct reset'))):
        p.label(SX + 12, y + 114 + 15 * i, 74, 15, wd, size=11, bold=True, fg='#c0602a')
        p.label(SX + 86, y + 114 + 15 * i, SW - 98, 15, t, size=11, fg=GREY)
    p.label(SX + 12, y + 194, SW - 24, 18, 'Click a room name for its page.', size=11, fg=GREY)
    return p


SUP_FILL, SUP_EDGE, AIR = '#e6f0fb', '#9db6d3', '#5b8fd6'
PERSON = AN.pulse('person', 22, 26, (126, 214, 140), (30, 142, 62), (200, 204, 208), (43, 47, 51))
HEAT = AN.wave('wave_heat', 20, 10, '#d9534f')
COOL = AN.wave('wave_cool', 20, 10, '#3b7dd8')


def anim(p, x, y, w, h, ordv, gifs):
    """An animated GIF while the boolean is true, its still image while false, at natural size (exactly w x h)."""
    p.symbol(x, y, w, h, ordv, gifs[0], gifs[1], scale='none')


DAMPER = {'v': AN.damper('damper_v', 16, 14, 'v', '#9fd8b0', IDLE, DARK),
          'h': AN.damper('damper_h', 14, 16, 'h', '#9fd8b0', IDLE, DARK)}


def damper_at(p, x, y, along, o, dx):
    """The room's VAV damper in its branch: open (blade along, green) while Damper_Open, else shut (across, grey);
    its position beside it in the corridor, right of the branch, or left where the building ends."""
    g = DAMPER[along]
    w, h = (16, 14) if along == 'v' else (14, 16)
    anim(p, x, y, w, h, o('Air/Damper_Open/out'), g)
    if dx is not None:
        tx = dx + 16 if dx + 70 <= 728 else dx - 56
        p.value(tx, y, o('IO/Damper'), w=52, h=16, size=11, fg=DARK, bg=None, halign='left')


def sens(p, x, y, o, q, w, h, size, fg):
    """A room's sensor value on the plan: the point's own number while the sensor is good; while it is faulted
    (Sensors/<q>_Bad) the number is hidden and the word "fault" stands in its place (two labels, never both)."""
    bad = o('Sensors/%s_Bad/out' % q)
    p.el('BoundLabel', {'layout': p.layout(x, y, w, h), 'font': npx.font(size, True), 'foreground': fg, 'halign': 'left'},
         [p.binding('BoundLabelBinding', o('IO/' + q), ['<ObjectToString name="text" format="%out.value%"/>'],
                    statusEffect='none'),
          p.binding('ValueBinding', bad, [p.bool_to('visible', 'Boolean', 'false', 'true')])])
    p.state(x, y, w, bad, 'fault', '', true_fg=LAMP_ON, false_fg=LAMP_ON, size=min(size, 14), h=h)
    p.boxes.pop()                                  # stands in the number's place on purpose: not an overlap


def room_box(p, r):
    x, y, w, h = r['plan']
    n = r['name']
    o = lambda s: 'slot:%s/%s' % (n, s)          # noqa: E731
    p.rect(x + 2, y + 2, w - 4, h - 4, stroke=DARK, pen=1, fill_by=(o('Ctrl/Too_Cold/out'), COLD, COMF))
    p.rect(x + 2, y + 2, w - 4, h - 4, stroke=DARK, pen=1, fill_by=(o('Ctrl/Too_Warm/out'), WARM, 'null'))
    outline(p, x + 5, y + 5, w - 10, h - 10, o('Ctrl/Occ/out'), OCC_EDGE, FREE_EDGE)
    anim(p, x + 2, y + 2, w - 4, h - 4, o('Alarms/Any_Alarm/out'),
         AN.frame('alarm_%dx%d' % (w - 4, h - 4), w - 4, h - 4, LAMP_ON, '#9aa0a6'))
    anim(p, x + w - 66, y + 12, 20, 10, o('Out/Heat_Act/out'), HEAT)
    anim(p, x + w - 66, y + 26, 20, 10, o('Out/Cool_Act/out'), COOL)
    # supply air: a branch from the corridor duct through the wall into a diffuser along the room's inner right side;
    # marks run toward the room while it gets air (Air/Air_On: flow above 1 l/s and the duct under pressure)
    air = o('Air/Air_On/out')
    dx = x + w - 15                                     # diffuser strip x .. x + 10
    p.rect(dx, y + 42, 10, h - 52, fill=SUP_FILL, stroke=SUP_EDGE, pen=1)
    if y + h <= 334:                                    # north side: branch up from the north duct
        p.rect(dx, y + h - 11, 10, 334 - (y + h - 11), fill=SUP_FILL, stroke=SUP_EDGE, pen=1)
        anim(p, dx + 1, y + h - 10, 8, 334 - (y + h - 10), air, AN.duct('br_up_%d' % (334 - (y + h - 10)), 8,
             334 - (y + h - 10), AIR, 'up'))
        anim(p, dx + 1, y + 43, 8, h - 54, air, AN.duct('diff_up_%d' % (h - 54), 8, h - 54, AIR, 'up'))
        damper_at(p, dx - 3, 318, 'v', o, dx)
    elif y >= 572:                                      # south side: branch down from the south duct
        p.rect(dx, 572, 10, y + 43 - 572, fill=SUP_FILL, stroke=SUP_EDGE, pen=1)
        anim(p, dx + 1, 572, 8, y + 43 - 572, air, AN.duct('br_dn_%d' % (y + 43 - 572), 8, y + 43 - 572, AIR, 'down'))
        anim(p, dx + 1, y + 43, 8, h - 54, air, AN.duct('diff_dn_%d' % (h - 54), 8, h - 54, AIR, 'down'))
        damper_at(p, dx - 3, 576, 'v', o, dx)
    else:                                               # beside the riser: a branch across from it
        by = y + h // 2
        p.rect(dx + 10, by - 5, 178 - dx - 10, 10, fill=SUP_FILL, stroke=SUP_EDGE, pen=1)
        anim(p, dx + 10, by - 4, 178 - dx - 10, 8, air, AN.duct('br_lt_%d' % (178 - dx - 10), 178 - dx - 10, 8, AIR, 'left'))
        anim(p, dx + 1, y + 43, 8, h - 54, air, AN.duct('diff_dn_%d' % (h - 54), 8, h - 54, AIR, 'down'))
        damper_at(p, dx + 11, by - 8, 'h', o, None)
        # its position beside the symbol like every other room's: right of the riser (it stood inside the room,
        # a bare "11 %" with nothing to say what it was)
        p.value(200, by - 8, o('IO/Damper'), w=52, h=16, size=11, fg=DARK, bg=None, halign='left')
    p.popup(x + 10, y + 10, 60, n, 'station:|slot:/%s/%s|view:Room' % (CFG['floor'], n), title='%s  %s' % (n, r['label']),
            size=POP_WIN, position=POP_POS, h=24)
    anim(p, x + w - 42, y + 12, 22, 26, o('Ctrl/Occ/out'), PERSON)
    # a faulted sensor's number is replaced by the word "fault" (never a plausible-looking wrong number)
    sens(p, x + 10, y + 38, o, 'T', 92, 28, 18, VAL)
    sens(p, x + 10, y + 68, o, 'CO2', 92, 18, 11, DARK)
    p.value(x + 10, y + 88, o('Ctrl/Mode_Text'), w=w - 20, h=18, size=11, fg=DARK, bg=None, halign='left')
    # FORCED beside the mode it forces, ROGUE beside ALARM, the valve words (INTERLOCK, GUARD, MANUAL) on their own
    # row: none of them can hide another (E3: INTERLOCK used to mask ROGUE)
    p.state(x + 61, y + 88, 51, o('Ctrl/Ovr_Act/out'), 'FORCED', '', true_fg='#c0602a', false_fg='#ffffff', size=11, h=18,
            halign='right')
    p.state(x + 61, y + 126, 51, o('Alarms/Rogue/out'), 'ROGUE', '', true_fg='#c0602a', false_fg='#ffffff', size=11, h=20)
    p.value(x + 10, y + 106, o('Ctrl/Comfort_Text'), w=w - 20, h=18, size=11, fg=DARK, bg=None, halign='left')
    p.state(x + 10, y + 126, 51, o('Alarms/Any_Alarm/out'), 'ALARM', '', true_fg=LAMP_ON, false_fg='#ffffff', size=11,
            h=20)
    p.value(x + 10, y + 146, o('Alarms/Status_Text'), w=w - 32, h=18, size=11, fg='#c0602a', bg=None, halign='left')
    if w >= 200:                                  # wider rooms: humidity, airflow and the two valves as well
        x2 = x + 116
        sens(p, x2, y + 68, o, 'RH', 80, 18, 11, DARK)
        p.value(x2, y + 88, o('IO/Flow'), w=80, h=18, size=11, fg=DARK, bg=None, halign='left')
        for i, (t, v, c) in enumerate((('heat', 'Out/HV_Out', '#d9534f'), ('cool', 'Out/CV_Out', '#3b7dd8'))):
            p.label(x2, y + 108 + 16 * i, 32, 15, t, size=11, fg=DARK)
            p.bar(x2 + 34, y + 111 + 16 * i, x + w - 22 - (x2 + 34), 8, o(v), fill=c)
    p.label(x + 10, y + 168, w - 32, 18, '%s, %d seats' % (r['label'], r['people']), size=11, bold=True, fg=DARK)


def room_page():
    W, H = POP
    p = npx.Page(W, H, background=POP_BG, fit=True)      # the colour of Workbench's view panel around it
    p.card(8, 8, W - 16, 34)
    p.value(20, 12, 'slot:Name', w=300, h=26, size=15, fg=DARK, bg=None, halign='left')
    p.value(340, 15, 'slot:Ctrl/Mode_Text', w=120, h=20, size=12, fg=OK, bg=None, halign='left')
    p.state(470, 15, 190, 'slot:Alarms/Any_Alarm/out', 'ALARM', 'no alarm', true_fg=LAMP_ON, false_fg=GREY, size=12, h=20)
    LX, LW, RX, RW = 8, 326, 342, 330

    # ---- occupancy
    p.card(LX, 50, LW, 128, 'Occupancy')
    person(p, LX + 300, 110, 'slot:Ctrl/Occ/out')
    p.label(LX + 14, 90, 70, 18, 'PIR', size=11, fg=DARK)
    p.state(LX + 84, 90, 120, 'slot:IO/PIR/out', 'movement', 'no movement', true_fg=OK, false_fg=GREY, size=11, h=18)
    p.label(LX + 14, 112, 70, 18, 'Mode', size=11, fg=DARK)
    p.value(LX + 84, 111, 'slot:Ctrl/Mode_Text', w=110, h=20, size=12, fg=VAL, bg=None, halign='left')
    p.state(LX + 196, 112, 70, 'slot:Ctrl/Ovr_Act/out', 'FORCED', '', true_fg='#c0602a', false_fg='#ffffff', size=11, h=18)
    for i, (t, v, lamp) in enumerate((('Auto', 0, 'Ovr_Auto'), ('Occ.', 1, 'Ovr_1'), ('Stby', 2, 'Ovr_2'),
                                      ('Unocc', 3, 'Ovr_3'))):
        x = LX + 14 + 76 * i
        p.button(x, 142, 56, t, 'slot:Set/Mode_Ovr/set', str(v), h=26)
        p.lamp(x + 64, 155, 'slot:Ctrl/%s/out' % lamp, r=5, true=OK, false=IDLE)

    # ---- air quality
    y0 = 186
    p.card(LX, y0, LW, 196, 'Air quality')
    p.label(LX + 14, y0 + 48, 60, 18, 'CO2', size=11, fg=DARK)
    p.value(LX + 70, y0 + 42, 'slot:IO/CO2', w=120, h=30, size=20, fg=VAL, bg=None, halign='left')
    p.label(LX + 196, y0 + 48, 30, 18, 'RH', size=11, fg=DARK)
    p.value(LX + 226, y0 + 45, 'slot:IO/RH', w=90, h=24, size=15, fg=VAL, bg=None, halign='left')
    for i, (t, o, st) in enumerate((('CO2 set value', 'Set/CO2_SP', 50.0), ('CO2 limit', 'Set/CO2_Lim', 50.0),
                                    ('RH limit', 'Set/RH_Lim', 5.0))):
        yy = y0 + 82 + 36 * i
        p.label(LX + 14, yy + 4, 100, 18, t, size=11, fg=DARK)
        p.value(LX + 116, yy + 3, 'slot:' + o, w=84, h=20, size=11, fg=DARK, bg=None, halign='left')
        p.step(LX + 206, yy, '-%g' % st, 'slot:' + o, -st, w=50, h=26)
        p.step(LX + 262, yy, '+%g' % st, 'slot:' + o, st, w=50, h=26)

    # ---- ventilation
    y0 = 390
    p.card(LX, y0, LW, 146, 'Ventilation (VAV)')
    p.label(LX + 14, y0 + 40, 90, 18, 'Airflow', size=11, fg=DARK)
    p.value(LX + 104, y0 + 37, 'slot:IO/Flow', w=96, h=24, size=15, fg=VAL, bg=None, halign='left')
    p.label(LX + 204, y0 + 40, 30, 18, 'set', size=11, fg=GREY)
    p.value(LX + 232, y0 + 39, 'slot:IO/VAV_SP', w=84, h=20, size=11, fg=DARK, bg=None, halign='left')
    p.bar(LX + 14, y0 + 68, LW - 28, 10, 'slot:Air/Flow_Pct', 0, 100, fill='#5b8fd6')   # 0 .. this room's maximum
    p.label(LX + 14, y0 + 86, 132, 18, 'Supply air (AHU01)', size=11, fg=DARK)
    p.value(LX + 150, y0 + 85, 'slot:IO/T_Sup', w=80, h=20, size=12, fg=VAL, bg=None, halign='left')
    p.label(LX + 14, y0 + 112, 30, 16, 'min', size=11, fg=GREY)
    p.value(LX + 42, y0 + 111, 'slot:Air/Q_Min', w=60, h=18, size=11, fg=DARK, bg=None, halign='left')
    p.label(LX + 108, y0 + 112, 30, 16, 'max', size=11, fg=GREY)
    p.value(LX + 138, y0 + 111, 'slot:Set/Q_Max', w=60, h=18, size=11, fg=DARK, bg=None, halign='left')
    p.label(LX + 206, y0 + 112, 50, 16, 'damper', size=11, fg=GREY)
    p.value(LX + 256, y0 + 111, 'slot:IO/Damper', w=60, h=18, size=11, fg=DARK, bg=None, halign='left')

    # ---- alarms
    y0 = 544
    p.card(LX, y0, LW, H - y0 - 8, 'Alarms')
    for i, (o, t) in enumerate((('Alm_CO2', 'CO2 high'), ('Alm_Temp', 'Temp. deviation'),
                                ('Alm_Sensor', 'Sensor fault'), ('Alm_VAV', 'Airflow deviation'),
                                ('Alm_HV', 'Heating valve fault'), ('Alm_CV', 'Cooling valve fault'),
                                ('Alm_Cond', 'Condensation risk'), ('Alm_Link', 'Input fault'))):
        x, yy = LX + 14 + 156 * (i % 2), y0 + 44 + 24 * (i // 2)
        p.lamp(x + 6, yy + 9, 'slot:Alarms/%s/out' % o, r=6, true=LAMP_ON, false=LAMP_OFF)
        p.label(x + 18, yy, 134, 18, t, size=11, fg=DARK)
    p.label(LX + 14, y0 + 144, LW - 28, 16, 'Also in the alarm console.', size=11, fg=GREY)

    # ---- temperature
    p.card(RX, 50, RW, 222, 'Temperature')
    p.value(RX + 14, 90, 'slot:IO/T', w=120, h=34, size=24, fg=VAL, bg=None, halign='left')
    p.value(RX + 140, 98, 'slot:Ctrl/Comfort_Text', w=176, h=20, size=11, fg=GREY, bg=None, halign='left')
    p.label(RX + 14, 130, 80, 18, 'heating set', size=11, fg=GREY)
    p.value(RX + 94, 129, 'slot:Ctrl/H_SP', w=70, h=20, size=11, fg='#c0602a', bg=None, halign='left')
    p.label(RX + 170, 130, 80, 18, 'cooling set', size=11, fg=GREY)
    p.value(RX + 250, 129, 'slot:Ctrl/C_SP', w=70, h=20, size=11, fg='#3b7dd8', bg=None, halign='left')
    p.label(RX + 14, 160, 80, 18, 'Offset', size=11, fg=DARK)
    p.value(RX + 94, 159, 'slot:Set/Offset', w=70, h=20, size=11, fg=DARK, bg=None, halign='left')
    p.step(RX + 170, 156, '-0.5', 'slot:Set/Offset', -0.5, w=60, h=26)
    p.step(RX + 236, 156, '+0.5', 'slot:Set/Offset', 0.5, w=60, h=26)
    for i, (t, o, c, m) in enumerate((('Heating', 'Out/HV_Out', '#d9534f', 'Out/HV_Man'),
                                      ('Cooling', 'Out/CV_Out', '#3b7dd8', 'Out/CV_Man'))):
        yy = 198 + 32 * i
        # the label says when the valve's command is an operator's: "Heating MANUAL"
        p.state(RX + 14, yy, 96, 'slot:%s/out' % m, t + ' MANUAL', t + ' valve', true_fg='#c0602a', false_fg=DARK, size=11,
                h=18, bold=False)
        p.value(RX + 110, yy - 1, 'slot:' + o, w=60, h=20, size=11, fg=VAL, bg=None, halign='left')
        p.bar(RX + 176, yy + 4, RW - 190, 10, 'slot:' + o, fill=c)
    p.value(RX + 14, 251, 'slot:Out/Hold_Text', w=RW - 28, h=18, size=11, fg='#c0602a', bg=None, halign='left')

    # ---- comfort set values
    y0 = 280
    p.card(RX, y0, RW, 148, 'Comfort set values')
    p.label(RX + 110, y0 + 36, 100, 16, 'heating', size=11, fg=GREY)
    p.label(RX + 220, y0 + 36, 100, 16, 'cooling', size=11, fg=GREY)
    for i, (t, m) in enumerate((('occupied', 'Occ'), ('standby', 'Stby'), ('unoccupied', 'Unocc'))):
        yy = y0 + 56 + 28 * i
        p.label(RX + 14, yy + 4, 90, 18, t, size=11, fg=DARK)
        for x, k in ((RX + 104, 'H_'), (RX + 214, 'C_')):
            p.value(x, yy + 4, 'slot:Set/%s%s' % (k, m), w=52, h=18, size=11, fg=DARK, bg=None, halign='left')
            p.step(x + 54, yy, '-', 'slot:Set/%s%s' % (k, m), -0.5, w=24, h=24)
            p.step(x + 80, yy, '+', 'slot:Set/%s%s' % (k, m), 0.5, w=24, h=24)

    # ---- trend
    y0 = 436
    p.card(RX, y0, RW, H - y0 - 8, 'Trend: temperature')
    # the chart widget lays out its plot for a box about as wide as high and cut its date line in a narrower,
    # taller box (seen): keep it near square
    p.chart(RX + 8, y0 + 40, RW - 16, min(RW - 16, H - y0 - 56) - 20, 'slot:IO/T')
    p.items[-1] = p.items[-1].replace('name="legendVisibility" f="3" value="responsive"', 'name="legendVisibility" f="3" value="hide"')
    return p


CFG = load_cfg(sys.argv[1] if len(sys.argv) > 1 else None)

if __name__ == '__main__':
    fp = floor_page(CFG)
    fp.write(os.path.join(HERE, '%s.px' % CFG['floor']))
    rp = room_page()
    rp.write(os.path.join(HERE, 'Room.px'))
    print('wrote %s.px, Room.px' % CFG['floor'])
    with open(os.path.join(HERE, 'anim', 'files.txt'), 'w') as f:
        f.write('\n'.join(AN.MADE) + '\n')
    print('%d GIFs in anim/ (anim/files.txt)' % len(AN.MADE))
    print('\n'.join(fp.positions()))
