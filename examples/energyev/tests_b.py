#!/usr/bin/env python3
"""tests_b.py - stage B of the energy / EV site on the RUNNING station: 12 chargers, peak limit, spot price, PV,
metering (the full prompt, tests 9-16), built on the helpers of tests.py. Run on the station: results-T9..T16.

  tests_b.py base_b   the base state (tests.py BASE with base_b.BASE_B), then every charger free
  tests_b.py state_b  a few lines of the stage B state
  tests_b.py t9       a weekday with 12 cars at warp 60: phase sums, every feasible departure met      ~28 min
  tests_b.py t10      cheapest hours by hand on CH05: plan 02-04 (22 kWh), + 8 kWh 04-05 (30 kWh), 71.4 c ~22 min
  tests_b.py t11      departure infeasible (40 kWh in 3 h): at risk at once, charges at once             ~3 min
  tests_b.py t12      peak limit 100 kW, load 85 -> 115 -> 85 kW: shed in order, hour <= 100 kWh, restore ~10 min
  tests_b.py t13      interlock: ladder exhausted -> alarm, safety loads on; fuse tight: restore adds no A  ~7 min
  tests_b.py t14      PV surplus at noon: start after 5 min, stop after 10 min, import <= 2 %, blend 6 A   ~12 min
  tests_b.py t15      price array not valid -> alarm, normal, EV at once; valid -> the plan back; 18:00     ~8 min
  tests_b.py t16      counters: day balance 0.5 %, an injected wrap books the hour right, a swap nothing   ~17 min

Same rules as tests.py: every verb sets its own stage (from `base`), restores through `base` (which includes
base_b.BASE_B; here `base_full`: also all 12 chargers free with offer 0, no peak stage shed, no Alm_Peak, no meter
held or replacement armed) and reads every restore back; a verb exits 0 only if every check passed; one test at a time. Each
verb's docstring gives its time factor (TF) and its bench minutes. These tests do not judge timing precision: a delay
check shows that the delay exists and roughly fits (bounds said in the check).

Timing at warp: Programs tick every 0.1 s real at TF >= 5 (model step 0.1 x TF s): at TF 60 a model step is 6 s,
at TF 120 12 s. Bounds below allow one step where they judge model seconds.
"""
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tests as T  # noqa: E402
from tests import (P, CFG, snap, N, B, setv, invoke, until, hold, trace, event, delay, stim, set_tf, M,  # noqa: E402,F401
                   say, rows, wait_model, arm)
import base_b  # noqa: E402

SITE = base_b.SITE
ALL = [c['id'] for c in CFG['chargers']]
CARS = {c['id']: c for c in SITE['cars']}
LADDER = SITE['ladder']
MTR = [m['id'] for m in SITE['meters']]
MAXWH = {m['id']: m['max_wh'] for m in SITE['meters']}
I_SITE = CFG['grid']['i_set_site_a']                # 225 A: the site's I_set (stage A's bench uses 150 A)
TODAY, TOMORROW = SITE['price']['test_today'], SITE['price']['test_tomorrow']


class ResultB(T.Result):
    def write(self):
        path = super().write()
        with open(path) as f:
            txt = f.read()
        with open(path, 'w') as f:
            f.write(txt.replace('by tests.py ', 'by tests_b.py '))
        return path


# ------------------------------------------------------------------------------------------------ helpers
def S(d, k):
    return d[k].strip()


def wh(d):
    return N(d, 'Clock/Week_Hour')


def jump(h):
    """The model clock to hour h of the week (Clock/Jump_To; written -1 first so the same value jumps again)."""
    setv('Clock/Jump_To', -1.0)
    time.sleep(0.6)
    setv('Clock/Jump_To', float(h))
    ok, _, _, d = until(lambda x: abs(wh(x) - h) < 0.05, 10, 0.5)
    if not ok:
        raise RuntimeError('stage: the clock did not jump to %.2f h (reads %s)' % (h, d['Clock/Week_Hour']))
    return d


def until_wh(target, tf, every=5.0):
    """Wait until the model week hour reaches `target` (no wrap). Returns the read."""
    d = snap()
    left = max(0.0, target - wh(d)) * 3600.0 / tf
    ok, _, _, d = until(lambda x: wh(x) >= target, left + 90, every)
    if not ok:
        raise RuntimeError('model clock did not reach %.3f h (%s)' % (target, d['Clock/Time_Text']))
    return d


def pslots(prog, slots):
    """Slots of a Program (not on any writable) in one BQL read: {slot: text}."""
    r = rows("select slotPath, %s from program:Program where slotPath = 'slot:%s/%s'" % (
        ', '.join(s + '.value' for s in slots), P, prog))
    if not r or len(r[0]) < len(slots) + 1:
        raise RuntimeError('no Program %s or slots %s' % (prog, slots))
    return dict(zip(slots, [x.strip() for x in r[0][1:]]))


def pnum(v):
    """A number as BQL prints it: leading space, thousands commas, a status or unit after a space (as keep.num)."""
    return float(v.replace(',', '').strip().split(' ')[0].split('{')[0])


def emerg(path, on):
    invoke(path, 'emergencyActive' if on else 'emergencyInactive')


def reload_prices():
    setv('Test/Price_Reload', True)
    time.sleep(1.5)
    setv('Test/Price_Reload', False)


def peak_log(text):
    """Peak/Peak_Log "S1+@693 S3+@753 S3-@2077" -> [(stage, '+' shed / '-' restore / 'x' max off, model s)]."""
    return [(s, k, float(t)) for s, k, t in re.findall(r'(S\d+)([+\-x])@(\d+)', text)]


def log_lines(n_new=None):
    """The newest `n_new` lines of the session log (all the station still shows when None): pages of 10, newest
    first. With n_new = Log_Count now - Log_Count at the test's start, only the lines this test wrote."""
    d = snap()
    n = int(N(d, 'Sched/Log_Count'))
    want = min(200, n if n_new is None else max(0, int(n_new)))
    out = []
    for pg in range((want + 9) // 10):
        setv('Sched/Log_Page', float(pg))
        time.sleep(1.5)
        out += [x.strip() for x in snap()['Sched/Log_Page_Text'].split(' | ') if x.strip()]
    setv('Sched/Log_Page', 0.0)
    return out[:want]


def meter_log(d, what, since):
    """Model s of the Metering log's entries "<what>@<model s>" at or after `since` (Meters/Meter_Log)."""
    return [float(t) for t in re.findall(re.escape(what) + r'@(\d+)', d['Meters/Meter_Log']) if float(t) >= since]


def wh_at(d, ms):
    """The week hour at model second `ms`, from Clock/Week_Hour and Clock/Model_S of the same read (valid when
    the clock has not jumped since `ms`)."""
    return wh(d) - (M(d) - ms) / 3600.0


# ------------------------------------------------------------------------------------------------ restore
# Stage B's restore also covers every charger (tests.base waits for and checks T.CH: all 12 here, this process
# only), the peak ladder (no stage shed, no Alm_Peak) and the meters (none held, no replacement armed).
T.CH[:] = ALL
_base_a = T.base


def base_full():
    ok, before, bad = _base_a()
    before, bad = list(before), list(bad)
    try:
        d = snap()
        if N(d, 'Peak/N_Shed') > 0 or B(d, 'Alarms/Alm_Peak'):
            # the ladder restores by its own rule (base load 72 kW against 120 kW); TF 10 so min off / restore times pass
            before.append('Peak: N_Shed %s, Alm_Peak %s (restored by the ladder at TF 10)' % (
                d['Peak/N_Shed'], d['Alarms/Alm_Peak']))
            setv('Clock/TF', 10.0)
            okp, _, _, d = until(lambda x: N(x, 'Peak/N_Shed') == 0 and not B(x, 'Alarms/Alm_Peak'), 150, 2.0)
            setv('Clock/TF', 1.0)
            if not okp:
                bad.append('Peak: still N_Shed %s, Alm_Peak %s' % (d['Peak/N_Shed'], d['Alarms/Alm_Peak']))
        for m in MTR:
            if B(d, 'Meters/%s_Alm' % m):
                # held: a replacement at the present reading ends it (the held energy stays unbooked)
                lr = pnum(pslots('Meters/Metering', ['lr_' + m])['lr_' + m])
                before.append('Meters/%s held (replacement entered: old %.0f, new %s)' % (m, lr, d['Meters/%s_Reg' % m]))
                setv('Meters/%s_Repl_Old' % m, lr)
                setv('Meters/%s_Repl_New' % m, N(d, 'Meters/%s_Reg' % m))
                invoke('Meters/%s_Repl_Apply' % m, 'fire')
                okm, _, _, d = until(lambda x: not B(x, 'Meters/%s_Alm' % m), 20, 1.0)
                setv('Meters/%s_Repl_Old' % m, 0.0)
                setv('Meters/%s_Repl_New' % m, 0.0)
                if not okm:
                    bad.append('Meters/%s still held' % m)
        ar = pslots('Meters/Metering', ['ar_' + m for m in MTR])
        armed = [m for m in MTR if ar['ar_' + m].lower() == 'true']
        if armed:
            bad.append('Metering: replacement armed (not cleared from outside) for %s' % armed)
        d = snap()
        bad += ['%s state %s offer %s' % (c, d[c + '/State'], d[c + '/Offer_Out']) for c in ALL
                if N(d, c + '/State') != 0 or N(d, c + '/Offer_Out') != 0]
    except Exception as e:
        bad.append('stage B restore check: %s: %s' % (type(e).__name__, e))
    if bad:
        say('base (stage B): PROBLEMS: ' + '; '.join(bad))
    return not bad, before, bad


T.base = base_full          # tests.run_test / stage_base call the module's `base`: they now use this one


def stage_b(r, i_set=I_SITE, mode=None, src=None, classes=True):
    """base (stage A + base_b), every charger free; then the site's I_set, Bldg_Mode, Price_Src, the classes of
    chargers.json (base puts CH01..CH03 at stage A's bench class 2)."""
    T.stage_base(r)
    ok, _, _, d = until(lambda x: all(N(x, c + '/State') == 0 for c in ALL), 60, 1.0)
    if not ok:
        raise RuntimeError('stage: not every charger free: %s' % [d[c + '/State'] for c in ALL])
    setv('Set/I_Set', float(i_set))
    if mode is not None:
        setv('Test/Bldg_Mode', float(mode))
    if src is not None:
        setv('Price/Price_Src', float(src))
    if classes:
        for c in CFG['chargers']:
            setv(c['id'] + '/Class', float(c['class']))
    r.note('stage B: I_Set %g A, Bldg_Mode %s, Price_Src %s, classes %s' % (
        i_set, mode if mode is not None else 0, src if src is not None else 0,
        'of chargers.json' if classes else 'bench (CH01..CH03 class 2)'))


def keysb(*more):
    return ['Clock/Week_Hour', 'IO/Main_kW', 'Model/Main_True_L1', 'Model/Main_True_L2', 'Model/Main_True_L3'] + list(more)


# ------------------------------------------------------------------------------------------------ T9
def t9_body(r):
    """TF 60, about 28 bench minutes (24 model hours = 24 min, stage and log read 4 min). Seen on the station
    (results-T9.txt, 30 bench min, 237 reads): the 38 Programs at TF 60 held the phase sums (highest main 235.75 A,
    longest run above I_set + 1 A 23 s); EvseModel's clock-driven cars arrived and left on time (CH01 06:00:05 -
    10:00:11); the session log read by BQL as strings with " | " gave all 10 lines."""
    stage_b(r, mode=1, src=1)
    jump(0.0)
    reload_prices()
    for c, car in CARS.items():
        if car['kwh'] > 0:
            setv(c + '/Departure_h', float(car['dep_h']))
            setv(c + '/Req_kWh', float(car['kwh']))
        setv(c + '/Budget/PV_Mode', float(car['pv_mode']))
    n0 = N(snap(), 'Sched/Log_Count')                 # this run's session lines are the ones after n0
    setv('Test/Arrivals', True)
    arm()
    d = snap()
    r.note('Mon 00:00 (%s), weekday profile + PV, profile prices (%s), cars of site.json on the clock (arrival / '
           'departure / kWh: %s)' % (d['Clock/Time_Text'], d['Price/Price_Text'],
                                      ', '.join('%s %g-%g %g kWh %dph' % (c, x['arr_h'], x['dep_h'], x['kwh'], x['phases'])
                                                for c, x in CARS.items())))
    set_tf(60.0)
    for h in range(1, 25):
        d = until_wh(float(h) + 0.02, 60.0, 5.0)
        r.note('%s: charging %d, main L1 %s A (A_L1 %s), main %s kW, PV %s kW, EV %s kW, ladder shed %s, signal %s, at '
               'risk %s' % (d['Clock/Time_Text'], sum(1 for c in ALL if N(d, c + '/State') == 2), d['Model/Main_True_L1'],
                            d['Status/A_L1'], d['IO/Main_kW'], d['ModelB/PV_kW'], d['ModelB/EV_kW'], d['Peak/N_Shed'],
                            d['Price/Signal_Text'], d['Sched/N_At_Risk']))
    set_tf(1.0)
    d = snap()
    step = 6.0
    r.check('phase sums hold as in test 3', 'a weekday of 12 cars, I_set %g A' % I_SITE,
            'Monitor (every tick, armed the whole day): main never above the fuse (%g A), and no run above I_set + %g A '
            'longer than 10 s + four model steps at TF 60 (%g s: the load management reacts in ticks, a 20 s lift pulse '
            'is a third of a bench second here)' % (CFG['grid']['fuse_a'], T.TOL_A, 4 * step),
            N(d, 'Test/Max_Main') <= CFG['grid']['fuse_a'] and N(d, 'Test/Run_Max_S') <= 10.0 + 4 * step,
            'Max_Main %s A, Max_Over %s A, %s s above in all, longest run %s s' % (
                d['Test/Max_Main'], d['Test/Max_Over'], d['Test/Over_S'], d['Test/Run_Max_S']))
    n1 = N(d, 'Sched/Log_Count')
    lines = log_lines(n1 - n0)
    want = [c for c, x in CARS.items() if x['kwh'] > 0]
    kw = {1: float(SITE['ev']['kw_1ph']), 3: float(SITE['ev']['kw_3ph'])}

    def feasible(x):                # physically: requested kWh <= hours plugged x its phase power x 0.9
        return x['kwh'] <= (x['dep_h'] - x['arr_h']) * kw[1 if x['phases'] == 1 else 3] * 0.9
    feas = [c for c in want if feasible(CARS[c])]
    got, missing, feas_bad, risk = {}, [], [], []
    for c in want:
        ls = [x for x in lines if x.startswith(c + ' Mon ') and ' dep ' in x]
        if not ls:
            missing.append(c)
            continue
        got[c] = ls[0]
        met = ' dep met' in ls[0]
        if ' risk' in ls[0]:
            risk.append('%s %s' % (c, 'met' if met else 'MISSED'))
        if c in feas and not met:
            feas_bad.append(c)
    r.check('every feasible departure met', 'as above, the session log at the end (only the %d lines this run wrote)'
            % len(lines),
            'every car with a departure and kWh has a line of this run starting on Mon; every car whose departure is '
            'physically feasible (kWh <= (dep - arr) h x %g kW three-phase / %g kW single-phase x 0.9: %s) says '
            '"dep met", whether or not the scheduler called it at risk; at least one feasible car' % (
                kw[3], kw[1], ', '.join(feas)),
            not missing and not feas_bad and len(feas) >= 1,
            'lines %d, missing %s, feasible not met %s, at risk %s; %s' % (
                len(got), missing, feas_bad, risk, ' || '.join(got[c] for c in sorted(got))))
    r.note('scheduler log: %s; peak log: %s' % (d['Sched/Sched_Log'][:400], d['Peak/Peak_Log'][:200]))


# ------------------------------------------------------------------------------------------------ T10
def plan_pairs(text):
    """"Tue 02:00 11.0 | Tue 03:00 11.0" -> [('Tue', 2, 11.0), ...]"""
    return [(a, int(b), float(c)) for a, b, c in re.findall(r'(\w{3}) (\d\d):00 (-?[0-9.]+)', text)]


def t10_body(r):
    """TF 1 for the plans, 60 to 01:55, 20 for the charging hours (02:00-05:00), 60 to the departure: about 22
    bench minutes. The arithmetic (the full prompt's profile, c/kWh): tomorrow 02:00 2.4, 03:00 2.2, 04:00 2.6 are the three
    cheapest hours before 07:00 (00:00 3.9, 01:00 3.1, 05:00 3.3, 06:00 7.0; tonight 18..23 all dearer). 22 kWh at
    11 kW = 2 h: 02:00 and 03:00. 30 kWh: 11 + 11 + 8 (04:00): 11 x 2.4 + 11 x 2.2 + 8 x 2.6 = 26.4 + 24.2 + 20.8 =
    71.4 c. Seen on the station (results-T10.txt): both plans exact, planned 71.40 c; the car stopped at 29.997 kWh
    (Stop_Lead_S 5 s + 1.5 model steps of lead; the charging hours run at TF 20, because offline at TF 60 the car
    overshot to 30.04 kWh); logged spot 71.8 c = 71.4 c + the 166 Wh phase probe from 23:00 (4.8 c) that 04:00
    (2.6 c) then did not need."""
    c = 'CH05'
    stage_b(r, i_set=CFG['grid']['i_set_a'], src=1)
    jump(17.98)
    reload_prices()
    setv(c + '/Departure_h', 31.0)
    setv(c + '/Req_kWh', 22.0)
    until_wh(18.0005, 1.0, 1.0)
    setv('Test/%s_Plug' % c, True)
    ok, _, _, d = until(lambda x: S(x, c + '/Budget/Plan_Text').startswith('Tue'), 15, 1.0)
    pairs = plan_pairs(d[c + '/Budget/Plan_Text'])
    r.check('22 kWh: tomorrow 02:00..04:00', '%s plugged Mon 18:00, Departure_h 31 (Tue 07:00), Req_kWh 22, SOC 20 %%, '
            'profile prices' % c, 'Plan_Text = Tue 02:00 11.0 | Tue 03:00 11.0 within 15 s; Cap_Sched 0 (waits)',
            ok and pairs == [('Tue', 2, 11.0), ('Tue', 3, 11.0)] and N(d, c + '/Budget/Cap_Sched') == 0,
            'Plan_Text "%s", Cap_Sched %s, Cap_Text %s' % (d[c + '/Budget/Plan_Text'], d[c + '/Budget/Cap_Sched'],
                                                          d[c + '/Budget/Cap_Text']))
    setv('Test/%s_Plug' % c, False)
    until(lambda x: N(x, c + '/State') == 0, 15, 1.0)
    setv(c + '/Req_kWh', 30.0)
    time.sleep(2)
    setv('Test/%s_Plug' % c, True)
    ok, _, _, d = until(lambda x: '04:00' in S(x, c + '/Budget/Plan_Text'), 15, 1.0)
    pairs = plan_pairs(d[c + '/Budget/Plan_Text'])
    price = {('Tue', h): TOMORROW[h] for h in range(24)}
    price.update({('Mon', h): TODAY[h] for h in range(24)})
    cost = sum(k * price[(dn, h)] for dn, h, k in pairs)
    r.check('30 kWh: 02:00..04:00 full plus 8 kWh in 04:00..05:00, planned spot cost 71.4 c',
            'unplugged, Req_kWh 30, plugged again (Mon 18:00)',
            'Plan_Text = Tue 02:00 11.0 | Tue 03:00 11.0 | Tue 04:00 8.0; its cost at the profile prices = 71.4 c '
            '(rounded to 0.1 c)', pairs == [('Tue', 2, 11.0), ('Tue', 3, 11.0), ('Tue', 4, 8.0)] and round(cost, 1) == 71.4,
            'Plan_Text "%s": %.2f c' % (d[c + '/Budget/Plan_Text'], cost))
    set_tf(60.0)
    d = until_wh(24 + 1 + 55 / 60.0, 60.0, 5.0)
    early = N(d, c + '/Session_Wh')
    set_tf(20.0)
    for h in (3, 4, 5):
        d = until_wh(24 + h + 0.005, 20.0, 5.0)
        r.note('%s: Session_Wh %s, Sess_Spot_c %s, offer %s, Cap_Text %s' % (
            d['Clock/Time_Text'], d[c + '/Session_Wh'], d[c + '/Budget/Sess_Spot_c'], d[c + '/Offer_Out'],
            d[c + '/Budget/Cap_Text']))
    set_tf(60.0)
    d = until_wh(31.01, 60.0, 5.0)
    set_tf(1.0)
    n0 = N(snap(), 'Sched/Log_Count')          # the first plug's line ("CH05 Mon 18... dep MISSED") is newest now
    setv('Test/%s_Plug' % c, False)
    ok, _, _, d = until(lambda x: N(x, 'Sched/Log_Count') >= n0 + 1, 20, 1.0)
    ok = ok and S(d, 'Sched/Log_Newest').startswith(c + ' Mon 18')
    line = d['Sched/Log_Newest']
    m = re.search(r'kWh ([0-9.]+) spot (-?[0-9.]+) c', line)
    kwh = float(m.group(1)) if m else float('nan')
    spot = m.group(2) if m else '?'
    r.check('logged: 30 kWh, spot cost 71.4 c, departure met', 'TF 60 to 01:55, TF 20 to 05:00, TF 60 to 07:00, unplugged',
            'before 01:55 at most the phase probe (<= 300 Wh: phases not known yet, a single-phase car could not reach '
            '30 kWh from 23:00, so it charges until its phases are learnt); the log line: kWh within 30.000 +- 0.050, '
            'spot = 71.4 c + probe kWh x (23:00 price 4.8 - 04:00 price 2.6) within 0.15 c (the log rounds to 0.1 c), '
            '"dep met"',
            ok and early <= 300 and abs(kwh - 30.0) <= 0.05 and spot != '?'
            and abs(float(spot) - (71.4 + early / 1000.0 * (4.8 - 2.6))) <= 0.15 and ' dep met' in line,
            'Session_Wh at 01:55 %s; log "%s"' % (early, line))


# ------------------------------------------------------------------------------------------------ T11
def t11_body(r):
    """TF 1, about 3 bench minutes. 40 kWh in 3 h at 11 kW (33 kWh at most) is not feasible. The
    scheduler replans in the tick of the plug-in (it reads the charger's Plugged point, not ChargerCore): on the
    station "AT RISK" was there in the first read after the plug-in (results-T11.txt)."""
    c = 'CH06'
    stage_b(r, i_set=CFG['grid']['i_set_a'], src=1)
    jump(10.0)
    reload_prices()
    setv(c + '/Departure_h', 13.0)
    setv(c + '/Req_kWh', 40.0)
    sm = stim(lambda: setv('Test/%s_Plug' % c, True))
    risk = lambda x: B(x, c + '/Budget/At_Risk')  # noqa: E731
    ok, h, d = trace(risk, 15, 0.3)
    h = [sm[4]] + h                              # the read right after the write counts as the first one
    e = event(h, risk)
    lo, hi = delay(sm, e)
    # one cycle: the EvseModel tick and the Scheduler tick (0.5 s each at TF 1) + 1 s for whole-second Model_S. The
    # bound is "no read taken more than one cycle after the write without it" (lo), so the gap between two reads
    # (about 1.5-2.5 s) does not count against the station; hi is only shown.
    cyc = 2.0
    late = [M(x) - sm[1] for x in h if not risk(x) and M(x) - sm[1] > cyc]
    r.check('"at risk" within one cycle', '%s plugged Mon 10:00, Departure_h 13 (3 h), Req_kWh 40 (33 kWh possible)' % c,
            'At_Risk true and Cap_Sched 16; no read more than %g model s after the write (one cycle: the charger and '
            'scheduler ticks of 0.5 s, + 1 s Model_S resolution) still without At_Risk' % cyc,
            ok and e[0] is not None and not late and N(d, c + '/Budget/Cap_Sched') == 16,
            'At_Risk after %.0f..%.0f s (read gap %.0f s); reads without it later than %g s: %s; Plan_Text "%s"; '
            'Cap_Sched %s' % (lo, hi, hi - lo, cyc, late, d[c + '/Budget/Plan_Text'], d[c + '/Budget/Cap_Sched']))
    ok, _, _, d = until(lambda x: N(x, c + '/State') == 2 and N(x, c + '/Offer_Out') >= 6, 90, 1.0)
    r.check('charges at once', 'as above', 'state 2 (charging) with an offer >= 6 A within 90 s (the stage A start)',
            ok, 'state %s, offer %s, Cap_Text %s' % (d[c + '/State'], d[c + '/Offer_Out'], d[c + '/Budget/Cap_Text']))


# ------------------------------------------------------------------------------------------------ T12
def t12_body(r):
    """TF 10, about 10 bench minutes (one clock hour = 6 min, stage 2 min, the next hour's start 1 min). Stage: no
    PV, building 11 kW + EV (CH11, class 3, 16 A = 11 kW; prices not valid: EV at once) + hot water 2 x 9 kW
    (forced on) + heating 3 x 15 kW = 85 kW; +30 kW at minute 10 (115 kW), back at minute 40. Seen on the station
    (results-T12.txt, model s): step at 1457, S1 shed at 1529, S3 at 1589, S3 back at 2879, S1 back at 3381; the
    hour 87.85 kWh. The full prompt's restore rule may give a stage back BEFORE minute 40 when the hour's forecast
    allows it: judged is the order, not the minute."""
    stage_b(r)
    setv('Test/Bldg_Mode', 2.0)
    setv('Test/PV_kWp', 0.0)
    setv('Test/Bldg_kW', 11.0)
    setv('Test/Heat_Dem', True)
    emerg('Loads/HW1_Cmd', True)
    emerg('Loads/HW2_Cmd', True)
    setv('Peak/Limit_kW', 100.0)
    setv('Test/Price_Invalid', True)   # defined: no valid prices -> CH11 (class 3, no departure) charges at once
    d = jump(9.97)
    t0 = M(d)                          # Peak_Log is never cleared: only this test's entries (model s >= t0) count
    setv('Test/CH11_Plug', True)
    ok, _, _, d = until(lambda x: N(x, 'CH11/Offer_Out') == 16, 120, 2.0)
    if not ok:
        raise RuntimeError('stage: CH11 not at 16 A in 120 s (offer %s, Cap_Sched %s, Cap_Text %s)' % (
            d['CH11/Offer_Out'], d['CH11/Budget/Cap_Sched'], d['CH11/Budget/Cap_Text']))
    d = until_wh(10.0005, 1.0, 1.0)
    r.note('Mon 10:00: main %s kW, CH11 offer %s A, HW1/HW2 %s/%s, heaters %s/%s/%s' % (
        d['IO/Main_kW'], d['CH11/Offer_Out'], d['Loads/HW1_Out'], d['Loads/HW2_Out'], d['Loads/HEAT1_Out'],
        d['Loads/HEAT2_Out'], d['Loads/HEAT3_Out']))
    set_tf(10.0)
    until_wh(10 + 10 / 60.0, 10.0, 3.0)
    sm = stim(lambda: setv('Test/Bldg_Step_kW', 30.0))
    t_step = sm[1]                     # the read after the write: "not before 60 s" judged from there
    d = until_wh(10 + 40 / 60.0, 10.0, 3.0)
    r.note('minute 40: %s' % d['Peak/Peak_Log'])
    setv('Test/Bldg_Step_kW', 0.0)
    d = until_wh(11.02, 10.0, 3.0)
    set_tf(1.0)
    log = [x for x in peak_log(d['Peak/Peak_Log']) if x[2] >= t0]
    sheds = [(s, t) for s, k, t in log if k == '+']
    rest = [(s, t) for s, k, t in log if k in '-x']
    order = [s['id'] for s in LADDER]
    ids_shed = [s for s, _ in sheds]
    r.check('stages shed in order', 'Bldg_Step_kW 0 -> 30 at minute 10 (85 -> 115 kW), limit 100 kW',
            'at least two stages shed; in ladder order (%s, a stage with nothing to shed skipped); the first not before '
            '60 model s after the step (shed after 60 s over limit - 2 %%)' % ', '.join(order),
            len(sheds) >= 2 and ids_shed == sorted(ids_shed, key=order.index) and sheds[0][1] - t_step >= 55,
            'this test\'s entries (model s >= %.0f) %s; step at model s %.0f; whole log "%s"' % (
                t0, log, t_step, d['Peak/Peak_Log']))
    ep = N(d, 'Peak/E_Prev_kWh')
    r.check('clock-hour energy <= 100.0 kWh', 'as above, the hour Mon 10:00-11:00',
            'Peak/E_Prev_kWh (the closed hour, read at 11:01) <= 100.0', ep <= 100.0, 'E_Prev_kWh %s' % d['Peak/E_Prev_kWh'])
    ids_rest = [s for s, _ in rest]
    lim = {s['id']: s for s in LADDER}
    times_ok = all(tr - ts >= lim[s]['min_off_s'] - 1 and (lim[s]['max_off_s'] == 0 or tr - ts <= lim[s]['max_off_s'] + 2)
                   for s, ts in sheds for s2, tr in rest if s2 == s)
    re_shed = [s for s, k, t in log if k == '+' and any(s2 == s and t > tr and t - tr < lim[s]['min_on_s'] for s2, tr in rest)]
    r.check('restored in reverse, min / max times kept', 'the load back at minute 40',
            'every shed stage restored by 11:01, in the reverse order of shedding; off time >= min off and <= max off '
            '(+2 s); no stage shed again inside its min on time; Alm_Peak false',
            sorted(ids_rest) == sorted(ids_shed) and ids_rest == list(reversed(ids_shed)) and times_ok and not re_shed
            and not B(d, 'Alarms/Alm_Peak') and N(d, 'Peak/N_Shed') == 0,
            'restores %s, sheds %s, times ok %s, re-shed inside min on %s, N_Shed %s' % (
                rest, sheds, times_ok, re_shed, d['Peak/N_Shed']))


# ------------------------------------------------------------------------------------------------ T13
def t13_body(r):
    """TF 5, about 5 bench minutes. Bench I_set 150 A, building 110 A (72 kW at cos phi 0.95), CH05 at 16 A
    (83 kW). Limit 70 kW: S1 has nothing (no class-3 car), S2 sheds (EV to 6 A: 76 kW), S3 (hot water, if its
    thermostat calls) sheds without effect in Bldg_Mode 0, then nothing is left: alarm. Then the fuse tight
    (building 143.5 A: 6.5 A left, the fuse share 6 A) and the limit 150 kW: the stages come back, Cap_Peak 16, the
    offer stays at the fuse share. Assumes: the alarm's 60 s start grace is over (the station has run 60 s)."""
    c = 'CH05'
    stage_b(r, i_set=CFG['grid']['i_set_a'])
    jump(10.1)     # Mon 10:06: the peak ladder decides nothing in the last 2 min of the hour; the test needs ~25 model min
    setv('Test/%s_Plug' % c, True)
    ok, _, _, d = until(lambda x: N(x, c + '/Offer_Out') == 16, 150, 2.0)
    if not ok:
        raise RuntimeError('stage: %s not at 16 A (%s)' % (c, d[c + '/Offer_Out']))
    set_tf(5.0)
    arm()
    sm = stim(lambda: setv('Peak/Limit_kW', 70.0))
    never = [x['id'] for x in SITE['never_shed']]
    ok, h, d = trace(lambda x: B(x, 'Alarms/Alm_Peak'), 150, 1.0)
    e = event(h, lambda x: B(x, 'Alarms/Alm_Peak'))
    lo, hi = delay(sm, e)
    safe = all(B(x, 'Loads/%s_Out' % n) for x in h for n in never)
    r.check('ladder exhausted: alarm, safety loads on', 'Peak/Limit_kW 120 -> 70 with 83 kW',
            'Alm_Peak true within 300 model s (60 s per stage shed + 60 s); in every read every never-shed load '
            '(%s) Out true; %s at 6 A (stage 2)' % (', '.join(never), c),
            ok and e[0] is not None and hi <= 300 and safe and N(d, c + '/Offer_Out') == 6,
            'alarm after %.0f..%.0f model s; peak log "%s"; safety loads %s; offer %s' % (
                lo, hi, d['Peak/Peak_Log'], [d['Loads/%s_Out' % n] for n in never], d[c + '/Offer_Out']))
    setv('Test/Bldg_A', 143.5)
    until(lambda x: N(x, 'Status/A_L1') <= 8, 60, 1.0)
    arm()
    setv('Peak/Limit_kW', 150.0)
    ok, h, d = trace(lambda x: N(x, 'Peak/N_Shed') == 0 and N(x, c + '/Budget/Cap_Peak') == 16, 200, 1.0)
    ok2, n, d2 = hold(lambda x: N(x, c + '/Offer_Out') <= 6, 30, 1.0)
    mx = max([N(x, c + '/Offer_Out') for x in h] + [N(d2, c + '/Offer_Out')])
    r.check('fuse budget tight: a peak restore adds no EV current', 'Test/Bldg_A 110 -> 143.5 A (A = 6.5 A), then '
            'Peak/Limit_kW 70 -> 150',
            'every stage back and Cap_Peak 16 within 200 s; in every read then and for 30 s after: Offer_Out <= 6 A '
            '(the fuse share), Cap_Text FUSE at the end; Monitor main - I_set <= %.1f A' % T.TOL_A,
            ok and ok2 and mx <= 6 and S(d2, c + '/Budget/Cap_Text') == 'FUSE' and N(d2, 'Test/Max_Over') <= T.TOL_A,
            'highest offer %s A; Cap_Peak %s, Cap_Text %s, A_L1 %s, Max_Over %s, peak log "%s"' % (
                mx, d2[c + '/Budget/Cap_Peak'], d2[c + '/Budget/Cap_Text'], d2['Status/A_L1'], d2['Test/Max_Over'],
                d2['Peak/Peak_Log']))


# ------------------------------------------------------------------------------------------------ T14
def t14_body(r):
    """TF 5, about 12 bench minutes (60 model min). Noon, clear sky (PV 51 kW), building 30 kW (Bldg_Mode 2), hot
    water forced off: 21 kW surplus. CH07 surplus only (PV_Mode 1), then CH08 blend (PV_Mode 2). Seen offline:
    charging 330 s after the plug, stopped 630 s after the cloud, import 0.3 %, blend 6 A at cloud 0.9."""
    stage_b(r, mode=2)
    setv('Test/Bldg_kW', 30.0)
    emerg('Loads/HW1_Cmd', False)
    emerg('Loads/HW2_Cmd', False)
    jump(11.5)
    setv('CH07/Budget/PV_Mode', 1.0)
    time.sleep(10)
    set_tf(5.0)
    arm()
    sm = stim(lambda: setv('Test/CH07_Plug', True))
    on = lambda x: N(x, 'CH07/Offer_Out') >= 6  # noqa: E731
    ok, h, d = trace(on, 120, 1.0)
    e = event(h, on)
    lo, hi = delay(sm, e)
    r.check('charging starts after 5 min of surplus', 'CH07 (PV_Mode 1) plugged at noon, surplus %s kW' % d['PV/Surplus_kW'],
            'Offer_Out >= 6 A: still none at 240 model s or later (lo: the delay exists; a read takes up to 45 model s at '
            'TF 5) and by 300 s + 90 s (hi: the start timer, the 6 A restart, reads)', ok and e[0] is not None and lo >= 240 and hi <= 390, 'after %.0f..%.0f model s' % (lo, hi))
    d = wait_model(15 * 60, 5.0, 3.0)
    r.note('15 min on surplus: offer %s, PV %s kW, main %s kW, EV import %s of %s Wh' % (
        d['CH07/Offer_Out'], d['ModelB/PV_kW'], d['IO/Main_kW'], d['ModelB/EV_Imp_Wh'], d['ModelB/EV_Wh']))
    sm = stim(lambda: setv('Test/Cloud', 0.9))
    low = lambda x: N(x, 'CH07/Budget/PV_State') == 3  # noqa: E731
    stop = lambda x: N(x, 'CH07/Budget/PV_State') == 1  # noqa: E731
    ok, h, d = trace(lambda x: stop(x), 200, 1.0)
    e1, e2 = event(h, low), event(h, stop)
    lo, hi = delay(sm, e2)
    r.check('cloud 0.9: stops after 10 min', 'Test/Cloud 0 -> 0.9 (filtered 30 s)',
            'PV_State 3 (surplus low, no current) first, then 1 (stopped, waiting for surplus) with lo >= 540 s (reads up to 45 model s apart) and hi '
            '<= 600 + 120 s (the cloud filter, the stop timer)', ok and e1[0] is not None and lo >= 540 and hi <= 720,
            'low at read %s, stopped after %.0f..%.0f model s' % (e1[0], lo, hi))
    imp, ev = N(d, 'ModelB/EV_Imp_Wh'), N(d, 'ModelB/EV_Wh')
    r.check('without blend: EV grid import <= 2 % of EV energy', 'the whole surplus-only part',
            'ModelB/EV_Imp_Wh (EV energy covered by import, armed at the plug) <= 2 % of ModelB/EV_Wh, and EV_Wh >= '
            '1000 Wh (so it cannot pass on nothing)', ev >= 1000 and imp <= 0.02 * ev,
            '%s Wh of %s Wh (%.2f %%)' % (imp, ev, 100.0 * imp / ev if ev else float('nan')))
    setv('Test/CH07_Plug', False)
    setv('Test/Cloud', 0.0)
    setv('CH08/Budget/PV_Mode', 2.0)
    setv('Test/CH08_Plug', True)
    d = wait_model(600, 5.0, 3.0)
    r.note('CH08 blend, clear: offer %s, Cap_PV %s, surplus %s kW' % (d['CH08/Offer_Out'], d['CH08/Budget/Cap_PV'],
                                                                      d['PV/Surplus_kW']))
    setv('Test/Cloud', 0.9)
    d = wait_model(120, 5.0, 3.0)
    okh, n, d = hold(lambda x: N(x, 'CH08/Offer_Out') == 6 and N(x, 'CH08/State') == 2, 120, 3.0)
    r.check('blend holds 6 A', 'CH08 PV_Mode 2 at clear sky 10 min, then cloud 0.9',
            'from 120 model s after the cloud, for 120 real s (600 model s): Offer_Out 6 A and charging in every read',
            okh, '%d reads; offer %s, Cap_PV %s, surplus %s kW, main %s kW' % (
                n, d['CH08/Offer_Out'], d['CH08/Budget/Cap_PV'], d['PV/Surplus_kW'], d['IO/Main_kW']))


# ------------------------------------------------------------------------------------------------ T15
def t15_body(r):
    """TF 1, about 6 bench minutes. Profile prices (Price_Src 1); Test/Price_Invalid stands for an array that is
    not valid (the bridge path itself: offline scenario s15, JSON written into Price/Json_*). Assumes: the alarm's
    60 s start grace is over; Alm_Tomorrow (class C) after its grace too."""
    c = 'CH05'
    stage_b(r, i_set=CFG['grid']['i_set_a'], src=1)
    jump(18.0)
    reload_prices()
    setv(c + '/Departure_h', 31.0)
    setv(c + '/Req_kWh', 22.0)
    setv('Test/%s_Plug' % c, True)
    ok, _, _, d = until(lambda x: S(x, c + '/Budget/Plan_Text').startswith('Tue 02:00'), 15, 1.0)
    plan0 = d[c + '/Budget/Plan_Text']
    r.note('planned: "%s", Cap_Sched %s, signal %s' % (plan0, d[c + '/Budget/Cap_Sched'], d['Price/Signal_Text']))
    sm = stim(lambda: setv('Test/Price_Invalid', True))
    cond = lambda x: B(x, 'Alarms/Alm_Price') and S(x, 'Price/Signal_Text') == 'NORMAL' and N(x, c + '/Budget/Cap_Sched') == 16  # noqa: E731
    ok, h, d = trace(cond, 15, 0.5)
    e = event(h, cond)
    lo, hi = delay(sm, e)
    r.check('not valid: alarm, normal, at once', 'Test/Price_Invalid false -> true (%s planned for Tue 02:00)' % c,
            'Alm_Price true, Signal_Text NORMAL, Cap_Sched 16 with hi <= 5 model s, or already at the first read after the '
            'write (lo nan: the read itself took longer than 5 s)', ok and e[0] is not None and (hi <= 5 or lo != lo),
            'after %.0f..%.0f s; Price_Text "%s", HW_Set %s' % (lo, hi, d['Price/Price_Text'], d['Price/HW_Set_C']))
    ok, _, _, d = until(lambda x: N(x, c + '/State') == 2, 90, 1.0)
    r.check('EV charges at once', 'as above', 'state 2 (charging) within 90 s', ok,
            'state %s, offer %s' % (d[c + '/State'], d[c + '/Offer_Out']))
    setv('Test/Price_Invalid', False)
    ok, _, _, d = until(lambda x: N(x, c + '/Budget/Cap_Sched') == 0 and not B(x, 'Alarms/Alm_Price'), 10, 0.5)
    ok2, _, _, d2 = until(lambda x: N(x, c + '/Offer_Out') == 0, 20, 1.0)
    p0, p1 = plan_pairs(plan0), plan_pairs(d[c + '/Budget/Plan_Text'])
    r.check('a valid array restores the plan', 'Test/Price_Invalid true -> false',
            'within 10 s Cap_Sched 0 and Alm_Price false; the plan in the same hours as before (the kWh less what was '
            'charged meanwhile); Offer_Out 0 within 20 s', ok and ok2 and [x[:2] for x in p0] == [x[:2] for x in p1],
            'Plan_Text "%s" (before "%s"), offer %s' % (d[c + '/Budget/Plan_Text'], plan0, d2[c + '/Offer_Out']))
    setv('Test/%s_Plug' % c, False)
    setv('Test/Tomorrow_Ok', False)
    jump(17.95)
    setv('Test/%s_Plug' % c, True)
    time.sleep(5)
    d0 = snap()
    d = until_wh(18.0 + 75 / 3600.0, 1.0, 2.0)
    r.check("tomorrow missing at 18:00: alarm, at once", 'Test/Tomorrow_Ok false, the clock at 17:57, %s plugged' % c,
            'before 18:00 Alm_Tomorrow false; 75 s after 18:00 Alm_Tomorrow true, Plan_Ok false, Signal NORMAL, '
            'Cap_Sched 16', not B(d0, 'Alarms/Alm_Tomorrow') and B(d, 'Alarms/Alm_Tomorrow') and not B(d, 'Price/Plan_Ok')
            and S(d, 'Price/Signal_Text') == 'NORMAL' and N(d, c + '/Budget/Cap_Sched') == 16,
            'before: alarm %s, plan "%s"; after: alarm %s, Plan_Ok %s, signal %s, Cap_Sched %s' % (
                d0['Alarms/Alm_Tomorrow'], d0[c + '/Budget/Plan_Text'], d['Alarms/Alm_Tomorrow'], d['Price/Plan_Ok'],
                d['Price/Signal_Text'], d[c + '/Budget/Cap_Sched']))


# ------------------------------------------------------------------------------------------------ T16
def t16_body(r):
    """TF 120, about 17 bench minutes (a model day = 12 min). Weekday profile + PV, no cars.
    Clean day: the clock jumps to Sun 23:58:48 and crosses midnight by itself, so Metering's day (dy_, cd) and the
    model's unmetered day (unmD) both start at Mon 00:00 (a jump inside Monday would not reset them).
    HVAC wrap, injected the clean way: at TF 120 to about 05:42, then TF 1 and a jump to 05:57 (skipped time is
    skipped by the model and the meters alike); the replacement entered first (old = the reading now, new start =
    maximum - 4 kWh), then the register jumps (hour 05). At 18..36 kW (night HVAC + hot water) it rolls over 6..13
    model min later, in hour 06: the swap's lost tick (12 s of HVAC power) stays out of the judged hour. Swap and
    roll-over times come from the Metering log's own "@model s" stamps, turned into week hours in one read.
    LIGHT: swapped at noon (register -> 1000 Wh), no replacement: alarm, hour flagged, and the total does not move
    while held; then the replacement (old final from the model, new start 1000) books the missing energy.
    The day: sub-meters + the model's unmetered energy against consumption (import - export + PV), all booked.
    A model step at TF 120 is 12 s: an hour's boundary is judged to one step (12 s x the meter's power), within
    0.5 %. Uses OneShot `fire` by nweb invoke and Program slots read by BQL (as keep.py)."""
    stage_b(r, mode=1, src=1)
    jump(167.98)
    set_tf(10.0)
    ok, _, _, d = until(lambda x: wh(x) < 1.0, 60, 1.0)
    set_tf(1.0)
    if not ok:
        raise RuntimeError('stage: the clock did not pass Sun -> Mon midnight (%s)' % d['Clock/Time_Text'])
    reload_prices()
    d = snap()
    t_start = M(d)
    r.note('clean day: Sun 23:58:48 -> %s (Metering and the model start the day at Mon 00:00)' % d['Clock/Time_Text'])
    set_tf(120.0)
    d = until_wh(5.2, 120.0, 1.0)          # a slow read at TF 120 is up to 16 model min: slow down before 05:57
    set_tf(10.0)
    d = until_wh(5.75, 10.0, 1.0)
    set_tf(1.0)
    d = snap()
    if wh(d) >= 5.95:
        raise RuntimeError('stage: overshot 05:57 at TF 120 (%s)' % d['Clock/Time_Text'])
    d = jump(5.95)
    new = float(MAXWH['HVAC'] - 4000)
    reg = N(d, 'Meters/HVAC_Reg')
    setv('Meters/HVAC_Repl_Old', reg)
    setv('Meters/HVAC_Repl_New', new)
    invoke('Meters/HVAC_Repl_Apply', 'fire')
    time.sleep(2.5)
    setv('Test/Reg_Set_Meter', float(MTR.index('HVAC') + 1))
    setv('Test/Reg_Set_Wh', new)
    setv('Test/Reg_Set', True)
    time.sleep(1.5)
    setv('Test/Reg_Set', False)
    d = snap()
    r.note('%s HVAC: replacement entered (old %s, new %d), register set to %d' % (d['Clock/Time_Text'], reg, new, new))
    set_tf(120.0)
    ok, _, _, d = until(lambda x: meter_log(x, 'HVAC roll-over', t_start), 120, 1.0)
    if not ok:
        raise RuntimeError('HVAC register did not roll over (register %s, log "%s")' % (
            d['Meters/HVAC_Reg'], d['Meters/Meter_Log'][-200:]))
    sw = meter_log(d, 'HVAC new meter (armed replacement)', t_start)
    tw = meter_log(d, 'HVAC roll-over', t_start)[0]
    wrap_wh = wh_at(d, tw)
    swap_wh = wh_at(d, sw[0]) if sw else float('nan')
    wrap_h = int(wrap_wh)
    d = until_wh(wrap_h + 1 + 0.01, 120.0, 1.0)
    pm = pslots('Meters/Metering', ['ph_HVAC', 'fp_HVAC'])
    pt = pslots('ModelB/SiteModel', ['tp_HVAC'])
    bk, tr = pnum(pm['ph_HVAC']), pnum(pt['tp_HVAC'])
    r.check('an injected register wrap books the right hourly delta', 'HVAC register near its maximum (replacement '
            'armed, register jumped at week hour %.3f), rolled over at week hour %.3f (Metering log stamps)' % (
                swap_wh, wrap_wh),
            'the swap booked by the armed replacement in an EARLIER hour than the roll-over; Metering ph_HVAC (the '
            'roll-over hour, booked) within 0.5 %% of the model\'s true HVAC energy of that hour; the hour not flagged',
            bool(sw) and int(swap_wh) < wrap_h and tr > 0 and abs(bk - tr) <= 0.005 * tr
            and pm['fp_HVAC'].lower() == 'false',
            'hour %02d:00: booked %.0f Wh, model %.0f Wh (%.3f %%), flag %s; log "%s"' % (
                wrap_h % 24, bk, tr, 100.0 * (bk - tr) / tr if tr else float('nan'), pm['fp_HVAC'],
                d['Meters/Meter_Log'][-200:]))
    d = until_wh(12.0, 120.0, 1.0)
    t0 = pnum(pslots('Meters/Metering', ['tot_LIGHT'])['tot_LIGHT'])
    setv('Test/Reg_Set_Meter', float(MTR.index('LIGHT') + 1))
    setv('Test/Reg_Set_Wh', 1000.0)
    setv('Test/Reg_Set', True)
    time.sleep(1.5)
    setv('Test/Reg_Set', False)
    ok, _, _, d = until(lambda x: B(x, 'Meters/LIGHT_Alm'), 30, 1.0)
    p0 = pslots('Meters/Metering', ['tot_LIGHT'])
    d0 = snap()
    time.sleep(10)                                 # 20 model min at TF 120: 25 kW of lighting would be ~8 kWh
    pm = pslots('Meters/Metering', ['tot_LIGHT', 'hr_LIGHT', 'fl_LIGHT'])
    d1 = snap()
    ta, t1 = pnum(p0['tot_LIGHT']), pnum(pm['tot_LIGHT'])
    r.check('an injected meter swap books nothing negative', 'LIGHT register 1000 Wh at 12:00 (swap), no replacement',
            'Meters/LIGHT_Alm true within 30 s; the LIGHT total at the alarm not lower than before the swap, and '
            'unchanged while held (%.0f model s between the two reads); this hour >= 0 and flagged; alarm still on' % (
                M(d1) - M(d0)),
            ok and t0 <= ta and t1 == ta and pnum(pm['hr_LIGHT']) >= 0 and pm['fl_LIGHT'].lower() == 'true'
            and B(d1, 'Meters/LIGHT_Alm'),
            'alarm %s; total before the swap %.0f, at the alarm %.0f, %.0f model s later %.0f Wh; hour %s Wh, flag %s' % (
                ok, t0, ta, M(d1) - M(d0), t1, pm['hr_LIGHT'], pm['fl_LIGHT']))
    old = N(snap(), 'ModelB/Reg_Old_Final')
    setv('Meters/LIGHT_Repl_Old', old)
    setv('Meters/LIGHT_Repl_New', 1000.0)
    invoke('Meters/LIGHT_Repl_Apply', 'fire')
    ok, _, _, d = until(lambda x: not B(x, 'Meters/LIGHT_Alm'), 30, 1.0)
    r.note('replacement entered: old %.0f, new 1000: alarm cleared %s; log "%s"' % (old, ok, d['Meters/Meter_Log'][-200:]))
    d = until_wh(24.02, 120.0, 1.0)
    set_tf(1.0)
    subs = [m['id'] for m in SITE['meters'] if m['kind'] == 'sub']
    pm = pslots('Meters/Metering', ['pd_' + m for m in subs] + ['cpd'])
    unm = pnum(pslots('ModelB/SiteModel', ['tupd'])['tupd'])
    sub = sum(pnum(pm['pd_' + m]) for m in subs)
    cons = pnum(pm['cpd'])
    r.check('sub-meters + unmetered against consumption within 0.5 % per day', 'the model day Mon 00:00-24:00 (clean '
            'start; profile, PV, the wrap, the swap and its replacement; the minutes before 05:57 skipped by the jump)',
            '|sum of the sub-meters\' booked day + the model\'s unmetered energy - booked consumption (import - export + '
            'PV)| <= 0.5 % of the consumption; consumption > 100 kWh',
            cons > 100000 and abs(sub + unm - cons) <= 0.005 * cons,
            'sub-meters %.0f + unmetered %.0f = %.0f Wh against %.0f Wh (%.3f %%); %s' % (
                sub, unm, sub + unm, cons, 100.0 * (sub + unm - cons) / cons if cons else float('nan'),
                ', '.join('%s %s' % (m, pm['pd_' + m]) for m in subs)))


# ------------------------------------------------------------------------------------------------ verbs
def mk(name, title, asks, keys, body):
    return lambda: T.run_test(ResultB(name, title, asks, keys), body)


KEYS_CH = lambda *cs: [k for c in cs for k in ('%s/State' % c, '%s/Offer_Out' % c, '%s/Budget/Cap_Sched' % c,  # noqa: E731
                                                  '%s/Budget/Cap_Text' % c, '%s/Session_Wh' % c)]
VERBS = {
    't9': mk('T9', 'a weekday with 12 cars at warp 60', 'phase sums hold as in test 3, every feasible departure met',
             keysb('Status/A_L1', 'Status/A_L2', 'Status/A_L3', 'ModelB/PV_kW', 'ModelB/EV_kW', 'Peak/N_Shed',
                   'Sched/N_At_Risk') + ['%s/State' % c for c in ALL], t9_body),
    't10': mk('T10', 'cheapest hours by hand, CH05', 'start SOC 20 %, plug 18:00, depart 07:00: 22 kWh -> 02:00..04:00; '
              '30 kWh -> + 8 kWh in 04:00..05:00, spot cost 71.4 c; plan and logged cost exact',
              keysb('Price/Spot_Now_c', 'CH05/Budget/Sess_Spot_c') + KEYS_CH('CH05'), t10_body),
    't11': mk('T11', 'departure infeasible', '40 kWh in 3 h: "at risk" within one cycle, the car charges at once',
              keysb('CH06/Budget/At_Risk') + KEYS_CH('CH06'), t11_body),
    't12': mk('T12', 'peak limit 100 kW', 'EV, hot water, heating; 115 kW at minute 10: stages shed in order, hour <= '
              '100.0 kWh; load falls at minute 40: restored in reverse, min / max times kept',
              keysb('Peak/E_kWh', 'Peak/Fc_kW', 'Peak/N_Shed', 'Peak/Limit_Eff_kW') +
              ['Peak/Ladder/%s_State' % s['id'] for s in LADDER] + KEYS_CH('CH11'), t12_body),
    't13': mk('T13', 'interlock: ladder exhausted, fuse wins', 'ladder exhausted -> safety loads on, alarm; fuse budget '
              'tight -> a peak restore adds no EV current',
              keysb('Peak/Fc_kW', 'Peak/N_Shed', 'Alarms/Alm_Peak', 'Status/A_L1', 'CH05/Budget/Cap_Peak') + KEYS_CH('CH05'),
              t13_body),
    't14': mk('T14', 'PV surplus', 'clear-sky noon, building 30 kW: charging starts after 5 min; cloud 0.9 -> stops '
              'after 10 min (blend: holds 6 A); without blend EV grid import <= 2 % of EV energy',
              keysb('ModelB/PV_kW', 'PV/Surplus_kW', 'ModelB/EV_Imp_Wh', 'ModelB/EV_Wh', 'CH07/Budget/PV_State',
                    'CH08/Budget/PV_State') + KEYS_CH('CH07', 'CH08'), t14_body),
    't15': mk('T15', 'fault: price array not valid', 'not valid -> alarm, normal signals, EV at once; a valid one '
              'restores the plan', keysb('Price/Valid', 'Price/Plan_Ok', 'Alarms/Alm_Price', 'Alarms/Alm_Tomorrow',
                                         'Price/Signal_Text') + KEYS_CH('CH05'), t15_body),
    't16': mk('T16', 'counters', 'sub-meters + unmetered against consumption within 0.5 % per day; an injected register '
              'wrap books the right hourly delta; an injected meter swap books nothing negative',
              keysb('Meters/HVAC_Reg', 'Meters/LIGHT_Reg', 'Meters/HVAC_Alm', 'Meters/LIGHT_Alm', 'KPI/Cons_Day_Wh',
                    'KPI/Unmetered_Day_Wh'), t16_body),
}


def base_b():
    ok, before, bad = T.base()
    if ok:
        ok2, _, _, d = until(lambda x: all(N(x, c + '/State') == 0 for c in ALL), 60, 1.0)
        if not ok2:
            say('base_b: not every charger free: %s' % [d[c + '/State'] for c in ALL])
        ok = ok and ok2
    return ok


def state_b():
    d = snap()
    keys = ['Clock/Time_Text', 'IO/Main_kW', 'Peak/Fc_kW', 'Peak/N_Shed', 'Price/Price_Text', 'Price/Signal_Text',
            'Sched/N_Planned', 'Sched/N_At_Risk', 'PV/Surplus_kW', 'KPI/Cons_Day_Wh', 'Meters/Meter_Log']
    print('  '.join('%s=%s' % (k, d.get(k)) for k in keys))
    print('  '.join('%s=%s/%s' % (c, d.get(c + '/State_Text'), d.get(c + '/Budget/Cap_Text')) for c in ALL))
    return True


def main():
    verbs = dict(VERBS, base_b=base_b, state_b=state_b)
    todo = sys.argv[1:]
    if not todo or any(v not in verbs for v in todo):
        print(__doc__)
        return 2
    ok = True
    for v in todo:
        ok = verbs[v]() and ok
    print('PASSED' if ok else 'SOME CHECKS FAILED')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
