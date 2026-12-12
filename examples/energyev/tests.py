#!/usr/bin/env python3
"""tests.py - stage A of the energy / EV site on the RUNNING station: the CHARGER type and the load management on
three chargers (the full prompt, tests 1-8). Run on the station: results-T1..T8.

  tests.py base        the site to its base state (see BASE), every value read back; cars unplugged, budget dynamic
  tests.py restore     base, then wait until the budget is dynamic again and nothing charges
  tests.py state       a few lines of the present state
  tests.py t1          single car: plug -> waiting -> charging, 16 A within 90 s; unplug: one log line, kWh 1 %
  tests.py t2          equal share: three cars, 40 A -> 13 A each within 60 s, phase sum <= 40 A
  tests.py t3          building step +30 A: main <= I_set again within 10 s, never above the fuse, <= 2 reversals
  tests.py t4          fair rotation: 15 A for three cars, 90 min: 60 +-15 min each, no pause under 2 min, 20 %
  tests.py t5          priority and strategy: earliest-departure-first, first-come, class 1 never paused for class 2
  tests.py t6          single-phase cars on rotated chargers: phase mapping, per-phase limits, imbalance, two cars on one phase trip a 10 A limit
  tests.py t7          main meter frozen: static budget within 8 s, alarm; good again: dynamic after 30 s, slow up
  tests.py t8          one charger's comms cut: failsafe reserved within 13 s, alarm, the others redistributed
Each test writes results-T<n>.txt (stimulus, pass condition with its limit and tolerance, what was seen, PASS /
FAIL per check) and results-T<n>.csv (every read of the test: model time and the values it judges).

Every test sets its own stage (from `base`), restores at the end through `base` and READS EVERY RESTORE BACK (a
mismatch is a failed check). Pass / fail is an explicit comparison of values read from the station, or a value the
station latched itself (Test/Monitor while Test/Arm is true; the charger's State_Trail; the LM log), never a printed
value alone. A verb exits 0 only if every check passed. One station test at a time (never two runs in parallel).

The station is reached only through `W` (default: the skill's `nia.sh web` with the station password in the
environment variable NIA_STATION_PW; BOX).
Timing (as in examples/chillerplant): every read is a snapshot of every `out` under /EnergyEV with Clock/Model_S in
the same read. A delay is measured in MODEL seconds between a stimulus bracketed by a read before and a read after
the write (m0, m1) and the first read that saw the event (with the read before it): lo..hi = (read before the
event - m1) .. (event read - m0). An upper limit is judged on hi, a lower limit ("not there yet") on lo. Model_S
counts whole seconds: allow 1 s where a limit is tight. At TF 1 a model second is a real second.
T4 runs 90 model minutes: TF 1 by default as the full prompt says ("Tests 1-8", at time factor 1), about
1 h 40 min real; T4_TF=10 runs it in about 10 min (rotation and timers are all in model time) and says so.
"""
import csv
import io
import json
import os
import re
import shlex
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SK = next(p for p in (os.path.join(HERE, '..', '..', 'scripts'), os.path.join(HERE, '..', '..', 'skill', 'scripts'))
          if os.path.isdir(p))                                   # the skill's scripts: public repo layout, or beside skill/
W = shlex.split(os.environ.get('W', '%s web --password-env %s' % (os.path.join(SK, 'nia.sh'),
                                                                  os.environ.get('NIA_STATION_PW_ENV', 'NIA_STATION_PW'))))
CFG = json.load(open(os.path.join(HERE, 'chargers.json')))
P = '/' + CFG['site']
CH = [c['id'] for c in CFG['chargers']][:3]           # stage A: the first three chargers of the json
C1, C2, C3 = CH

# the operator's set values as generated (make_program.SETS; I_Set and Static_A from chargers.json)
SETS = {'I_Set': CFG['grid']['i_set_a'], 'Static_A': CFG['grid']['static_a'], 'Imb_Limit': 20.0, 'Strategy': 0.0,
        'Slot_S': 900.0, 'Min_Run_S': 300.0, 'Min_Pause_S': 120.0, 'Max_Pause_S': 1800.0, 'Episode_End_S': 300.0,
        'Up_Headroom_A': 2.0, 'Up_Hold_S': 30.0, 'Ramp_Step_A': 2.0, 'Ramp_S': 10.0, 'Restart_A': 6.0,
        'Meter_Stale_S': 5.0, 'Meter_Good_S': 30.0, 'Meter_Lo_A': -400.0, 'Meter_Hi_A': 400.0, 'Comms_S': 10.0,
        'Imb_Delay_S': 10.0, 'Skew_S': 3.0}
# The base state: writable -> the value its fallback must have. Nothing forced (no in1 / in8 anywhere).
BASE = {'Clock/TF': 1.0, 'Clock/Jump_To': -1.0, 'Clock/Clock_Station': False,
        'Test/Bldg_A': CFG['bench']['building_a'], 'Test/Bldg_Step_A': 0.0, 'Test/Skew_Pct': 0.0,
        'Test/Noise_A': CFG['bench']['noise_a'], 'Test/Wdog_S': 10.0, 'Test/Batt_kWh': 60.0, 'Test/Tol_A': 1.0,
        'Test/Grace_S': 5.0, 'Test/Meter_Freeze': False, 'Test/Meter_Bad': False, 'Test/Meter_Range': False,
        'Test/Arm': False}
BASE.update({'Set/' + k: float(v) for k, v in SETS.items()})
for _c in CFG['chargers']:
    _i = _c['id']
    BASE.update({'Test/%s_Plug' % _i: False, 'Test/%s_Phases' % _i: 3.0, 'Test/%s_CarMax' % _i: 16.0, 'Test/%s_Car_Ph' % _i: 1.0,
                 'Test/%s_SOC0' % _i: 20.0, 'Test/%s_Cut' % _i: False, 'Test/%s_Fault' % _i: False,
                 _i + '/Enabled': True, _i + '/Class': float(CFG['bench'].get('class', {}).get(_i, _c.get('class', 2))),
                 _i + '/Max_A': float(_c.get('max_a', 16)),
                 _i + '/Failsafe_A': float(_c.get('failsafe_a', 16)), _i + '/Departure_h': -1.0, _i + '/Req_kWh': 0.0,
                 _i + '/Cap_A': 16.0})
try:                      # stage B's inputs and operator values (base_b.py), so a restore here puts them back too
    import base_b
    BASE.update(base_b.BASE_B)
except ImportError:
    pass
TOL_A = 1.0               # A: the main current judged against I_set (meter resolution, the car's 3 s lag tail)
LOG, REC = [], {'on': False, 'keys': (), 'rows': []}
OUT = os.environ.get('RESULTS_DIR', HERE)          # where results-T<n>.txt / .csv go (an offline dry run: elsewhere)


def say(msg):
    line = '%s %s' % (time.strftime('%H:%M:%S'), msg)
    LOG.append(line)
    print(line, flush=True)


# ------------------------------------------------------------------------------------------------ the station
def web(*args, retry=0):
    for i in range(retry + 1):
        r = subprocess.run(W + [str(a) for a in args], capture_output=True, text=True)
        if r.returncode == 0 or i == retry:
            return r.returncode, r.stdout + r.stderr
        time.sleep(1.0)


def rows(query, base=P, retry=2):
    rc, out = web('bql', base, query, retry=retry)
    if rc:
        raise RuntimeError('bql failed: %s' % out.strip()[-300:])
    return [r for r in csv.reader(io.StringIO(out.lstrip('﻿')))][1:]


def snap(base=P, retry=2):
    """{path below the site: out.value as text} of every component with an `out`, in one read (recorded)."""
    d = {r[0].replace('slot:' + P + '/', ''): r[1].strip()
         for r in rows('select slotPath, out.value from baja:Component where out != null', base, retry) if len(r) > 1}
    if REC['on'] and base == P:
        REC['rows'].append([time.strftime('%H:%M:%S')] + [d.get(k, '') for k in REC['keys']])
    return d


def N(d, k):
    return float(d[k].replace(',', '').strip())


def B(d, k):
    v = d[k].lower()
    if v not in ('true', 'false'):
        raise ValueError('%s is not a boolean: %s' % (k, d[k]))
    return v == 'true'


def M(d):
    return N(d, 'Clock/Model_S')


def invoke(path, action, value=None):
    args = ['invoke', P + '/' + path, action] + ([] if value is None else [value])
    t0 = time.time()
    rc, out = web(*args)
    t1 = time.time()
    if rc:
        raise RuntimeError('invoke %s %s %s failed: %s' % (path, action, value, out.strip()[-300:]))
    return t0, t1


def fmt(v):
    return ('true' if v else 'false') if isinstance(v, bool) else repr(float(v))


def setv(path, v):
    """Write a writable's set value (its fallback)."""
    return invoke(path, 'set', fmt(v))


def until(cond, timeout, every=1.0):
    """Poll until cond(snapshot) is true. Returns (ok, start of that read, its return, snapshot)."""
    end = time.time() + timeout
    while True:
        a = time.time()
        d = snap()
        b = time.time()
        if cond(d):
            return True, a, b, d
        if b > end:
            return False, a, b, d
        time.sleep(every)


def hold(cond, seconds, every=1.0):
    """cond(snapshot) must be true in every read for `seconds` real s. Returns (ok, reads, last or failing read)."""
    end = time.time() + seconds
    n = 0
    while True:
        d = snap()
        n += 1
        if not cond(d):
            return False, n, d
        if time.time() >= end:
            return True, n, d
        time.sleep(every)


def stim(write):
    """A stimulus bracketed by two reads: (m0, m1, (write start, return), read before, read after)."""
    d0 = snap()
    w = write()
    d1 = snap()
    return M(d0), M(d1), w, d0, d1


def trace(stop, timeout, every=0.5):
    """Reads until stop(read) or `timeout` real s. Returns (ok, [reads], last)."""
    hist, end = [], time.time() + timeout
    while True:
        d = snap()
        hist.append(d)
        if stop(d):
            return True, hist, d
        if time.time() > end:
            return False, hist, d
        time.sleep(every)


def event(hist, pred, start=0):
    """The first read from `start` on with pred(read): (index, model s of the read before it, of that read)."""
    for i in range(start, len(hist)):
        if pred(hist[i]):
            return i, (M(hist[i - 1]) if i > 0 else float('nan')), M(hist[i])
    return None, float('nan'), float('nan')


def delay(sm, ev):
    """lo..hi in model s from a stimulus (stim) to an event (event)."""
    return ev[1] - sm[1], ev[2] - sm[0]


def forced():
    out = []

    def act(s):                                    # {null} = level not in use; NULL = the point has no such level
        return s.strip().startswith('{') and s.strip() != '{null}'
    for r in rows('select slotPath, in1.status, in8.status from control:ControlPoint'):
        if len(r) > 2 and (act(r[1]) or act(r[2])):
            out.append((r[0].replace('slot:' + P + '/', ''), act(r[1]), act(r[2])))
    return out


def fallbacks():
    d = {}
    for r in rows('select slotPath, fallback.value from control:ControlPoint'):
        if len(r) > 1:
            d[r[0].replace('slot:' + P + '/', '')] = r[1].strip()
    return d


def differs(have, want):
    if isinstance(want, bool):
        return have.lower() != fmt(want)
    try:
        return abs(float(have.replace(',', '')) - want) > 0.005
    except ValueError:
        return True


def set_tf(tf):
    setv('Clock/TF', float(tf))
    ok, _, _, d = until(lambda x: abs(N(x, 'Clock/TF') - tf) < 0.01, 6, 0.5)
    if not ok:
        raise RuntimeError('Clock/TF does not read %s (%s)' % (tf, d['Clock/TF']))


def wait_model(seconds, tf=1.0, every=2.0):
    """Let `seconds` of model time pass (read on Clock/Model_S). Returns the last read."""
    d = snap()
    target = M(d) + seconds
    ok, _, _, d = until(lambda x: M(x) >= target, seconds / tf + 30, every)
    if not ok:
        raise RuntimeError('model clock did not reach %.0f s (%s)' % (target, d['Clock/Model_S']))
    return d


def arm():
    """Test/Monitor freshly armed (false, then true): its extremes count from now."""
    setv('Test/Arm', False)
    time.sleep(1.0)
    setv('Test/Arm', True)
    ok, _, _, d = until(lambda x: B(x, 'Test/Arm') and N(x, 'Test/Armed_S') <= 3 * max(1.0, N(x, 'Clock/TF')), 6, 0.5)  # model s
    if not ok:
        raise RuntimeError('stage: the Monitor did not arm (Arm %s, Armed_S %s)' % (d.get('Test/Arm'), d.get('Test/Armed_S')))
    return d


# ------------------------------------------------------------------------------------------------ base
def base():
    """The base state; returns (ok, what differed before, problems after the read-back)."""
    want = dict(BASE)
    before = []
    for path, e, o in forced():
        before.append('%s forced (%s)' % (path, 'emergency' if e else 'override'))
        if e:
            invoke(path, 'emergencyAuto')
        if o:
            invoke(path, 'auto')
    fb = fallbacks()
    for k, v in want.items():
        if k not in fb:
            raise RuntimeError('base: no writable %s in the station' % k)
        if differs(fb[k], v):
            before.append('%s = %s (base %s)' % (k, fb[k], fmt(v)))
            setv(k, v)
    # every car unplugged and the chargers free, the budget dynamic again (meter good for Meter_Good_S), no episode
    ok, _, _, d = until(lambda x: all(N(x, c + '/State') == 0 for c in CH) and B(x, 'Meter/Dynamic')
                        and not B(x, 'Status/Episode') and N(x, 'Status/N_Charging') == 0, 90, 1.0)
    bad = []
    if not ok:
        bad.append('not settled in 90 s: states %s, Dynamic %s, Episode %s' % (
            [d[c + '/State'] for c in CH], d['Meter/Dynamic'], d['Status/Episode']))
    fb = fallbacks()
    for k, v in want.items():
        if differs(fb.get(k, '?'), v):
            bad.append('%s reads %s, wanted %s' % (k, fb.get(k), fmt(v)))
    for path, e, o in forced():
        bad.append('%s still forced' % path)
    d = snap()
    for k, v in want.items():                        # and the value really out (no link overrides it)
        if k in d and differs(d[k], v):
            bad.append('%s out reads %s, wanted %s' % (k, d[k], fmt(v)))
    for c in CH:
        if B(d, c + '/Comms_Lost') or N(d, c + '/Offer_Out') != 0:
            bad.append('%s: Comms_Lost %s, Offer_Out %s' % (c, d[c + '/Comms_Lost'], d[c + '/Offer_Out']))
    say('base: %d value(s) differed before%s; read back %d values: %s' % (
        len(before), (': ' + '; '.join(before)) if before else '', len(want),
        'all equal, nothing forced' if not bad else 'PROBLEMS: ' + '; '.join(bad)))
    return not bad, before, bad


# ------------------------------------------------------------------------------------------------ results
class Result:
    def __init__(self, name, title, asks, keys):
        self.name, self.title, self.asks = name, title, asks
        self.checks, self.stage, self.t0 = [], [], time.time()
        REC.update(on=True, keys=('Clock/Model_S',) + tuple(keys), rows=[])

    def note(self, text):
        self.stage.append(text)
        say('%s stage: %s' % (self.name, text))

    def check(self, title, stimulus, cond, ok, seen):
        self.checks.append((title, stimulus, cond, bool(ok), seen))
        say('%s [%s] %s: %s' % (self.name, 'PASS' if ok else 'FAIL', title, seen))
        return bool(ok)

    @property
    def ok(self):
        return bool(self.checks) and all(c[3] for c in self.checks)

    def write(self):
        REC['on'] = False
        with open(os.path.join(OUT, 'results-%s.csv' % self.name), 'w', newline='') as f:
            w = csv.writer(f)
            w.writerow(['time'] + list(REC['keys']))
            w.writerows(REC['rows'])
        path = os.path.join(OUT, 'results-%s.txt' % self.name)
        with open(path, 'w') as f:
            f.write('%s  %s\n' % (self.name, self.title))
            f.write('OVERALL: %s   (%d of %d checks passed)\n' % ('PASS' if self.ok else 'FAIL',
                                                                 sum(1 for c in self.checks if c[3]), len(self.checks)))
            f.write('run: %s .. %s, %s, by tests.py %s\n' % (
                time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.t0)), time.strftime('%H:%M:%S'), P,
                self.name.lower()))
            f.write('asks: %s\n' % self.asks)
            f.write('delays in model s: lo..hi = from the read after the write to the read before the event .. from\n'
                    '        the read before the write to the read that saw it; an upper limit on hi, a lower on lo\n')
            f.write('csv: results-%s.csv, %d reads\n' % (self.name, len(REC['rows'])))
            f.write('\nstage\n')
            for s in self.stage:
                f.write('  - %s\n' % s)
            f.write('\nchecks\n')
            for i, (title, stim_, cond, ok, seen) in enumerate(self.checks, 1):
                f.write('%2d. [%s] %s\n' % (i, 'PASS' if ok else 'FAIL', title))
                f.write('      stimulus : %s\n      pass if  : %s\n      seen     : %s\n' % (stim_, cond, seen))
            f.write('\nOVERALL: %s\n' % ('PASS' if self.ok else 'FAIL'))
        say('%s: %s -> %s' % (self.name, 'PASS' if self.ok else 'FAIL', path))
        return path


def run_test(r, body):
    """Stage and checks in `body`, then always the restore (base, read back) as the last check."""
    try:
        body(r)
    except Exception as e:                           # a test that could not be finished is a failed test
        r.check('test aborted', '-', 'the test runs to its end', False, '%s: %s' % (type(e).__name__, e))
    try:
        ok, before, bad = base()
        r.check('restore read back', 'base: %d writables to their base values (TF 1, cars unplugged, no test fault, '
                'set values as generated), overrides released' % len(BASE),
                'every fallback and every out reads its base value, no point forced, every charger available with '
                'offer 0, budget dynamic, no episode',
                ok, ('restored: ' + '; '.join(before) if before else 'nothing differed') +
                (' | all read back equal' if ok else ' | NOT RESTORED: ' + '; '.join(bad)))
    except Exception as e:
        r.check('restore read back', 'base', 'every value reads its base value', False, '%s: %s' % (type(e).__name__, e))
    r.write()
    return r.ok


def stage_base(r):
    ok, before, bad = base()
    if not ok:
        raise RuntimeError('stage: base not reached: %s' % '; '.join(bad))
    r.note('base: %s' % ('; '.join(before) if before else 'already at base'))


def offers(d):
    return [N(d, c + '/Offer_Out') for c in CH]


def plug_three(r, order=None, gap=0.0, share=13.0, timeout=150):
    """Plug the cars (in `order`, `gap` real s apart) and wait until every offer is `share` and every actual
    current is within 0.5 A of it (three-phase cars, 40 A available: 13 A each)."""
    for c in order or CH:
        setv('Test/%s_Plug' % c, True)
        if gap:
            time.sleep(gap)
    ok, _, _, d = until(lambda x: all(N(x, c + '/Offer_Out') == share and all(abs(N(x, '%s/I%d' % (c, k)) - share) <= 0.5
                                                                               for k in (1, 2, 3)) for c in CH),
                        timeout, 1.0)
    if not ok:
        raise RuntimeError('stage: not every car at %g A in %d s (offers %s, states %s)' % (
            share, timeout, offers(d), [d[c + '/State'] for c in CH]))
    r.note('cars plugged (%s), every offer %g A and every actual current within 0.5 A of it; A_L1..3 %s / %s / %s A, '
           'main %s / %s / %s A' % (', '.join(order or CH), share, d['Status/A_L1'], d['Status/A_L2'], d['Status/A_L3'],
                                    d['Model/Main_True_L1'], d['Model/Main_True_L2'], d['Model/Main_True_L3']))
    return d


# ------------------------------------------------------------------------------------------------ T1
def t1_body(r):
    c = C1
    stage_base(r)
    d = snap()
    s0 = N(d, c + '/Sessions')
    r.note('%s available (state %s), Sessions %s, Bldg_A %s A, I_Set %s A, car: 3 phases, 16 A, SOC 20 %%' % (
        c, d[c + '/State'], d[c + '/Sessions'], d['Test/Bldg_A'], d['Set/I_Set']))
    sm = stim(lambda: setv('Test/%s_Plug' % c, True))

    def at16(x):
        return N(x, c + '/Offer_Out') == 16 and all(N(x, '%s/I%d' % (c, k)) >= 15.5 for k in (1, 2, 3))
    ok, h, d = trace(at16, 120, 0.5)
    e = event(h, at16)
    lo, hi = delay(sm, e)
    r.check('16 A within 90 s', 'Test/%s_Plug false -> true (a three-phase car, 16 A, 40 A available)' % c,
            'Offer_Out 16 A and I1..I3 >= 15.5 A (tolerance 0.5 A) with hi <= 90 model s',
            ok and e[0] is not None and hi <= 90.0,
            'after %.0f..%.0f model s; Offer_Out %s, I1..I3 %s / %s / %s A' % (lo, hi, d[c + '/Offer_Out'], d[c + '/I1'],
                                                                           d[c + '/I2'], d[c + '/I3']))
    # the station's own trail of states: "state@model s"
    trail = [(int(a), float(b)) for a, b in re.findall(r'(\d)@(\d+)', d[c + '/State_Trail'])]
    after = [s for s, t in trail if t >= sm[0]]
    seq_ok = after[:2] == [1, 2]
    r.check('plug -> waiting -> charging', 'as above',
            'Core trail (latched in the station) after the plug-in starts 1 (waiting), then 2 (charging)',
            seq_ok, 'State_Trail "%s"; after the plug (model s >= %.0f): %s' % (d[c + '/State_Trail'], sm[0], after))
    # charge 5 min, then unplug
    d = wait_model(300)
    r.note('charged on 5 model min: model session %s Wh, Session_Wh %s, Est_Wh %s' % (
        d['Model/%s_Sess_Wh' % c], d[c + '/Session_Wh'], d[c + '/Est_Wh']))
    sm = stim(lambda: setv('Test/%s_Plug' % c, False))
    ok, _, _, d = until(lambda x: N(x, c + '/Sessions') == s0 + 1, 15, 0.5)
    okh, n, d2 = hold(lambda x: N(x, c + '/Sessions') == s0 + 1 and N(x, c + '/State') == 0, 10, 1.0)
    log = d2[c + '/Log']
    r.check('unplug: one log line', 'Test/%s_Plug true -> false' % c,
            'Sessions = before + 1 within 15 s and still before + 1 (no second line) for 10 s; state 0; Log names %s and '
            'has "kWh"' % c, ok and okh and c in log and 'kWh' in log,
            'Sessions %s -> %s, %d reads; Log "%s"' % (s0, d2[c + '/Sessions'], n, log))
    m = re.search(r'kWh ([0-9.]+) est ([0-9.]+)', log)
    true_kwh = N(d2, 'Model/%s_Sess_Wh' % c) / 1000.0
    if m and true_kwh > 0:
        k_log, k_est = float(m.group(1)), float(m.group(2))
        err, err_e = abs(k_log - true_kwh) / true_kwh * 100, abs(k_est - true_kwh) / true_kwh * 100
    else:
        k_log = k_est = err = err_e = float('nan')
    r.check('session kWh within 1 %', 'as above',
            'the log line\'s kWh (the charger\'s register) and the Core\'s own estimate (sum of I x 230 V) each within '
            '1 % of the model\'s session energy; at least 0.5 kWh charged (so 1 % is 5 Wh, the log resolution 1 Wh)',
            m is not None and true_kwh >= 0.5 and err <= 1.0 and err_e <= 1.0,
            'model %.3f kWh; log %.3f kWh (%.2f %%), estimate %.3f kWh (%.2f %%)' % (true_kwh, k_log, err, k_est, err_e))


def t1():
    return run_test(Result('T1', 'single car on %s' % C1, 'plug -> waiting -> charging, 16 A within 90 s; unplug -> '
                           'one log line; session kWh within 1 %',
                           ['%s/%s' % (C1, k) for k in ('State', 'Offer_Out', 'I1', 'I2', 'I3', 'Session_Wh', 'Sessions')]
                           + ['Model/%s_Sess_Wh' % C1, 'Status/A_L1', 'Model/Main_True_L1']), t1_body)


# ------------------------------------------------------------------------------------------------ T2
KEYS3 = ['%s/%s' % (c, k) for c in CH for k in ('State', 'Offer_Out', 'I1')] + \
    ['Status/A_L1', 'Status/A_L2', 'Status/A_L3', 'Model/Main_True_L1', 'Model/Main_True_L2', 'Model/Main_True_L3',
     'Status/Static', 'Status/Episode']


def t2_body(r):
    stage_base(r)
    arm()
    r.note('Test/Monitor armed; Bldg_A %s A per phase, I_Set %s A: A = 40 A per phase' % (BASE['Test/Bldg_A'], SETS['I_Set']))
    for c in CH[:2]:
        setv('Test/%s_Plug' % c, True)
    sm = stim(lambda: setv('Test/%s_Plug' % C3, True))

    def eq(x):
        return all(N(x, c + '/Offer_Out') == 13 for c in CH)
    ok, h, d = trace(lambda x: eq(x) and all(abs(N(x, c + '/I1') - 13) <= 0.5 for c in CH), 120, 0.5)
    e = event(h, eq)
    lo, hi = delay(sm, e)
    r.check('13 A each within 60 s', 'three three-phase cars plugged (%s last), 40 A available per phase' % C3,
            'every Offer_Out 13 A with hi <= 60 model s after the last plug-in; then every I1 within 13 +-0.5 A',
            ok and e[0] is not None and hi <= 60.0,
            'offers 13 / 13 / 13 after %.0f..%.0f model s; actual %s A' % (lo, hi, [d[c + '/I1'] for c in CH]))
    over = [x for x in h if sum(offers(x)) > 40.0]
    okh, n, d = hold(lambda x: eq(x) and sum(offers(x)) <= 40, 30, 1.0)
    d = snap()
    r.check('phase sum <= 40 A', 'as above, then held 30 s',
            'in every read the offers sum <= 40 A; the station\'s Monitor (every tick): highest main current per phase '
            '<= I_set (150 A) + 0.0 A, i.e. EV <= 40 A on every phase (tolerance 0); offers still 13 A each for 30 s',
            not over and okh and N(d, 'Test/Max_Main') <= SETS['I_Set'],
            '%d reads over 40 A; held %d reads; Monitor Max_Main %s A (Max_Over %s A)' % (
                len(over), n, d['Test/Max_Main'], d['Test/Max_Over']))


def t2():
    return run_test(Result('T2', 'equal share, three chargers', 'three three-phase cars, 40 A available -> 13 A each '
                           'within 60 s, phase sum <= 40 A', KEYS3), t2_body)


# ------------------------------------------------------------------------------------------------ T3
def t3_body(r):
    stage_base(r)
    plug_three(r)
    time.sleep(30)
    d = arm()
    sm = stim(lambda: setv('Test/Bldg_Step_A', 30.0))
    a0 = N(sm[3], 'Test/Armed_S')
    r.note('Monitor armed %s s before the step (Tol_A %s A)' % (a0, d['Test/Tol_A']))
    d = wait_model(120)
    last = N(d, 'Test/Last_Over_S')
    back = last - a0 if last >= 0 else 0.0
    r.check('main <= I_set again within 10 s', 'Test/Bldg_Step_A 0 -> 30 A per phase with three cars at 13 A',
            'the step arrived (Monitor Max_Main >= I_set + 20 A, an over-limit moment after the step) and the '
            'station\'s Monitor: the last moment any phase was above I_set + %.1f A is <= 10 model s after the step '
            '(tolerance %.1f A: the car model\'s 3 s lag reaches the new value only asymptotically)' % (TOL_A, TOL_A),
            last >= a0 and back <= 10.0 + 0.5 and N(d, 'Test/Max_Main') >= SETS['I_Set'] + 20.0,
            'last over %.1f model s after the step (Last_Over_S %s, armed %s s before the step, Max_Main %s A); main now %s / %s / %s A' % (
                back, d['Test/Last_Over_S'], a0, d['Test/Max_Main'], d['Model/Main_True_L1'], d['Model/Main_True_L2'], d['Model/Main_True_L3']))
    r.check('never above the fuse rating', 'as above', 'Monitor Max_Main <= %.0f A (the fuse)' % CFG['grid']['fuse_a'],
            N(d, 'Test/Max_Main') <= CFG['grid']['fuse_a'], 'Max_Main %s A' % d['Test/Max_Main'])
    revs = [N(d, 'Test/%s_Rev' % c) for c in CH]
    r.check('no hunting', 'as above, 120 model s', 'Monitor: reversals of each charger\'s offer direction <= 2',
            all(v <= 2 for v in revs), 'reversals %s; offers now %s; LM log "%s"' % (revs, offers(d), d['Status/LM_Log'][:200]))
    r.check('after the step: within the budget', 'as above',
            'each phase: main <= I_set + %.1f A; A_L1 10 +-2 A (the step is in the budget); the offers sum <= A_L1 + 0.5 A' % TOL_A,
            all(N(d, 'Model/Main_True_L%d' % p) <= SETS['I_Set'] + TOL_A for p in (1, 2, 3))
            and sum(offers(d)) <= N(d, 'Status/A_L1') + 0.5 and 8.0 <= N(d, 'Status/A_L1') <= 12.0,
            'offers %s, A_L1 %s A, charging %s, paused %s' % (offers(d), d['Status/A_L1'], d['Status/N_Charging'],
                                                            d['Status/N_Paused']))


def t3():
    return run_test(Result('T3', 'building step +30 A per phase', 'main <= I_set again within 10 s, never above the '
                           'fuse rating; no hunting (<= 2 reversals)', KEYS3), t3_body)


# ------------------------------------------------------------------------------------------------ T4
def t4_body(r):
    tf = float(os.environ.get('T4_TF', '1'))
    stage_base(r)
    plug_three(r)
    sm = stim(lambda: setv('Test/Bldg_A', 135.0))

    def two7(x):
        o = sorted(offers(x))
        return o == [0.0, 7.0, 7.0] and sum(1 for c in CH if N(x, c + '/State') == 3) == 1
    ok, h, d = trace(two7, 90, 0.5)
    e = event(h, two7)
    lo, hi = delay(sm, e)
    r.check('two at 7 A, one paused', 'Test/Bldg_A 110 -> 135 A (15 A left for three cars)',
            'offers 7 / 7 / 0 A with one charger in state 3 (paused), hi <= 60 model s (limit chosen here: the full prompt '
            'gives none; the increase from 6 to 7 A waits for 30 s of headroom above 2 A)',
            ok and e[0] is not None and hi <= 60.0, 'after %.0f..%.0f model s: offers %s, states %s' % (
                lo, hi, offers(d), [d[c + '/State'] for c in CH]))
    arm()
    if tf != 1:
        set_tf(tf)
    r.note('Monitor armed; TF %g (T4_TF)%s; waiting 90 model min' % (tf, '' if tf == 1 else ': the rotation, min run / '
                                                                       'pause and the ramps all count model time'))
    d = wait_model(5400, tf, 5.0)
    if tf != 1:
        set_tf(1.0)
    mins = [N(d, 'Test/%s_Chg_S' % c) / 60 for c in CH]
    r.check('every car charged 60 +-15 min', '90 model min with 15 A for three cars',
            'Monitor: charging time (state 2) of each car within 45..75 min', all(45 <= m <= 75 for m in mins),
            'charged %s min' % ['%.1f' % m for m in mins])
    minp = [N(d, 'Test/%s_MinP' % c) for c in CH]
    nps = [N(d, 'Test/%s_nP' % c) for c in CH]
    r.check('no pause under 2 min', 'as above', 'Monitor: the shortest finished pause of each car >= 120 s (-1 = none)',
            all(p < 0 or p >= 120 for p in minp), 'pauses %s, shortest %s s' % (nps, minp))
    wh = [N(d, 'Test/%s_dWh' % c) for c in CH]
    spread = (max(wh) - min(wh)) / max(wh) * 100 if max(wh) > 0 else float('nan')
    r.check('energies within 20 % of each other', 'as above',
            'Monitor: energy since arming, (highest - lowest) / highest <= 20 %', spread <= 20.0,
            'energies %s Wh: %.1f %%' % (wh, spread))
    r.check('fuse budget held throughout', 'as above', 'Monitor Max_Over (main - I_set, every tick) <= %.1f A' % TOL_A,
            N(d, 'Test/Max_Over') <= TOL_A, 'Max_Over %s A; LM log "%s"' % (d['Test/Max_Over'], d['Status/LM_Log'][:200]))


def t4():
    return run_test(Result('T4', 'fair rotation, three chargers, 15 A', 'building 135 A, 15 A left for three cars -> '
                           'two at 7 A, one paused; over 90 min every car charged 60 +- 15 min, no pause under 2 min, '
                           'energies within 20 %', KEYS3 + ['%s/Charged_Min' % c for c in CH]), t4_body)


# ------------------------------------------------------------------------------------------------ T5
def one_left(r, keep, why):
    """Bldg_A 110 -> 140 (10 A: one car) with three at 13 A: `keep` must be the one charging."""
    sm = stim(lambda: setv('Test/Bldg_A', 140.0))

    def single(x):
        return sum(1 for c in CH if N(x, c + '/State') == 2) == 1 and N(x, keep + '/State') == 2 \
            and all(N(x, c + '/State') == 3 for c in CH if c != keep)
    ok, h, d = trace(single, 60, 0.5)
    e = event(h, lambda x: sum(1 for c in CH if N(x, c + '/State') == 2) == 1)
    lo, hi = delay(sm, e)
    okh, n, d2 = hold(single, 60, 2.0)
    r.check(why, 'Test/Bldg_A 110 -> 140 A (10 A left: one car) with three cars at 13 A',
            'within 30 model s exactly one car charging and it is %s, the other two paused (state 3); held 60 s' % keep,
            ok and hi <= 30.0 and okh,
            'one charging after %.0f..%.0f model s; states %s, offers %s; held %d reads; LM log "%s"' % (
                lo, hi, [d2[c + '/State'] for c in CH], offers(d2), n, d2['Status/LM_Log'][:160]))


def t5_body(r):
    # (a) earliest departure first
    stage_base(r)
    setv('Set/Strategy', 1.0)
    d = snap()
    now = N(d, 'Clock/Week_Hour')
    deps = {C1: 6.0, C2: 2.0, C3: 4.0}
    for c, h in deps.items():
        setv(c + '/Departure_h', round((now + h) % 168, 2))
    d = plug_three(r)
    r.note('(a) Strategy 1 (earliest departure first); departures in %s h (%s), plugged in the order %s' % (
        [deps[c] for c in CH], [d[c + '/Dep_Left_h'] for c in CH], ', '.join(CH)))
    one_left(r, C2, 'earliest-departure-first keeps the earliest departure charging')
    # (b) first come
    stage_base(r)
    order = [C3, C1, C2]
    d = plug_three(r, order=order, gap=3.0)
    arr = [N(d, c + '/Arrival_S') for c in order]
    r.note('(b) Strategy 0 (first come), plugged in the order %s 3 s apart: Arrival_S %s' % (', '.join(order), arr))
    if not arr[0] < arr[1] < arr[2]:
        raise RuntimeError('stage: arrivals not in the plug order: %s' % arr)
    one_left(r, C3, 'first-come keeps the first arrival charging')
    # (c) class 1 is never paused while a class-2 car charges
    stage_base(r)
    setv(C3 + '/Class', 1.0)
    plug_three(r)
    arm()
    tf = float(os.environ.get('T5_TF', '1'))
    setv('Test/Bldg_A', 135.0)
    if tf != 1:
        set_tf(tf)
    r.note('(c) %s (the LAST arrival: first-come alone would pause it first) class 1, the others class 2; Monitor '
           'armed; Bldg_A 135 A (two fit), TF %g, 17 model min (one rotation slot and 2 min)' % (C3, tf))
    ok, h, d = trace(lambda x: False, 17 * 60 / tf, 2.0 if tf == 1 else 0.5)
    if tf != 1:
        set_tf(1.0)
    bad = [x for x in h if N(x, C3 + '/State') != 2]
    rot = [c for c in CH[:2] if any(N(x, c + '/State') == 2 for x in h) and any(N(x, c + '/State') == 3 for x in h)]
    r.check('class 1 never paused while a class-2 car charges (two fit)', 'as above',
            'Monitor Viol_Class false (latched in the station when a car waits or is paused for longer than Grace_S '
            '(5 s) while a car of a higher class number charges); %s charging in every read' % C3,
            not B(d, 'Test/Viol_Class') and not bad,
            'Viol_Class %s; %d of %d reads with %s not charging; class-2 cars that both charged and paused in the '
            'window: %s' % (d['Test/Viol_Class'], len(bad), len(h), C3, rot))
    one_left(r, C3, 'class 1 keeps charging when only one car fits')
    d = snap()
    r.check('class 1 rule latched clean to the end', 'as above', 'Monitor Viol_Class still false',
            not B(d, 'Test/Viol_Class'), 'Viol_Class %s' % d['Test/Viol_Class'])


def t5():
    return run_test(Result('T5', 'priority and strategy', 'a class-1 car is never paused while a class-2 car charges; '
                           'earliest-departure-first keeps the earliest departure charging, first-come keeps the first '
                           'arrival', KEYS3 + ['%s/Arrival_S' % c for c in CH] + ['%s/Dep_Left_h' % c for c in CH]),
                    t5_body)


# ------------------------------------------------------------------------------------------------ T6
def t6_body(r):
    stage_base(r)
    for c in CH:
        setv('Test/%s_Phases' % c, 1.0)
    arm()
    for c in CH:
        setv('Test/%s_Plug' % c, True)
    rot = {c['id']: c['rotation'] for c in CFG['chargers']}
    want = {c: 1 << (int(rot[c][1]) - 1) for c in CH}           # the grid phase of charger phase 1 as a bit
    ok, _, _, d = until(lambda x: all(N(x, c + '/Offer_Out') == 16 and N(x, c + '/Session_Phases') == want[c]
                                      and max(N(x, '%s/Grid_L%d' % (c, p)) for p in (1, 2, 3)) >= 15.5   # the car follows with a lag
                                      for c in CH), 150, 1.0)
    grid = {c: [N(d, '%s/Grid_L%d' % (c, p)) for p in (1, 2, 3)] for c in CH}
    mapped = all(grid[c][int(rot[c][1]) - 1] >= 15.5 and sum(grid[c]) - grid[c][int(rot[c][1]) - 1] <= 0.5 for c in CH)
    r.check('phase mapping: one single-phase car per grid phase', 'three single-phase cars on %s (%s)' % (
        ', '.join(CH), ', '.join(rot[c] for c in CH)),
        'each charger\'s Session_Phases = the grid phase its phase 1 is wired to (%s), its current on that grid '
        'phase >= 15.5 A and <= 0.5 A on the others; offers 16 A' % [want[c] for c in CH],
        ok and mapped, 'Session_Phases %s; Grid_L1..3 %s; EV_True %s / %s / %s A' % (
            [d[c + '/Session_Phases'] for c in CH], grid, d['Model/EV_True_L1'], d['Model/EV_True_L2'], d['Model/EV_True_L3']))
    # per-phase limits: a skewed building, the tightest phase decides
    setv('Test/Bldg_A', 130.0)
    setv('Test/Skew_Pct', 10.0)
    time.sleep(20)
    arm()
    okh, n, d = hold(lambda x: all(N(x, 'Status/EV_L%d' % p) <= N(x, 'Status/A_L%d' % p) + 0.5
                                   for p in (1, 2, 3)), 60, 1.0)
    r.check('per-phase limits hold', 'Test/Bldg_A 130 A, Skew_Pct 10 (143 / 130 / 117 A: A = 7 / 20 / 33 A)',
            'for 60 s in every read: EV current on each grid phase <= A on that phase + 0.5 A; Monitor (armed 20 s after '
            'the change): main - I_set <= %.1f A on every phase; a single-phase car is limited only by its own phase: '
            'the cars on the looser phases at 16 A' % TOL_A,
            okh and N(d, 'Test/Max_Over') <= TOL_A and N(d, C2 + '/Offer_Out') == 16 and N(d, C3 + '/Offer_Out') == 16,
            '%d reads; EV %s / %s / %s A against A %s / %s / %s A; offers %s; Max_Over %s A' % (
                n, d['Status/EV_L1'], d['Status/EV_L2'], d['Status/EV_L3'], d['Status/A_L1'], d['Status/A_L2'],
                d['Status/A_L3'], offers(d), d['Test/Max_Over']))
    # imbalance within 20 A: two cars on L1 / L2 at 16 A, L3 empty
    setv('Test/Bldg_A', 110.0)
    setv('Test/Skew_Pct', 0.0)
    setv('Test/%s_Plug' % C3, False)
    ok, _, _, d = until(lambda x: N(x, C1 + '/Offer_Out') == 16 and N(x, C2 + '/Offer_Out') == 16 and
                        N(x, C3 + '/State') == 0, 360, 2.0)        # a car paused on L1 by the skew: min pause, fit hold, ramp
    arm()
    okh, n, d = hold(lambda x: not B(x, 'Status/Imb_Act') and not B(x, 'Alarms/Alm_Imbalance') and
                     N(x, 'Status/Imb_A') <= 20.0, 30, 1.0)
    r.check('imbalance <= 20 A, no alarm', '%s unplugged: %s on one phase, %s on another at 16 A, the third phase '
            'empty (16 A imbalance)' % (C3, C1, C2),
            'for 30 s: Imb_A <= 20 A, Imb_Act false, Alm_Imbalance false; Monitor Max_Imb <= 20 A',
            ok and okh and N(d, 'Test/Max_Imb') <= 20.0,
            'Imb_A %s A, Max_Imb %s A, offers %s, %d reads' % (d['Status/Imb_A'], d['Test/Max_Imb'], offers(d), n))
    # the imbalance limit at a test value of 10 A: two single-phase cars on the same grid phase, 6 A each (12 A)
    two = [C1, C2]
    rot1 = {c['id']: c['rotation'] for c in CFG['chargers']}
    ph2 = [k + 1 for k in range(3) if rot1[C2][2 * k + 1] == rot1[C1][1]][0]   # C2's charger phase on C1's grid phase
    for c in CH:
        setv('Test/%s_Plug' % c, False)
    until(lambda x: all(N(x, c + '/State') == 0 for c in CH), 30, 1.0)
    for c in two:
        setv('Test/%s_CarMax' % c, 6.0)
    setv('Test/%s_Car_Ph' % C2, float(ph2))
    for c in two:
        setv('Test/%s_Plug' % c, True)
    ok, _, _, d = until(lambda x: all(N(x, c + '/State') == 2 and N(x, c + '/Session_Phases') == want[C1] for c in two)
                        and N(x, 'Status/Imb_A') >= 11.0, 120, 1.0)
    okh, n, d = hold(lambda x: not B(x, 'Status/Imb_Act') and all(N(x, c + '/State') == 2 for c in two), 20, 1.0)
    r.check('two single-phase cars on one phase within the 20 A limit', '%s and %s single-phase, 6 A cars, both on '
            'grid phase %s (%s car on its charger phase %d)' % (C1, C2, rot1[C1][:2], C2, ph2),
            'both charging on the same grid phase (Session_Phases %d), Imb_A >= 11 A (12 A), for 20 s no imbalance '
            'pause' % want[C1], ok and okh,
            'states %s, Session_Phases %s, Imb_A %s A, %d reads' % ([d[c + '/State'] for c in two],
                                                                    [d[c + '/Session_Phases'] for c in two], d['Status/Imb_A'], n))
    sm = stim(lambda: setv('Set/Imb_Limit', 10.0))
    ok, h, d = trace(lambda x: B(x, 'Alarms/Alm_Imbalance'), 30, 0.5)
    e = event(h, lambda x: B(x, 'Alarms/Alm_Imbalance'))
    lo, hi = delay(sm, e)
    early = [x for x in h if B(x, 'Alarms/Alm_Imbalance') and M(x) - sm[0] < 9.0]
    r.check('a 10 A limit trips: alarm, not before its delay',
            'Set/Imb_Limit 20 -> 10 A with 12 A imbalance (Imb_Delay_S 10 s)',
            'Alm_Imbalance true with hi <= 15 model s and lo >= 9 s (no read with the alarm before 9 s)',
            ok and e[0] is not None and hi <= 15.0 and lo >= 9.0 and not early,
            'alarm after %.0f..%.0f model s; Imb_Act %s' % (lo, hi, d['Status/Imb_Act']))
    ok, _, _, d = until(lambda x: N(x, 'Status/Imb_A') <= 10.0, 20, 1.0)
    st = [N(d, c + '/State') for c in two]
    r.check('one of the two pauses', 'as above',
            'within 20 s: measured Imb_A <= 10 A, exactly one of the two paused (state 3), the other charging, '
            'Imb_Act true', ok and sorted(st) == [2.0, 3.0] and B(d, 'Status/Imb_Act'),
            'Imb_A %s A, states %s, LM log "%s"' % (d['Status/Imb_A'], st, d['Status/LM_Log'][:160]))
    setv('Set/Imb_Limit', 20.0)
    ok, _, _, d = until(lambda x: all(N(x, c + '/State') == 2 for c in two) and
                        not B(x, 'Alarms/Alm_Imbalance'), 300, 2.0)
    r.check('limit back to 20 A: the paused car resumes, alarm clears', 'Set/Imb_Limit 10 -> 20 A',
            'both cars charging and Alm_Imbalance false within 300 s (min pause 120 s + all-fit hold 30 s)',
            ok, 'states %s, alarm %s' % ([d[c + '/State'] for c in two], d['Alarms/Alm_Imbalance']))


def t6():
    return run_test(Result('T6', 'single-phase cars on rotated chargers', 'per-phase limits hold, imbalance <= 20 A; '
                           'at a test limit of 10 A two cars on one phase trip it',
                           KEYS3 + ['Status/EV_L1', 'Status/EV_L2', 'Status/EV_L3', 'Status/Imb_A', 'Status/Imb_Act',
                                    'Alarms/Alm_Imbalance'] + ['%s/Grid_L%d' % (c, p) for c in CH for p in (1, 2, 3)]),
                    t6_body)


# ------------------------------------------------------------------------------------------------ T7
def t7_body(r):
    stage_base(r)
    plug_three(r)
    time.sleep(20)
    sm = stim(lambda: setv('Test/Meter_Freeze', True))
    ok, h, d = trace(lambda x: B(x, 'Status/Static') and B(x, 'Alarms/Alm_Meter') and sum(offers(x)) <= SETS['Static_A'],
                     30, 0.3)
    e = event(h, lambda x: B(x, 'Status/Static'))
    lo, hi = delay(sm, e)
    early = [x for x in h if B(x, 'Meter/Meter_Lost') and M(x) - sm[0] < 4.0]
    r.check('frozen meter: fallback budget within 8 s', 'Test/Meter_Freeze false -> true (no new reading: value and '
            'update counter stand still)',
            'Status/Static true with hi <= 8 model s (5 s stale + margin); lower bound: no read with Meter_Lost '
            'before 4 s (stale time 5 s)',
            e[0] is not None and hi <= 8.0 and not early,
            'static after %.0f..%.0f model s; %d early reads' % (lo, hi, len(early)))
    e2 = event(h, lambda x: B(x, 'Alarms/Alm_Meter'))
    lo2, hi2 = delay(sm, e2)
    r.check('alarm', 'as above', 'Alarms/Alm_Meter true with hi <= 8 model s', e2[0] is not None and hi2 <= 8.0,
            'alarm after %.0f..%.0f model s' % (lo2, hi2))
    r.check('static budget used', 'as above', 'the offers sum <= Static_A (%.0f A) on every phase (three-phase cars: '
            '11 A each) within 30 s' % SETS['Static_A'], ok, 'offers %s, A_L1 %s' % (offers(d), d['Status/A_L1']))
    time.sleep(10)
    arm()
    sm = stim(lambda: setv('Test/Meter_Freeze', False))
    ok, h, d = trace(lambda x: not B(x, 'Status/Static'), 60, 0.3)
    e = event(h, lambda x: not B(x, 'Status/Static'))
    lo, hi = delay(sm, e)
    r.check('good again: dynamic after 30 s', 'Test/Meter_Freeze true -> false',
            'Status/Static false, not before 25 and by 40 model s (Meter_Good_S 30 s)',
            e[0] is not None and lo >= 25.0 and hi <= 40.0, 'dynamic after %.0f..%.0f model s' % (lo, hi))
    ok, _, _, d = until(lambda x: all(N(x, c + '/Offer_Out') == 13 for c in CH), 120, 2.0)
    ups = [N(d, 'Test/%s_MaxUp' % c) for c in CH]
    r.check('back with the slow-up ramp', 'as above',
            'every offer 13 A again within 120 s; Monitor: no single offer increase above Ramp_Step_A (2 A); Alm_Meter '
            'false', ok and all(u <= 2.0 for u in ups) and not B(d, 'Alarms/Alm_Meter'),
            'offers %s, largest steps %s A, alarm %s' % (offers(d), ups, d['Alarms/Alm_Meter']))
    # a bad STATUS (not a frozen value): the phase currents arrive with status fault, the counter goes on
    sm = stim(lambda: setv('Test/Meter_Bad', True))
    ok, h, d = trace(lambda x: B(x, 'Status/Static') and B(x, 'Alarms/Alm_Meter') and sum(offers(x)) <= SETS['Static_A'],
                     30, 0.5)
    r.check('bad status: fallback budget', 'Test/Meter_Bad false -> true (the three currents with status fault, the '
            'update counter still moving)',
            'within 30 s: Status/Static and Alm_Meter true, Meter/Meter_Bad true, IO/Main_L1 not ok, the offers sum '
            '<= Static_A', ok and B(d, 'Meter/Meter_Bad'),
            'static %s, alarm %s, Meter_Bad %s, IO/Main_L1 reads "%s", offers %s' % (
                d['Status/Static'], d['Alarms/Alm_Meter'], d['Meter/Meter_Bad'], d.get('IO/Main_L1'), offers(d)))
    setv('Test/Meter_Bad', False)
    ok, _, _, d = until(lambda x: not B(x, 'Status/Static') and not B(x, 'Alarms/Alm_Meter'), 60, 2.0)
    r.check('status good again: dynamic', 'Test/Meter_Bad true -> false', 'Status/Static and Alm_Meter false within 60 s',
            ok, 'static %s, alarm %s' % (d['Status/Static'], d['Alarms/Alm_Meter']))


def t7():
    return run_test(Result('T7', 'fault: main meter frozen', 'main meter value frozen -> fallback budget within 8 s, '
                           'alarm; good again -> dynamic after 30 s',
                           KEYS3 + ['Meter/Meter_Lost', 'Meter/Meter_Age', 'Meter/Dynamic', 'Alarms/Alm_Meter']), t7_body)


# ------------------------------------------------------------------------------------------------ T8
def t8_body(r):
    stage_base(r)
    plug_three(r)
    time.sleep(20)
    arm()
    fs = BASE[C3 + '/Failsafe_A']
    # (a) the comms of a CHARGING charger are cut: lost, alarm; its current stays in "main minus EV", nothing more
    # to reserve (it had 13 A, its failsafe is 6 A); the model's charger falls back to 6 A after its watchdog
    sm = stim(lambda: setv('Test/%s_Cut' % C3, True))
    ok, h, d = trace(lambda x: B(x, C3 + '/Comms_Lost') and B(x, C3 + '/Alm_Comms'), 30, 0.3)
    e = event(h, lambda x: B(x, C3 + '/Comms_Lost'))
    lo, hi = delay(sm, e)
    early = [x for x in h if B(x, C3 + '/Comms_Lost') and M(x) - sm[0] < 8.0]
    r.check('(a) charging charger: comms lost within 13 s, alarm', 'Test/%s_Cut false -> true while it charges at '
            '13 A (its readings freeze, its heartbeat stops)' % C3,
            '%s/Comms_Lost true with hi <= 13 model s (10 s + margin), not before 8 s; Alm_Comms true, State 6' % C3,
            ok and e[0] is not None and hi <= 13.0 and not early and N(d, C3 + '/State') == 6,
            'lost after %.0f..%.0f model s; %d early reads; alarm %s; state %s' % (
                lo, hi, len(early), d[C3 + '/Alm_Comms'], d[C3 + '/State']))
    d = wait_model(90)
    others = [N(d, c + '/Offer_Out') for c in (C1, C2)]
    want = min(16.0, float(int(N(d, 'Status/A_L1') / 2)))
    r.check('(a) the others get the rest', 'as above, 90 model s later (the model\'s charger is at its failsafe 6 A)',
            'both other chargers at min(16, A_L1 / 2) and above the 13 A they had; Reserve_L1..3 = 0 (it had more '
            'than its failsafe when it was lost); Monitor main - I_set <= %.1f A' % TOL_A,
            all(o == want and o > 13 for o in others) and all(N(d, 'Status/Reserve_L%d' % p) == 0 for p in (1, 2, 3))
            and N(d, 'Test/Max_Over') <= TOL_A,
            'offers %s (wanted %g), A %s / %s / %s A, reserve %s, lost charger really draws %s A, Max_Over %s A' % (
                others, want, d['Status/A_L1'], d['Status/A_L2'], d['Status/A_L3'], d['Status/Reserve_L1'],
                d['Model/EV_True_L1'], d['Test/Max_Over']))
    setv('Test/%s_Cut' % C3, False)
    ok, _, _, d = until(lambda x: not B(x, C3 + '/Comms_Lost') and not B(x, C3 + '/Alm_Comms'), 30, 1.0)
    r.check('(a) comms back: alarm clears', 'Test/%s_Cut true -> false' % C3, 'Comms_Lost and Alm_Comms false within 30 s',
            ok, 'lost %s, alarm %s, state %s' % (d[C3 + '/Comms_Lost'], d[C3 + '/Alm_Comms'], d[C3 + '/State']))
    # (b) the comms of an IDLE charger are cut: it could start at its failsafe unseen -> that is reserved
    setv('Test/%s_Plug' % C3, False)
    ok, _, _, d = until(lambda x: N(x, C3 + '/State') == 0 and N(x, C3 + '/Grid_L1') < 0.5, 30, 1.0)
    if not ok:
        raise RuntimeError('stage: %s not available after the unplug (state %s)' % (C3, d[C3 + '/State']))
    time.sleep(5)
    sm = stim(lambda: setv('Test/%s_Cut' % C3, True))

    def reserved(x):
        return all(N(x, 'Status/Reserve_L%d' % p) == fs for p in (1, 2, 3))
    ok, h, d = trace(lambda x: reserved(x) and B(x, C3 + '/Alm_Comms'), 30, 0.3)
    e = event(h, reserved)
    lo, hi = delay(sm, e)
    r.check('(b) idle charger: failsafe current reserved within 13 s', 'Test/%s_Cut false -> true with no car on it '
            '(0 A)' % C3,
            'Status/Reserve_L1..3 = %g A (%s/Failsafe_A) with hi <= 13 model s; Alm_Comms true' % (fs, C3),
            ok and e[0] is not None and hi <= 13.0, 'reserved after %.0f..%.0f model s; alarm %s' % (
                lo, hi, d[C3 + '/Alm_Comms']))
    d = wait_model(60)
    others = [N(d, c + '/Offer_Out') for c in (C1, C2)]
    a1 = N(d, 'Status/A_L1')
    r.check('(b) the reserve is off the budget', 'as above, 60 model s later',
            'A_L1 = I_set - building - reserve = %.0f +-2 A; the others within it (16 A each), Max_Over <= %.1f A' % (
                SETS['I_Set'] - BASE['Test/Bldg_A'] - fs, TOL_A),
            abs(a1 - (SETS['I_Set'] - BASE['Test/Bldg_A'] - fs)) <= 2.0 and sum(others) <= a1 + 0.5
            and all(o == 16 for o in others) and N(d, 'Test/Max_Over') <= TOL_A,
            'A_L1 %s A, reserve %s A, offers %s, Max_Over %s A' % (d['Status/A_L1'], d['Status/Reserve_L1'], others,
                                                                 d['Test/Max_Over']))


def t8():
    return run_test(Result('T8', 'fault: one charger\'s comms cut', 'one charger\'s comms cut -> failsafe current '
                           'reserved within 13 s, alarm, the others redistributed',
                           KEYS3 + ['Status/Reserve_L1', '%s/Comms_Lost' % C3, '%s/Alm_Comms' % C3]), t8_body)


# ------------------------------------------------------------------------------------------------ verbs
def state():
    d = snap()
    keys = ['Clock/TF', 'Clock/Time_Text', 'Meter/Dynamic', 'Status/Static', 'Status/Episode', 'Status/A_L1',
            'Status/A_L2', 'Status/A_L3', 'Status/N_Charging', 'Status/N_Paused'] + \
        ['%s/%s' % (c, k) for c in CH for k in ('State_Text', 'Offer_Out')]
    print('  '.join('%s=%s' % (k, d.get(k)) for k in keys))
    f = forced()
    print('forced: %s' % (', '.join(x[0] for x in f) if f else 'nothing'))
    return True


def restore():
    return base()[0]


def main():
    verbs = {'base': restore, 'restore': restore, 'state': state, 't1': t1, 't2': t2, 't3': t3, 't4': t4, 't5': t5,
             't6': t6, 't7': t7, 't8': t8}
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
