#!/usr/bin/env python3
"""scen_s3.py - dry runs of part S3's station verbs t7..t11 (tests_s3.py, THE SAME CODE) in the OFFLINE emulator
(emu.py), with the station's web calls replaced by an emulated station:

  - every read (snap) and every write (setv) is one web call of 2..8 s real (uniform, seeded; the gap measured over
    the slow link), x TF in model seconds: the emulator runs half the call before and half after the action;
  - `time.time()` / `time.sleep()` of the verbs run on that emulated real time (a sleep advances the model);
  - `base` writes every BASE value at once (one call), then waits for SETTLE like ytest.base;
  - results go to offline/dry/results-T<n>.txt (the station's go to the example folder).

NOT the station tests, not a pass: they show whether the logic, the models and the checks of the verbs work with a
realistic read gap, before station time. Not modelled: BQL formatting, the station's scheduling and tick overruns,
alarm extensions, the station's writable skipping a fault level (here the fault status passes; both are 'bad').
Each verb starts a fresh emulator (Programs from init, model time 0, past their 10 s start grace).

  python3 make_program.py && python3 offline/emu.py build && python3 offline/scen_s3.py [t7 .. t11] [--gap=2,8]
"""
import os
import random
import sys
import time as _time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import emu  # noqa: E402
import ytest  # noqa: E402
import tests_s3 as T  # noqa: E402

DRY = os.path.join(HERE, 'dry')


class FakeTime:
    """time for the verbs: time() and sleep() on the emulated real time; the rest from the real module."""
    def __init__(self, st):
        self.st = st

    def time(self):
        return self.st.t

    def sleep(self, s):
        self.st.adv(s)

    def __getattr__(self, k):
        return getattr(_time, k)


class Station:
    def __init__(self, gap, seed):
        self.e = emu.Emu()
        self.tf, self.t, self.gap, self.rng = 1.0, 0.0, gap, random.Random(seed)
        self.calls = 0
        self.e.run(15)                                # past every Program's 10 s start grace at TF 1

    def adv(self, real):
        if real > 0:
            self.e.run(real * self.tf)
            self.t += real

    def call(self, fn):
        g = self.rng.uniform(*self.gap)
        self.calls += 1
        self.adv(g / 2)
        x = fn()
        self.adv(g / 2)
        return x

    def snap(self, *a, **k):
        d = self.call(self.e.snap)
        return {key: v.split(' {')[0] for key, v in d.items()}

    def _set(self, path, v):
        self.e.set(path, v)
        if path == 'Clock/TF':
            self.tf = max(1.0, float(v))

    def setv(self, path, v):
        return self.call(lambda: self._set(path, v))

    def invoke(self, *a, **k):
        raise RuntimeError('invoke is not emulated (the S3 verbs do not use it)')

    def base(self):
        def all_():
            for k, v in ytest.BASE.items():
                self._set(k, v)
        self.call(all_)
        bad = []
        if ytest.SETTLE:
            ok, _, _, d = ytest.until(lambda x: all(c(x) for _, c in ytest.SETTLE), 120, 1.0)
            if not ok:
                bad.append('not settled: ' + '; '.join(t for t, c in ytest.SETTLE if not c(d)))
        ytest.say('base (emulated): %d values written%s' % (len(ytest.BASE), '' if not bad else ', ' + '; '.join(bad)))
        return not bad, [], bad

    def close(self):
        self.e.close()


def run(name, gap, seed):
    st = Station(gap, seed)
    ft = FakeTime(st)
    for mod in (ytest, T):
        mod.snap, mod.setv, mod.time = st.snap, st.setv, ft
    ytest.invoke = T.invoke = st.invoke
    ytest.base = st.base
    ytest.OUT = DRY
    t0 = _time.time()
    ok = T.VERBS[name]()
    print('%s: %s  (%d web calls, %.0f min of emulated bench, %.0f s here)' % (
        name, 'all checks passed' if ok else 'SOME CHECKS FAILED', st.calls, st.t / 60, _time.time() - t0), flush=True)
    st.close()
    return ok


if __name__ == '__main__':
    gap, names = (2.0, 8.0), []
    for a in sys.argv[1:]:
        if a.startswith('--gap='):
            gap = tuple(float(x) for x in a.split('=', 1)[1].split(','))
        else:
            names.append(a)
    os.makedirs(DRY, exist_ok=True)
    res = {n: run(n, gap, 7) for n in names or list(T.VERBS)}
    print('scen_s3: %s (offline, emulator, read gap %g..%g s real: not a station result)' % (
        ', '.join('%s %s' % (k, 'PASS' if v else 'FAIL') for k, v in res.items()), gap[0], gap[1]))
    sys.exit(0 if all(res.values()) else 1)
