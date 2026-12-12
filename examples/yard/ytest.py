"""ytest.py - the station test harness of the housing yard (taken from examples/energyev/tests.py, unchanged in its
mechanics): one snapshot of every `out` under /Yard per read with Clock/Model_S in the same read, writes through
`invoke ... set` on a writable's fallback, waits on conditions, delays in model seconds with two bounds, one Result
per test (results-T<n>.txt + .csv), `base()` that sets every registered writable to its base value, releases every
override and READS IT BACK.

Each part's test module (tests_outlet.py, tests_s3.py, tests_s45.py) does `from ytest import *`, adds its base values to
BASE and its settle conditions to SETTLE at import, and defines verbs t<n>() returning run_test(Result(...), body).
test.py collects the verbs. The station is reached only through `W` (default: the skill's nia.sh web with the station
password in the environment variable NIA_STATION_PW).
"""
import csv
import io
import json
import os
import shlex
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SK = next(p for p in (os.path.join(HERE, '..', '..', 'scripts'), os.path.join(HERE, '..', '..', 'skill', 'scripts'))
          if os.path.isdir(p))                                   # the skill's scripts: public repo layout, or beside skill/
W = shlex.split(os.environ.get('W', '%s web --password-env %s' % (os.path.join(SK, 'nia.sh'),
                                                                  os.environ.get('NIA_STATION_PW_ENV', 'NIA_STATION_PW'))))
P = '/Yard'
BASE = {'Clock/TF': 1.0, 'Clock/Jump_To': -1.0, 'Clock/Clock_Station': False}
SETTLE = []               # (text, cond(snapshot)) pairs: what `base` waits for after writing BASE
STR_BASE = {}             # StringWritable base texts {path: text} (never ""; written by invoke <path> set <text>)
LOG, REC = [], {'on': False, 'keys': (), 'rows': []}
OUT = os.environ.get('RESULTS_DIR', HERE)          # where results-T<n>.txt / .csv go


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
    for k, v in STR_BASE.items():                    # strings: compared stripped, written as one argument
        if k not in fb:
            raise RuntimeError('base: no writable %s in the station' % k)
        if fb[k].strip() != v:
            before.append('%s = "%s" (base "%s")' % (k, fb[k].strip(), v))
            invoke(k, 'set', v)
    # every part's own settle condition (SETTLE: (text, cond(snapshot)) pairs registered by the parts' tests)
    bad = []
    if SETTLE:
        ok, _, _, d = until(lambda x: all(c(x) for _, c in SETTLE), 120, 1.0)
        if not ok:
            bad.append('not settled in 120 s: ' + '; '.join(t for t, c in SETTLE if not c(d)))
    fb = fallbacks()
    for k, v in want.items():
        if differs(fb.get(k, '?'), v):
            bad.append('%s reads %s, wanted %s' % (k, fb.get(k), fmt(v)))
    for k, v in STR_BASE.items():
        if fb.get(k, '?').strip() != v:
            bad.append('%s reads "%s", wanted "%s"' % (k, fb.get(k), v))
    for path, e, o in forced():
        bad.append('%s still forced' % path)
    d = snap()
    for k, v in want.items():                        # and the value really out (no link overrides it)
        if k in d and differs(d[k], v):
            bad.append('%s out reads %s, wanted %s' % (k, d[k], fmt(v)))
    say('base: %d value(s) differed before%s; read back %d values: %s' % (
        len(before), (': ' + '; '.join(before)) if before else '', len(want) + len(STR_BASE),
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
            f.write('run: %s .. %s, %s, by test.sh %s\n' % (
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
        r.check('restore read back', 'base: %d writables to their base values (TF 1, no test input active, '
                'set values as generated), overrides released' % len(BASE),
                'every fallback and every out reads its base value, no point forced, every part settled',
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


def jump(day_of_year, hhmm):
    """Model clock to a date and time: Clock/Jump_To = hours since 1 Jan 00:00 (day_of_year 1 = 1 Jan)."""
    hh, mm = (int(x) for x in hhmm.split(':'))
    h = (day_of_year - 1) * 24 + hh + mm / 60.0
    setv('Clock/Jump_To', -1.0)                      # the clock jumps on a CHANGE of Jump_To
    time.sleep(0.6)
    setv('Clock/Jump_To', h)
    ok, _, _, d = until(lambda x: abs(N(x, 'Clock/Year_H') - h) < 0.05 * max(1.0, N(x, 'Clock/TF')), 10, 0.5)
    if not ok:
        raise RuntimeError('clock did not jump to %s (Year_H %s)' % (h, d.get('Clock/Year_H')))
    return d


def hm(d):
    """The model time of day of a snapshot as minutes after midnight."""
    return N(d, 'Clock/Hour') * 60.0
