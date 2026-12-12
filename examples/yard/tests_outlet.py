#!/usr/bin/env python3
"""tests_outlet.py - tests 1-6 of the housing yard on the RUNNING station: the OUTLET type on P01 (1-4), the 24
places under the group limit (5), billing (6). Harness: ytest.py (snapshots of /Yard, model seconds, Result files).

  t1   departure 07:00 at +2, -7, -25 degC -> on 06:30, 06:00, 05:00 (+-1 min), off 07:15; +6 degC no heating
  t2   one-off 05:40 -> on at its lead, the weekday time ignored once, back the next day
  t3   forced on (Manual_On) -> off after 3 h +-1 min, note
  t4   no load -> note within 70 s, share freed; overload -> off within 6 s, alarm, off until reset (interlock)
  t5   24 places plugged, departure 07:00, -25 degC, limit 18 kW: never over > 10 s, <= 2 starts / 10 s,
       every place heated >= 60 min before 07:00, rotation logged
  t6   billing: a month of mornings at -25 degC (jump per day), kWh per place against the model's integral;
       the month roll-over at 00:00 on the 1st
Times of day are read from values the station latched (On_Edge, Off_Edge: hour of the day of the contactor's last
edge, cleared by a clock jump), so the runs go at a time factor of 60 to 120 without losing the minute.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ytest import *  # noqa: F401,F403
import ytest as Y
import make_outlet as MO

CFG = json.load(open(os.path.join(HERE, 'outlets.json')))['outlets']
IDS = [o['place'] for o in CFG]
MON = 355                                   # Mon 21 Dec 2026 (the full prompt, LIGHTGROUP: the 21 December check)
Y.BASE.update({'Wx/Tout_Set': -5.0, 'Wx/Snow_Mmh': 0.0, 'Wx/Precip': 0.0, 'Wx/Cloud': 0.0, 'Wx/Lux_Add': 0.0,
               'Wx/Lux_Fault': False, 'OutletSim/Arm': False})
for _nm, _v, _u, _p, _r in MO.PARAMS:
    Y.BASE['Outlets/Param/' + _nm] = float(_v)
for _o in CFG:
    _i = _o['place']
    Y.BASE.update({'OutletSim/Plug_' + _i: False, 'OutletSim/Flt_' + _i: 0.0, 'Outlets/%s/One_Off' % _i: -1.0,
                   'Outlets/%s/Manual_On' % _i: False, 'Outlets/%s/Reset' % _i: False,
                   'Outlets/%s/Enabled' % _i: True, 'Outlets/%s/Cabin_En' % _i: bool(_o.get('cabin'))})
    for _k in range(7):
        Y.BASE['Outlets/%s/Dep_%s' % (_i, MO.DAYN[_k])] = MO.hours(_o['dep'].get(MO.DAYS[_k]))
Y.SETTLE.append(('no outlet overload latched', lambda d: not any(B(d, 'Outlets/%s/Ovl_Alm' % i) for i in IDS)))


def hm(h):
    if h < 0:
        return '--:--'
    return '%02d:%02d' % (int(h), int(round(h % 1 * 60)) % 60)


def run_until(hour, tf, timeout_min=15):
    """Let the model clock run at `tf` until its hour of the day reaches `hour` (same day). Returns the read."""
    set_tf(tf)
    ok, _, _, d = until(lambda x: N(x, 'Clock/Hour') >= hour, timeout_min * 60, 2.0)
    set_tf(1.0)
    if not ok:
        raise RuntimeError('model clock did not reach %s (%s)' % (hm(hour), d['Clock/Text']))
    return d


def t1():
    r = Result('T1', 'OUTLET P01: lead time from the outdoor temperature',
               'departure 07:00 at +2, -7, -25 degC -> on at 06:30, 06:00, 05:00 (+-1 min), off 07:15; +6 degC: no heating',
               ['Clock/Text', 'IO/Tout', 'Outlets/P01/Heat_Out', 'Outlets/P01/On_Edge', 'Outlets/P01/Off_Edge',
                'Outlets/P01/Lead_H', 'Outlets/P01/State_Text'])

    def body(r):
        stage_base(r)
        for t, on in ((2.0, 6.5), (-7.0, 6.0), (-25.0, 5.0), (6.0, None)):
            setv('Wx/Tout_Set', t)
            jump(MON, '04:30')
            d = snap()
            r.note('Tout %+.0f degC, clock %s, P01 Dep_Mon %s, Heat_Out %s, lead %s h' % (
                t, d['Clock/Text'], d['Outlets/P01/Dep_Mon'], d['Outlets/P01/Heat_Out'], d['Outlets/P01/Lead_H']))
            d = run_until(7.42, 60)
            on_e, off_e = N(d, 'Outlets/P01/On_Edge'), N(d, 'Outlets/P01/Off_Edge')
            if on is None:
                r.check('T %+.0f: no heating' % t, 'jump to Mon 04:30, run to 07:25 at TF 60',
                        'no contactor edge (On_Edge -1) and state WARM', on_e < 0 and not B(d, 'Outlets/P01/Heat_Out'),
                        'On_Edge %s, state %s' % (hm(on_e), d['Outlets/P01/State_Text']))
            else:
                r.check('T %+.0f: on at %s' % (t, hm(on)), 'jump to Mon 04:30, run to 07:25 at TF 60',
                        'On_Edge within 1 min of %s' % hm(on), on_e >= 0 and abs(on_e - on) * 60 <= 1.0,
                        'On_Edge %s (%.3f h)' % (hm(on_e), on_e))
                r.check('T %+.0f: off at 07:15' % t, 'same run', 'Off_Edge within 1 min of 07:15',
                        off_e >= 0 and abs(off_e - 7.25) * 60 <= 1.0, 'Off_Edge %s (%.3f h)' % (hm(off_e), off_e))
    return run_test(r, body)


def t2():
    r = Result('T2', 'OUTLET P01: one-off departure', 'one-off 05:40 -> on at the right lead, weekday time ignored once',
               ['Clock/Text', 'Outlets/P01/Heat_Out', 'Outlets/P01/On_Edge', 'Outlets/P01/Off_Edge',
                'Outlets/P01/One_Off_Pending', 'Outlets/P01/State_Text'])

    def body(r):
        stage_base(r)
        setv('Wx/Tout_Set', -7.0)
        jump(MON, '03:00')
        setv('Outlets/P01/One_Off', round(5 + 40 / 60.0, 4))
        ok, _, _, d = until(lambda x: B(x, 'Outlets/P01/One_Off_Pending'), 10, 0.5)
        r.note('Tout -7 degC (lead 1.0 h), Mon 03:00, One_Off 05:40 written; pending %s, state %s' % (
            d['Outlets/P01/One_Off_Pending'], d['Outlets/P01/State_Text']))
        d = run_until(7.5, 60)
        on_e, off_e = N(d, 'Outlets/P01/On_Edge'), N(d, 'Outlets/P01/Off_Edge')
        r.check('on at 04:40', 'one-off 05:40 at -7 degC, run to 07:30 at TF 60', 'On_Edge within 1 min of 04:40',
                abs(on_e - (4 + 40 / 60.0)) * 60 <= 1.0, 'On_Edge %s' % hm(on_e))
        r.check('weekday 07:00 ignored once', 'same run', 'Off_Edge 05:55 +-1 min and no later start (On_Edge stays '
                '04:40, the 07:00 departure would start at 06:00)', abs(off_e - (5 + 55 / 60.0)) * 60 <= 1.0
                and abs(on_e - (4 + 40 / 60.0)) * 60 <= 1.0, 'Off_Edge %s, On_Edge %s' % (hm(off_e), hm(on_e)))
        r.check('one-off cleared', 'after its departure', 'One_Off_Pending false',
                not B(d, 'Outlets/P01/One_Off_Pending'), d['Outlets/P01/One_Off_Pending'])
        jump(MON + 1, '05:30')
        d = run_until(6.2, 60)
        on_e = N(d, 'Outlets/P01/On_Edge')
        r.check('next day: weekday time again', 'jump to Tue 05:30, run to 06:12', 'On_Edge 06:00 +-1 min',
                abs(on_e - 6.0) * 60 <= 1.0, 'On_Edge %s' % hm(on_e))
    return run_test(r, body)


def t3():
    r = Result('T3', 'OUTLET P01: maximum on-time', 'forced on -> off after 3 h +-1 min',
               ['Clock/Text', 'Outlets/P01/Heat_Out', 'Outlets/P01/On_Edge', 'Outlets/P01/Off_Edge',
                'Outlets/P01/Sess_On_S', 'Outlets/P01/Note'])

    def body(r):
        stage_base(r)
        setv('Wx/Tout_Set', -7.0)
        jump(MON, '09:00')
        setv('Outlets/P01/Manual_On', True)
        ok, _, _, d = until(lambda x: B(x, 'Outlets/P01/Heat_Out') and N(x, 'Outlets/P01/On_Edge') >= 0, 10, 0.5)
        r.check('forced on', 'Manual_On true at Mon 09:00', 'Heat_Out true and its edge latched within 10 s', ok,
                '%s, state %s, On_Edge %s' % (d['Outlets/P01/Heat_Out'], d['Outlets/P01/State_Text'],
                                               hm(N(d, 'Outlets/P01/On_Edge'))))
        on_e = N(d, 'Outlets/P01/On_Edge')
        d = run_until(12.3, 60)
        off_e = N(d, 'Outlets/P01/Off_Edge')
        r.check('off after 3 h', 'run to 12:18 at TF 60', 'Off_Edge - On_Edge = 3 h +-1 min',
                on_e >= 0 and off_e >= 0 and abs((off_e - on_e) - 3.0) * 60 <= 1.0,
                'on %s, off %s: %.1f min' % (hm(on_e), hm(off_e), (off_e - on_e) * 60))
        r.check('note', 'same', 'Max_Note true and the note names the max on-time',
                B(d, 'Outlets/P01/Max_Note') and 'max on-time' in d['Outlets/P01/Note'],
                '%s / %s' % (d['Outlets/P01/Max_Note'], d['Outlets/P01/Note']))
    return run_test(r, body)


def t4():
    r = Result('T4', 'OUTLET P01: load supervision and the overload interlock',
               'no load -> note within 70 s, share freed; overload -> off within 6 s, alarm, off until reset',
               ['Clock/Text', 'Outlets/P01/Heat_Out', 'Outlets/P01/I_A', 'Outlets/P01/Kw_Plan', 'Outlets/P01/NoLoad_Note',
                'Outlets/P01/Ovl_Alm', 'OutletSim/Trip_S_P01', 'Outlets/P01/State_Text'])

    def body(r):
        stage_base(r)
        setv('Wx/Tout_Set', -7.0)
        jump(MON, '09:00')
        setv('OutletSim/Plug_P01', True)
        setv('Outlets/P01/Manual_On', True)
        ok, _, _, d = until(lambda x: B(x, 'Outlets/P01/Heat_Out') and N(x, 'Outlets/P01/I_A') > 2.0, 15, 0.5)
        r.note('P01 plugged and forced on at TF 1: Heat_Out %s, I %s A, planned %s kW' % (
            d['Outlets/P01/Heat_Out'], d['Outlets/P01/I_A'], d['Outlets/P01/Kw_Plan']))
        if not ok:
            raise RuntimeError('stage: P01 not heating with load')
        sm = stim(lambda: setv('OutletSim/Flt_P01', 2.0 - 1.0))           # no load
        ok, hist, d = trace(lambda x: B(x, 'Outlets/P01/NoLoad_Note'), 100, 1.0)
        ev = event(hist, lambda x: B(x, 'Outlets/P01/NoLoad_Note'))
        lo, hi = delay(sm, ev)
        r.check('no-load note within 70 s', 'Flt_P01 = 1 (plugged, nothing drawn)', 'NoLoad_Note true, hi <= 70 s '
                'and lo >= 55 s (the 60 s delay exists)', ok and hi <= 70 and lo >= 55,
                '%.0f..%.0f model s, state %s' % (lo, hi, d['Outlets/P01/State_Text']))
        r.check('share freed', 'same', 'planned kW 0 while the note stands (the group limit gets its share back)',
                N(d, 'Outlets/P01/Kw_Plan') == 0.0, 'Kw_Plan %s' % d['Outlets/P01/Kw_Plan'])
        setv('OutletSim/Flt_P01', 0.0)
        ok, _, _, d = until(lambda x: not B(x, 'Outlets/P01/NoLoad_Note'), 10, 0.5)
        r.note('load back: note %s, I %s A' % (d['Outlets/P01/NoLoad_Note'], d['Outlets/P01/I_A']))
        sm = stim(lambda: setv('OutletSim/Flt_P01', 2.0))                 # overload: 13 A
        ok, hist, d = trace(lambda x: not B(x, 'Outlets/P01/Heat_Out'), 20, 0.5)
        ev = event(hist, lambda x: not B(x, 'Outlets/P01/Heat_Out'))
        lo, hi = delay(sm, ev)
        ok2, _, _, d = until(lambda x: N(x, 'OutletSim/Trip_S_P01') >= 0, 5, 0.5)
        trip = N(d, 'OutletSim/Trip_S_P01')
        r.check('overload off within 6 s', 'Flt_P01 = 2 (13 A)', 'contactor off: the model latched delay '
                'Trip_S <= 6 s (and >= 4.5 s: the 5 s delay exists); outside reads %.0f..%.0f s' % (lo, hi),
                ok and 4.5 <= trip <= 6.0, 'Trip_S %.1f s, alarm %s' % (trip, d['Outlets/P01/Ovl_Alm']))
        setv('OutletSim/Flt_P01', 0.0)
        ok, n, d = hold(lambda x: not B(x, 'Outlets/P01/Heat_Out') and B(x, 'Outlets/P01/Ovl_Alm'), 30, 2.0)
        r.check('off until reset (interlock)', 'fault gone, no reset, 30 s', 'Heat_Out false and Ovl_Alm true in '
                'every read while Manual_On still asks for heat', ok, '%d reads, state %s' % (n, d['Outlets/P01/State_Text']))
        setv('Outlets/P01/Reset', True)
        time.sleep(1.0)
        setv('Outlets/P01/Reset', False)
        ok, _, _, d = until(lambda x: B(x, 'Outlets/P01/Heat_Out') and not B(x, 'Outlets/P01/Ovl_Alm'), 10, 0.5)
        r.check('reset', 'Reset pulse', 'Heat_Out true, alarm normal within 10 s', ok,
                '%s, alarm %s' % (d['Outlets/P01/State_Text'], d['Outlets/P01/Ovl_Alm']))
    return run_test(r, body)


def t5():
    keys = ['Clock/Text', 'Outlets/Group/Planned_kW', 'Outlets/Group/Actual_kW', 'Outlets/Group/N_On',
            'Outlets/Group/N_Wait', 'Outlets/Group/Starts_10s', 'Outlets/Group/Rotations', 'OutletSim/Max_Over_S']
    r = Result('T5', 'Group limit: 24 places on an 18 kW feeder',
               'all 24 plugged, departure 07:00, -25 degC, limit 18 kW -> outlet power never over the limit longer than '
               '10 s, at most 2 starts per 10 s, every place heated >= 60 min before 07:00, rotation log kept', keys)

    def body(r):
        stage_base(r)
        setv('Wx/Tout_Set', -25.0)
        jump(MON, '04:50')
        for i in IDS:
            setv('Outlets/%s/Dep_Mon' % i, 7.0)
            setv('OutletSim/Plug_' + i, True)
        setv('OutletSim/Arm', False)
        time.sleep(1.0)
        setv('OutletSim/Arm', True)
        d = snap()
        r.note('-25 degC (lead 2 h), every Dep_Mon 07:00, 24 plugged (12 with a cabin socket), armed at %s' % d['Clock/Text'])
        d = run_until(7.0, 20, 20)
        heated = {i: N(d, 'Outlets/%s/Heated_S' % i) for i in IDS}
        r.check('never over the limit > 10 s', '05:00 -> 07:00 at TF 20', 'Max_Over_S <= 10 (the model\'s actual '
                'outlet kW over Limit_kW, longest run)', N(d, 'OutletSim/Max_Over_S') <= 10.0,
                'Max_Over_S %s s, Max_kW %s' % (d['OutletSim/Max_Over_S'], d['OutletSim/Max_kW']))
        r.check('<= 2 starts per 10 s', 'same', 'Group Max_Starts_10s <= 2', N(d, 'Outlets/Group/Max_Starts_10s') <= 2,
                d['Outlets/Group/Max_Starts_10s'])
        low = sorted(heated.items(), key=lambda kv: kv[1])[:3]
        r.check('every place heated >= 60 min', 'same', 'Heated_S >= 3600 for all 24 at 07:00',
                min(heated.values()) >= 3600, 'lowest %s' % ', '.join('%s %.0f min' % (k, v / 60) for k, v in low))
        r.check('rotation log', 'same', 'Rotations > 0 and the log line names it', N(d, 'Outlets/Group/Rotations') > 0,
                '%s rotations, last: %s' % (d['Outlets/Group/Rotations'], d['Outlets/Group/Log']))
    return run_test(r, body)


def t6():
    ps = ('P01', 'P13', 'P19')
    keys = ['Clock/Text'] + ['Outlets/%s/E_Month' % p for p in ps] + ['OutletSim/True_kWh_' + p for p in ps]
    r = Result('T6', 'Billing: a month per place, the roll-over',
               'one simulated month -> per-place kWh within 2 % of the model\'s integral; month rollover', keys)

    def body(r):
        stage_base(r)
        setv('Wx/Tout_Set', -25.0)
        for p in ps:
            setv('OutletSim/Plug_' + p, True)
        jump(334, '04:55')                                      # Mon 30 Nov: one heated morning, so November
        run_until(7.30, 120, 10)                                # has kWh to roll over
        set_tf(1)
        jump(334, '23:50')                                      # 30 Nov 23:50: nothing heats until 05:00
        d = snap()
        before = {p: N(d, 'Outlets/%s/E_Month' % p) for p in ps}
        set_tf(10)
        ok, _, _, d = until(lambda x: N(x, 'Clock/Month') == 12, 120, 1.0)
        set_tf(1)
        r.check('roll-over at 00:00 on the 1st', '30 Nov 23:50 -> 1 Dec 00:00', 'E_Last = November\'s E_Month, '
                'E_Month restarts near 0 (November > 0)', ok and all(before[p] > 0 and abs(N(d, 'Outlets/%s/E_Last' % p) - before[p]) <= 0.01 and
                                                      N(d, 'Outlets/%s/E_Month' % p) < 0.01 for p in ps),
                '; '.join('%s Nov %.3f -> Last %s, Dec %s' % (p, before[p], d['Outlets/%s/E_Last' % p],
                                                            d['Outlets/%s/E_Month' % p]) for p in ps))
        t0 = {p: N(d, 'OutletSim/True_kWh_' + p) for p in ps}
        e0 = {p: N(d, 'Outlets/%s/E_Month' % p) for p in ps}
        for day in range(1, 32):
            doy = 334 + day
            if doy > 365:
                break
            jump(doy, '04:55')
            d = run_until(7.30, 120, 10)
        for p, kind in zip(ps, ('current', 'energy', 'none')):
            tru = N(d, 'OutletSim/True_kWh_' + p) - t0[p]
            bil = N(d, 'Outlets/%s/E_Month' % p) - e0[p]
            if kind == 'none':
                r.check('%s (no meter): estimated' % p, '31 December mornings, 2 h 15 min each at -25 degC',
                        'billed = on-time x 0.6 kW (+ cabin 1.5 kW), marked estimated: within 10 % of the model '
                        '(the heater really takes 0.55 kW)', tru > 0 and abs(bil - tru) <= 0.10 * tru and
                        B(d, 'Outlets/%s/Estimated' % p), 'billed %.3f, model %.3f kWh (%+.1f %%)' % (
                            bil, tru, 100 * (bil - tru) / tru if tru else 0))
            else:
                r.check('%s (%s meter): within 2 %%' % (p, kind), '31 December mornings, 2 h 15 min each at -25 degC',
                        'billed kWh within 2 % of the model\'s integral', tru > 0 and abs(bil - tru) <= 0.02 * tru,
                        'billed %.3f, model %.3f kWh (%+.2f %%)' % (bil, tru, 100 * (bil - tru) / tru if tru else 0))
    return run_test(r, body)


VERBS = {'t1': t1, 't2': t2, 't3': t3, 't4': t4, 't5': t5, 't6': t6}
