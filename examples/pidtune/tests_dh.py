#!/usr/bin/env python3
"""The district heating copy on the station: the tuner copies bound to the two loops of the district heating copy /DHT (dh/gen_dh.py).

    PIDTUNE_BENCH=station python3 tests_dh.py T13a T13 T14       (station only: the dh-ex2 plant model is
                                                                  kitControl blocks, which the offline bench lacks)
T13a  the example as it is (Delay L = 0, pure lags): each tuner run; both must abort with reason 10 "swing no
      wider than the hysteresis: no dead time to measure".
T13   with the sensor and transport delay in the copy's PV wiring (3 s hot water, 10 s heating): each loop tuned one
      after the other, Result, Apply (calm PI), then a set value step of 5 K: overshoot <= 10 %, stable.
T14   independence (delays on): T1 in Relay does not move loop T2; a second start on T1 is refused; T2 (same plant group)
      refuses to start while T1 runs.
Test conditions of the copy (set by test_conditions(), said in each result): outdoor filter TE2B_F 20 s instead of 900 s
(the heating set value follows the outdoor value within a minute instead of an hour after an apply), outdoor -5,
tapping 6 l/min, pumps not tripped. Results: results/station/T13a.json, T13.json, T14.json.
The copy is made from the dh-ex2 example beside this one (dh/gen_dh.py, dh/make_hmi_tune.py run its generators).
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench as bm  # noqa: E402
import tests as tt  # noqa: E402

DCFG = json.load(open(os.path.join(HERE, 'dh', 'loops.json')))
D = '/' + DCFG['folder']
DL = {lp['tag']: lp for lp in DCFG['loops']}
LOOPPATH = {'T1': D + '/TC1_DHW', 'T2': D + '/TC2_HEAT'}
PTS = {'T1': {'act': 'TV1_OUT', 'pv': 'TE1_IN', 'lp': 'TC1', 'delay': 'DelayTE1'},
       'T2': {'act': 'TV2_OUT', 'pv': 'TE2A_IN', 'lp': 'TC2', 'delay': 'DelayTE2A'}}
# present tuning of the example (make_program.py): TC1 band 60 K, 15 s; TC2 band 40 K, 60 s
PRESENT = {'T1': (100.0 / 60.0, 15.0), 'T2': (100.0 / 40.0, 60.0)}


class DHStation(bm.Station):
    def tune_path(self, tag):
        return '%s/Tuning/Tune_%s' % (D, tag)

    def loop_path(self, tag):
        return LOOPPATH[tag]

    def points(self, tag):
        return {'act': PTS[tag]['act'], 'pv': PTS[tag]['pv'], 'spv': PTS[tag]['pv'], 'lp': PTS[tag]['lp']}

    def setp(self, path, value):
        return self.boxdo(lambda b: b.invoke(path, 'set', str(value)))

    def boxdo(self, f):
        for i in range(3):
            try:
                return f(self.box)
            except self.nweb.BoxError as e:
                if 'Session' not in str(e) or i == 2:
                    raise
                self.renew()


B = None


def g(T, *n):
    return B.get(T, *n)


def test_conditions():
    """The test conditions of the copy: outdoor -5, tapping 6 l/min (as in the PLCnext example: the hot water valve
    near 40 %, not at its low end where the exchanger's gain is about 7 times higher), pumps ok, outdoor filter 20 s."""
    B.setp(D + '/Sim/SIM_TOUT', -5.0)
    B.setp(D + '/Sim/SIM_TAP', 6.0)
    B.setp(D + '/Sim/P1_TRIP', 'false')
    B.setp(D + '/Sim/P2_TRIP', 'false')
    B.boxdo(lambda b: b.set(D + '/OUTDOOR/TE2B_F/integralConstant', 1200.0 / 20.0))


def delays(on):
    for T in ('T1', 'T2'):
        B.boxdo(lambda b: b.set('%s/%s/L' % (LOOPPATH[T], PTS[T]['delay']), DL[T]['delay_s'] if on else 0.0))


def present(T):
    kp, ti = PRESENT[T]
    B.boxdo(lambda b: b.set('%s/%s/proportionalConstant' % (LOOPPATH[T], PTS[T]['lp']), kp))
    B.boxdo(lambda b: b.set('%s/%s/integralConstant' % (LOOPPATH[T], PTS[T]['lp']), 60.0 / ti))


def close(T):
    v = g(T, 'step', 'running')
    if v['running'] or v['step'] in (4, 9):
        B.set(T, 'cmd', 2)
        time.sleep(2)


def settle(T, max_s=900, tol=0.3):
    """|pv - sp| < tol K and the output within 0.5 % for 30 s."""
    t0, last, stable = time.time(), None, 0.0
    while time.time() - t0 < max_s:
        v = g(T, 'pv', 'sp', 'u')
        if abs(v['pv'] - v['sp']) < tol and last is not None and abs(v['u'] - last) < 0.5:
            stable += 5.0
            if stable >= 30.0:
                return True
        else:
            stable = 0.0
        last = v['u']
        time.sleep(5.0)
    return False


def tune(T, max_s=1200):
    B.set(T, 'arm', False)
    time.sleep(1)
    B.set(T, 'arm', True)
    B.set(T, 'cmd', 11)
    time.sleep(1)
    B.set(T, 'cmd', 1)
    t0, tr = time.time(), []
    while time.time() - t0 < max_s:
        time.sleep(2.0)
        v = g(T, 'step', 'pv', 'sp', 'u')
        tr.append([round(time.time() - t0, 1), v['pv'], v['sp'], v['u'], v['step']])
        if v['step'] in (4, 9, 0) and time.time() - t0 > 3:
            break
    t1 = time.time()
    while g(T, 'handBack')['handBack'] and time.time() - t1 < 150:
        time.sleep(2.0)
    time.sleep(3.0)
    r = g(T, 'step', 'seq', 'ku', 'tu', 'amp', 'hz', 'dz', 'out0', 'runT', 'reason', 'reasonText', 'kp', 'ti',
          'pKp', 'pTi', 'pKi', 'pKpN', 'kpN', 'log', 'rec.pvMax', 'rec.pvMin', 'rec.jb', 'rec.eb', 'rec.jh')
    return r, tr


def step_test(T, k, hold):
    """Set value step of k K through the example's own set value points; overshoot and settling from a polled
    trace (pv and sp read in one query)."""
    srcs = DL[T]['test']['step']
    base = {}
    for s_ in srcs:
        rows = B._bql(D, "select slotPath, fallback from control:NumericWritable where name = '%s'" % s_.split('/')[-1])
        base[s_] = B._val(rows[1][1])
    sp0 = g(T, 'sp')['sp']
    for s_ in srcs:
        B.setp(D + '/' + s_, base[s_] + k)
    t0, tr = time.time(), []
    while time.time() - t0 < hold:
        v = g(T, 'pv', 'sp', 'u')
        tr.append([round(time.time() - t0, 1), v['pv'], v['sp'], v['u']])
        time.sleep(2.0)
    for s_ in srcs:
        B.setp(D + '/' + s_, base[s_])
    sp1 = tr[-1][2]
    stp = sp1 - sp0
    over = max(0.0, max((r[1] - sp1) / stp * 100.0 for r in tr)) if stp > 0 else None
    last_out = max([r[0] for r in tr if abs(r[1] - sp1) > 1.0] or [0.0])
    return {'sp0': sp0, 'sp1': sp1, 'step': stp, 'over': over, 'last_outside_1K': last_out, 'hold': hold}, tr


def T13a():
    t = tt.Test('T13a', 'dh-ex2 as it is (pure lags, Delay L = 0): each loop tuned; the honest record')
    t.note('test conditions of the copy: outdoor -5 degC, tapping 6 l/min, outdoor filter 20 s (900 s in the example)')
    test_conditions()
    delays(False)
    for T in ('T1', 'T2'):
        close(T)
        present(T)
    for T in ('T1', 'T2'):
        t.check('%s: settled before the test' % T, settle(T), eq=True)
        r, tr = tune(T)
        t.data[T] = r
        t.data[T + '_trace'] = tr
        t.note('%s: step %s, reason %s (%s), log: %s' % (T, r['step'], r['reason'], r['reasonText'], r['log']))
        t.check('%s: Aborted with reason 10 (swing no wider than the hysteresis), no proposal' % T,
                (r['step'], r['reason']), eq=(9.0, 10.0))
        v = g(T, 'kp', 'ti')
        t.check('%s: tuning untouched (as the station shows it, 2 decimals)' % T, (round(v['kp'], 2), round(v['ti'], 1)),
                eq=(round(PRESENT[T][0], 2), PRESENT[T][1]))
        close(T)
    return t.save()


def T13():
    t = tt.Test('T13', 'dh-ex2 with a sensor and transport delay in the copy\'s PV wiring (3 s hot water, 10 s '
                       'heating): each loop tuned one after the other, Result, Apply calm PI, set value step 5 K: '
                       'overshoot <= 10 %, stable')
    t.note('the dead time is a test injection in the copy\'s wiring between the plant model and the control blocks '
           '(TE1_IN / TE2A_IN delayed by Delay Programs): the PID and the tuner read the same delayed value; the '
           'example\'s blocks unchanged')
    t.note('test conditions of the copy: outdoor -5 degC, tapping 6 l/min, outdoor filter 20 s (900 s in the example)')
    test_conditions()
    delays(True)
    res = {}
    for T in ('T1', 'T2'):
        close(T)
        present(T)
    for T in ('T1', 'T2'):
        t.check('%s: settled before the test' % T, settle(T), eq=True)
        r, tr = tune(T)
        t.data[T] = r
        t.data[T + '_trace'] = tr
        t.check('%s: Result' % T, r['step'], eq=4.0)
        t.check('%s: steps 1 -> 2 -> 3 -> 4' % T, r['seq'], eq=1234.0)
        if r['step'] != 4:
            continue
        B.set(T, 'cmd', 3)
        time.sleep(2)
        a = g(T, 'kp', 'ti', 'hasOld', 'oldKp', 'oldTi', 'log')
        t.data[T + '_applied'] = a
        t.check('%s: Apply wrote the proposal: gain (%% per K) - proposal' % T, round(a['kp'] - r['pKp'], 3), -0.0015, 0.0015)
        t.check('%s: Apply wrote the proposal: Ti s - proposal' % T, round(a['ti'] - r['pTi'], 1), -0.15, 0.15)
        res[T] = r
        t.check('%s: settled after Apply' % T, settle(T), eq=True)
        s, tr2 = step_test(T, DL[T]['test']['step_k'], 300 if T == 'T1' else 480)
        t.data[T + '_step'] = s
        t.data[T + '_trace_after'] = tr2
        t.check('%s: set value step, K' % T, round(s['step'], 2), 4.5, 5.5)
        t.check('%s: overshoot, %% of the step' % T, s['over'], None, 10.0)
        t.check('%s: stable: inside +- 1 K for the last part of the hold, s' % T, s['hold'] - s['last_outside_1K'],
                60.0, None)
        settle(T)
        # the record: the example's own tuning with the same delay (Undo puts it back), the same step, last
        B.set(T, 'cmd', 4)
        time.sleep(2)
        s0, tr0 = step_test(T, DL[T]['test']['step_k'], 300 if T == 'T1' else 480)
        t.data[T + '_before'] = s0
        t.data[T + '_trace_before'] = tr0
        t.note('%s with the example\'s own tuning and the same delay: overshoot %s %% of the 5 K step, last outside '
               '+- 1 K at %.0f s of %.0f s (recorded, not judged)' % (T, None if s0['over'] is None else round(s0['over'], 1),
                                                                     s0['last_outside_1K'], s0['hold']))
        B.set(T, 'cmd', 2)
        present(T)
        settle(T, max_s=300)
    if 'T1' in res and 'T2' in res:
        t.check('proposals differ, hot water faster: Tu T1 < Tu T2', res['T1']['tu'] < res['T2']['tu'], eq=True)
    return t.save()


def T14():
    t = tt.Test('T14', 'independence: T1 in Relay does not move loop T2; a second start on T1 is refused; T2 (same '
                       'plant group) refuses to start while T1 runs')
    test_conditions()
    delays(True)                      # with the delays: T1 swings for real while T2 is watched
    for T in ('T1', 'T2'):
        close(T)
        present(T)
    t.note('delays on (3 s / 10 s), both loops on the example\'s own tuning: T1 swings by the relay while T2 is watched')
    t.check('T2 settled', settle('T2'), eq=True)
    t.check('T1 settled', settle('T1'), eq=True)
    k2 = g('T2', 'kp', 'ti')
    B.set('T1', 'cmd', 11)
    time.sleep(1)
    B.set('T1', 'cmd', 1)
    t0 = time.time()
    while g('T1', 'step')['step'] != 3 and time.time() - t0 < 300:
        time.sleep(2)
    t.check('T1 in Relay', g('T1', 'step')['step'], eq=3.0)
    B.set('T1', 'cmd', 1)
    time.sleep(2)
    v = g('T1', 'step', 'refused')
    t.check('second start on T1 while it runs: refused 17, T1 still in Relay', (v['refused'], v['step']), eq=(17.0, 3.0))
    B.set('T2', 'cmd', 1)
    time.sleep(2)
    v2 = g('T2', 'step', 'refused', 'drvOk', 'reasonText')
    t.check('start on T2 while T1 (same plant group) runs: refused 16, T2 idle, not driving',
            (v2['refused'], v2['step'], v2['drvOk']), eq=(16.0, 0.0, False))
    us, ps = [], []
    t0 = time.time()
    while time.time() - t0 < 60:
        v = g('T2', 'u', 'pv')
        us.append(v['u'])
        ps.append(v['pv'])
        time.sleep(2)
    t.check("T2's actuator while T1 drives its own: spread, %", round(max(us) - min(us), 3), 0.0, 0.5)
    t.check("T2's PV meanwhile: spread, K", round(max(ps) - min(ps), 3), None, 0.5)
    k2b = g('T2', 'kp', 'ti')
    t.check("T2's tuning untouched", (k2b['kp'], k2b['ti']), eq=(k2['kp'], k2['ti']))
    B.set('T1', 'cmd', 2)
    time.sleep(3)
    close('T1')
    return t.save()


TESTS = {'T13a': T13a, 'T13': T13, 'T14': T14}


def main(argv):
    global B
    B = DHStation([])
    tt.B = B
    out = {}
    for n in argv or ['T13a', 'T13', 'T14']:
        print('== %s' % n, flush=True)
        out[n] = TESTS[n]()
    print(' '.join('%s %s' % kv for kv in out.items()))
    return 0 if all(v == 'PASS' for v in out.values()) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
