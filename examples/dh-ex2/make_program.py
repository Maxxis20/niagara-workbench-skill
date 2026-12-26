#!/usr/bin/env python3
"""make_program.py - DH-ex2 (district heating substation: hot water TC1, heating TC2) as a Niagara BOG.

Writes DH-ex2.bog: one folder DH with Set (set values), Sim (operator of the plant model), OUTDOOR, TC1_DHW,
TC2_HEAT, ALARM (the controller, kitControl blocks and links) and Plant (the plant model, kitControl blocks).
Also writes lags.txt (path and time constant of each lag, for `test.sh settle`).
Load: nia.sh web apply DH-ex2.bog / --replace   (the skill's scripts/nia.sh)
  make_program.py NAME   the same plant in the folder NAME, written as NAME.bog (a test copy; no lags.txt)

The recipes (pid, lag, out_of_range, latch, delay_on, null_fallback) are nbog's; sensor() and sensor_fault() below
give every sensor point a null fallback and a fault flag on bad status, range and not-a-number. Set values that are
times or tuning are properties of their block (delay of the BooleanDelay, gain and integral of the LoopPoint), not
points: see the table in README.md.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public repo layout, or beside skill/
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
import nbog as nb  # noqa: E402

doc = nb.new_doc()
NAME = sys.argv[1] if len(sys.argv) > 1 else 'DH'      # the folder in the station (a second name: a test copy)
DH = doc.root.add(nb.Folder(NAME))


def folder(name, x, y):
    return DH.add(nb.Folder(name)).at(x, y, 10)


def num(f, name, value, x, y, units='celsius', prec=1, lo=None, hi=None):
    """A writable an operator sets; lo / hi: its facets, so the `set` action refuses a value outside them."""
    return f.add(nb.NumericWritable(name, value, units=units, precision=prec, min=lo, max=hi)).at(x, y, 10)


def boo(f, name, value, x, y, t='true', fl='false'):
    return f.add(nb.BooleanWritable(name, value, trueText=t, falseText=fl)).at(x, y, 10)


def blk(f, typ, name, x, y, units=None, **inputs):
    b = f.add(nb.Block(typ, name, **inputs)).at(x, y, 10)
    if units:
        b.set('facets', nb.facets(units=units, precision=1), 'baja:Facets')
    return b


def wire(src, dst, slot, out='out'):
    nb.link(src, out, dst, slot)
    return dst


def sensor(f, name, x, y):
    """A sensor input point, fed by a link. NULL fallback: a dead link or a bad status reads {null}, never a
    healthy-looking 0.0 (a writable skips a bad input and falls to its fallback: reference/blocks.md)."""
    return nb.null_fallback(blk(f, 'control:NumericWritable', name, x, y, units='celsius'))


def sensor_fault(f, name, pt, lo, hi, x, y):
    """true while the sensor is faulted: its status is fault, down, stale or null, or its value is outside
    lo..hi, not-a-number included (the in-range test GreaterThanEqual AND LessThanEqual is false on NaN, where a
    LessThan OR GreaterThan would also be false and let NaN through)."""
    dm = blk(f, 'StatusDemux', name + '_St', x, y)
    wire(pt, dm, 'inNumeric')
    st = blk(f, 'Or', name + '_StBad', x + 14, y)
    for s, slot in zip('ABCD', ('fault', 'down', 'stale', 'nullStatus')):
        nb.link(dm, slot, st, 'in' + s)
    ge = blk(f, 'GreaterThanEqual', name + '_Lo', x, y + 9, inB=lo)
    le = blk(f, 'LessThanEqual', name + '_Hi', x, y + 15, inB=hi)
    wire(pt, ge, 'inA')
    wire(pt, le, 'inA')
    inr = wire(le, wire(ge, blk(f, 'And', name + '_InRng', x + 14, y + 11), 'inA'), 'inB')
    rng = wire(inr, blk(f, 'Not', name + '_OutRng', x + 28, y + 11), 'in')
    return wire(rng, wire(st, blk(f, 'Or', name, x + 42, y + 4), 'inA'), 'inB')


# ---- set values and the operator of the plant model --------------------------------------------------------------
S = folder('Set', 2, 2)
sv = {}
for i, (n, v, lo, hi) in enumerate([                    # default, min, max of the set values (the description's table)
        ('TOUT_FALLBACK', 0.0, -30, 20), ('DHW_SP', 58.0, 50, 65), ('DHW_HI_LIM', 65.0, 55, 90),
        ('DHW_LO_LIM', 50.0, 30, 58), ('SUM_START', 16.0, 0, 30), ('SUM_STOP', 18.0, 5, 30),
        ('CRV_N20', 58.0, 10, 95), ('CRV_0', 41.0, 10, 95), ('CRV_P20', 20.0, 10, 95),
        ('TS_MIN', 18.0, 10, 50), ('TS_MAX', 70.0, 20, 90), ('HEAT_HI_LIM', 80.0, 40, 110),
        ('HEAT_LO_LIM', 8.0, 2, 30)]):
    sv[n] = num(S, n, v, 2 + 14 * (i % 4), 2 + 9 * (i // 4), lo=float(lo), hi=float(hi))
sv['DHW_ENABLE'] = boo(S, 'DHW_ENABLE', True, 2, 40, 'in use', 'off')
sv['HEAT_ENABLE'] = boo(S, 'HEAT_ENABLE', True, 16, 40, 'in use', 'off')


# ---- every numeric setting reaches the logic only through a range test --------------------------------------------
# The facets refuse +-inf and values out of range, but a not-a-number passes them (measured, 4.15). <name>_V =
# NumericSwitch(<name>_Ok, the point, its default): the value when it lies within its min / max, NaN and +-inf
# never; otherwise the default, and <name>_Bad true. Any bad setting: Set/SET_BAD, into the common alarm.
raw = dict(sv)
bads = []
out_bads = []                                            # a controller output that is no valve position


def guard(f, pt, lo, hi, default, x, y, flags=None):
    n = pt.name
    ge = blk(f, 'GreaterThanEqual', n + '_GeMin', x, y, inB=lo)
    le = blk(f, 'LessThanEqual', n + '_LeMax', x, y + 6, inB=hi)
    wire(pt, ge, 'inA')
    wire(pt, le, 'inA')
    ok = wire(le, wire(ge, blk(f, 'And', n + '_Ok', x + 14, y + 2), 'inA'), 'inB')
    v = blk(f, 'NumericSwitch', n + '_V', x + 28, y + 2, inFalse=default)
    wire(ok, v, 'inSwitch')
    wire(pt, v, 'inTrue')
    (bads if flags is None else flags).append(wire(ok, blk(f, 'Not', n + '_Bad', x + 28, y + 8), 'in'))
    return v


GUARD = {'TOUT_FALLBACK': (-30, 20, 0.0), 'DHW_SP': (50, 65, 58.0), 'DHW_HI_LIM': (55, 90, 65.0),
         'DHW_LO_LIM': (30, 58, 50.0), 'SUM_START': (0, 30, 16.0), 'SUM_STOP': (5, 30, 18.0),
         'CRV_N20': (10, 95, 58.0), 'CRV_0': (10, 95, 41.0), 'CRV_P20': (10, 95, 20.0), 'TS_MIN': (10, 50, 18.0),
         'TS_MAX': (20, 90, 70.0), 'HEAT_HI_LIM': (40, 110, 80.0), 'HEAT_LO_LIM': (2, 30, 8.0)}
for i, (n, (lo, hi, d)) in enumerate(GUARD.items()):
    sv[n] = guard(S, raw[n], float(lo), float(hi), d, 60, 2 + 16 * i)

M = folder('Sim', 2, 10)
SIM_TOUT = num(M, 'SIM_TOUT', -5.0, 2, 2)
SIM_TAP = num(M, 'SIM_TAP', 0.0, 2, 11, units=None, lo=0.0, hi=12.0)     # hot water tapping 0..12 (the model's range)
SIM_TAP_V = guard(M, SIM_TAP, 0.0, 12.0, 0.0, 30, 2)                     # NaN passes the facets: the model takes 0
P1_TRIP = boo(M, 'P1_TRIP', False, 16, 2, 'tripped', 'ok')
P2_TRIP = boo(M, 'P2_TRIP', False, 16, 11, 'tripped', 'ok')

# ---- inputs: no I/O, the temperatures come from the plant model -----------------------------------------------------
P = folder('Plant', 30, 26)
O = folder('OUTDOOR', 16, 2)
T1 = folder('TC1_DHW', 30, 2)
T2 = folder('TC2_HEAT', 30, 10)
A = folder('ALARM', 44, 6)

TE2B_IN = sensor(O, 'TE2B_IN', 2, 2)
wire(SIM_TOUT, TE2B_IN, 'in10')

# ---- 3.1 outdoor temperature: range check, fallback, slow filter ----------------------------------------------------
TE2B_FAULT = sensor_fault(O, 'TE2B_FAULT', TE2B_IN, -45.0, 50.0, x=16, y=16)
TE2B = blk(O, 'NumericSwitch', 'TE2B', 44, 4, units='celsius')
wire(TE2B_FAULT, TE2B, 'inSwitch')
wire(sv['TOUT_FALLBACK'], TE2B, 'inTrue')
# the value path clamped to the sensor range: a value far out (1e300) that passes the switch in the instant before
# the fault flag turns cannot reach the filter (a lag fed 1e300 once leaves its range; measured)
TE2B_C = blk(O, 'Minimum', 'TE2B_C', 30, 8, units='celsius', inB=50.0)
wire(blk(O, 'Maximum', 'TE2B_CLo', 30, 2, inB=-45.0), TE2B_C, 'inA')
wire(TE2B_IN, O.get('TE2B_CLo'), 'inA')
wire(TE2B_C, TE2B, 'inFalse')
TE2B_F = nb.lag(O, 'TE2B_F', TE2B, 900.0, units='celsius', x=58, y=4)             # TOUT_FILT_T = 900 s
# what the curve and the summer stop read: the filter while it lies in the sensor range, else the unfiltered
# value (a bad time constant written into the filter leaves it out of range, a not-a-number too)
TE2B_FV = blk(O, 'NumericSwitch', 'TE2B_FV', 86, 4, units='celsius')
wire(wire(blk(O, 'LessThanEqual', 'TE2B_F_Le', 72, 14, inB=50.0), wire(blk(O, 'GreaterThanEqual', 'TE2B_F_Ge', 72, 8, inB=-45.0),
     blk(O, 'And', 'TE2B_F_Ok', 86, 12), 'inA'), 'inB'), TE2B_FV, 'inSwitch')
wire(TE2B_F, O.get('TE2B_F_Ge'), 'inA')
wire(TE2B_F, O.get('TE2B_F_Le'), 'inA')
wire(TE2B_F, TE2B_FV, 'inTrue')
wire(TE2B, TE2B_FV, 'inFalse')
# a filter out of range (an infinity written into minimumOutput stays in the LoopPoint's integral after the
# property is put back; measured) disables itself for one cycle: that clears the integral, it starts again from 0
wire(O.get('TE2B_F_Ok'), TE2B_F, 'loopEnable')

# ---- 3.2 domestic hot water TC1 -------------------------------------------------------------------------------------
TE1_IN = sensor(T1, 'TE1_IN', 2, 2)
TE1_FAULT = sensor_fault(T1, 'TE1_FAULT', TE1_IN, -20.0, 120.0, x=2, y=34)
P1_OUT = blk(T1, 'control:BooleanWritable', 'P1_OUT', 2, 20)
wire(sv['DHW_ENABLE'], P1_OUT, 'in10')
TE1_OK = blk(T1, 'Not', 'TE1_OK', 44, 5)
wire(TE1_FAULT, TE1_OK, 'in')
TC1_EN = blk(T1, 'And', 'TC1_EN', 58, 8)
wire(P1_OUT, TC1_EN, 'inA')
wire(TE1_OK, TC1_EN, 'inB')
TC1 = nb.pid(T1, 'TC1', sv['DHW_SP'], TE1_IN, enable=TC1_EN, pband=60.0, ti=15.0, x=72, y=4)     # DHW_PID_P 60 degC, DHW_PID_I 15 s
TV1_OUT = blk(T1, 'control:NumericWritable', 'TV1_OUT', 88, 4, units='percent')
# the valve takes the controller's output only within 0..100 %: a not-a-number or a far value (a bad number written
# into a LoopPoint property: minimumOutput 1e300 drove the valve to 1e300, measured) shuts the valve, with an alarm
wire(guard(T1, TC1, 0.0, 100.0, 0.0, 88, 14, flags=out_bads), TV1_OUT, 'in10')
DHW_LIM = nb.out_of_range(T1, 'DHW_LIM', TE1_IN, sv['DHW_LO_LIM'], sv['DHW_HI_LIM'], x=16, y=22)
DHW_LIM_EN = blk(T1, 'And', 'DHW_LIM_EN', 44, 25)
wire(DHW_LIM, DHW_LIM_EN, 'inA')
wire(TC1_EN, DHW_LIM_EN, 'inB')
DHW_TEMP_ALM = nb.delay_on_gated(T1, 'DHW_TEMP_ALM', DHW_LIM_EN, 300, x=58, y=25)      # DHW_ALM_DLY = 300 s

# ---- 3.3 heating TC2 ------------------------------------------------------------------------------------------------
TE2A_IN = sensor(T2, 'TE2A_IN', 2, 2)
TE2A_FAULT = sensor_fault(T2, 'TE2A_FAULT', TE2A_IN, -20.0, 120.0, x=100, y=22)
# summer stop: above SUM_STOP for SUM_DLY sets, below SUM_START resets at once (reset wins)
SUM_ABOVE = blk(T2, 'GreaterThan', 'SUM_ABOVE', 2, 22)
wire(TE2B_FV, SUM_ABOVE, 'inA')
wire(sv['SUM_STOP'], SUM_ABOVE, 'inB')
SUM_SET = nb.delay_on_gated(T2, 'SUM_SET', SUM_ABOVE, 3600, x=16, y=12)               # SUM_DLY = 3600 s
SUM_BELOW = blk(T2, 'LessThan', 'SUM_BELOW', 2, 31)
wire(TE2B_FV, SUM_BELOW, 'inA')
wire(sv['SUM_START'], SUM_BELOW, 'inB')
SUMMER = nb.latch(T2, 'SUMMER', SUM_SET, SUM_BELOW, x=30, y=22)
WINTER = blk(T2, 'Not', 'WINTER', 58, 24)
wire(SUMMER, WINTER, 'in')
P2_CMD = blk(T2, 'And', 'P2_CMD', 72, 22)
wire(sv['HEAT_ENABLE'], P2_CMD, 'inA')
wire(WINTER, P2_CMD, 'inB')
P2_OUT = blk(T2, 'control:BooleanWritable', 'P2_OUT', 86, 22)
wire(P2_CMD, P2_OUT, 'in10')
# heating curve: three points at -20 / 0 / +20 degC outdoor, then TS_MIN / TS_MAX
CRV_COLD = blk(T2, 'Reset', 'CRV_COLD', 2, 42, units='celsius',
               inputLowLimit=-20.0, inputHighLimit=0.0)
CRV_WARM = blk(T2, 'Reset', 'CRV_WARM', 2, 54, units='celsius',
               inputLowLimit=0.0, inputHighLimit=20.0)
for c, lo, hi in ((CRV_COLD, 'CRV_N20', 'CRV_0'), (CRV_WARM, 'CRV_0', 'CRV_P20')):
    wire(TE2B_FV, c, 'inA')
    wire(sv[lo], c, 'outputLowLimit')
    wire(sv[hi], c, 'outputHighLimit')
CRV_SIDE = blk(T2, 'GreaterThan', 'CRV_SIDE', 16, 66, inB=0.0)
wire(TE2B_FV, CRV_SIDE, 'inA')
CRV = blk(T2, 'NumericSwitch', 'CRV', 30, 48, units='celsius')
wire(CRV_SIDE, CRV, 'inSwitch')
wire(CRV_WARM, CRV, 'inTrue')
wire(CRV_COLD, CRV, 'inFalse')
CRV_MIN = blk(T2, 'Maximum', 'CRV_MIN', 44, 48, units='celsius')
wire(CRV, CRV_MIN, 'inA')
wire(sv['TS_MIN'], CRV_MIN, 'inB')
HEAT_SP = blk(T2, 'Minimum', 'HEAT_SP', 58, 48, units='celsius')
wire(CRV_MIN, HEAT_SP, 'inA')
wire(sv['TS_MAX'], HEAT_SP, 'inB')
# controller: enabled while P2 runs, TE2A is plausible and P2 is not tripped (pump fault: TV2 closes)
TE2A_OK = blk(T2, 'Not', 'TE2A_OK', 44, 5)
wire(TE2A_FAULT, TE2A_OK, 'in')
P2_OK = blk(T2, 'Not', 'P2_OK', 44, 12)
wire(P2_TRIP, P2_OK, 'in')
TC2_EN = blk(T2, 'And', 'TC2_EN', 58, 8)
wire(P2_OUT, TC2_EN, 'inA')
wire(TE2A_OK, TC2_EN, 'inB')
wire(P2_OK, TC2_EN, 'inC')
TC2 = nb.pid(T2, 'TC2', HEAT_SP, TE2A_IN, enable=TC2_EN, pband=40.0, ti=60.0, x=72, y=4)         # HEAT_PID_P 40 degC, HEAT_PID_I 60 s
TV2_OUT = blk(T2, 'control:NumericWritable', 'TV2_OUT', 88, 4, units='percent')
# the valve takes the controller's output only within 0..100 %: a not-a-number or a far value (a bad number written
# into a LoopPoint property: minimumOutput 1e300 drove the valve to 1e300, measured) shuts the valve, with an alarm
wire(guard(T2, TC2, 0.0, 100.0, 0.0, 88, 14, flags=out_bads), TV2_OUT, 'in10')
HEAT_LIM = nb.out_of_range(T2, 'HEAT_LIM', TE2A_IN, sv['HEAT_LO_LIM'], sv['HEAT_HI_LIM'], x=58, y=60)
HEAT_TEMP_ALM = nb.delay_on_gated(T2, 'HEAT_TEMP_ALM', HEAT_LIM, 600, x=72, y=63)     # HEAT_ALM_DLY = 600 s

# ---- 3.4 common alarm -------------------------------------------------------------------------------------------------
ALM_A = blk(A, 'Or', 'ALM_SENSORS', 2, 2)
for s, src in zip('ABC', (TE2B_FAULT, TE1_FAULT, TE2A_FAULT)):
    wire(src, ALM_A, 'in' + s)
ALM_B = blk(A, 'Or', 'ALM_PROCESS', 2, 14)
for s, src in zip('ABCD', (DHW_TEMP_ALM, HEAT_TEMP_ALM, P1_TRIP, P2_TRIP)):
    wire(src, ALM_B, 'in' + s)
# SET_BAD: any setting not a number or out of its range. Or blocks of four inputs, chained: the first takes four
# flags, each next one three flags and the one before it.
rest, SET_BAD, k = list(bads), None, 0
while rest:
    take, rest = (rest[:4], rest[4:]) if SET_BAD is None else (rest[:3], rest[3:])
    o = blk(S, 'Or', 'SET_BAD' if not rest else 'SET_BAD_%d' % k, 100, 2 + 10 * k)
    for s_, b in zip('ABCD', take + ([SET_BAD] if SET_BAD is not None else [])):
        wire(b, o, 'in' + s_)
    SET_BAD, k = o, k + 1
ALARM_SUM = blk(A, 'Or', 'ALARM_SUM', 16, 8)
wire(ALM_A, ALARM_SUM, 'inA')
wire(ALM_B, ALARM_SUM, 'inB')
wire(SET_BAD, ALARM_SUM, 'inC')
OUT_BAD = blk(A, 'Or', 'OUT_BAD', 16, 20)                # TC1 or TC2 gave a valve position outside 0..100 %
for s_, b in zip('AB', out_bads):
    wire(b, OUT_BAD, 'in' + s_)
wire(OUT_BAD, ALARM_SUM, 'inD')
ALARM_OUT = blk(A, 'control:BooleanWritable', 'ALARM_OUT', 30, 8)
wire(ALARM_SUM, ALARM_OUT, 'in10')

# ---- plant model (teaching model, not calibrated; the same as in the sister examples) ----------------------------
# hot water exchanger: TE1 -> 8 + 82 * v / (v + 3.66 * (1 + tap)), lag 8 s; works without P1 (circulation pump)
TAP0 = blk(P, 'Maximum', 'TAP0', 2, 10, inB=0.0)        # tapping below 0 (a link, an override) taken as 0: no divide by 0
wire(SIM_TAP_V, TAP0, 'inA')
TAP1 = blk(P, 'Add', 'TAP1', 2, 2, inB=1.0)
wire(TAP0, TAP1, 'inA')
K1 = blk(P, 'Multiply', 'K1', 16, 2, inB=3.66)
wire(TAP1, K1, 'inA')
D1 = blk(P, 'Add', 'D1', 30, 2)
wire(TV1_OUT, D1, 'inA')
wire(K1, D1, 'inB')
Q1 = blk(P, 'Divide', 'Q1', 44, 2)
wire(TV1_OUT, Q1, 'inA')
wire(D1, Q1, 'inB')
G1 = blk(P, 'Multiply', 'G1', 58, 2, inB=82.0)
wire(Q1, G1, 'inA')
TE1_S = blk(P, 'Add', 'TE1_S', 72, 2, units='celsius', inB=8.0)
wire(G1, TE1_S, 'inA')
TE1 = nb.lag(P, 'TE1', TE1_S, 8.0, units='celsius', x=86, y=2)
# heating exchanger: TE2A -> 25 + 70 * v / (v + 60), lag 30 s; P2 not running: 20 degC
P2_FREE = blk(P, 'Not', 'P2_FREE', 2, 30)
wire(P2_TRIP, P2_FREE, 'in')
P2_ON = blk(P, 'And', 'P2_ON', 16, 30)
wire(P2_OUT, P2_ON, 'inA')
wire(P2_FREE, P2_ON, 'inB')
P1_FREE = blk(P, 'Not', 'P1_FREE', 2, 40)
wire(P1_TRIP, P1_FREE, 'in')
P1_ON = blk(P, 'And', 'P1_ON', 16, 40)
wire(P1_OUT, P1_ON, 'inA')
wire(P1_FREE, P1_ON, 'inB')
D2 = blk(P, 'Add', 'D2', 2, 18, inB=60.0)
wire(TV2_OUT, D2, 'inA')
Q2 = blk(P, 'Divide', 'Q2', 16, 18)
wire(TV2_OUT, Q2, 'inA')
wire(D2, Q2, 'inB')
G2 = blk(P, 'Multiply', 'G2', 30, 18, inB=70.0)
wire(Q2, G2, 'inA')
H2 = blk(P, 'Add', 'H2', 44, 18, units='celsius', inB=25.0)
wire(G2, H2, 'inA')
TE2A_S = blk(P, 'NumericSwitch', 'TE2A_S', 58, 18, units='celsius', inFalse=20.0)
wire(P2_ON, TE2A_S, 'inSwitch')
wire(H2, TE2A_S, 'inTrue')
TE2A = nb.lag(P, 'TE2A', TE2A_S, 30.0, units='celsius', x=72, y=18)
wire(TE1, TE1_IN, 'in10')
wire(TE2A, TE2A_IN, 'in10')

# ---- trends: a history extension on the points an operator wants to look back at (interval 5 s on the bench) -----
for pt in (TE1_IN, TE2A_IN, TV1_OUT, TV2_OUT, HEAT_SP, TE2B_IN, TE2B_F, raw['DHW_SP']):
    pt.add(nb.NumericIntervalHistoryExt('Trend', interval_s=5))
# the operator page: DH-ex2.px from make_hmi.py, put into the station as file:^px/dh-ex2/DH-ex2.px
# the pages in the station's file space under px/dh-ex2/ (a copy: the pages of make_hmi.py / make_trends.py --folder NAME)
PG = 'DH-ex2' if NAME == 'DH' else NAME
DH.add(nb.PxView('Overview', 'file:^px/dh-ex2/%s.px' % PG))
DH.add(nb.PxView('TrendDHW', 'file:^px/dh-ex2/%s-trend-dhw.px' % PG))      # make_trends.py; opened as pop-ups from the page
DH.add(nb.PxView('TrendHeat', 'file:^px/dh-ex2/%s-trend-heat.px' % PG))

# the lags of the model and the outdoor filter: path and time constant, for the settle step (test.sh settle)
LAGS = [(TE2B_F, 900.0), (TE1, 8.0), (TE2A, 30.0)]
out = os.path.join(HERE, 'DH-ex2.bog' if NAME == 'DH' else NAME + '.bog')
if __name__ == '__main__' and NAME == 'DH':
    with open(os.path.join(HERE, 'lags.txt'), 'w') as fl:
        fl.write(''.join('/%s/%s/%s %g\n' % (NAME, b.parent.name, b.name, t) for b, t in LAGS))
problems = nb.check(doc)
for p in problems:
    print('check:', p)
# ---- every block computed again from its inputs, every 5 s --------------------------------------------------------
# A kitControl block computes only when an input changes. A number written into its out slot (readonly, but the
# station took it from an admin over its web transport; measured, 4.15) stayed there for good while its inputs held
# still: NaN in TC2_HEAT/CRV kept the heating set value NaN and the heating off. TICK (a Ramp that moves every 5 s)
# is linked to the hidden execute action of every control point: each computes again from its inputs. Not the
# LoopPoints (an execute is one more PI or lag step; they run on their own timer and write out on each step).
# nb.tick: skill/reference/blocks.md.
TICK, _ = nb.tick(DH)
nb.write(doc, out)
print('wrote %s: %d components' % (out, sum(1 for n in doc.root.walk() if n.handle is not None)))
