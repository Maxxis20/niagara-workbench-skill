#!/usr/bin/env python3
"""tests_s45.py - tests 12-16 of the housing yard on the RUNNING station (sauna, laundry, site budget, price), verbs on
top of ytest.py. Run on the station: results-T12..T16.txt (offline/scen_s45.py dry-runs the same stages in the
emulator).

  tests_s45.py t12   sauna slot Tue 18:00: on 17:10, >= 75 degC at 18:00, off 19:00 (+-1 min); booking text   TF 10, ~16 min
  tests_s45.py t13   interlocks: 105 degC -> off within 5 s, latched, reset; sensor fault; door open at start  TF 1/10, ~8 min
  tests_s45.py t14   laundry: wrong / right tag, washer finishing past the end, 60 min cut, drying, energy     TF 20, ~16 min
  tests_s45.py t15   budget: P_max lowered -> shed order, melting >= 50 %, restore in reverse, 30 min limit   TF 5/60, ~15 min
  tests_s45.py t16   price: expensive -> EV 6 A, drying delayed, outlets unchanged; cheap; stale 2 h -> normal TF 1/30, ~12 min

Each verb makes its own stage from `base` and restores through it (ytest.run_test). Registered at import: BASE values
of this part's test inputs and operator values, SETTLE conditions (sauna not tripped, site not over), and STR_BASE
(ytest.py: the booking texts as generated, "-" = no tag at the reader; no empty string is ever written).

Timing: one web call over the link takes 2-8 s real, so whatever is judged in seconds or minutes is a value LATCHED
in the station (the Programs record their own edges as hour of day or as a delay) and read afterwards: Sauna/On_At_H,
Off_At_H, T_At_Start, SaunaSim/Trip_Off_S, Laundry/RH_At_On, RH_At_Off, Fan_Off_H, <id>_Off_H, LaundrySim/<id>_Start_H,
<id>_Done_H, the budget's log "EV6+@<model s>". The reads only wait (generous timeouts) and stage. TF: Programs tick at
0.5 s / TF real (at least 0.1 s), capped at TF 120 by the common tick.

Stage of t15 / t16 (all demand at Tue 18:05): 4 EVs plugged, sauna in its slot (room held at 60 degC), drying room
humid in a live laundry slot, the outlets P01..P12 plugged with a one-off departure 19:00 at -5 degC (lead 1 h: in
their lead window), snowing 2 mm/h at -5 degC (both snow zones melt). Built without the outlet or snow part, the
stand-ins SiteSim/<name>_Dem_kW of make_site.py are used instead (programs.txt lists <name>_Stub).
"""
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ytest  # noqa: E402
from ytest import (BASE, SETTLE, snap, N, B, M, setv, invoke, until, hold, trace, event, delay, stim, set_tf,  # noqa: E402,F401
                   wait_model, Result, run_test, stage_base, say, hm)
import json  # noqa: E402

with open(os.path.join(HERE, 'site.json')) as _f:
    SITE = json.load(_f)
with open(os.path.join(HERE, 'bookings.json')) as _f:
    BOOK = json.load(_f)
DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')


def book_text(table):                       # the same text make_sauna.book_text generates
    return ' '.join('%s%d=%s' % (d, int(h), a) for d in DAYS
                    for h, a in sorted((table.get(d) or {}).items(), key=lambda x: int(x[0])) if a)


with open(os.path.join(HERE, 'programs.txt')) as _f:
    PROGS = _f.read()
STUBS = [n for n in ('Outlets', 'Snow_Ramp', 'Snow_Entr') if '/Yard/SiteSim/%s_Stub ' % n in PROGS]
EVS = SITE['ev']['points']
MACH = [m['id'] for m in SITE['laundry']['machines']]
LADDER = SITE['site']['ladder']
TUE = 349                                   # 15 Dec 2026 is a Tuesday in the model year (1 Jan = Thursday)
PLACES = ['P%02d' % k for k in range(1, 13)]   # the outlets staged with a one-off departure in t15 / t16

# ------------------------------------------------------------------------------------------------ base
BASE.update({
    'SaunaSim/Hold_T': 20.0, 'SaunaSim/Force_T': -99.0, 'SaunaSim/Sensor_Fault': False, 'SaunaSim/Door_Open': False,
    'Sauna/Reset': False, 'Sauna/Set_T': SITE['sauna']['set_c'], 'Sauna/Hyst_K': SITE['sauna']['hyst_k'],
    'Sauna/Heat_Up_Min': SITE['sauna']['heatup_min'], 'Sauna/Max_On_H': SITE['sauna']['max_on_h'],
    'Sauna/Trip_T': SITE['sauna']['trip_c'],
    'LaundrySim/Hang_Kg': 0.0, 'LaundrySim/RH_Fault': False,
    'Laundry/Run_A': SITE['laundry']['run_a'], 'Laundry/Finish_Min': float(SITE['laundry']['finish_min']),
    'Laundry/Stop_S': float(SITE['laundry']['stop_s']), 'Laundry/Run_On_Min': float(SITE['laundry']['dry']['run_on_min']),
    'Laundry/Dry_Max_H': float(SITE['laundry']['dry']['max_h']), 'Laundry/RH_On': SITE['laundry']['dry']['rh_on'],
    'Laundry/RH_Off': SITE['laundry']['dry']['rh_off'], 'Laundry/Price_Max_Min': float(SITE['price']['dry_delay_max_min']),
    'Site/P_Max_kW': SITE['site']['p_max_kw'], 'Site/Shed_S': float(SITE['site']['shed_s']),
    'Site/Restore_S': float(SITE['site']['restore_s']), 'Site/Min_Off_S': float(SITE['site']['min_off_s']),
    'Site/Snow_Max_S': float(SITE['site']['snow_max_s']), 'Site/Margin_kW': SITE['site']['margin_kw'],
    'Site/Price_Stale_S': float(SITE['price']['stale_s']), 'Site/Price_In': float(SITE['price']['normal']),
    'Site/Budget_Reset': False,
    'SiteSim/Base_kW': SITE['site']['base_kw'], 'SiteSim/Meter_Fault': False,
})
for _m in MACH:
    BASE['LaundrySim/%s_Start' % _m] = False
    BASE['LaundrySim/%s_Prog_Min' % _m] = 0.0
for _e in EVS:
    BASE['SiteSim/%s_Plug' % _e] = False
for _n in STUBS:
    BASE['SiteSim/%s_Dem_kW' % _n] = 0.0
if 'Outlets' not in STUBS:
    for _p in PLACES:                       # the same values tests_outlet.py registers (for a run of this file alone)
        BASE.update({'Outlets/%s/One_Off' % _p: -1.0, 'OutletSim/Plug_' + _p: False})
if 'Snow_Ramp' not in STUBS:
    BASE.update({'Wx/Tout_Set': -5.0, 'Wx/Snow_Mmh': 0.0, 'Wx/Precip': 0.0})
ytest.STR_BASE.update({'Book/Sauna_Book': book_text(BOOK['sauna']), 'Book/Laundry_Book': book_text(BOOK['laundry']),
                       'LaundrySim/Tag': '-'})
SETTLE.append(('sauna not tripped', lambda d: not B(d, 'Sauna/Trip')))
SETTLE.append(('site not over its budget', lambda d: not B(d, 'Site/Over')))


def sets(path, text, wait=40):
    """A StringWritable's set value (invoke ... set <text>), read back on its out."""
    invoke(path, 'set', text)
    ok, _, _, d = until(lambda x: x.get(path, '').strip() == text.strip(), wait, 1.0)
    if not ok:
        raise RuntimeError('%s does not read "%s" (%s)' % (path, text, d.get(path)))
    return d


def jump(doy, hhmm):
    """The model clock to a date and time; Jump_To written -1 first so that the same value jumps again."""
    setv('Clock/Jump_To', -1.0)
    time.sleep(1.0)
    return ytest.jump(doy, hhmm)


def until_hm(minute, tf, every=1.0):
    d = snap()
    left = max(0.0, minute - hm(d)) * 60.0 / tf
    ok, _, _, d = until(lambda x: hm(x) >= minute, left + 60, every)
    if not ok:
        raise RuntimeError('model clock did not reach %s (%s)' % (clk(minute), d.get('Clock/Text')))
    return d


def clk(m):
    return '--:--' if m is None or m != m else '%02d:%02d:%02d' % (int(m // 60), int(m % 60), int(round(m * 60)) % 60)


def near(h, target_min, tol_min):
    """A latched hour of day (h) within target +- tol minutes."""
    return h is not None and h >= 0 and abs(h * 60.0 - target_min) <= tol_min


def pulse(path, seconds=2.0):
    setv(path, True)
    time.sleep(seconds)
    setv(path, False)


def price(v):
    """A price write from outside: the value, then the beat counter + 1 (the stale timer starts again)."""
    beat = N(snap(), 'Site/Price_Beat')
    setv('Site/Price_In', float(v))
    setv('Site/Price_Beat', beat + 1)
    ok, _, _, d = until(lambda x: N(x, 'Site/Price_Beat') == beat + 1, 30, 1.0)
    if not ok:
        raise RuntimeError('price write not read back')
    return d


# ------------------------------------------------------------------------------------------------ T12
def t12_body(r):
    """TF 10, about 16 bench minutes (16:50 -> 19:03 model = 13 min, booking text 2 min). Judged on latched values."""
    stage_base(r)
    sets('Book/Sauna_Book', 'tue18=B1 xx18=A1 mon25=A1 tue18=C2 sun18=A1 wed19=')
    ok, _, _, d = until(lambda x: N(x, 'Book/Sauna_Bad') == 5, 40, 2.0)
    r.check('booking text: malformed entries not booked, a note, never an exception',
            'Book/Sauna_Book = "tue18=B1 xx18=A1 mon25=A1 tue18=C2 sun18=A1 wed19="',
            'Sauna_Bad 5 (bad day, bad hour, slot twice, no sauna on Sunday, no apartment), Sauna_Book_Bad true, '
            'Book/Sauna/Tue_18 = B1 (the good entry stands)',
            ok and B(d, 'Book/Sauna_Book_Bad') and d['Book/Sauna/Tue_18'].strip() == 'B1',
            'Sauna_Bad %s, note "%s", Sauna_Book_Bad %s, Tue_18 "%s"' % (
                d['Book/Sauna_Bad'], d['Book/Sauna_Note'], d['Book/Sauna_Book_Bad'], d['Book/Sauna/Tue_18']))
    sets('Book/Sauna_Book', 'tue18=B1')
    jump(TUE, '16:50')
    setv('SaunaSim/Hold_T', -99.0)
    d = snap()
    r.note('Tue 15.12. 16:50 (%s), booking "tue18=B1" only, room %s degC (model free from 20), door closed, TF 10' % (
        d['Clock/Text'], d['Sauna/Room_T']))
    set_tf(10.0)
    until_hm(18 * 60 + 2, 10.0, 5.0)
    d = snap()
    r.check('heater on at slot start - heat-up time', 'slot 18:00, Heat_Up_Min 50',
            'Sauna/On_At_H (latched: the first heater-on edge of the window, the contactor read back) 17:10 +- 1 min',
            near(N(d, 'Sauna/On_At_H'), 17 * 60 + 10, 1.0), 'On_At_H %s (%s)' % (d['Sauna/On_At_H'], clk(N(d, 'Sauna/On_At_H') * 60)))
    r.check('>= 75 degC at 18:00', 'as above', 'Sauna/T_At_Start (latched when the slot went live) >= 75 degC',
            N(d, 'Sauna/T_At_Start') >= 75.0, 'T_At_Start %s degC; Live %s' % (d['Sauna/T_At_Start'], d['Sauna/Live']))
    until_hm(19 * 60 + 3, 10.0, 5.0)
    d = snap()
    set_tf(1.0)
    r.check('off at the slot end', 'as above', 'Sauna/Off_At_H (latched: the window closed and the heater read off) '
            '19:00 +- 1 min; the heater off now', near(N(d, 'Sauna/Off_At_H'), 19 * 60, 1.0) and not B(d, 'Sauna/Heater'),
            'Off_At_H %s (%s), heater %s; heat-up from below 30 to 75 degC took %s min' % (
                d['Sauna/Off_At_H'], clk(N(d, 'Sauna/Off_At_H') * 60), d['Sauna/Heater'], d['Sauna/Last_Heat_Min']))


def t12():
    return run_test(Result('T12', 'sauna slot: start at slot - heat-up, 75 degC at slot start, off at the end',
                           '(12) Sauna slot 18:00 -> on 17:10, >= 75 degC at 18:00, off 19:00 (+-1 min)',
                           ['Clock/Hour', 'Sauna/Room_T', 'Sauna/Heater', 'Sauna/Window', 'Sauna/State',
                            'Sauna/On_At_H', 'Sauna/Off_At_H', 'Sauna/T_At_Start']), t12_body)


# ------------------------------------------------------------------------------------------------ T13
def reset_trip():
    pulse('Sauna/Reset')
    return until(lambda x: not B(x, 'Sauna/Trip'), 40, 2.0)


def t13_body(r):
    """TF 1 for the trip (about 4 min), TF 10 for the door (about 3 min)."""
    stage_base(r)
    sets('Book/Sauna_Book', 'tue18=B1')
    jump(TUE, '17:30')
    setv('SaunaSim/Hold_T', 60.0)
    ok, _, _, d = until(lambda x: B(x, 'Sauna/Heater'), 40, 2.0)
    if not ok:
        raise RuntimeError('stage: heater not on in the heat-up window (%s)' % d['Sauna/State_Text'])
    r.note('Tue 17:30, slot 18:00 booked, room held at 60 degC: heater on (%s)' % d['Sauna/State_Text'])
    setv('SaunaSim/Force_T', 105.0)
    ok, _, _, d = until(lambda x: B(x, 'Sauna/Trip') and N(x, 'SaunaSim/Trip_Off_S') >= 0, 40, 2.0)
    r.check('over-temperature -> heater off within 5 s', 'SaunaSim/Force_T 105 (the sensor reads 105 degC)',
            'SaunaSim/Trip_Off_S (latched by the model: sensor above 100 -> contactor read off, model s at TF 1) '
            '<= 5; Trip true, heater off', ok and N(d, 'SaunaSim/Trip_Off_S') <= 5.0 and not B(d, 'Sauna/Heater'),
            'Trip_Off_S %s s, Trip %s, heater %s' % (d['SaunaSim/Trip_Off_S'], d['Sauna/Trip'], d['Sauna/Heater']))
    setv('SaunaSim/Force_T', -99.0)
    ok, n, d = hold(lambda x: B(x, 'Sauna/Trip') and not B(x, 'Sauna/Heater') and N(x, 'Sauna/Room_T') < 70, 30, 2.0)
    r.check('latched', 'Force_T back to -99 (the room reads 60 degC again)',
            'Trip true and heater off in every read for 30 s while Room_T reads below 70', ok,
            '%d reads; last: Trip %s Heater %s Room_T %s' % (n, d['Sauna/Trip'], d['Sauna/Heater'], d['Sauna/Room_T']))
    pulse('Sauna/Reset')
    ok, _, _, d = until(lambda x: not B(x, 'Sauna/Trip') and B(x, 'Sauna/Heater'), 40, 2.0)
    r.check('operator reset', 'Sauna/Reset true -> false', 'Trip false and the heater back on', ok,
            'Trip %s Heater %s' % (d['Sauna/Trip'], d['Sauna/Heater']))
    setv('SaunaSim/Sensor_Fault', True)
    ok, _, _, d = until(lambda x: not B(x, 'Sauna/Heater') and B(x, 'Sauna/Trip') and B(x, 'Sauna/Sensor_Fault'), 40, 2.0)
    r.check('sensor fault -> off, latched trip, alarm', 'SaunaSim/Sensor_Fault true (the reading with status fault)',
            'heater off, Trip and Sensor_Fault true', ok, 'Room_T %s Heater %s Trip %s Sensor_Fault %s' % (
                d['Sauna/Room_T'], d['Sauna/Heater'], d['Sauna/Trip'], d['Sauna/Sensor_Fault']))
    setv('SaunaSim/Sensor_Fault', False)
    time.sleep(3.0)
    reset_trip()
    # ---- door open at the timed start
    jump(TUE, '17:00')
    setv('SaunaSim/Door_Open', True)
    r.note('Tue 17:00, door open, TF 10 until 17:20')
    set_tf(10.0)
    until_hm(17 * 60 + 20, 10.0, 5.0)
    d = snap()
    set_tf(1.0)
    r.check('door open at start -> no start, note', 'SaunaSim/Door_Open true through 17:10 (the timed start)',
            'Sauna/On_At_H still -1 at 17:20 (latched: no heater-on edge since the window opened at 17:10), '
            'Window true, No_Start true', N(d, 'Sauna/On_At_H') < 0 and B(d, 'Sauna/Window') and B(d, 'Sauna/No_Start'),
            'On_At_H %s, Window %s, No_Start %s, state "%s"' % (d['Sauna/On_At_H'], d['Sauna/Window'],
                                                              d['Sauna/No_Start'], d['Sauna/State_Text']))


def t13():
    return run_test(Result('T13', 'sauna interlocks: over-temperature trip latched, sensor fault, door open at start',
                           '(13) Interlocks: model forces 105 degC -> off within 5 s, latched; door open at start -> no start',
                           ['Clock/Hour', 'Sauna/Room_T', 'Sauna/Heater', 'Sauna/Trip', 'SaunaSim/Trip_Off_S',
                            'Sauna/No_Start', 'Sauna/State']), t13_body)


# ------------------------------------------------------------------------------------------------ T14
def t14_body(r):
    """TF 1 for the tags (2 min), TF 20 from 10:05 to 14:05 (13 min). Judged on latched values."""
    stage_base(r)
    sets('Book/Laundry_Book', 'tue10=B2')
    sets('LaundrySim/Tag', '-')
    jump(TUE, '10:05')
    r.note('Tue 10:05, laundry slot 10-13 booked for B2 only, no tag')
    sets('LaundrySim/Tag', 'A1')
    ok, n, d = hold(lambda x: not any(B(x, 'Laundry/%s_Enable' % m) for m in MACH), 20, 2.0)
    r.check('wrong tag -> no enable', 'LaundrySim/Tag "A1" in B2\'s slot', 'no machine enabled in any read for 20 s; '
            'Wrong_Tag note', ok and B(d, 'Laundry/Wrong_Tag'), '%d reads, Wrong_Tag %s, Auth %s' % (
                n, d['Laundry/Wrong_Tag'], d['Laundry/Auth']))
    sets('LaundrySim/Tag', 'B2')
    ok, _, _, d = until(lambda x: all(B(x, 'Laundry/%s_Enable' % m) for m in MACH), 40, 2.0)
    r.check('right tag -> enable', 'LaundrySim/Tag "B2"', 'all %d machines enabled' % len(MACH), ok,
            ', '.join('%s %s' % (m, d['Laundry/%s_Enable' % m]) for m in MACH))
    sets('LaundrySim/Tag', '-')
    k0 = N(d, 'LaundrySim/Model_kWh')
    set_tf(20.0)
    setv('LaundrySim/Hang_Kg', 5.0)
    ok1, _, _, d = until(lambda x: B(x, 'Laundry/Dry_Fan') and B(x, 'Laundry/Dry_Heater'), 120, 3.0)
    ok2, _, _, d = until(lambda x: not B(x, 'Laundry/Dry_Fan') and not B(x, 'Laundry/Dry_Heater'), 360, 3.0)
    ron, roff = N(d, 'Laundry/RH_At_On'), N(d, 'Laundry/RH_At_Off')
    r.check('drying: fan and heater by RH', 'LaundrySim/Hang_Kg 5 at 10:05 (wet laundry, RH rises, then dries)',
            'both seen on, then both off; latched Laundry/RH_At_On in 50..51.5 %RH (switched above 50), RH_At_Off in '
            '43.5..45 %RH (switched below 45)', ok1 and ok2 and 50.0 < ron <= 51.5 and 43.5 <= roff < 45.0,
            'on seen %s, off seen %s at %s; RH_At_On %s, RH_At_Off %s' % (ok1, ok2, d['Clock/Text'], ron, roff))
    until_hm(12 * 60 + 30, 20.0, 5.0)
    setv('LaundrySim/W1_Start', True)
    until_hm(12 * 60 + 45, 20.0, 5.0)
    setv('LaundrySim/W2_Prog_Min', 90.0)
    setv('LaundrySim/W2_Start', True)
    until_hm(13 * 60 + 5, 20.0, 5.0)
    d = snap()
    r.note('W1 started %s (60 min program), W2 started %s with a 90 min program' % (
        clk(N(d, 'LaundrySim/W1_Start_H') * 60), clk(N(d, 'LaundrySim/W2_Start_H') * 60)))
    r.check('after the end: running machines stay, idle ones off', 'slot end 13:00, W1 and W2 running',
            'at 13:05: W1 and W2 enabled; D1_Off_H and C1_Off_H (latched) 13:00 +- 0.5 min; fan on (run-on)',
            B(d, 'Laundry/W1_Enable') and B(d, 'Laundry/W2_Enable') and near(N(d, 'Laundry/D1_Off_H'), 13 * 60, 0.5)
            and near(N(d, 'Laundry/C1_Off_H'), 13 * 60, 0.5) and B(d, 'Laundry/Dry_Fan'),
            'W1 %s W2 %s D1_Off_H %s C1_Off_H %s fan %s' % (d['Laundry/W1_Enable'], d['Laundry/W2_Enable'],
                                                        d['Laundry/D1_Off_H'], d['Laundry/C1_Off_H'], d['Laundry/Dry_Fan']))
    until_hm(14 * 60 + 5, 20.0, 5.0)
    d = snap()
    set_tf(1.0)
    w1s, w1d, w1o = (N(d, k) * 60 for k in ('LaundrySim/W1_Start_H', 'LaundrySim/W1_Done_H', 'Laundry/W1_Off_H'))
    r.check('a running washer finishes past the end', 'W1 started before 13:00 with a 60 min program',
            'latched: W1_Done_H - W1_Start_H 60 min (+-0.5), W1_Off_H after 13:00 and 0.9..2.5 min after W1_Done_H '
            '(Stop_S 60 s below 0.5 A)', w1s < 13 * 60 and abs(w1d - w1s - 60) <= 0.5 and w1o > 13 * 60
            and 0.9 <= w1o - w1d <= 2.5, 'start %s, done %s, disabled %s' % (clk(w1s), clk(w1d), clk(w1o)))
    r.check('drying run-on 30 min after the slot', 'slot end 13:00, RH below 45',
            'Laundry/Fan_Off_H (latched: the last fan off edge) 13:30 +- 0.5 min', near(N(d, 'Laundry/Fan_Off_H'), 13 * 60 + 30, 0.5),
            'Fan_Off_H %s (%s)' % (d['Laundry/Fan_Off_H'], clk(N(d, 'Laundry/Fan_Off_H') * 60)))
    r.check('off by end + 60 min', 'W2 still running at 14:00 (90 min program from before 13:00)',
            'Laundry/W2_Off_H (latched) 14:00 +- 0.5 min, W2_Done_H -1 (the program was cut)',
            near(N(d, 'Laundry/W2_Off_H'), 14 * 60, 0.5) and N(d, 'LaundrySim/W2_Done_H') < 0,
            'W2_Off_H %s (%s), W2_Done_H %s' % (d['Laundry/W2_Off_H'], clk(N(d, 'Laundry/W2_Off_H') * 60),
                                                d['LaundrySim/W2_Done_H']))
    ok, _, _, d = until(lambda x: not B(x, 'Laundry/Book_Open'), 40, 2.0)
    k1 = N(d, 'LaundrySim/Model_kWh')
    got, ref = N(d, 'Laundry/Last_kWh'), k1 - k0
    r.check('energy per booking within 2 %', 'the booking closed (every machine disabled after the end)',
            'Laundry/Last_Apt B2, Last_kWh within 2 % of the model\'s own integral over the same span',
            ok and d['Laundry/Last_Apt'].strip() == 'B2' and ref > 0 and abs(got - ref) <= 0.02 * ref,
            'booked %s %.3f kWh, model %.3f kWh; log "%s"' % (d['Laundry/Last_Apt'], got, ref, d['Laundry/Book_Log'][-120:]))


def t14():
    return run_test(Result('T14', 'laundry: tag reader, finishing past the end, drying room by RH, energy per booking',
                           '(14) Laundry: wrong tag -> no enable; right tag -> enable; running washer finishes past the '
                           'end, off by +60 min; drying run-on and humidity stop; energy per booking within 2 %',
                           ['Clock/Hour'] + ['Laundry/%s_Enable' % m for m in MACH] + ['Laundry/W1_I', 'Laundry/W2_I',
                            'Laundry/Dry_RH', 'Laundry/Dry_Fan', 'Laundry/Dry_Heater', 'Laundry/Book_kWh']), t14_body)


# ------------------------------------------------------------------------------------------------ T15
def log_events(text, since=0.0):
    return [(s, k, float(t)) for s, k, t in re.findall(r'([A-Z0-9]+)([+\-x])@(\d+)', text) if float(t) >= since]


def all_demand(r):
    """Tue 18:05, every flexible load drawing: 4 EVs, sauna in its slot, drying heater, outlets, snow."""
    sets('Book/Sauna_Book', 'tue18=B1')
    sets('Book/Laundry_Book', 'tue16=C3')
    jump(TUE, '18:05')
    setv('SaunaSim/Hold_T', 60.0)
    setv('LaundrySim/Hang_Kg', 5.0)
    for e in EVS:
        setv('SiteSim/%s_Plug' % e, True)
    for n, kw in (('Outlets', 18.0), ('Snow_Ramp', 18.0), ('Snow_Entr', 6.0)):
        if n in STUBS:
            setv('SiteSim/%s_Dem_kW' % n, kw)
    if 'Snow_Ramp' not in STUBS:             # the snow part is built: snowing at -5 degC (its own model melts)
        setv('Wx/Tout_Set', -5.0)
        setv('Wx/Precip', 1.0)
        setv('Wx/Snow_Mmh', 2.0)
    if 'Outlets' not in STUBS:               # the outlet part is built: a one-off departure 19:00, cars plugged
        setv('Wx/Tout_Set', -5.0)
        for p in PLACES:
            setv('Outlets/%s/One_Off' % p, 19.0)
            setv('OutletSim/Plug_' + p, True)
    set_tf(5.0)
    want_kw = {'EV': 40.0, 'Sauna': 0.1, 'Dry_Heat': 0.1, 'Outlets': 2.0, 'Snow_Ramp': 1.0}
    ok, _, _, d = until(lambda x: all(N(x, 'Site/Holders/P_%s_kW' % n) >= v for n, v in want_kw.items()), 240, 3.0)
    hp = {n: N(d, 'Site/Holders/P_%s_kW' % n) for n in ('EV', 'Dry_Heat', 'Sauna', 'Outlets', 'Snow_Ramp', 'Snow_Entr')}
    r.note('Tue 18:05, TF 5: main %s kW of P_max %s; holders %s; stand-ins %s; every holder drawing: %s' % (
        d['Site/Main_kW'], d['Site/P_Max_kW'], ', '.join('%s %.1f' % kv for kv in hp.items()), STUBS or 'none', ok))
    if not ok:
        raise RuntimeError('stage: not every flexible load draws (%s)' % hp)
    return d, hp


def tail_snow():
    """Snowing stopped; the snow zones back to idle (after-run 60 min: at TF 60) so the next test starts clean."""
    if 'Snow_Ramp' in STUBS:
        return
    setv('Wx/Precip', 0.0)
    setv('Wx/Snow_Mmh', 0.0)
    set_tf(60.0)
    until(lambda x: all(N(x, 'Site/Holders/P_%s_kW' % z) == 0 for z in ('Snow_Ramp', 'Snow_Entr')), 180, 5.0)
    set_tf(1.0)


def t15_body(r):
    """TF 5 (shed and restore: about 6 bench minutes), TF 60 for the 30 min snow limit (about 2 min); the tail
    waits for the snow after-run at TF 60."""
    stage_base(r)
    try:
        t15_steps(r)
    finally:
        setv('Site/P_Max_kW', SITE['site']['p_max_kw'])
        pulse('Site/Budget_Reset')
        tail_snow()


def t15_steps(r):
    d, hp = all_demand(r)
    t0 = M(d)
    snow = hp['Snow_Ramp'] + hp['Snow_Entr']
    low = round(N(d, 'Site/Main_kW') - N(d, 'Site/Flex_kW') + 0.5 * snow + 3.0, 1)
    r.note('P_max to %.1f kW = the site without its flexible loads (%.1f) + half the melting (%.1f) + 3 kW: every step '
           'is needed, the last one brings it under' % (low, N(d, 'Site/Main_kW') - N(d, 'Site/Flex_kW'), 0.5 * snow))
    setv('Site/P_Max_kW', low)
    ok, hist, d = trace(lambda x: N(x, 'Site/N_Shed') >= len(LADDER) and not B(x, 'Site/Over'), 240, 2.0)
    time.sleep(10.0)
    d = snap()
    ev = log_events(d['Site/Log'], t0)
    sheds = [(s, t) for s, k, t in ev if k == '+']
    gaps = [round(b[1] - a[1]) for a, b in zip(sheds, sheds[1:])]
    r.check('shed in order', 'Site/P_Max_kW 120 -> %.1f with every load on' % low,
            'Site/Log (stamped in the station): %s shed in that order, 9..12 model s apart (Shed_S 10 s, one step per '
            'Shed_S, whole model seconds)' % LADDER,
            [s for s, _ in sheds] == LADDER and all(9 <= g <= 12 for g in gaps),
            'sheds %s, gaps %s, log "%s"' % ([(s, round(t - t0)) for s, t in sheds], gaps, d['Site/Log'][-200:]))
    lowest = min(N(x, 'Site/Snow_Cap_Pct') for x in hist + [d])
    r.check('melting kept >= 50 %', 'as above', 'Site/Snow_Cap_Pct >= 50 in every read; melting still drawing',
            lowest >= 50.0 and N(d, 'Site/Holders/P_Snow_Ramp_kW') + N(d, 'Site/Holders/P_Snow_Entr_kW') > 0,
            'lowest %.0f %%; snow holders %s + %s kW' % (lowest, d['Site/Holders/P_Snow_Ramp_kW'], d['Site/Holders/P_Snow_Entr_kW']))
    r.check('the shed loads are off', 'as above', 'every EV at 0 A, sauna and drying heater off, outlet cap below their '
            'draw before, under P_max, no budget alarm', all(N(d, 'EV/%s_A_Set' % e) == 0 for e in EVS)
            and not B(d, 'Sauna/Heater') and not B(d, 'Laundry/Dry_Heater') and N(d, 'Site/Outlet_kW_Max') < hp['Outlets']
            and N(d, 'Site/Main_kW') <= low and not B(d, 'Site/Alm_Budget'),
            'EV %s A, sauna %s, drying %s, outlet cap %s kW (drew %.1f), main %s kW, Alm_Budget %s' % (
                [d['EV/%s_A_Set' % e] for e in EVS], d['Sauna/Heater'], d['Laundry/Dry_Heater'], d['Site/Outlet_kW_Max'],
                hp['Outlets'], d['Site/Main_kW'], d['Site/Alm_Budget']))
    t1 = M(d)
    setv('Site/P_Max_kW', SITE['site']['p_max_kw'])
    ok, _, _, d = until(lambda x: N(x, 'Site/N_Shed') == 0, 300, 3.0)
    time.sleep(5.0)
    d = snap()
    rest = [(s, t) for s, k, t in log_events(d['Site/Log'], t1) if k == '-']
    rg = [round(b[1] - a[1]) for a, b in zip(rest, rest[1:])]
    st = dict(sheds)
    offs = [round(t - st[s]) for s, t in rest if s in st]
    r.check('restore in reverse', 'Site/P_Max_kW back to 120',
            'restores %s in that order, >= 29 s apart (Restore_S 30), each off >= 299 s (Min_Off_S 300); all back '
            '(N_Shed 0, EV 16 A, sauna session on)' % list(reversed(LADDER)),
            ok and [s for s, _ in rest] == list(reversed(LADDER)) and all(g >= 29 for g in rg) and all(o >= 299 for o in offs)
            and all(N(d, 'EV/%s_A_Set' % e) == 16 for e in EVS) and B(d, 'Sauna/Session'),
            'restores %s, gaps %s s, off times %s s; EV1 %s A, sauna session %s' % (
                [s for s, _ in rest], rg, offs, d['EV/EV1_A_Set'], d['Sauna/Session']))
    t2 = M(d)
    setv('Site/P_Max_kW', low)
    until(lambda x: B(x, 'Site/Shed_SNOW'), 240, 3.0)
    set_tf(60.0)
    ok, _, _, d = until(lambda x: 'SNOWx' in x['Site/Log'][-60:] and B(x, 'Site/Alm_Budget'), 180, 3.0)
    set_tf(5.0)
    ev = log_events(d['Site/Log'], t2)
    s_on = [t for s, k, t in ev if s == 'SNOW' and k == '+']
    s_x = [t for s, k, t in ev if s == 'SNOW' and k == 'x']
    dur = (s_x[0] - s_on[0]) if s_on and s_x else float('nan')
    r.check('melting at 50 % for at most 30 min', 'P_max %.1f again, held' % low, 'Site/Log: SNOW back 1800 s after its '
            'shed (+- 2 Program steps at TF 60 = 24 s), Snow_Cap_Pct 100, then the budget alarm (nothing left to shed)',
            ok and abs(dur - 1800) <= 24 and N(d, 'Site/Snow_Cap_Pct') == 100 and B(d, 'Site/Alm_Budget'),
            'held %.0f s, Snow_Cap_Pct %s, Alm_Budget %s' % (dur, d['Site/Snow_Cap_Pct'], d['Site/Alm_Budget']))
    setv('Site/P_Max_kW', SITE['site']['p_max_kw'])
    set_tf(20.0)
    until(lambda x: N(x, 'Site/N_Shed') == 0, 180, 3.0)
    set_tf(1.0)


def t15():
    return run_test(Result('T15', 'site budget: shed ladder in order, melting >= 50 %, restore in reverse, 30 min limit',
                           '(15) Budget: P_max lowered while all demand -> shed EV, drying, sauna, outlets in that order, '
                           'melting kept >= 50 %, restore in reverse',
                           ['Site/Main_kW', 'Site/P_Max_kW', 'Site/Flex_kW', 'Site/Avail_kW', 'Site/N_Shed', 'Site/EV_A',
                            'Site/Snow_Cap_Pct', 'Site/Outlet_kW_Max', 'Site/Sauna_Ok', 'Site/Dry_Ok', 'Site/Level']),
                    t15_body)


# ------------------------------------------------------------------------------------------------ T16
def t16_body(r):
    stage_base(r)
    try:
        t16_steps(r)
    finally:
        price(SITE['price']['normal'])
        tail_snow()


def t16_steps(r):
    """TF 5 for the stage, TF 1 for the price steps (3 min), TF 30 for the 2 h stale timer (about 5 min)."""
    all_demand(r)
    set_tf(1.0)
    d = price(1)
    out0, cap0 = N(d, 'Site/Holders/P_Outlets_kW'), N(d, 'Site/Outlet_kW_Max')
    r.note('normal price written: %s, EV1 %s A, drying heater %s, outlets %.1f kW (cap %s)' % (
        d['Site/Price_Text'], d['EV/EV1_A_Set'], d['Laundry/Dry_Heater'], out0, d['Site/Outlet_kW_Max']))
    price(2)
    ok, _, _, d = until(lambda x: N(x, 'Site/Price') == 2 and all(N(x, 'EV/%s_A_Set' % e) == 6 for e in EVS), 40, 2.0)
    r.check('expensive -> EV 6 A', 'Site/Price_In 2, Price_Beat + 1', 'Site/Price 2, Price_Text EXPENSIVE, every '
            'plugged EV at 6 A', ok and d['Site/Price_Text'].strip() == 'EXPENSIVE',
            'Price %s (%s), EV %s A' % (d['Site/Price'], d['Site/Price_Text'], [d['EV/%s_A_Set' % e] for e in EVS]))
    ok, _, _, d = until(lambda x: B(x, 'Laundry/Price_Hold') and not B(x, 'Laundry/Dry_Heater'), 40, 2.0)
    r.check('expensive delays the drying heater', 'as above (RH above 50, slot live)', 'Price_Hold true, heater off, fan on',
            ok and B(d, 'Laundry/Dry_Fan'), 'Price_Hold %s heater %s fan %s' % (
                d['Laundry/Price_Hold'], d['Laundry/Dry_Heater'], d['Laundry/Dry_Fan']))
    r.check('outlets, sauna, melting ignore the price', 'as above', 'Outlet_kW_Max unchanged and the outlets still '
            'drawing (within 1.5 kW of before: cabin sockets may switch), sauna session on, Snow_Cap_Pct 100',
            N(d, 'Site/Outlet_kW_Max') == cap0 and out0 > 1 and abs(N(d, 'Site/Holders/P_Outlets_kW') - out0) <= 1.5
            and B(d, 'Sauna/Session') and N(d, 'Site/Snow_Cap_Pct') == 100,
            'cap %s (was %s), outlets %s kW (was %.1f), sauna session %s, snow cap %s' % (
                d['Site/Outlet_kW_Max'], cap0, d['Site/Holders/P_Outlets_kW'], out0, d['Sauna/Session'], d['Site/Snow_Cap_Pct']))
    price(0)
    ok, _, _, d = until(lambda x: all(N(x, 'EV/%s_A_Set' % e) == 16 for e in EVS) and B(x, 'Laundry/Dry_Heater'), 40, 2.0)
    r.check('cheap -> EV 16 A, drying heater on', 'Site/Price_In 0', 'every EV 16 A and the drying heater on, '
            'Price_Text CHEAP', ok and d['Site/Price_Text'].strip() == 'CHEAP',
            'EV %s A, heater %s, %s' % ([d['EV/%s_A_Set' % e] for e in EVS], d['Laundry/Dry_Heater'], d['Site/Price_Text']))
    d = price(2)
    tw = M(d)                                          # the read after the write: at most one gap (TF 1) after it
    set_tf(30.0)
    d = wait_model(5400, 30.0, 5.0)
    r.check('not stale before 2 h', 'Site/Price_In 2 written once, then nothing',
            'at >= 5400 model s after the write (read %.0f s) still Price 2, Price_Stale false' % (M(d) - tw),
            N(d, 'Site/Price') == 2 and not B(d, 'Site/Price_Stale') and M(d) - tw < 7200,
            '%.0f s: Price %s Stale %s age %s min' % (M(d) - tw, d['Site/Price'], d['Site/Price_Stale'], d['Site/Price_Age_Min']))
    ok, _, _, d = until(lambda x: B(x, 'Site/Price_Stale'), 240, 3.0)
    set_tf(1.0)
    if ok:                                             # the EV set values follow one tick later (blocks.md)
        ok2, _, _, d2 = until(lambda x: all(N(x, 'EV/%s_A_Set' % e) == 16 for e in EVS), 20, 1.0)
        if ok2:
            d = dict(d2, **{'Clock/Model_S': d['Clock/Model_S']})
    r.check('stale after 2 h -> normal', 'as above', 'Price_Stale true, Price 1, Price_Text STALE, every EV 16 A, seen '
            'no earlier than 7190 model s after the write',
            ok and N(d, 'Site/Price') == 1 and d['Site/Price_Text'].strip() == 'STALE'
            and all(N(d, 'EV/%s_A_Set' % e) == 16 for e in EVS) and M(d) - tw >= 7200 - 10,
            'stale seen %.0f model s after the write; Price %s (%s), EV %s A' % (
                M(d) - tw, d['Site/Price'], d['Site/Price_Text'], [d['EV/%s_A_Set' % e] for e in EVS]))


def t16():
    return run_test(Result('T16', 'price: expensive -> EV 6 A and drying delayed, cheap -> 16 A, stale 2 h -> normal',
                           '(16) Price: expensive blocks idle hold, EV 6 A, outlets unchanged; stale -> normal',
                           ['Site/Price_In', 'Site/Price', 'Site/Price_Text', 'Site/Price_Age_Min', 'Site/EV_A',
                            'Laundry/Price_Hold', 'Laundry/Dry_Heater', 'Site/Outlet_kW_Max']), t16_body)


VERBS = {'t12': t12, 't13': t13, 't14': t14, 't15': t15, 't16': t16}

if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in VERBS:
        print(__doc__)
        sys.exit(2)
    sys.exit(0 if VERBS[sys.argv[1]]() else 1)
