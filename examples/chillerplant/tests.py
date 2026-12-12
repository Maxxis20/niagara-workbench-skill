#!/usr/bin/env python3
"""tests.py - the chiller plant's tests on the RUNNING station (stage A: the unit types, T1..T3; stage B: the
mechanical plant, T4..T9, T11, T12, T14).

  tests.py base        the plant to its base state (see BASE), every value read back; plant Auto
  tests.py restore     base, then wait until the plant runs again by itself (step 4, a chiller running)
  tests.py t1          pump type on P11: start, hand speed, run feedback lost, run hours   -> results-T1.txt
  tests.py t2          chiller type on CH01: no start without evaporator flow, start, leaving water -> results-T2.txt
  tests.py t3          chiller type on CH01: fault during run, pump run-on, reset and min off -> results-T3.txt
  tests.py t4          start-up: load 0 -> 40 kW at 20 degC, order, CH01 running within 4 min -> results-T4.txt
  tests.py t5          stage up: 40 -> 160 kW at 25 degC, order, gaps, supply 30 min after   -> results-T5.txt
  tests.py t6          stage down: 160 -> 30 kW, order, min run / min off kept              -> results-T6.txt
  tests.py t7          rotation at 06:00: run hours 1200 / 1000, lead CH01 -> CH02, supply  -> results-T7.txt
  tests.py t8          CH02 fault at 50 kW: CH01 within 2 min, alarm B, supply in 20 min    -> results-T8.txt
  tests.py t9          P01 fault while CH01 runs: CH01 off within 5 s, alarm A              -> results-T9.txt
  tests.py t11         reset: AHU01 valve forced (counts double), set value falls; trim to R 0 -> results-T11.txt
  tests.py t12         pumps: P11 fault -> P12 within 10 s, dp in 60 s; Monday 10:00 changeover -> results-T12.txt
  tests.py t14         no demand: off after 20 min, run-ons 120 s / 180 s / 5 min, restart  -> results-T14.txt
  tests.py state       a few lines of the present state

Every test sets its own stage (from `base`), restores at the end through `base` and READS EVERY RESTORE BACK (a
mismatch is a failed check). Pass / fail of a check is the exit code of `nweb wait` or an explicit comparison of
values read from the station, never a printed value. A verb exits 0 only if every check passed. One station test
at a time (never two runs in parallel).

The station is reached only through `W` (default: the skill's `nia.sh web` with the station password in the
environment variable NIA_STATION_PW): BOX, no screen.
Timing: one call takes about 0.4 s, and nobody knows where in that call the station acted. A delay is therefore
reported as two bounds: `lo` (from the return of the write to the start of the read that saw it) and `hi` (from the
start of the write to the return of that read). An upper limit is judged on `hi`, a lower limit on `lo`. Reads
around a limit are staggered 0.2 s apart (`burst`), so the resolution is about 0.2 s plus one call.
"""
import csv
import io
import os
import shlex
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SK = next(p for p in (os.path.join(HERE, '..', '..', 'scripts'), os.path.join(HERE, '..', '..', 'skill', 'scripts'))
          if os.path.isdir(p))                                   # the skill's scripts: public repo layout, or beside skill/
W = shlex.split(os.environ.get('W', '%s web --password-env %s' % (os.path.join(SK, 'nia.sh'),
                                                                  os.environ.get('NIA_STATION_PW_ENV', 'NIA_STATION_PW'))))
P = '/ChillerPlant'
PUMPS = ('P01', 'P02', 'P11', 'P12', 'P21')
CHILLERS = ('CH01', 'CH02')
SENS = ('TT01', 'TT02', 'TT03', 'TT11', 'TT12', 'TT21', 'FT01', 'PDT01')
CLOCK_HOUR = 0.5          # every test starts on the model clock's Monday 00:30: night load 10 kW, hours away from
#                           the events (rotation 06:00, changeover Monday 10:00), so none falls into a test

# The base state: writable -> the value its fallback must have. Nothing forced (no in1 / in8 anywhere).
BASE = {'Clock/TF': 1.0, 'Clock/Jump_To': -1.0, 'Clock/Clock_Station': False,
        'Set/Plant_Auto': True, 'Set/FC_Enable': True, 'Set/CHW_Max': 14.0, 'Set/Duty_Sel': 0.0, 'Set/Lead_Sel': 0.0,
        'Test/OAT': 20.0, 'Test/OAT_RampTo': 20.0, 'Test/OAT_RampKph': 5.0, 'Test/Load_Mode': 0.0,
        'Test/Load_kW': 40.0, 'Test/Load_Scale': 1.0, 'Test/Tank_Preset_T': 12.0, 'Test/OAT_Ramp': False,
        'Test/Tank_Preset': False, 'Test/Gly_Preset': False, 'Test/Sec_Flow_Fault': False, 'Test/Arm': False,
        'Cons/AHU01_SA_Dev': 0.0}
for _p in PUMPS:
    BASE.update({_p + '/HOA': 2.0, _p + '/Hand_Speed': 50.0, 'Test/%s_Trip' % _p: False, 'Test/%s_NoFb' % _p: False})
for _c in CHILLERS:
    BASE.update({_c + '/HOA': 2.0, _c + '/Lockout': False, _c + '/Viol_Reset': False, _c + '/LWT_Own': 7.0,
                 _c + '/Min_Run': 900.0, _c + '/Min_Off': 600.0, _c + '/Run_On': 120.0, _c + '/Fail_Time': 120.0,
                 _c + '/No_Flow_Time': 5.0, 'Test/%s_Trip' % _c: False})
for _s in SENS:
    BASE.update({'Test/F_' + _s: 0.0, 'Test/FV_' + _s: 0.0})

LOG = []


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
    """{path below the plant: out.value as text} of every component with an `out` under base, in one read."""
    return {r[0].replace('slot:' + P + '/', ''): r[1].strip()
            for r in rows('select slotPath, out.value from baja:Component where out != null', base, retry) if len(r) > 1}


def N(d, k):
    return float(d[k].replace(',', ''))


def B(d, k):
    v = d[k].lower()
    if v not in ('true', 'false'):
        raise ValueError('%s is not a boolean: %s' % (k, d[k]))
    return v == 'true'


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
    """Write a writable's set value (its fallback). Returns (start, return) of the call."""
    return invoke(path, 'set', fmt(v))


def pulse(path, seconds=1.5):
    setv(path, True)
    time.sleep(seconds)
    setv(path, False)


def wait(path, lo, hi, hold, timeout, every=1):
    """nweb wait: True if the value stayed within lo..hi for hold s before the timeout (its exit code)."""
    rc, out = web('wait', P + '/' + path, lo, hi, '--hold', hold, '--timeout', timeout, '--every', every)
    lines = [x for x in out.strip().splitlines() if x.strip()]
    return rc == 0, (lines[-1] if lines else '')


def until(cond, timeout, every=1.0, base=P):
    """Poll until cond(snapshot) is true. Returns (ok, start of that read, its return, snapshot)."""
    end = time.time() + timeout
    while True:
        a = time.time()
        d = snap(base)
        b = time.time()
        if cond(d):
            return True, a, b, d
        if b > end:
            return False, a, b, d
        time.sleep(every)


def hold(cond, seconds, every=1.0, base=P):
    """cond(snapshot) must be true in every read for `seconds`. Returns (ok, reads, first failing snapshot)."""
    end = time.time() + seconds
    n = 0
    while True:
        d = snap(base)
        n += 1
        if not cond(d):
            return False, n, d
        if time.time() >= end:
            return True, n, d
        time.sleep(every)


def burst(t_from, t_to, step=0.2, base=P):
    """Reads staggered `step` s apart between two wall times: [(start, return, snapshot)] in start order."""
    res, ths = [], []

    def one(t):
        time.sleep(max(0.0, t - time.time()))
        a = time.time()
        try:
            d = snap(base, retry=0)
        except Exception:                      # a lost read is a missing sample, nothing more
            return
        res.append((a, time.time(), d))
    t = max(t_from, time.time())
    while t <= t_to:
        th = threading.Thread(target=one, args=(t,))
        th.start()
        ths.append(th)
        t += step
    for th in ths:
        th.join()
    return sorted(res, key=lambda x: x[0])


def forced():
    """Every control point under the plant with an active in1 (emergency) or in8 (override)."""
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


# ------------------------------------------------------------------------------------------------ base
def base(auto=True, clock=True):
    """The base state; returns (ok, what differed before, problems after the read-back)."""
    want = dict(BASE)
    want['Set/Plant_Auto'] = auto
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
    time.sleep(1.5)
    for u in PUMPS + CHILLERS:                      # the latches of every unit and of the plant
        invoke(u + '/Reset_Pulse', 'fire')
    invoke('Set/Fault_Reset', 'fire')
    for c in CHILLERS:
        setv(c + '/Viol_Reset', True)
    time.sleep(1.5)
    for c in CHILLERS:
        setv(c + '/Viol_Reset', False)
    # duty pump P11 and lead CH01 (a unit taken out of Auto hands its role over and does not take it back)
    d = snap()
    for point, sel, name in (('Sec/Duty', 'Set/Duty_Sel', 'duty pump'), ('Status/Lead', 'Set/Lead_Sel', 'lead chiller')):
        if N(d, point) != 1:
            before.append('%s = %s (base 1)' % (point, d[point]))
            setv(sel, 1.0)
            ok, _, _, d2 = until(lambda x: N(x, point) == 1, 15)
            setv(sel, 0.0)
            if not ok:
                say('base: %s did not go back to 1 (%s)' % (name, d2[point]))
    if clock:                                        # model clock to Monday 00:30
        setv('Clock/Jump_To', CLOCK_HOUR)
        ok, _, _, d2 = until(lambda x: CLOCK_HOUR - 0.01 <= N(x, 'Clock/Hour') <= CLOCK_HOUR + 0.2 and N(x, 'Clock/Day') == 0, 10)
        setv('Clock/Jump_To', -1.0)
        if not ok:
            say('base: the model clock did not jump (%s)' % d2['Clock/Time_Text'])
    time.sleep(2.5)                                  # the reset pulses (2 s) are over
    # read everything back
    bad = []
    fb = fallbacks()
    for k, v in want.items():
        if differs(fb.get(k, '?'), v):
            bad.append('%s reads %s, wanted %s' % (k, fb.get(k), fmt(v)))
    for path, e, o in forced():
        bad.append('%s still forced' % path)
    d = snap()
    for k, v in want.items():                        # and the value that is really out (no link overrides it)
        if k in d and differs(d[k], v):
            bad.append('%s out reads %s, wanted %s' % (k, d[k], fmt(v)))
    for point in ('Sec/Duty', 'Status/Lead'):
        if N(d, point) != 1:
            bad.append('%s reads %s, wanted 1' % (point, d[point]))
    for u in PUMPS + CHILLERS:
        if B(d, u + '/Lock_Out'):
            bad.append('%s still locked out' % u)
    for c in CHILLERS:
        if B(d, c + '/Viol_MinRun') or B(d, c + '/Viol_MinOff'):
            bad.append('%s violation flag still set' % c)
    if B(d, 'Status/Frost'):
        bad.append('frost trip still latched')
    say('base (plant %s): %d value(s) differed before%s; read back %d values: %s' % (
        'Auto' if auto else 'off', len(before), (': ' + '; '.join(before)) if before else '', len(want),
        'all equal, nothing forced' if not bad else 'PROBLEMS: ' + '; '.join(bad)))
    return not bad, before, bad


def plant_off(min_off=False):
    """Plant Off and standing still: sequence step 0, no pump and no chiller running (and, for a chiller test, both
    chillers past their min off time). The waiting runs at TF 5 (dp loop still closed), then 10; back to TF 1."""
    setv('Set/Plant_Auto', False)
    setv('Clock/TF', 5.0)
    ok, _, _, d = until(lambda x: N(x, 'Status/Step') == 0, 420, 2.0)
    if not ok:
        setv('Clock/TF', 1.0)
        raise RuntimeError('stage: the plant did not reach step 0 (step %s)' % d['Status/Step'])
    setv('Clock/TF', 10.0)

    def still(x):
        return (not any(B(x, p + '/Run_Fb') for p in PUMPS) and not any(B(x, c + '/Running') for c in CHILLERS)
                and all(N(x, c + '/State') == 0 for c in CHILLERS)
                and (not min_off or all(N(x, c + '/Min_Off_Left') == 0 for c in CHILLERS)))
    ok, _, _, d = until(still, 200, 2.0)
    setv('Clock/TF', 1.0)
    if not ok:
        raise RuntimeError('stage: the plant does not stand still (CH01 state %s, min off left %s)' % (
            d['CH01/State'], d['CH01/Min_Off_Left']))
    ok, _, _, d = until(lambda x: N(x, 'Clock/TF') == 1, 5)
    if not ok:
        raise RuntimeError('stage: TF did not go back to 1')
    return d


# ------------------------------------------------------------------------------------------------ results
class Result:
    def __init__(self, name, title, asks):
        self.name, self.title, self.asks = name, title, asks
        self.checks, self.stage, self.t0 = [], [], time.time()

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
        path = os.path.join(HERE, 'results-%s.txt' % self.name)
        with open(path, 'w') as f:
            f.write('%s  %s\n' % (self.name, self.title))
            f.write('OVERALL: %s   (%d of %d checks passed)\n' % ('PASS' if self.ok else 'FAIL',
                                                                 sum(1 for c in self.checks if c[3]), len(self.checks)))
            f.write('run: %s .. %s, station Bench, %s, by tests.py %s over BOX\n' % (
                time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.t0)), time.strftime('%H:%M:%S'), P,
                self.name.lower()))
            f.write('asks: %s\n' % self.asks)
            f.write('delays: lo..hi = from the return of the write to the start of the read that saw it .. from the\n'
                    '        start of the write to the return of that read; an upper limit is judged on hi, a lower on lo\n')
            f.write('\nstage\n')
            for s in self.stage:
                f.write('  - %s\n' % s)
            f.write('\nchecks\n')
            for i, (title, stim, cond, ok, seen) in enumerate(self.checks, 1):
                f.write('%2d. [%s] %s\n' % (i, 'PASS' if ok else 'FAIL', title))
                f.write('      stimulus : %s\n      pass if  : %s\n      seen     : %s\n' % (stim, cond, seen))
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
        ok, before, bad = base(auto=True)
        r.check('restore read back', 'base: %d writables to their base values (TF 1, plant Auto, every HOA 2, no test '
                'fault, load by the clock), overrides released, latches reset, duty P11, lead CH01, model clock Monday '
                '00:30' % len(BASE),
                'every fallback and every out reads its base value, no point forced, no unit locked out',
                ok, ('restored: ' + '; '.join(before) if before else 'nothing differed') +
                (' | all read back equal' if ok else ' | NOT RESTORED: ' + '; '.join(bad)))
    except Exception as e:
        r.check('restore read back', 'base', 'every value reads its base value', False, '%s: %s' % (type(e).__name__, e))
    r.write()
    return r.ok


def bounds(w, s):
    """lo..hi of a delay: write (start, return), read (start, return)."""
    return max(0.0, s[0] - w[1]), s[1] - w[0]


# ------------------------------------------------------------------------------------------------ T1 pump
def t1_body(r):
    u = 'P11'
    ok, before, bad = base(auto=False)
    if not ok:
        raise RuntimeError('stage: base not reached: %s' % '; '.join(bad))
    d = plant_off()
    r.note('base, then plant Off (Set/Plant_Auto false), waited at TF 5 / 10 for sequence step 0 and every pump '
           'stopped; TF 1 again. Before the stage: %s' % ('; '.join(before) if before else 'already at base'))
    r.note('P11 HOA 2, Run_Fb %s, State %s, Starts %s, Run_Hours %s h; timers as generated (fail-to-start 10 s)' % (
        d[u + '/Run_Fb'], d[u + '/State'], d[u + '/Starts'], d[u + '/Run_Hours']))
    starts0 = N(d, u + '/Starts')

    # 1. start
    w = setv(u + '/HOA', 1.0)
    ok, a, b, d = until(lambda x: B(x, u + '/Run_Fb'), 10 - 0.5, 0.2, P + '/' + u)
    lo, hi = bounds(w, (a, b))
    r.check('start: running within 10 s', 'P11/HOA 2 -> 1 (Hand) with the pump stopped',
            'P11/Run_Fb true, hi <= 10.0 s; Cmd_Out true; Starts +1',
            ok and hi <= 10.0 and B(d, u + '/Cmd_Out'),
            'Run_Fb %s after %.1f..%.1f s, Cmd_Out %s, State %s' % (d[u + '/Run_Fb'], lo, hi, d[u + '/Cmd_Out'], d[u + '/State']))
    ok, line = wait(u + '/Run_Fb', 'true', 'true', 5, 12)
    d = snap(P + '/' + u)
    r.check('start: stays running, one start counted', 'as above', 'nweb wait Run_Fb true held 5 s (exit 0); Starts = before + 1; State 2',
            ok and N(d, u + '/Starts') == starts0 + 1 and N(d, u + '/State') == 2,
            'wait exit %s (%s); Starts %s -> %s; State %s' % (0 if ok else 1, line, starts0, d[u + '/Starts'], d[u + '/State']))

    # 2. hand speed
    setv(u + '/Hand_Speed', 80.0)
    ok, a, b, d = until(lambda x: abs(N(x, u + '/Speed_Out') - 80) <= 0.1, 8, 0.5, P + '/' + u)
    r.check('hand speed followed (80 %)', 'P11/Hand_Speed 50 -> 80 in Hand', 'P11/Speed_Out = 80 +-0.1 % within 8 s', ok,
            'Speed_Out %s %%' % d[u + '/Speed_Out'])
    setv(u + '/Hand_Speed', 50.0)
    ok, line = wait(u + '/Speed_Out', 49.9, 50.1, 30, 40)
    m = rows("select slotPath, sAct.value from program:Program where name = 'M_P11'")
    sact = float(m[0][1]) if m and len(m[0]) > 1 else float('nan')
    r.check('Hand 50 % holds 50 %', 'P11/Hand_Speed 80 -> 50 in Hand',
            'nweb wait P11/Speed_Out within 49.9..50.1 % held 30 s (exit 0); the drive in the model at 50 +-0.5 %',
            ok and abs(sact - 50) <= 0.5, 'wait exit %s (%s); model drive speed %s %%' % (0 if ok else 1, line, sact))

    # 3. run hours against the model clock and the wall clock
    def edge():                                      # the moment the 0.01 h display of the counter steps (TF 1)
        v0 = N(snap(P + '/' + u), u + '/Run_Hours')
        end = time.time() + 60
        while time.time() < end:
            a = time.time()
            x = snap()
            b = time.time()
            if N(x, u + '/Run_Hours') != v0:
                return (a + b) / 2, N(x, u + '/Run_Hours'), N(x, 'Clock/Model_S'), x
            time.sleep(0.5)
        raise RuntimeError('P11/Run_Hours did not step in 60 s at TF 1')
    tA, hA, mA, d = edge()
    setv('Clock/TF', 60.0)
    time.sleep(3)
    a = time.time(); x1 = snap(); t1_ = (a + time.time()) / 2
    time.sleep(120)
    a = time.time(); x2 = snap(); t2_ = (a + time.time()) / 2
    setv('Clock/TF', 1.0)
    okt, _, _, _ = until(lambda x: N(x, 'Clock/TF') == 1, 5)
    tB, hB, mB, d = edge()
    dh, dm = hB - hA, mB - mA
    rate = (N(x2, 'Clock/Model_S') - N(x1, 'Clock/Model_S')) / (t2_ - t1_)
    per_h = dh / (dm / 3600.0) if dm > 0 else float('nan')
    r.check('run hours: 1 h of model time counts 1.00 h +-1 %',
            'P11 running in Hand; TF 1 -> 60 for 123 s real, then 1; P11/Run_Hours and Clock/Model_S read in the same '
            'read at two steps of the counter display (0.01 h), at TF 1',
            'counter delta / model clock delta within 0.99..1.01 h per h, over at least 1 h of model time; pump '
            'running throughout (Starts unchanged)',
            okt and dm >= 3600 and 0.99 <= per_h <= 1.01 and N(d, u + '/Starts') == starts0 + 1 and B(d, u + '/Run_Fb'),
            'Run_Hours %.2f -> %.2f = %.2f h; Model_S %.0f -> %.0f = %.0f s = %.3f h; %.4f h counted per model hour; '
            'Starts %s' % (hA, hB, dh, mA, mB, dm, dm / 3600.0, per_h, d[u + '/Starts']))
    r.check('model clock against the wall clock at TF 60', 'Clock/TF 60, two reads of Clock/Model_S %.1f s apart' % (t2_ - t1_),
            'model seconds per real second within 60 +-1 % (59.4..60.6); read timing +-0.25 s each',
            59.4 <= rate <= 60.6, 'Model_S %s -> %s in %.2f s real = %.2f model s per s; so %.2f h of model time in '
            '%.1f s real, counted %.2f h' % (x1['Clock/Model_S'], x2['Clock/Model_S'], t2_ - t1_, rate,
                                             dm / 3600.0, tB - tA, dh))

    # 4. run feedback lost
    w = setv('Test/P11_NoFb', True)
    s = burst(w[1] + 8.0, w[1] + 8.4, 0.2, P + '/' + u)
    early = [x for x in s if x[0] >= w[1] + 8.0]
    ok8 = bool(early) and all(not B(x[2], u + '/Alm_Fault') and B(x[2], u + '/Cmd_Out') and not B(x[2], u + '/Lock_Out') for x in early)
    r.check('run feedback lost: no alarm before the delay ends', 'Test/P11_NoFb false -> true (the motor runs on, the feedback is gone)',
            'in every read started 8.0 s or more after the return of the write (lo >= 8.0): P11/Alm_Fault false, '
            'Cmd_Out true, Lock_Out false',
            ok8, '%d read(s) at lo %s s: Alm_Fault %s, Cmd_Out %s' % (
                len(early), ', '.join('%.1f' % (x[0] - w[1]) for x in early),
                ', '.join(x[2][u + '/Alm_Fault'] for x in early), ', '.join(x[2][u + '/Cmd_Out'] for x in early)))
    s = burst(time.time(), w[0] + 12.6, 0.2, P + '/' + u)
    hit = [x for x in s if B(x[2], u + '/Alm_Fault') and not B(x[2], u + '/Cmd_Out')]
    first = min(hit, key=lambda x: x[1]) if hit else None
    lo, hi = bounds(w, first[:2]) if first else (float('nan'), float('nan'))
    r.check('run feedback lost: fault alarm within 12 s, command dropped', 'as above',
            'a read with P11/Alm_Fault true and Cmd_Out false, hi <= 12.0 s; State 3 (fail to start), Lock_Out true',
            bool(first) and hi <= 12.0 and N(first[2], u + '/State') == 3 and B(first[2], u + '/Lock_Out'),
            ('Alm_Fault true and Cmd_Out false after %.1f..%.1f s, State %s, Speed_Out %s' % (
                lo, hi, first[2][u + '/State'], first[2][u + '/Speed_Out'])) if first else
            'not seen in %d reads up to %.1f s' % (len(s), (s[-1][1] - w[0]) if s else 0))
    # the latch holds without the cause, a reset clears it, the pump starts again
    setv('Test/P11_NoFb', False)
    okh, n, d = hold(lambda x: B(x, u + '/Lock_Out') and B(x, u + '/Alm_Fault') and not B(x, u + '/Cmd_Out')
                     and not B(x, u + '/Run_Fb'), 6, 1.0, P + '/' + u)
    r.check('fault is latched', 'Test/P11_NoFb true -> false, no reset, HOA still Hand',
            'for 6 s in every read: Lock_Out true, Alm_Fault true, Cmd_Out false, Run_Fb false', okh,
            '%d reads, last: Lock_Out %s, Alm_Fault %s, Cmd_Out %s, Run_Fb %s' % (
                n, d[u + '/Lock_Out'], d[u + '/Alm_Fault'], d[u + '/Cmd_Out'], d[u + '/Run_Fb']))
    w = invoke(u + '/Reset_Pulse', 'fire')
    # (the counter and the state come from the pump's Core one tick after the feedback: they are part of the wait)
    ok, a, b, d = until(lambda x: B(x, u + '/Run_Fb') and not B(x, u + '/Alm_Fault') and N(x, u + '/Starts') == starts0 + 2
                        and N(x, u + '/State') == 2, 9.5, 0.2, P + '/' + u)
    lo, hi = bounds(w, (a, b))
    r.check('reset: alarm gone, pump runs again', 'P11/Reset_Pulse fire (HOA still Hand)',
            'P11/Run_Fb true, Alm_Fault false, State 2 and Starts = before + 2, hi <= 10 s', ok and hi <= 10,
            'after %.1f..%.1f s: Run_Fb %s, Alm_Fault %s, Starts %s' % (lo, hi, d[u + '/Run_Fb'], d[u + '/Alm_Fault'], d[u + '/Starts']))
    # Off
    w = setv(u + '/HOA', 0.0)
    ok, a, b, d = until(lambda x: not B(x, u + '/Run_Fb') and N(x, u + '/Speed_Out') == 0 and N(x, u + '/State') == 0,
                        5, 0.2, P + '/' + u)
    r.check('Off stops the pump', 'P11/HOA 1 -> 0 (Off)', 'P11/Run_Fb false, Speed_Out 0 and State 0 within 5 s', ok,
            'Run_Fb %s, Speed_Out %s, State %s' % (d[u + '/Run_Fb'], d[u + '/Speed_Out'], d[u + '/State']))


def t1():
    return run_test(Result('T1', 'pump type, on P11 (variable speed)',
                           'start -> running within 10 s; run feedback removed -> fault alarm within 12 s, command '
                           'dropped; Hand 50 % holds 50 %; 1 h model time counts 1.00 h +-1 %'), t1_body)


# ------------------------------------------------------------------------------------------------ T2, T3 chiller
def chiller_stage(r, p01_hoa):
    """Plant Off; CH01's surroundings by hand: secondary flow (P11 Hand 70 %), glycol flow (P21 Hand), fans 100 %,
    load 40 kW, the tank at 12 degC, CH01 on its own set value (7 degC)."""
    ok, before, bad = base(auto=False)
    if not ok:
        raise RuntimeError('stage: base not reached: %s' % '; '.join(bad))
    plant_off(min_off=True)
    r.note('base, then plant Off (Set/Plant_Auto false), waited at TF 5 / 10 for sequence step 0, everything stopped '
           'and both chillers past min off; TF 1 again. Before the stage: %s' % ('; '.join(before) if before else 'already at base'))
    setv('Test/Load_Mode', 1.0)
    setv('Test/Load_kW', 40.0)
    setv('P01/HOA', float(p01_hoa))
    setv('P11/Hand_Speed', 70.0)
    setv('P11/HOA', 1.0)
    setv('P21/HOA', 1.0)
    invoke('IO/Fans', 'override', 'value=100')
    invoke('CH01/Own_SP', 'emergencyActive')
    setv('Test/Tank_Preset_T', 12.0)
    pulse('Test/Tank_Preset')
    ok, _, _, d = until(lambda x: B(x, 'P11/Flow_Proven') and B(x, 'P21/Flow_Proven') and B(x, 'CH01/Gly_OK')
                        and abs(N(x, 'CH01/LWT_SP') - 7.0) < 0.05 and N(x, 'CH01/State') == 0
                        and N(x, 'CH01/Min_Off_Left') == 0 and not B(x, 'P01/Run_Fb'), 40)
    if not ok:
        raise RuntimeError('stage: not ready (P11 proven %s, P21 proven %s, LWT_SP %s, CH01 state %s)' % (
            d['P11/Flow_Proven'], d['P21/Flow_Proven'], d['CH01/LWT_SP'], d['CH01/State']))
    r.note('Test/Load_Mode 1 with Load_kW 40; P11 Hand 70 %% (flow %s l/s, proven), P21 Hand (proven, CH01/Gly_OK '
           'true), IO/Fans override 100 %%, tank preset 12 degC (TT01 %s), CH01/Own_SP forced true: LWT_SP %s degC; '
           'P01 HOA %d; CH01 HOA 2, State 0, Min_Off_Left 0' % (d['IO/FT01'], d['IO/TT01'], d['CH01/LWT_SP'], p01_hoa))
    return d


def t2_body(r):
    c = 'CH01'
    d = chiller_stage(r, 0)
    starts0 = N(d, c + '/Starts')
    # 1. enable without evaporator flow
    w = setv(c + '/HOA', 1.0)
    ok, a, b, d = until(lambda x: N(x, c + '/Wait_On') == 1, 5, 0.3)
    okh, n, d = hold(lambda x: N(x, c + '/Wait_On') == 1 and N(x, c + '/State') == 1 and not B(x, c + '/Running')
                     and not B(x, c + '/Enable_Out') and not B(x, c + '/Enable') and not B(x, 'P01/Cmd_Out')
                     and x[c + '/Wait_Text'] == 'no evaporator flow' and x[c + '/State_Text'] == 'WAITING FOR FLOW', 20, 1.0)
    r.check('no start without evaporator flow, "no flow" shown', 'CH01/HOA 2 -> 1 (Hand) with P01 HOA 0 (stopped), glycol flow proven',
            'for 20 s in every read: Wait_On 1 with Wait_Text "no evaporator flow", State 1 (waiting for flow), '
            'Running false, Enable false, Enable_Out false, P01/Cmd_Out false',
            ok and okh, '%d reads over 20 s; last: Wait_On %s "%s", State %s "%s", Running %s, Enable_Out %s, Evap_OK %s' % (
                n, d[c + '/Wait_On'], d[c + '/Wait_Text'], d[c + '/State'], d[c + '/State_Text'], d[c + '/Running'],
                d[c + '/Enable_Out'], d[c + '/Evap_OK']))
    # 2. the interlock holds against an operator forcing the enable
    invoke(c + '/Enable', 'emergencyActive')
    okh, n, d = hold(lambda x: B(x, c + '/Enable') and not B(x, c + '/Enable_Out') and B(x, c + '/Ilk_Act')
                     and not B(x, c + '/Running'), 10, 1.0)
    invoke(c + '/Enable', 'emergencyAuto')
    ok, _, _, d2 = until(lambda x: not B(x, c + '/Enable'), 5, 0.5)
    r.check('interlock holds against a forced enable', 'CH01/Enable forced true (emergency override) with P01 stopped, released after 10 s',
            'for 10 s in every read: Enable true, Enable_Out false, Ilk_Act true, Running false; Enable false after the release',
            okh and ok, '%d reads; last: Enable %s, Enable_Out %s, Ilk_Act %s, Running %s; after release Enable %s' % (
                n, d[c + '/Enable'], d[c + '/Enable_Out'], d[c + '/Ilk_Act'], d[c + '/Running'], d2[c + '/Enable']))
    # 3. P01 on -> running within 130 s
    w = setv('P01/HOA', 2.0)
    ok, line = wait(c + '/Running', 'true', 'true', 1, 127)
    t_seen = time.time()
    d = snap()
    r.check('P01 on: CH01 running within 130 s', 'P01/HOA 0 -> 2 (Auto; CH01 requests its pump)',
            'nweb wait CH01/Running true (exit 0) returned <= 130.0 s after the start of the write; State 3; Starts +1',
            ok and t_seen - w[0] <= 130.0 and N(d, c + '/State') == 3 and N(d, c + '/Starts') == starts0 + 1,
            'wait exit %s (%s), returned %.1f s after the write; State %s, Starts %s -> %s, P01/Flow_Proven %s' % (
                0 if ok else 1, line, t_seen - w[0], d[c + '/State'], starts0, d[c + '/Starts'], d['P01/Flow_Proven']))
    # 4. leaving water at its set value +-0.5 K within 10 min at 40 kW
    sp = N(d, c + '/LWT_SP')
    left = 600 - (time.time() - w[0]) - 3
    ok, line = wait(c + '/T_Leave', sp - 0.5, sp + 0.5, 60, max(left, 61))
    t_done = time.time()
    d = snap()
    r.check('leaving water at its set value +-0.5 K within 10 min at 40 kW', 'as above; Test/Load_kW 40, tank from 12 degC',
            'nweb wait CH01/T_Leave within LWT_SP +-0.5 K (%.1f..%.1f) held 60 s (exit 0), the 60 s complete <= 600 s '
            'after P01 on; the load still 40 kW' % (sp - 0.5, sp + 0.5),
            ok and t_done - w[0] <= 600 and abs(N(d, 'Model/Load_Tot') - 40) < 0.1,
            'wait exit %s (%s), complete %.0f s after P01 on; LWT_SP %s, T_Leave %s, T_Enter %s, CH01 Q %s kW (load '
            '%s %%), model load %s kW, served %s kW, TT01 %s, TT02 %s' % (
                0 if ok else 1, line, t_done - w[0], d[c + '/LWT_SP'], d[c + '/T_Leave'], d[c + '/T_Enter'], d[c + '/Q'],
                d[c + '/Load'], d['Model/Load_Tot'], d['Model/Served'], d['IO/TT01'], d['IO/TT02']))
    r.check('no alarm, no violation flag', '-', 'CH01 Alm_Fault, Alm_FailStart, Alm_NoFlow, Viol_MinRun, Viol_MinOff all false',
            not any(B(d, c + '/' + k) for k in ('Alm_Fault', 'Alm_FailStart', 'Alm_NoFlow', 'Viol_MinRun', 'Viol_MinOff')),
            ', '.join('%s %s' % (k, d[c + '/' + k]) for k in ('Alm_Fault', 'Alm_FailStart', 'Alm_NoFlow', 'Viol_MinRun', 'Viol_MinOff')))


def t2():
    return run_test(Result('T2', 'chiller type, interlock and start, on CH01 (60 kW) with P01',
                           'enable with P01 stopped -> no start, "no flow" shown; P01 on -> running within 130 s, '
                           'leaving water at its set value +-0.5 K within 10 min at 40 kW'), t2_body)


def alarm_records(source_part, since, cls='ChillerPlant_B'):
    """Alarm records of class `cls` whose source contains source_part, raised at `since` (wall time) or later."""
    rc, out = web('alarms', 'list', '--class', cls, retry=1)
    if rc:
        raise RuntimeError('alarms list failed: %s' % out.strip()[-200:])
    hits = []
    for row in list(csv.reader(io.StringIO(out.lstrip('﻿'))))[1:]:
        if len(row) > 12 and source_part in row[2]:
            try:
                ts = time.mktime(time.strptime(' '.join(row[0].split(' ')[:3]), '%d-%b-%y %I:%M:%S %p'))
            except ValueError:
                continue
            if ts >= since - 30:                   # the station's clock and this machine's may differ a little
                hits.append(row)
    return hits


def t3_body(r):
    c = 'CH01'
    d = chiller_stage(r, 2)
    setv(c + '/HOA', 1.0)
    ok, line = wait(c + '/Running', 'true', 'true', 5, 140)
    if not ok:
        raise RuntimeError('stage: CH01 did not start (%s)' % line)
    d = snap()
    starts0 = N(d, c + '/Starts')
    min_off, run_on = N(d, c + '/Min_Off'), N(d, c + '/Run_On')
    r.note('CH01 HOA 1 (Hand): running (State %s, Starts %s), P01 running (Cmd_Out %s); Min_Off %s s, Run_On %s s; '
           'the run is younger than min run (Min_Run_Left %s s)' % (
               d[c + '/State'], d[c + '/Starts'], d['P01/Cmd_Out'], d[c + '/Min_Off'], d[c + '/Run_On'], d[c + '/Min_Run_Left']))
    # 1. fault during run -> disabled within 2 s, alarm
    w = setv('Test/CH01_Trip', True)
    s = burst(time.time(), w[0] + 3.0, 0.2)
    hit = [x for x in s if not B(x[2], c + '/Enable_Out')]
    first = min(hit, key=lambda x: x[1]) if hit else None
    lo, hi = bounds(w, first[:2]) if first else (float('nan'), float('nan'))
    m_trip = N(first[2], 'Clock/Model_S') if first else float('nan')
    r.check('fault during run: disabled within 2 s', 'Test/CH01_Trip false -> true while CH01 runs (unit fault)',
            'a read with CH01/Enable_Out false, hi <= 2.0 s',
            bool(first) and hi <= 2.0,
            ('Enable_Out false after %.1f..%.1f s (Running %s, State %s)' % (lo, hi, first[2][c + '/Running'], first[2][c + '/State']))
            if first else 'not seen in %d reads up to %.1f s' % (len(s), (s[-1][1] - w[0]) if s else 0))
    ok, a, b, d = until(lambda x: B(x, c + '/Alm_Fault') and N(x, c + '/State') == 5, 5, 0.3)
    time.sleep(1.5)
    recs = alarm_records('/' + c + '/Alm_Fault', w[0])
    r.check('fault during run: alarm', 'as above',
            'CH01/Alm_Fault true and State 5 (locked out) within 5 s; a new record of class ChillerPlant_B from '
            'CH01/Alm_Fault in state Offnormal; no min-run violation flagged (a fault is not one)',
            ok and len(recs) >= 1 and recs[-1][5].lower() == 'offnormal' and not B(d, c + '/Viol_MinRun'),
            'Alm_Fault %s, State %s "%s", Fault_Latched %s, Viol_MinRun %s; %d new record(s): %s' % (
                d[c + '/Alm_Fault'], d[c + '/State'], d[c + '/State_Text'], d[c + '/Fault_Latched'], d[c + '/Viol_MinRun'],
                len(recs), ('"%s" %s, priority %s, %s' % (recs[-1][11], recs[-1][5], recs[-1][4], recs[-1][0])) if recs else '-'))
    # 2. P01 runs on 120 s, then stops
    need = 100.0 - (time.time() - w[1]) + 1.0
    ok, line = wait('P01/Cmd_Out', 'true', 'true', need, need + 6)
    t_held = time.time() - w[1]
    r.check('P01 runs on: still running 100 s after the fault', 'as above (run-on %s s)' % d[c + '/Run_On'],
            'nweb wait P01/Cmd_Out true held without a break (exit 0) until lo >= 100 s after the fault',
            ok and t_held >= 100.0, 'wait exit %s (%s); held until %.1f s after the return of the write' % (0 if ok else 1, line, t_held))
    ok, a, b, d = until(lambda x: not B(x, 'P01/Cmd_Out'), 130.0 - (time.time() - w[0]) - 0.6, 0.5)
    lo, hi = bounds(w, (a, b))
    r.check('P01 stops after the run-on, by 130 s', 'as above', 'P01/Cmd_Out false, hi <= 130.0 s (and not before 100 s, the check above)',
            ok and hi <= 130.0, 'P01/Cmd_Out %s after %.1f..%.1f s; CH01 Running %s, State %s, Pump_Req %s' % (
                d['P01/Cmd_Out'], lo, hi, d[c + '/Running'], d[c + '/State'], d[c + '/Pump_Req']))
    # 3. no restart before the reset
    setv('Test/CH01_Trip', False)
    okh, n, d = hold(lambda x: N(x, c + '/State') == 5 and not B(x, c + '/Running') and not B(x, c + '/Enable_Out')
                     and B(x, c + '/Alm_Fault') and N(x, c + '/Wait_On') == 4, 20, 1.0)
    r.check('no restart before the reset', 'Test/CH01_Trip true -> false (the fault is gone), HOA still Hand (requesting), no reset',
            'for 20 s in every read: State 5, Running false, Enable_Out false, Alm_Fault true, Wait_On 4 (reset needed)',
            okh, '%d reads; last: State %s, Running %s, Enable_Out %s, Alm_Fault %s, Wait_On %s "%s"' % (
                n, d[c + '/State'], d[c + '/Running'], d[c + '/Enable_Out'], d[c + '/Alm_Fault'], d[c + '/Wait_On'], d[c + '/Wait_Text']))
    # 4. reset: no restart before min off
    wr = invoke(c + '/Reset_Pulse', 'fire')
    ok, a, b, d = until(lambda x: N(x, c + '/State') == 0 and N(x, c + '/Wait_On') == 3 and not B(x, c + '/Alm_Fault'), 6, 0.3)
    since_trip = (a + b) / 2 - (w[0] + w[1]) / 2          # TF 1 so far: model time = real time
    left = N(d, c + '/Min_Off_Left')
    r.check('reset: alarm gone, waits for min off', 'CH01/Reset_Pulse fire, HOA still Hand',
            'within 6 s: State 0, Wait_On 3 (min off time), Alm_Fault false, Running false; Min_Off_Left = Min_Off - '
            'time since the fault, +-5 s (min off counts from the stop)',
            ok and not B(d, c + '/Running') and abs(left - (min_off - since_trip)) <= 5,
            'State %s, Wait_On %s "%s", Alm_Fault %s; Min_Off_Left %s s at %.0f s after the fault (expected %.0f)' % (
                d[c + '/State'], d[c + '/Wait_On'], d[c + '/Wait_Text'], d[c + '/Alm_Fault'], d[c + '/Min_Off_Left'],
                since_trip, min_off - since_trip))
    setv('Clock/TF', 10.0)
    early, n, end, seen, last = [], 0, time.time() + left / 10.0 + 40, None, d
    while time.time() < end:
        x = snap()
        n += 1
        last = x
        if N(x, c + '/Min_Off_Left') > 20 and (B(x, c + '/Running') or B(x, c + '/Enable_Out') or N(x, c + '/State') >= 2):
            early.append('Min_Off_Left %s: Running %s, Enable_Out %s, State %s' % (
                x[c + '/Min_Off_Left'], x[c + '/Running'], x[c + '/Enable_Out'], x[c + '/State']))
        if B(x, c + '/Running'):
            seen = x
            break
        time.sleep(0.3)
    setv('Clock/TF', 1.0)
    okt, _, _, _ = until(lambda x: N(x, 'Clock/TF') == 1, 5)
    m_run = N(seen, 'Clock/Model_S') if seen else float('nan')
    r.check('no restart before min off', 'Clock/TF 1 -> 10 while waiting (min off %s s of model time), then 1' % d[c + '/Min_Off'],
            'in every read with Min_Off_Left > 20 s: Running false, Enable_Out false, State < 2; the model clock between '
            'the fault and running again >= Min_Off (%.0f s)' % min_off,
            not early and seen is not None and m_run - m_trip >= min_off,
            '%d reads, %d early; Clock/Model_S %.0f at the fault, %.0f running again: %.0f s off' % (n, len(early), m_trip, m_run, m_run - m_trip)
            + (' | early: ' + '; '.join(early[:3]) if early else ''))
    d = snap()
    r.check('then running again, min off not violated', 'as above',
            'CH01/Running true after min off; Starts = before + 1; the station\'s own latch Viol_MinOff false (start '
            'before min off, judged on the running feedback); TF 1 read back',
            seen is not None and okt and N(d, c + '/Starts') == starts0 + 1 and not B(d, c + '/Viol_MinOff') and B(d, c + '/Running'),
            'Running %s, State %s, Starts %s -> %s, Viol_MinOff %s, Viol_MinRun %s, TF %s' % (
                d[c + '/Running'], d[c + '/State'], starts0, d[c + '/Starts'], d[c + '/Viol_MinOff'], d[c + '/Viol_MinRun'], d['Clock/TF']))


def t3():
    return run_test(Result('T3', 'chiller type, fault during run, on CH01 (60 kW) with P01',
                           'fault during run -> disabled within 2 s, alarm, P01 runs on 120 s then stops; no restart '
                           'before reset and min off'), t3_body)


# ------------------------------------------------------------------------------------------------ stage B helpers
# Plant tests run in model time: delays are measured on Clock/Model_S, read in the same snapshot as the values. A
# stimulus is bracketed by a read before and a read after the write (model s m0, m1); an event between two reads of
# a trace (model s of the read before, of the read that saw it). A delay is then lo..hi = (event read before - m1)
# .. (event read - m0): an upper limit is judged on hi, a lower limit on lo, as in stage A. Model_S is whole
# seconds and a Program value comes one tick late (0.5 model s): lower limits allow 2 s for that where stated.
TF_PLANT = 5.0            # model time factor of the plant tests: the dp loop stays calm up to about 5
DAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
VALVES = ('CR101', 'CR102', 'CR103', 'CR104', 'CR105', 'CR106', 'CR107', 'CR108', 'AHU01', 'REST')


def M(d):
    return N(d, 'Clock/Model_S')


def set_tf(tf):
    setv('Clock/TF', float(tf))
    ok, _, _, d = until(lambda x: abs(N(x, 'Clock/TF') - tf) < 0.01, 6, 0.5)
    if not ok:
        raise RuntimeError('Clock/TF does not read %s (%s)' % (tf, d['Clock/TF']))
    return d


def setslot(path, v):
    """Write a Program slot (not a writable point; nweb set). Used for the run hours of T7."""
    rc, out = web('set', P + '/' + path, fmt(v))
    if rc:
        raise RuntimeError('set %s %s failed: %s' % (path, v, out.strip()[-300:]))


def clock_min(d):
    """Minutes since Monday 00:00 from Clock/Time_Text ("Mon 06:00"; Clock/Hour prints only 0.01 h = 36 s)."""
    day, hm = d['Clock/Time_Text'].split()
    hh, mm = hm.split(':')
    return DAYS.index(day) * 1440 + int(hh) * 60 + int(mm)


def jump(hour):
    """The model clock to Monday `hour` (Clock/Jump_To, then -1 again)."""
    setv('Clock/Jump_To', float(hour))
    ok, _, _, d = until(lambda x: hour - 0.01 <= N(x, 'Clock/Hour') <= hour + 0.2 and N(x, 'Clock/Day') == 0, 10, 0.5)
    setv('Clock/Jump_To', -1.0)
    if not ok:
        raise RuntimeError('the model clock did not jump to %.3f h (%s)' % (hour, d['Clock/Time_Text']))
    return d


def stim(write):
    """A stimulus bracketed by two reads: (m0, m1, (write start, return), read before, read after)."""
    d0 = snap()
    w = write()
    d1 = snap()
    return M(d0), M(d1), w, d0, d1


def trace(keys, stop, timeout, every=1.0):
    """Reads of the whole plant until stop(read) or `timeout` real s. Keeps `keys`, Clock/Model_S and
    Clock/Time_Text of every read (not the whole read: a long trace would not fit). Returns (ok, [read], last)."""
    keys = tuple(keys) + ('Clock/Model_S', 'Clock/Time_Text')
    hist, end = [], time.time() + timeout
    while True:
        a = time.time()
        d = snap()
        b = time.time()
        rec = {k: d[k] for k in keys}
        rec['_a'], rec['_b'] = a, b
        hist.append(rec)
        if stop(d):
            return True, hist, d
        if b > end:
            return False, hist, d
        time.sleep(every)


def event(hist, pred, start=0):
    """The first read from `start` on with pred(read): (index, model s of the read before it, of that read); the
    event happened between the two. (None, nan, nan) if no read has it."""
    for i in range(start, len(hist)):
        if pred(hist[i]):
            return i, (M(hist[i - 1]) if i > 0 else float('nan')), M(hist[i])
    return None, float('nan'), float('nan')


def delay(sm, ev):
    """lo..hi in model s from a stimulus (stim) to an event (event)."""
    return ev[1] - sm[1], ev[2] - sm[0]


def span(hist, e1, e2):
    """lo..hi in model s between two events of one trace (e2 after e1)."""
    i1, i2 = e1[0], e2[0]
    if i1 is None or i2 is None or i2 <= i1:
        return float('nan'), float('nan')
    return M(hist[i2 - 1]) - M(hist[i1]), M(hist[i2]) - (M(hist[i1 - 1]) if i1 > 0 else float('nan'))


def wait_model(target, tf, every=2.0):
    """Until Clock/Model_S >= target."""
    d = snap()
    ok, _, _, d = until(lambda x: M(x) >= target, max(1.0, (target - M(d)) / tf) + 30, every)
    if not ok:
        raise RuntimeError('model clock did not reach %.0f s (%s)' % (target, d['Clock/Model_S']))
    return d


def monitor(seconds, tf):
    """Test/Monitor armed for `seconds` model s: the extremes are judged in the station every tick (Max_Dev, Min_Dev
    of supply minus set value, Max_DpErr, Min_TT03). Returns (ok, the last read while armed); disarmed again."""
    setv('Test/Arm', True)
    ok, _, _, d = until(lambda x: B(x, 'Test/Arm') and N(x, 'Test/Armed_S') >= seconds, seconds / tf + 30, 2.0)
    setv('Test/Arm', False)
    return ok, d


def stage_log(d):
    """Status/Stage_Log as [(model s of Staging, mask, normal change)] ("f": a change forced by availability,
    start or stop, not bound to the gap)."""
    out = []
    for e in d['Status/Stage_Log'].split(','):
        e = e.strip()
        if ':' in e:
            t, m = e.split(':', 1)
            out.append((float(t), int(m.rstrip('f')), not m.endswith('f')))
    return out


def new_changes(d0, d):
    """The Staging log entries written between two reads (by the change counter)."""
    n = int(round(N(d, 'Status/Stage_Changes') - N(d0, 'Status/Stage_Changes')))
    return (stage_log(d)[-n:] if n > 0 else []), n


def viol(d):
    return ['%s/%s' % (c, k) for c in CHILLERS for k in ('Viol_MinRun', 'Viol_MinOff') if B(d, c + '/' + k)]


def ch_text(d):
    return ', '.join('%s %s "%s" running %s' % (c, d[c + '/State'], d[c + '/State_Text'], d[c + '/Running'])
                     for c in CHILLERS)


def plant_stage(r, load_kw, oat, mask, settle, timeout, extra=None, prep=None, tf=TF_PLANT):
    """The plant running by itself: base (plant Auto), Test/Load_Mode 1 with load_kw, Test/OAT oat, prep() (more
    stage writes), then at TF tf until sequence step 4 with exactly the chillers of `mask` running (and extra(read)),
    held `settle` model s, within `timeout` model s. TF stays at tf. Returns the last read."""
    ok, before, bad = base(auto=True)
    if not ok:
        raise RuntimeError('stage: base not reached: %s' % '; '.join(bad))
    setv('Test/Load_Mode', 1.0)
    setv('Test/Load_kW', float(load_kw))
    setv('Test/OAT', float(oat))
    if prep:
        prep()
    set_tf(tf)

    masks = tuple(mask) if isinstance(mask, (tuple, list)) else (mask,)

    def ready(x):
        m = int(N(x, 'Status/Mask'))
        return (N(x, 'Status/Step') == 4 and m in masks
                and all(B(x, c + '/Running') == bool(m & (1 << i)) for i, c in enumerate(CHILLERS))
                and (extra is None or extra(x)))
    end = time.time() + timeout / tf + 30
    while True:
        ok, _, _, d = until(ready, max(1.0, end - time.time()), 2.0)
        if ok:
            okh, n, d = hold(ready, settle / tf, 2.0)
            if okh:
                break
        if time.time() > end:
            raise RuntimeError('stage: not settled in %.0f model s (step %s, mask %s, lead %s, %s)' % (
                timeout, d['Status/Step'], d['Status/Mask'], d['Status/Lead'], ch_text(d)))
    r.note('base (plant Auto)%s; Test/Load_Mode 1, Load_kW %g, OAT %g; TF %g; waited for step 4, mask %s with exactly '
           'its chillers running%s, held %g model s' % (
               (': ' + '; '.join(before)) if before else ', already at base', load_kw, oat, tf,
               ' or '.join(str(m) for m in masks),
               ' and the test\'s own condition' if extra else '', settle))
    r.note('at the stimulus: %s; stage %s, lead %s, duty %s; TT01 %s, CHW_SP %s, DP_SP %s, PDT01 %s, R %s %%, '
           'load %s kW, clock %s' % (ch_text(d), d['Status/Stage'], d['Status/Lead'], d['Sec/Duty'], d['IO/TT01'],
                                     d['Seq/CHW_SP'], d['Seq/DP_SP'], d['IO/PDT01'], d['Status/R'], d['Model/Load_Tot'],
                                     d['Clock/Time_Text']))
    return d


# ------------------------------------------------------------------------------------------------ T4 start-up
def t4_body(r):
    ok, before, bad = base(auto=False)
    if not ok:
        raise RuntimeError('stage: base not reached: %s' % '; '.join(bad))
    setv('Test/Load_Mode', 1.0)
    setv('Test/Load_kW', 0.0)
    plant_off(min_off=True)
    set_tf(10.0)                                     # demand off needs every valve < 5 % for 20 min
    ok, _, _, d = until(lambda x: not B(x, 'Status/Demand'), 1300 / 10.0 + 30, 2.0)
    set_tf(1.0)
    if not ok:
        raise RuntimeError('stage: demand did not go off with load 0 (Dem_Off_Timer %s)' % d['Status/Dem_Off_Timer'])
    setv('Set/Plant_Auto', True)
    okh, n, d = hold(lambda x: N(x, 'Status/Step') == 0 and not B(x, 'Status/Demand'), 10, 1.0)
    if not okh:
        raise RuntimeError('stage: the plant does not stay off without demand (step %s)' % d['Status/Step'])
    r.note('base, Test/Load_Mode 1 with Load_kW 0, plant Off until everything stood still and both chillers were past '
           'min off, demand off (waited at TF 10); plant Auto again: step 0 held 10 s; TF 1 for the whole test (a start-'
           'up is 4 min). Before the stage: %s' % ('; '.join(before) if before else 'already at base'))
    r.note('OAT %s degC (mechanical, mode %s), duty %s, lead %s, CH01 Min_Off_Left %s, TT01 %s' % (
        d['IO/TT21'], d['Status/Mode'], d['Sec/Duty'], d['Status/Lead'], d['CH01/Min_Off_Left'], d['IO/TT01']))
    starts0 = N(d, 'CH01/Starts')
    sm = stim(lambda: setv('Test/Load_kW', 40.0))
    keys = ('Status/Demand', 'Status/Step', 'Sec/Duty', 'P11/Run_Fb', 'P12/Run_Fb', 'Status/Sec_Flow', 'P21/Run_Fb',
            'P21/Flow_Proven', 'P01/Run_Fb', 'P01/Flow_Proven', 'P02/Run_Fb', 'CH01/State', 'CH01/Enable_Out',
            'CH01/Running', 'CH02/Enable_Out', 'CH02/Running', 'Alarms/Alm_StepFail', 'IO/V01')
    ok, h, d = trace(keys, lambda x: B(x, 'CH01/Running') and N(x, 'Status/Step') == 4, 330, 0.3)

    # 1. demand after 2 min, not before
    ev = event(h, lambda x: B(x, 'Status/Demand'))
    lo, hi = delay(sm, ev)
    r.check('demand on after 2 min, not before', 'Test/Load_kW 0 -> 40 (stand-in valves open, plant Off, TF 1)',
            'Status/Demand true; lo >= 118 s (2 min; 2 s for the whole model seconds and the valves one tick late)',
            ev[0] is not None and lo >= 118, 'Demand true after %.0f..%.0f model s, %d reads' % (lo, hi, len(h)))

    # 2. the order, each step after the previous one proven
    names = ('P11/Run_Fb', 'Status/Sec_Flow', 'P21/Run_Fb', 'P21/Flow_Proven', 'P01/Run_Fb', 'P01/Flow_Proven',
             'CH01/Enable_Out', 'CH01/Running')
    first = {k: event(h, lambda x, k=k: B(x, k)) for k in names}
    seq = [first[k][0] for k in ('P11/Run_Fb', 'P21/Run_Fb', 'P01/Run_Fb', 'CH01/Running')]
    order = all(i is not None for i in seq) and all(seq[j] < seq[j + 1] for j in range(3))
    bad = [x for x in h if (B(x, 'P21/Run_Fb') and not B(x, 'Status/Sec_Flow'))
           or (B(x, 'P01/Run_Fb') and not B(x, 'P21/Flow_Proven'))
           or (B(x, 'CH01/Enable_Out') and not B(x, 'P01/Flow_Proven'))]
    r.check('order: secondary, P21, P01, CH01, each after the previous one proven', 'as above',
            'first reads with P11 (duty) running < P21 running < P01 running < CH01 running; in no read P21 runs '
            'without secondary flow proven, P01 without P21 proven, CH01 enabled without P01 proven',
            order and not bad,
            '; '.join('%s at %s s' % (k, '-' if first[k][0] is None else '%.0f' % (first[k][2] - sm[0]))
                      for k in names) + '; %d read(s) out of order' % len(bad))

    # 3. CH01 running within 4 min
    lo, hi = delay(sm, first['CH01/Running'])
    r.check('CH01 running within 4 min', 'as above', 'CH01/Running true, hi <= 240 model s after the load step',
            first['CH01/Running'][0] is not None and hi <= 240,
            'CH01 running after %.0f..%.0f model s (step 4 after %s s)' % (
                lo, hi, '-' if event(h, lambda x: N(x, 'Status/Step') == 4)[0] is None else
                '%.0f' % (event(h, lambda x: N(x, 'Status/Step') == 4)[2] - sm[0])))

    # 4. a clean start
    ok2, _, _, d = until(lambda x: N(x, 'CH01/Starts') == starts0 + 1, 5, 0.5)
    other = [x for x in h if B(x, 'P12/Run_Fb') or B(x, 'P02/Run_Fb') or B(x, 'CH02/Enable_Out')]
    fails = [x for x in h if B(x, 'Alarms/Alm_StepFail')]
    r.check('a clean start: no step timeout, nothing else started', 'as above',
            'Alarms/Alm_StepFail false in every read (step timeout 60 s); P12, P02 and CH02 never on; then step 4, '
            'stage 1 (mask 1), CH01 Starts + 1, V01 0 % (mechanical)',
            ok2 and not other and not fails and N(d, 'Status/Step') == 4 and N(d, 'Status/Mask') == 1
            and N(d, 'IO/V01') == 0,
            '%d read(s) with a step timeout, %d with P12 / P02 / CH02; step %s, stage %s, mask %s, Starts %s -> %s, '
            'V01 %s' % (len(fails), len(other), d['Status/Step'], d['Status/Stage'], d['Status/Mask'], starts0,
                        d['CH01/Starts'], d['IO/V01']))


def t4():
    return run_test(Result('T4', 'plant start-up from Off, 40 kW at 20 degC',
                           'load 0 -> 40 kW at 20 degC: order secondary, P21, P01, CH01; CH01 running within 4 min'),
                    t4_body)


# ------------------------------------------------------------------------------------------------ T5, T6 staging
def t5_body(r):
    tf = TF_PLANT
    plant_stage(r, 40.0, 25.0, 1, 300, 4000,
                extra=lambda x: N(x, 'Status/Up_Timer') == 0 and N(x, 'Status/Lead') == 1
                and N(x, 'Status/Sup_Dev') <= 1.0)
    sm = stim(lambda: setv('Test/Load_kW', 160.0))
    d0 = sm[3]
    keys = ('Status/Mask', 'Status/Stage', 'Status/Stage_Changes', 'CH01/Running', 'CH02/Running', 'Status/Up_Timer',
            'Status/Sup_Dev', 'Seq/CHW_SP', 'IO/TT01', 'Status/R')
    ok, h, d = trace(keys, lambda x: N(x, 'Status/Mask') == 3 and B(x, 'CH01/Running') and B(x, 'CH02/Running'),
                     3600 / tf + 30, 1.0)
    new, n = new_changes(d0, d)

    # 1. in order
    r.check('stages in order', 'Test/Load_kW 40 -> 160 at OAT 25 degC, lead CH01 at stage 1 (CH01), TF %g' % tf,
            'new Staging log entries (masks) exactly 2 (CH02 alone), then 3 (both), both normal changes; then stage 3 '
            'with CH01 and CH02 running, within 3600 model s',
            ok and [m for _, m, _ in new] == [2, 3] and all(nm for _, _, nm in new) and N(d, 'Status/Stage') == 3,
            '%d change(s): %s; stage %s, mask %s; %s' % (
                n, ', '.join('%.0f:%d%s' % (t, m, '' if nm else 'f') for t, m, nm in new) or '-', d['Status/Stage'],
                d['Status/Mask'], ch_text(d)))

    # 2. at least 10 min apart (gaps in the station's own log; the first change against the load step from reads)
    ev = event(h, lambda x: N(x, 'Status/Stage_Changes') > N(d0, 'Status/Stage_Changes'))
    lo1, hi1 = delay(sm, ev)
    gaps = [new[j + 1][0] - new[j][0] for j in range(len(new) - 1)]
    r.check('stage changes >= 10 min apart', 'as above',
            'first change lo >= 600 model s after the load step (up delay 10 min); every gap between the new log '
            'entries >= 600 model s (Staging\'s own clock)',
            ev[0] is not None and lo1 >= 600 and len(gaps) >= 1 and all(g >= 600 for g in gaps),
            'first change after %.0f..%.0f model s; gaps %s s' % (lo1, hi1, ', '.join('%.0f' % g for g in gaps) or '-'))

    # 3. supply 30 min after the last change
    if not ok:
        r.check('supply within set value + 1.5 K 30 min after the last stage', 'as above', 'stage 3 reached first',
                False, 'stage 3 not reached')
    else:
        ev3 = event(h, lambda x: N(x, 'Status/Mask') == 3)
        wait_model(ev3[2] + 1800, tf)
        okm, dm = monitor(600, tf)
        r.check('supply within set value + 1.5 K 30 min after the last stage', 'as above, then 30 min of model time',
                'Test/Monitor armed from 30 min after the read that first saw mask 3, for 600 model s: Max_Dev (TT01 '
                'minus Seq/CHW_SP, every tick in the station) <= 1.5 K; Armed_S >= 600',
                okm and N(dm, 'Test/Max_Dev') <= 1.5,
                'Max_Dev %s K, Min_Dev %s K over %s model s; at the end TT01 %s, CHW_SP %s, R %s %%, %s' % (
                    dm['Test/Max_Dev'], dm['Test/Min_Dev'], dm['Test/Armed_S'], dm['IO/TT01'], dm['Seq/CHW_SP'],
                    dm['Status/R'], ch_text(dm)))
    d = snap()
    r.check('min run / min off kept', 'the whole test', 'the station\'s latches CH01 / CH02 Viol_MinRun, Viol_MinOff '
            'all false', not viol(d), 'set: %s' % (', '.join(viol(d)) or 'none'))


def t5():
    return run_test(Result('T5', 'stage up, 40 -> 160 kW at 25 degC',
                           '40 -> 160 kW at 25 degC: stages in order, >= 10 min apart, supply within set value + 1.5 K '
                           '30 min after the last'), t5_body)


def t6_body(r):
    tf = TF_PLANT
    plant_stage(r, 160.0, 25.0, 3, 60, 6000, extra=lambda x: N(x, 'Status/Lead') == 1)
    d = snap()
    r.note('violation latches before the stimulus (then reset): %s' % (', '.join(viol(d)) or 'none'))
    for c in CHILLERS:
        setv(c + '/Viol_Reset', True)
    time.sleep(1.5)
    for c in CHILLERS:
        setv(c + '/Viol_Reset', False)
    sm = stim(lambda: setv('Test/Load_kW', 30.0))
    d0 = sm[3]
    st0 = {c: N(d0, c + '/Starts') for c in CHILLERS}
    keys = ('Status/Mask', 'Status/Stage', 'Status/Stage_Changes', 'CH01/Running', 'CH02/Running', 'Status/Down_Timer',
            'Status/Sup_Dev', 'CH01/Viol_MinRun', 'CH01/Viol_MinOff', 'CH02/Viol_MinRun', 'CH02/Viol_MinOff')
    ok, h, d = trace(keys, lambda x: N(x, 'Status/Mask') == 1 and B(x, 'CH01/Running') and not B(x, 'CH02/Running'),
                     3600 / tf + 30, 1.0)
    new, n = new_changes(d0, d)
    e_off = event(h, lambda x: not B(x, 'CH01/Running'))
    e_on = event(h, lambda x: B(x, 'CH01/Running'), (e_off[0] or 0) + 1) if e_off[0] is not None else (None, 0, 0)
    e2 = event(h, lambda x: not B(x, 'CH02/Running'))

    # 1. in order
    r.check('stages down in order', 'Test/Load_kW 160 -> 30, stage 3 (both), lead CH01, TF %g' % tf,
            'new Staging log entries (masks) exactly 2 (CH02 alone: CH01 stops), then 1 (CH01: starts again, CH02 '
            'stops), both normal changes; then stage 1, CH01 running, CH02 off, within 3600 model s',
            ok and [m for _, m, _ in new] == [2, 1] and all(nm for _, _, nm in new) and e_on[0] is not None
            and e2[0] is not None and N(d, 'Status/Stage') == 1,
            '%d change(s): %s; CH01 stopped at %s s, ran again at %s s, CH02 stopped at %s s (model s after the load '
            'step); %s' % (n, ', '.join('%.0f:%d%s' % (t, m, '' if nm else 'f') for t, m, nm in new) or '-',
                           '-' if e_off[0] is None else '%.0f' % (e_off[2] - sm[0]),
                           '-' if e_on[0] is None else '%.0f' % (e_on[2] - sm[0]),
                           '-' if e2[0] is None else '%.0f' % (e2[2] - sm[0]), ch_text(d)))

    # 2. delays and gaps
    ev = event(h, lambda x: N(x, 'Status/Stage_Changes') > N(d0, 'Status/Stage_Changes'))
    lo1, hi1 = delay(sm, ev)
    gaps = [new[j + 1][0] - new[j][0] for j in range(len(new) - 1)]
    r.check('down delay 15 min, changes >= 10 min apart', 'as above',
            'first change lo >= 900 model s after the load step (down delay 15 min); every gap between the new log '
            'entries >= 600 model s',
            ev[0] is not None and lo1 >= 900 and len(gaps) >= 1 and all(g >= 600 for g in gaps),
            'first change after %.0f..%.0f model s; gaps %s s' % (lo1, hi1, ', '.join('%.0f' % g for g in gaps) or '-'))

    # 3. no run < 15 min, 4. no restart < 10 min after a stop
    time.sleep(2.0)
    d = snap()
    r.check('no run shorter than 15 min', 'as above',
            'the station\'s latches CH01 / CH02 Viol_MinRun false (a run that ended before Min_Run 900 s, judged on '
            'the running feedback, not by a fault)',
            not B(d, 'CH01/Viol_MinRun') and not B(d, 'CH02/Viol_MinRun'),
            'CH01 Viol_MinRun %s, CH02 Viol_MinRun %s; Starts CH01 %s -> %s, CH02 %s -> %s' % (
                d['CH01/Viol_MinRun'], d['CH02/Viol_MinRun'], st0['CH01'], d['CH01/Starts'], st0['CH02'],
                d['CH02/Starts']))
    lo, hi = span(h, e_off, e_on)
    r.check('no restart within 10 min of a stop', 'as above',
            'the latches CH01 / CH02 Viol_MinOff false; CH01\'s off time between its stop and its restart lo >= 600 '
            'model s; CH01 Starts + 1, CH02 Starts + 0',
            not B(d, 'CH01/Viol_MinOff') and not B(d, 'CH02/Viol_MinOff') and lo >= 600
            and N(d, 'CH01/Starts') == st0['CH01'] + 1 and N(d, 'CH02/Starts') == st0['CH02'],
            'Viol_MinOff CH01 %s, CH02 %s; CH01 off %.0f..%.0f model s' % (
                d['CH01/Viol_MinOff'], d['CH02/Viol_MinOff'], lo, hi))


def t6():
    return run_test(Result('T6', 'stage down, 160 -> 30 kW',
                           '160 -> 30 kW: in order, no run < 15 min, no restart < 10 min after a stop'), t6_body)


# ------------------------------------------------------------------------------------------------ T7 rotation
def t7_body(r):
    tf = TF_PLANT
    # 10 kW: the night load the profile has at 06:00 (without the profile, so nothing moves with the clock)
    d = plant_stage(r, 10.0, 20.0, 1, 120, 3600,
                    extra=lambda x: N(x, 'Status/Lead') == 1 and N(x, 'CH01/Min_Run_Left') == 0
                    and N(x, 'CH02/Min_Off_Left') == 0)
    h0 = {c: N(d, c + '/Run_Hours') for c in CHILLERS}
    want = {'CH01': 1200.0, 'CH02': 1000.0}
    try:
        for c in CHILLERS:
            setslot(c + '/Core/runHours', want[c])
        ok, _, _, d = until(lambda x: all(abs(N(x, c + '/Run_Hours') - want[c]) < 0.05 for c in CHILLERS), 10, 0.5)
        if not ok:
            raise RuntimeError('stage: run hours not taken (CH01 %s, CH02 %s)' % (
                d['CH01/Run_Hours'], d['CH02/Run_Hours']))
        r.note('run hours set in the Programs (CH01/Core/runHours, CH02/Core/runHours): CH01 %s h, CH02 %s h (were %.2f, '
               '%.2f: put back at the end, plus what they counted); Set/Rot_Thr %s h, Set/Lead_Sel %s (auto)' % (
                   d['CH01/Run_Hours'], d['CH02/Run_Hours'], h0['CH01'], h0['CH02'], d['Set/Rot_Thr'],
                   d['Set/Lead_Sel']))
        rot0 = d['Status/Rot_Log']                   # the text of the last rotation before (it is not a list)
        d = jump(5.0 + 50 / 60.0)
        setv('Test/Arm', True)
        r.note('model clock to Monday 05:50 (%s), Test/Arm true (the monitor runs until 06:15)' % d['Clock/Time_Text'])
        keys = ('Status/Lead', 'Status/Mask', 'Status/Stage', 'CH01/Running', 'CH02/Running', 'Status/Rot_Log',
                'Status/Sup_Dev')
        ok, h, d = trace(keys, lambda x: clock_min(x) >= 6 * 60 + 15, 25 * 60 / tf + 30, 1.0)
        dm = d                                       # the last read, still armed
        setv('Test/Arm', False)
        if not ok:
            raise RuntimeError('the model clock did not reach 06:15 (%s)' % d['Clock/Time_Text'])

        # 1. nothing before 06:00
        pre = [x for x in h if clock_min(x) < 360]
        r.check('no rotation before 06:00', 'run hours CH01 1200, CH02 1000 (difference 200 >= Rot_Thr 100), lead CH01, '
                'stage 1, 10 kW; model clock 05:50 -> 06:15 at TF %g' % tf,
                'in every read with Clock/Time_Text before Mon 06:00: Status/Lead 1, mask 1',
                bool(pre) and all(N(x, 'Status/Lead') == 1 and N(x, 'Status/Mask') == 1 for x in pre),
                '%d reads before 06:00, last %s: lead %s' % (len(pre), pre[-1]['Clock/Time_Text'] if pre else '-',
                                                            pre[-1]['Status/Lead'] if pre else '-'))
        # 2. lead CH02 at 06:00
        ev = event(h, lambda x: N(x, 'Status/Lead') == 2)
        r.check('lead CH02 at 06:00', 'as above',
                'the first read with Status/Lead 2 shows Mon 06:00 or 06:01; Status/Rot_Log changed and says "lead CH02"',
                ev[0] is not None and 360 <= clock_min(h[ev[0]]) <= 361 and 'lead CH02' in d['Status/Rot_Log']
                and d['Status/Rot_Log'] != rot0,
                'lead 2 first at %s; Rot_Log "%s" (before "%s")' % (
                    h[ev[0]]['Clock/Time_Text'] if ev[0] is not None else '-', d['Status/Rot_Log'], rot0))
        # 3. CH02 takes stage 1 over
        e2 = event(h, lambda x: B(x, 'CH02/Running'))
        e1 = event(h, lambda x: not B(x, 'CH01/Running'))
        r.check('CH02 takes over, CH01 stops after it runs', 'as above',
                'by 06:15: mask 2, stage 1 (lead CH02: CH02 -> both), CH02 running, CH01 off, CH01 stopped only after '
                'CH02 ran; no violation latch',
                N(d, 'Status/Mask') == 2 and N(d, 'Status/Stage') == 1 and B(d, 'CH02/Running')
                and not B(d, 'CH01/Running') and e2[0] is not None and e1[0] is not None and e1[0] >= e2[0]
                and not viol(snap()),
                'CH02 running from %s, CH01 off from %s; mask %s, stage %s; violations: %s' % (
                    h[e2[0]]['Clock/Time_Text'] if e2[0] is not None else '-',
                    h[e1[0]]['Clock/Time_Text'] if e1[0] is not None else '-', d['Status/Mask'], d['Status/Stage'],
                    ', '.join(viol(snap())) or 'none'))
        # 4. supply
        r.check('supply within +-1 K through the rotation', 'as above',
                'Test/Monitor armed 05:50 .. 06:15 (every tick in the station): Max_Dev <= 1.0 K and Min_Dev >= -1.0 K '
                '(TT01 minus Seq/CHW_SP); Armed_S >= 1440 model s',
                N(dm, 'Test/Max_Dev') <= 1.0 and N(dm, 'Test/Min_Dev') >= -1.0 and N(dm, 'Test/Armed_S') >= 1440,
                'Max_Dev %s K, Min_Dev %s K over %s model s; CHW_SP %s, TT01 %s' % (
                    dm['Test/Max_Dev'], dm['Test/Min_Dev'], dm['Test/Armed_S'], dm['Seq/CHW_SP'], dm['IO/TT01']))
    finally:
        try:
            d = snap()
            back = {c: h0[c] + max(0.0, N(d, c + '/Run_Hours') - want[c]) for c in CHILLERS}
            for c in CHILLERS:
                setslot(c + '/Core/runHours', back[c])
            ok, _, _, d = until(lambda x: all(abs(N(x, c + '/Run_Hours') - back[c]) < 0.05 for c in CHILLERS), 10, 0.5)
            r.check('run hours put back', 'CH01/Core/runHours, CH02/Core/runHours: the values before the test plus the '
                    'hours counted during it', 'CH01 / CH02 Run_Hours read back within 0.05 h', ok,
                    'CH01 %s (want %.2f), CH02 %s (want %.2f)' % (d['CH01/Run_Hours'], back['CH01'], d['CH02/Run_Hours'],
                                                               back['CH02']))
        except Exception as e:
            r.check('run hours put back', '-', 'read back', False, '%s: %s' % (type(e).__name__, e))


def t7():
    return run_test(Result('T7', 'lead rotation at 06:00',
                           'run hours CH01 1200, CH02 1000, lead CH01, stage 1 -> at 06:00 lead CH02, supply within '
                           '+-1 K'), t7_body)


# ------------------------------------------------------------------------------------------------ T8, T9 faults
def t8_body(r):
    tf = TF_PLANT

    def lead2():                                     # lead fixed to CH02 by the operator and LEFT fixed: the fault
        setv('Set/Lead_Sel', 2.0)                    # must still bring CH01 (a fixed lead holds only while available;
        ok, _, _, d = until(lambda x: N(x, 'Status/Lead') == 2, 15, 0.5)   # `base` puts Lead_Sel back to 0)
        if not ok:
            raise RuntimeError('stage: lead did not go to CH02 (%s)' % d['Status/Lead'])
    # settled before the fault: past the reset's 10 min freeze, supply not more than 0.7 K above its set value for
    # 10 min (run 2 gave the fault 2 min after step 4, with the supply still falling to a set value still at
    # 14 degC; run 3 asked for +-0.7 K and never settled: CH02 alone delivers more than the secondary takes, so the
    # supply sits at the leaving set value, 0.5 K below, while the reset moves the set value in steps)
    plant_stage(r, 50.0, 20.0, 2, 600, 7000, prep=lead2,
                extra=lambda x: N(x, 'Status/Lead') == 2 and N(x, 'CH01/State') == 0
                and N(x, 'CH01/Min_Off_Left') == 0 and B(x, 'CH01/Available')
                and N(x, 'Status/Since_Start') >= 900 and N(x, 'Status/Sup_Dev') <= 0.7)
    sm = stim(lambda: setv('Test/CH02_Trip', True))
    mol = N(sm[3], 'CH01/Min_Off_Left')
    keys = ('CH01/Running', 'CH01/State', 'CH01/Enable_Out', 'CH02/Running', 'CH02/Enable_Out', 'CH02/Alm_Fault',
            'Status/Mask', 'Status/Lead', 'Status/Sup_Dev', 'Alarms/Alm_NoChiller')
    ok, h, d = trace(keys, lambda x: B(x, 'CH01/Running'), (120 + mol + 120) / tf + 20, 0.5)

    # 1. CH02 leaves at once
    ev = event(h, lambda x: not B(x, 'CH02/Enable_Out') and N(x, 'Status/Mask') == 1)
    lo, hi = delay(sm, ev)
    r.check('CH02 leaves the table at once', 'Test/CH02_Trip false -> true, CH02 running alone at 50 kW (lead fixed to CH02: Set/Lead_Sel 2), '
            'CH01 off past min off, TF %g' % tf,
            'CH02/Enable_Out false and Status/Mask 1 (CH01), hi <= 10 model s',
            ev[0] is not None and hi <= 10, 'after %.0f..%.0f model s' % (lo, hi))
    # 2. CH01 within 2 min
    ev = event(h, lambda x: B(x, 'CH01/Running'))
    lo, hi = delay(sm, ev)
    r.check('CH01 running within 2 min (or its min off)', 'as above',
            'CH01/Running true, hi <= 120 + Min_Off_Left at the fault (%.0f) model s' % mol,
            ev[0] is not None and hi <= 120 + mol, 'CH01 running after %.0f..%.0f model s; lead %s' % (
                lo, hi, d['Status/Lead']))
    # 3. alarm B, no "no chiller" alarm
    time.sleep(1.0)
    recs = alarm_records('/CH02/Alm_Fault', sm[2][0])
    d = snap()
    noch = [x for x in h if B(x, 'Alarms/Alm_NoChiller')]
    r.check('alarm B', 'as above',
            'CH02/Alm_Fault true; a new record of class ChillerPlant_B from CH02/Alm_Fault, Offnormal; '
            'Alarms/Alm_NoChiller (A) false in every read',
            B(d, 'CH02/Alm_Fault') and len(recs) >= 1 and recs[-1][5].lower() == 'offnormal' and not noch
            and not B(d, 'Alarms/Alm_NoChiller'),
            'Alm_Fault %s; %d new record(s)%s; %d read(s) with Alm_NoChiller' % (
                d['CH02/Alm_Fault'], len(recs), (': "%s" %s, priority %s' % (recs[-1][11], recs[-1][5], recs[-1][4]))
                if recs else '', len(noch)))
    # 4. supply back within set value + 1 K in 20 min
    if ev[0] is None:
        r.check('supply within set value + 1 K in 20 min', 'as above', 'CH01 running first', False, 'CH01 not running')
        return
    ok, h2, d = trace(('Status/Sup_Dev', 'IO/TT01', 'Seq/CHW_SP'), lambda x: M(x) >= sm[1] + 1200, 1200 / tf + 30, 2.0)
    back = event(h + h2, lambda x: N(x, 'Status/Sup_Dev') <= 1.0 and M(x) > sm[1] + 30)
    okm, dm = monitor(300, tf)
    r.check('supply within set value + 1 K in 20 min', 'as above, 20 min of model time',
            'Test/Monitor armed from 20 min after the fault for 300 model s: Max_Dev (TT01 minus Seq/CHW_SP) <= 1.0 K',
            ok and okm and N(dm, 'Test/Max_Dev') <= 1.0,
            'Max_Dev %s K, Min_Dev %s K over %s model s; first back within + 1 K %s; R %s %%, CHW_SP %s, %s' % (
                dm['Test/Max_Dev'], dm['Test/Min_Dev'], dm['Test/Armed_S'],
                ('%.0f model s after the fault' % (M((h + h2)[back[0]]) - sm[0])) if back[0] is not None else 'not seen',
                dm['Status/R'], dm['Seq/CHW_SP'], ch_text(dm)))


def t8():
    return run_test(Result('T8', 'chiller fault: CH02 at 50 kW',
                           'CH02 faults at 50 kW -> CH01 running within 2 min (or its min off), alarm B, supply within '
                           'set value + 1 K in 20 min'), t8_body)


def t9_body(r):
    c = 'CH01'
    plant_stage(r, 40.0, 20.0, 1, 120, 3600, extra=lambda x: N(x, 'Status/Lead') == 1)
    set_tf(1.0)
    d = snap()
    r.note('TF 1 for the stimulus (limits of seconds): CH01 State %s, P01 Cmd_Out %s, Flow_Proven %s' % (
        d[c + '/State'], d['P01/Cmd_Out'], d['P01/Flow_Proven']))
    w = setv('Test/P01_Trip', True)
    s = burst(time.time(), w[0] + 5.5, 0.3)

    # 1. CH01 off within 5 s
    off = [x for x in s if not B(x[2], c + '/Running') and not B(x[2], c + '/Enable_Out')]
    first = min(off, key=lambda x: x[1]) if off else None
    lo, hi = bounds(w, first[:2]) if first else (float('nan'), float('nan'))
    r.check('CH01 off within 5 s', 'Test/P01_Trip false -> true while CH01 runs (P01 drive trip: no evaporator flow)',
            'a read with CH01/Running false and Enable_Out false, hi <= 5.0 s',
            bool(first) and hi <= 5.0,
            ('off after %.1f..%.1f s (State %s, Evap_OK %s, P01 Flow_Proven %s)' % (
                lo, hi, first[2][c + '/State'], first[2][c + '/Evap_OK'], first[2]['P01/Flow_Proven'])) if first else
            'not seen in %d reads up to %.1f s' % (len(s), (s[-1][1] - w[0]) if s else 0))

    # 2. alarm A (no flow at a running chiller, 5 s)
    early = [x for x in s if x[1] - w[0] <= 4.5]
    ok, a, b, d = until(lambda x: B(x, c + '/Alm_NoFlow'), max(0.5, w[0] + 8.0 - time.time()), 0.3)
    hi = b - w[0]
    time.sleep(1.5)
    recs = alarm_records('/%s/Alm_NoFlow' % c, w[0], 'ChillerPlant_A')
    d = snap()
    r.check('alarm A: no flow at a running chiller', 'as above',
            'CH01/Alm_NoFlow false in every read that returned <= 4.5 s after the write (the 5 s delay); true with hi '
            '<= 8.0 s; a new record of class ChillerPlant_A from CH01/Alm_NoFlow, Offnormal',
            bool(early) and all(not B(x[2], c + '/Alm_NoFlow') for x in early) and ok and hi <= 8.0 and len(recs) >= 1
            and recs[-1][5].lower() == 'offnormal',
            'Alm_NoFlow %s (%s); %d early read(s) clear; %d new A record(s); then CH01 State %s "%s", Wait "%s", '
            'Available %s, No_Flow %s; P01 Alm_Fault %s; mask %s, CH02 State %s' % (
                d[c + '/Alm_NoFlow'], ('true after hi %.1f s' % hi) if ok else 'not seen by 8 s', len(early), len(recs),
                d[c + '/State'], d[c + '/State_Text'], d[c + '/Wait_Text'], d[c + '/Available'], d[c + '/No_Flow'],
                d['P01/Alm_Fault'], d['Status/Mask'], d['CH02/State']))


def t9():
    return run_test(Result('T9', 'interlock: P01 fault while CH01 runs',
                           'P01 fault while CH01 runs -> CH01 off within 5 s, alarm A'), t9_body)


# ------------------------------------------------------------------------------------------------ T11 reset
def t11_body(r):
    tf = TF_PLANT
    # a fresh start-up puts R to TR_Start (50 %); at 10 kW no valve requests, so R trims 2 % per 5 min after the
    # 10 min freeze. The forced valve starts at R <= 44 %, so the dp set value (R 0..50 %) can rise first.
    ok, before, bad = base(auto=False)
    if not ok:
        raise RuntimeError('stage: base not reached: %s' % '; '.join(bad))
    setv('Test/Load_Mode', 1.0)
    setv('Test/Load_kW', 10.0)
    plant_off()
    set_tf(tf)
    setv('Set/Plant_Auto', True)
    ok, _, _, d = until(lambda x: N(x, 'Status/Step') == 4, 600 / tf + 30, 2.0)
    if not ok:
        raise RuntimeError('stage: no start-up (step %s)' % d['Status/Step'])
    r_start = N(d, 'Status/R')
    ok, _, _, d = until(lambda x: N(x, 'Status/R') <= 44.01, (600 + 4 * 300) / tf + 60, 2.0)
    if not ok:
        raise RuntimeError('stage: R did not trim to 44 %% (R %s, requests %s)' % (d['Status/R'], d['Status/Requests']))
    r.note('base, Test/Load_Mode 1 with 10 kW, plant Off then Auto (a fresh start-up: R %.2f %% at step 4), TF %g; '
           'trimmed to R %s %% (DP_SP %s kPa, CHW_SP %s degC), requests %s; before the stage: %s' % (
               r_start, tf, d['Status/R'], d['Seq/DP_SP'], d['Seq/CHW_SP'], d['Status/Requests'],
               '; '.join(before) if before else 'already at base'))

    # (a) AHU01's valve forced to 100 % with its supply air 2 K above set value: 2 requests, + 3 % per 5 min
    def force():
        w = invoke('Cons/V_AHU01', 'override', 'value=100')
        setv('Cons/AHU01_SA_Dev', 2.0)
        return w
    sm = stim(force)
    d0 = sm[3]
    dp0, chw0, r0 = N(d0, 'Seq/DP_SP'), N(d0, 'Seq/CHW_SP'), N(d0, 'Status/R')
    keys = ('Status/R', 'Seq/DP_SP', 'Seq/CHW_SP', 'Status/Requests', 'Status/AHU_Double', 'Cons/V_AHU01',
            'Status/TR_Next')
    ok, h, d = trace(keys, lambda x: N(x, 'Seq/CHW_SP') <= chw0 - 1.0, (2700 + 300) / tf + 30, 1.0)
    stim_a = 'Cons/V_AHU01 override 100 %%, Cons/AHU01_SA_Dev 0 -> 2 K (counts double after 5 min), 10 kW, R %.2f %%, ' \
             'DP_SP %.1f kPa, CHW_SP %.2f degC, TF %g' % (r0, dp0, chw0, tf)
    ev_dbl = event(h, lambda x: B(x, 'Status/AHU_Double') and N(x, 'Status/Requests') == 2)
    steps = []
    for j in range(1, len(h)):
        dr = N(h[j], 'Status/R') - N(h[j - 1], 'Status/R')
        if abs(dr) > 0.005:
            steps.append((j, dr))
    ups = [dr for j, dr in steps if ev_dbl[0] is not None and j > ev_dbl[0]]
    r.check('AHU01 counts double, respond + 3 % per interval', stim_a,
            'Status/AHU_Double true with Status/Requests 2 (one ignored); every R change after that is + 3.00 % '
            '(respond 3 % per request above 1, at most 7 %)',
            ev_dbl[0] is not None and bool(ups) and all(abs(x - 3.0) <= 0.02 for x in ups),
            'double with 2 requests after %s model s; R changes %s' % (
                '-' if ev_dbl[0] is None else '%.0f..%.0f' % delay(sm, ev_dbl),
                ', '.join('%+.2f' % dr for _, dr in steps) or 'none'))
    dpmax = max(N(x, 'Seq/DP_SP') for x in h)
    late = [x for x in h if N(x, 'Seq/CHW_SP') < N(d0, 'Set/CHW_Max') - 0.01
            and N(x, 'Seq/DP_SP') < N(d0, 'Set/DP_Max') - 0.05]
    r.check('dp set value rises first', 'as above',
            'Seq/DP_SP rises by > 1 kPa and reaches DP_Max (%s kPa) ; in no read the chilled water set value is below '
            'CHW_Max (%s) while DP_SP is below DP_Max (pressure first)' % (d0['Set/DP_Max'], d0['Set/CHW_Max']),
            dpmax >= dp0 + 1.0 and dpmax >= N(d0, 'Set/DP_Max') - 0.05 and not late,
            'DP_SP %.1f -> max %.1f kPa; %d read(s) out of order' % (dp0, dpmax, len(late)))
    ev = event(h, lambda x: N(x, 'Seq/CHW_SP') <= chw0 - 1.0)
    lo, hi = delay(sm, ev)
    r.check('then the set value falls >= 1 K within 45 min', 'as above',
            'Seq/CHW_SP <= %.2f (start - 1 K), hi <= 2700 model s after the valve was forced' % (chw0 - 1.0),
            ok and ev[0] is not None and hi <= 2700,
            'CHW_SP %.2f -> %s after %.0f..%.0f model s; R %s %%' % (chw0, d['Seq/CHW_SP'], lo, hi, d['Status/R']))

    # (b) everything released, every valve < 50 %: trim to R 0 (14 degC, 25 kPa)
    tf_b = 10.0                                      # only T&R arithmetic is judged here; TF 10 is fine for it
    set_tf(tf_b)

    def release():
        w = invoke('Cons/V_AHU01', 'auto')
        setv('Cons/AHU01_SA_Dev', 0.0)
        return w
    sm = stim(release)
    rb = N(sm[4], 'Status/R')
    lim = (int(rb / 2.0 + 0.999) + 1) * 300.0       # R / 2 % per interval, plus the interval already running
    keys = ('Status/R', 'Seq/DP_SP', 'Seq/CHW_SP', 'Status/Requests') + tuple('Cons/V_' + v for v in VALVES)
    ok, h, d = trace(keys, lambda x: N(x, 'Status/R') <= 0.001, (lim + 600) / tf_b + 30, 2.0)
    ev = event(h, lambda x: N(x, 'Status/R') <= 0.001)
    lo, hi = delay(sm, ev)
    wide = [x for x in h if any(N(x, 'Cons/V_' + v) >= 50 for v in VALVES) or N(x, 'Status/Requests') > 0]
    steps = [N(h[j], 'Status/R') - N(h[j - 1], 'Status/R') for j in range(1, len(h))
             if abs(N(h[j], 'Status/R') - N(h[j - 1], 'Status/R')) > 0.005]
    time.sleep(2.0)
    d = snap()
    r.check('all valves < 50 %: R reaches 0 % (14 degC, 25 kPa)',
            'Cons/V_AHU01 released (auto), AHU01_SA_Dev 0; 10 kW (stand-in valves at about a third); R %.2f %%; TF %g'
            % (rb, tf_b),
            'every valve < 50 %% and no request in every read; R steps all -2.00 %% (the last one to 0 may be smaller); '
            'R 0 with hi <= %.0f model s '
            '(R / 2 intervals of 5 min, plus one: the full prompt\'s 2 h cannot hold from R 50 %%, see the README, Deviations); then '
            'Seq/CHW_SP 14.00 and Seq/DP_SP 25.0' % lim,
            ok and not wide and bool(steps) and all(abs(x + 2.0) <= 0.02 for x in steps[:-1])
            and -2.02 <= steps[-1] < 0 and hi <= lim
            and abs(N(d, 'Seq/CHW_SP') - N(d, 'Set/CHW_Max')) <= 0.01
            and abs(N(d, 'Seq/DP_SP') - N(d, 'Set/DP_Min')) <= 0.05,
            'R 0 after %.0f..%.0f model s (%.2f h; full prompt 2 h: %s); %d read(s) with a valve >= 50 %% or a request; '
            '%d steps, %s; CHW_SP %s, DP_SP %s' % (
                lo, hi, hi / 3600.0, 'within' if hi <= 7200 else 'NOT within', len(wide), len(steps),
                ', '.join(sorted(set('%+.2f' % x for x in steps))) or '-', d['Seq/CHW_SP'], d['Seq/DP_SP']))


def t11():
    return run_test(Result('T11', 'reset (trim and respond)',
                           'one valve forced to 100 % -> dp rises, then the set value falls >= 1 K within 45 min; all '
                           'valves < 50 % -> R reaches 0 % (14 degC, 25 kPa) within 2 h'), t11_body)


# ------------------------------------------------------------------------------------------------ T12 pumps
def t12_body(r):
    plant_stage(r, 40.0, 20.0, 1, 120, 3600,
                extra=lambda x: (N(x, 'Sec/Duty') == 1 and B(x, 'P11/Run_Fb') and not B(x, 'P12/Run_Fb')
                                 and abs(N(x, 'IO/PDT01') - N(x, 'Seq/DP_SP')) <= 0.05 * N(x, 'Seq/DP_SP')))
    set_tf(1.0)                                      # the dp loop and limits of seconds: TF 1
    okm, dm = monitor(30, 1.0)
    r.note('TF 1; dp before the fault over 30 s: Max_DpErr %s %% (PDT01 %s, DP_SP %s kPa), P11 speed %s %%' % (
        dm['Test/Max_DpErr'], dm['IO/PDT01'], dm['Seq/DP_SP'], dm['P11/Speed_Out']))

    # 1. P11 fault -> P12 within 10 s
    w = setv('Test/P11_Trip', True)
    ok, a, b, d = until(lambda x: B(x, 'P12/Run_Fb'), 10 - 0.5, 0.2)
    lo, hi = bounds(w, (a, b))
    r.check('P11 fault: P12 running within 10 s', 'Test/P11_Trip false -> true (drive trip of the duty pump)',
            'P12/Run_Fb true, hi <= 10.0 s; P11/Cmd_Out false; Sec/Duty 2',
            ok and hi <= 10.0 and not B(d, 'P11/Cmd_Out') and N(d, 'Sec/Duty') == 2,
            'P12 Run_Fb %s after %.1f..%.1f s; P11 Cmd_Out %s, duty %s, P12 Speed_Out %s' % (
                d['P12/Run_Fb'], lo, hi, d['P11/Cmd_Out'], d['Sec/Duty'], d['P12/Speed_Out']))
    ok, _, _, d = until(lambda x: B(x, 'Alarms/Alm_PumpCo') and B(x, 'P11/Alm_Fault'), 5, 0.5)
    time.sleep(1.0)
    recs = alarm_records('/Alarms/Alm_PumpCo', w[0])
    r.check('alarm B: pump fault with standby running', 'as above',
            'P11/Alm_Fault and Alarms/Alm_PumpCo true; a new record of class ChillerPlant_B from Alarms/Alm_PumpCo, '
            'Offnormal', ok and len(recs) >= 1 and recs[-1][5].lower() == 'offnormal',
            'P11 Alm_Fault %s, Alm_PumpCo %s; %d new record(s)%s' % (
                d['P11/Alm_Fault'], d['Alarms/Alm_PumpCo'], len(recs),
                (': "%s" %s' % (recs[-1][11], recs[-1][5])) if recs else ''))
    # 2. dp within +-10 % in 60 s
    time.sleep(max(0.0, w[1] + 60.0 - time.time()))
    okm, dm = monitor(60, 1.0)
    r.check('dp within +-10 % in 60 s', 'as above',
            'Test/Monitor armed from 60 s after the fault for 60 s: Max_DpErr (|PDT01 - DP_SP| / DP_SP, every tick in '
            'the station) <= 10 %',
            okm and N(dm, 'Test/Max_DpErr') <= 10.0,
            'Max_DpErr %s %% over %s s; PDT01 %s, DP_SP %s kPa, P12 speed %s %%' % (
                dm['Test/Max_DpErr'], dm['Test/Armed_S'], dm['IO/PDT01'], dm['Seq/DP_SP'], dm['P12/Speed_Out']))

    # 3. weekly changeover, Monday 10:00 (P12 is duty now: P11 is the standby that must prove itself)
    setv('Test/P11_Trip', False)
    time.sleep(1.5)
    invoke('P11/Reset_Pulse', 'fire')
    invoke('Set/Fault_Reset', 'fire')
    ok, _, _, d = until(lambda x: not B(x, 'P11/Lock_Out') and B(x, 'P11/Available') and not B(x, 'Alarms/Alm_PumpCo')
                        and N(x, 'Sec/Duty') == 2 and not B(x, 'P11/Run_Fb'), 10, 0.5)
    if not ok:
        raise RuntimeError('stage: P11 not back as standby (Lock_Out %s, Alm_PumpCo %s, duty %s)' % (
            d['P11/Lock_Out'], d['Alarms/Alm_PumpCo'], d['Sec/Duty']))
    d = jump(9.0 + 58 / 60.0)
    r.note('P11 trip off, P11 reset and plant fault reset: P11 available as standby, duty P12 (kept); model clock to '
           '%s, TF 1' % d['Clock/Time_Text'])
    keys = ('P11/Run_Fb', 'P12/Run_Fb', 'P11/Cmd_Out', 'P12/Cmd_Out', 'Sec/Duty', 'Status/Chg_Active', 'IO/PDT01',
            'Seq/DP_SP', 'Alarms/Alm_ChgFail')
    ok, h, d = trace(keys, lambda x: N(x, 'Sec/Duty') == 1 and not B(x, 'P12/Run_Fb') and clock_min(x) >= 600,
                     120 + 90, 0.3)
    pre = [x for x in h if clock_min(x) < 600]
    r.check('no changeover before Monday 10:00', 'model clock Mon 09:58 -> 10:00, duty P12, plant running',
            'in every read before Mon 10:00: P11 not running, Status/Chg_Active false',
            bool(pre) and all(not B(x, 'P11/Run_Fb') and not B(x, 'Status/Chg_Active') for x in pre),
            '%d reads before 10:00, last %s' % (len(pre), pre[-1]['Clock/Time_Text'] if pre else '-'))
    e1 = event(h, lambda x: B(x, 'P11/Run_Fb'))
    e2 = event(h, lambda x: not B(x, 'P12/Run_Fb'), (e1[0] or 0) + 1) if e1[0] is not None else (None, 0, 0)
    lo, hi = span(h, e1, e2)
    errs = [abs(N(x, 'IO/PDT01') - N(x, 'Seq/DP_SP')) / max(N(x, 'Seq/DP_SP'), 1) * 100 for x in h]
    r.check('Monday 10:00: standby starts, duty stops 15 s later', 'as above',
            'P11 (standby) running first at Mon 10:00 or 10:01 with P12 still running; P12 stops lo >= 14, hi <= 20 '
            'model s after P11 runs (overlap 15 s); then Sec/Duty 1, no Alm_ChgFail, Chg_Active false',
            ok and e1[0] is not None and 600 <= clock_min(h[e1[0]]) <= 601 and B(h[e1[0]], 'P12/Run_Fb')
            and e2[0] is not None and lo >= 14 and hi <= 20 and not B(d, 'Alarms/Alm_ChgFail')
            and not B(d, 'Status/Chg_Active'),
            'P11 running from %s, P12 off %.1f..%.1f model s later; duty %s, Alm_ChgFail %s; dp error in the reads up '
            'to %.1f %%' % (h[e1[0]]['Clock/Time_Text'] if e1[0] is not None else '-', lo, hi, d['Sec/Duty'],
                            d['Alarms/Alm_ChgFail'], max(errs) if errs else float('nan')))


def t12():
    return run_test(Result('T12', 'secondary pumps: changeover on fault and weekly',
                           'P11 fault -> P12 running within 10 s, dp within +-10 % in 60 s; Monday 10:00 changeover '
                           'happens'), t12_body)


# ------------------------------------------------------------------------------------------------ T14 no demand
def t14_body(r):
    tf = TF_PLANT
    d = plant_stage(r, 40.0, 20.0, 1, 120, 3600,
                    extra=lambda x: N(x, 'Sec/Duty') == 1 and B(x, 'P21/Run_Fb') and N(x, 'CH01/Min_Run_Left') == 0)
    sm = stim(lambda: setv('Test/Load_kW', 0.0))
    # 1. TF 5 up to 1100 model s (demand must stay), then TF 1 for the edges and the run-ons
    keys = ('Status/Demand', 'Status/Step', 'CH01/Running', 'Status/Dem_Off_Timer') + tuple('Cons/V_' + v for v in VALVES)
    ok, h1, d = trace(keys, lambda x: M(x) - sm[1] >= 1100, 1100 / tf + 30, 2.0)
    if not ok:
        raise RuntimeError('model clock did not reach 1100 s after the load step')
    set_tf(1.0)
    keys = ('Status/Demand', 'Status/Step', 'CH01/Enable_Out', 'CH01/Running', 'CH01/State', 'P01/Cmd_Out',
            'P21/Cmd_Out', 'P11/Cmd_Out', 'P12/Cmd_Out', 'IO/V01', 'IO/Fans', 'Status/Dem_Off_Timer')
    ok, h, d = trace(keys, lambda x: N(x, 'Status/Step') == 0 and not B(x, 'P11/Cmd_Out') and not B(x, 'P12/Cmd_Out'),
                     100 + 30 + 300 + 120, 0.3)
    stim_t = 'Test/Load_kW 40 -> 0 (stand-in valves to 0 %%), stage 1 on CH01 past min run; TF %g until 1100 model s, ' \
             'then TF 1' % tf
    open_ = [x for x in h1 if any(N(x, 'Cons/V_' + v) >= 5 for v in VALVES)]
    early = [x for x in h1 if not B(x, 'Status/Demand') or not B(x, 'CH01/Running')]
    e_dem = event(h, lambda x: not B(x, 'Status/Demand'))
    lo, hi = delay(sm, e_dem)
    r.check('no demand after 20 min, not before', stim_t,
            'every valve < 5 %% and Demand true, CH01 running in every read up to 1100 s; Status/Demand false with lo '
            '>= 1198 and hi <= 1210 model s (20 min; 2 s for whole model seconds and one tick)',
            not open_ and not early and e_dem[0] is not None and lo >= 1198 and hi <= 1210,
            '%d / %d early read(s) with a valve open / demand off; demand off after %.0f..%.0f model s' % (
                len(open_), len(early), lo, hi))
    e_en = event(h, lambda x: not B(x, 'CH01/Enable_Out'))
    lo2, hi2 = delay(sm, e_en)
    r.check('chillers off with the demand (min run already kept)', 'as above',
            'CH01/Enable_Out true in every read while Demand is true; false with lo >= 1198 and hi <= 1215 model s',
            e_en[0] is not None and e_dem[0] is not None and e_en[0] >= e_dem[0] and lo2 >= 1198 and hi2 <= 1215,
            'CH01 disabled after %.0f..%.0f model s (State %s)' % (
                lo2, hi2, h[e_en[0]]['CH01/State'] if e_en[0] is not None else '-'))
    # 2. run-ons
    e_run = event(h, lambda x: not B(x, 'CH01/Running'))
    e_p01 = event(h, lambda x: not B(x, 'P01/Cmd_Out'), (e_en[0] or 0) + 1) if e_en[0] is not None else (None, 0, 0)
    lo, hi = span(h, e_en, e_p01)
    r.check('primary pump runs on 120 s', 'as above',
            'P01/Cmd_Out false lo >= 118 and hi <= 130 model s after CH01 was disabled', lo >= 118 and hi <= 130,
            'P01 off %.1f..%.1f model s after the disable' % (lo, hi))
    e_p21 = event(h, lambda x: not B(x, 'P21/Cmd_Out'), (e_run[0] or 0) + 1) if e_run[0] is not None else (None, 0, 0)
    lo, hi = span(h, e_run, e_p21)
    after = h[e_p21[0]:] if e_p21[0] is not None else []
    step6 = [x for x in h if N(x, 'Status/Step') >= 5]
    r.check('P21 and fans run on 180 s, V01 0 %', 'as above',
            'P21/Cmd_Out false lo >= 178 and hi <= 190 model s after the last chiller stopped running; IO/Fans 0 in '
            'every read after it; IO/V01 0 in every read from step 5 on',
            lo >= 178 and hi <= 190 and bool(after) and all(N(x, 'IO/Fans') == 0 for x in after)
            and all(N(x, 'IO/V01') == 0 for x in step6),
            'P21 off %.1f..%.1f model s after CH01 stopped; fans before it %s %%' % (
                lo, hi, ', '.join(sorted(set(x['IO/Fans'] for x in h[(e_run[0] or 0):(e_p21[0] or 0)]))) or '-'))
    e_sec = event(h, lambda x: not B(x, 'P11/Cmd_Out') and not B(x, 'P12/Cmd_Out'), (e_run[0] or 0) + 1) \
        if e_run[0] is not None else (None, 0, 0)
    lo, hi = span(h, e_run, e_sec)
    r.check('secondary pump stops 5 min after the last chiller', 'as above',
            'P11 and P12 Cmd_Out false lo >= 298 and hi <= 310 model s after the last chiller stopped; then step 0',
            ok and lo >= 298 and hi <= 310 and N(d, 'Status/Step') == 0,
            'secondary off %.1f..%.1f model s after CH01 stopped; step %s' % (lo, hi, d['Status/Step']))

    # 3. restart on demand
    set_tf(tf)
    sm2 = stim(lambda: setv('Test/Load_kW', 40.0))
    mol = N(sm2[3], 'CH01/Min_Off_Left')
    ok, h2, d = trace(('Status/Demand', 'Status/Step', 'CH01/Running', 'CH01/Wait_On'),
                      lambda x: B(x, 'CH01/Running') and N(x, 'Status/Step') == 4, (120 + mol + 300) / tf + 30, 1.0)
    e = event(h2, lambda x: B(x, 'CH01/Running'))
    lo, hi = delay(sm2, e)
    e_d = event(h2, lambda x: B(x, 'Status/Demand'))
    time.sleep(1.0)
    d = snap()
    r.check('restart on demand', 'Test/Load_kW 0 -> 40 with the plant off (step 0), TF %g; CH01 Min_Off_Left %.0f s'
            % (tf, mol),
            'step 4 and CH01 running with hi <= 120 (demand) + Min_Off_Left + 240 model s; Viol_MinOff false',
            ok and e[0] is not None and hi <= 120 + mol + 240 and not B(d, 'CH01/Viol_MinOff'),
            'demand after %s model s; CH01 running after %.0f..%.0f model s; Viol_MinOff %s' % (
                '-' if e_d[0] is None else '%.0f..%.0f' % delay(sm2, e_d), lo, hi, d['CH01/Viol_MinOff']))


def t14():
    return run_test(Result('T14', 'no demand: shut-down, run-ons, restart',
                           'valves < 5 % -> chillers off after 20 min, run-ons 120 s / 180 s / 5 min kept; restart on '
                           'demand'), t14_body)


# ------------------------------------------------------------------------------------------------ verbs
def state():
    d = snap()
    keys = ('Clock/TF', 'Clock/Time_Text', 'Set/Plant_Auto', 'Status/Step', 'Status/Stage', 'Status/Lead', 'Sec/Duty',
            'Status/Demand', 'CH01/State', 'CH02/State', 'P11/Speed_Out', 'IO/PDT01', 'Seq/DP_SP', 'IO/TT01', 'Seq/CHW_SP',
            'Model/Load_Tot')
    print('  '.join('%s=%s' % (k, d.get(k)) for k in keys))
    f = forced()
    print('forced: %s' % (', '.join(x[0] for x in f) if f else 'nothing'))
    return True


def restore():
    ok, before, bad = base(auto=True)
    if not ok:
        return False
    say('restore: waiting for the plant to start by itself (demand after 2 min, then the steps and the chiller)')
    ok, line = wait('Status/Step', 4, 4, 5, 420, 5)
    ok2, line2 = wait('CH01/Running', 'true', 'true', 5, 240, 5)
    say('restore: step 4 %s (%s); CH01 running %s (%s)' % ('reached' if ok else 'NOT reached', line, ok2, line2))
    return ok and ok2


def main():
    verbs = {'base': lambda: base(auto=True)[0], 'restore': restore, 't1': t1, 't2': t2, 't3': t3, 't4': t4, 't5': t5,
             't6': t6, 't7': t7, 't8': t8, 't9': t9, 't11': t11, 't12': t12, 't14': t14, 'state': state}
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
