#!/usr/bin/env python3
"""tests_g.py - twelve faults G1..G12 found in another build of the same tuner (on another platform, by a second
reader of its finished blocks; the README lists them), one test each, on the same benches as tests.py
(PIDTUNE_BENCH=offline | station). Result files results/<bench>/G<n>.json like the T tests.

    python3 tests_g.py G1 G2 ...     some        python3 tests_g.py all

Copies (loops.json): GA model A (G1 G3 G8 G4 G6 G11, one after the other), GB model A whose LoopPoint is disabled by a
bad PV and holds (G2), GC model A with disableAction zero (G5 G7), GD (G9 G10), GE (G12 G13 G14 G16), GF + GG in one
group (G15), GH (G17: every Program slot written past its pins, offline only, the loop built again per write). G13..G16: four more faults of the other build (G16 a reading of the pop-up and station files, not a
two-browser run; G13 (b) and G15 (b) offline only: the bench's loopAction, a lock with the time of now). On the station run one
process per copy: run_station.sh-like, `tests_g.py GA` runs the GA tests in their order.
Each test states the stimulus, what the faulty build did, and what is wanted; a check that fails = the fault is
present.
"""
import math
import time
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tests as tt  # noqa: E402
from tests import Test, prep, run_tune, g, POLL  # noqa: E402
from bench import bench  # noqa: E402

NAN = float('nan')


def B():
    return tt.B


def isnum(x):
    return isinstance(x, (int, float)) and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))


def relay_wait(T, max_s=600):
    """Start and wait for step 3 (Relay); -> the values then."""
    B().set(T, 'arm', False)
    B().run(1.0)
    B().set(T, 'arm', True)
    B().set(T, 'cmd', 1)
    t0 = B().now()
    while B().now() - t0 < max_s:
        B().run(POLL)
        v = g(T, 'step', 'cycle', 'out0', 'dz', 'act')
        if v['step'] in (3, 4, 9, 0) and B().now() - t0 > 2:
            return v
    return v


def until(T, names, f, max_s, every=None):
    t0 = B().now()
    while True:
        v = g(T, *names)
        if f(v) or B().now() - t0 >= max_s:
            return v
        B().run(every or POLL)


def close(T):
    B().set(T, 'cmd', 2)
    B().run(1.0)
    if g(T, 'step')['step'] != 0:
        B().set(T, 'cmd', 2)
        B().run(1.0)


def G1():
    t = Test('G1', 'output limit of the LoopPoint narrowed during the relay test (maximumOutput to Out0 + d/2): '
                   'wanted: the test ends, no result, the actuator not above the new limit')
    T = 'GA'
    t.check('loop settled', prep(T), eq=True)
    ku0 = g(T, 'ku')['ku']
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    lim = round(v['out0'] + v['dz'] / 2.0, 2)
    B().set(T, 'maximumOutput', lim)
    over, t0, end = 0.0, B().now(), None
    while B().now() - t0 < 900:
        B().run(POLL)
        w = g(T, 'step', 'act', 'reason', 'ku', 'valid')
        if w['act'] is not None:
            over = max(over, w['act'] - lim)
        if w['step'] in (4, 9):
            end = w
            break
    end = end or w
    t.data.update(limit=lim, end=end, over=over, ku_before=ku0)
    t.check('test ended (step 9, not Result)', end['step'], eq=9.0)
    t.check('no new result (Ku unchanged)', end['ku'], eq=ku0)
    t.check('actuator never above the new limit after it was set, %', round(over, 3), None, 0.05)
    close(T)
    B().set(T, 'maximumOutput', 100.0)
    return t.save()


def G2():
    t = Test('G2', 'PV bad during the relay, the loop\'s bad-PV action is hold (LoopPoint disabled by NOT bad, '
                   'disableAction hold): wanted: the output held is the one from before the test, not the relay level')
    T = 'GB'
    t.check('loop settled', prep(T), eq=True)
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    B().run(20.0)
    B().set(T, 'bad', True)
    B().run(2.0)
    a = g(T, 'step', 'reason', 'act', 'out0', 'dz', 'drvOk')
    B().run(20.0)
    a2 = g(T, 'act')
    t.data.update(after=a, after20=a2)
    t.check('Aborted, reason 2', (a['step'], a['reason']), eq=(9.0, 2.0))
    t.check('the tuner no longer drives', a['drvOk'], eq=False)
    t.check('output 2 s after: |act - Out0| %% (relay level is Out0 +- %.1f)' % a['dz'], round(abs(a['act'] - a['out0']), 2), None, 1.0)
    t.check('output 22 s after: |act - Out0| %', round(abs(a2['act'] - a['out0']), 2), None, 1.0)
    B().set(T, 'bad', False)
    close(T)
    return t.save()


def G3():
    t = Test('G3', 'Start pressed while a result waits for Apply, the start refused (loop in Man): wanted: the '
                   'result stays, Apply still possible')
    T = 'GA'
    t.check('loop settled', prep(T), eq=True)
    r = run_tune(T)
    t.check('Result', r['step'], eq=4.0)
    a = g(T, 'act')['act']
    B().set(T, 'lvl8', round(a, 2))
    B().run(2.0)
    B().set(T, 'cmd', 1)
    B().run(2.0)
    v = g(T, 'step', 'refused', 'valid', 'sPKp', 'resHead')
    B().set(T, 'lvl8', None)
    B().run(2.0)
    t.data.update(result=r, after_refused=v)
    t.check('start refused 11 (not Auto)', v['refused'], eq=11.0)
    t.check('the result still waits: step 4', v['step'], eq=4.0)
    t.check('the proposal still shown', v['sPKp'] not in ('-', None, ''), eq=True)
    B().set(T, 'cmd', 3)
    B().run(2.0)
    w = g(T, 'kp', 'hasOld')
    t.data['apply'] = w
    t.check('Apply after the refused start writes the proposal, difference', round(w['kp'] - r['pKp'], 3), -0.0015, 0.0015)
    return t.save()


def G8():
    t = Test('G8', 'tuning written straight into the LoopPoint (past the pop-up) after an Apply, then the tuner '
                   'reloaded: wanted: the last written value stays')
    T = 'GA'
    B().set(T, 'proportionalConstant', 3.33)
    B().set(T, 'integralConstant', 0.75)
    B().run(2.0)
    B().restart_tuner(T)
    B().run(5.0)
    v = g(T, 'kp', 'ti', 'hasOld')
    t.data['after'] = v
    t.check('Kp after the reload = the one written last', round(v['kp'], 3), eq=3.33)
    t.check('Ti after the reload = the one written last (60 / 0.75), s', round(v['ti'], 1), eq=80.0)
    t.note('a reload of the tuner Program; a whole-station restart is not part of this test')
    return t.save()


def G4():
    t = Test('G4', 'a second Start while a test runs: wanted: refused, and no "already runs" text left on the '
                   'finished result nor after closing it')
    T = 'GA'
    t.check('loop settled', prep(T), eq=True)
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    B().set(T, 'cmd', 1)
    B().run(2.0)
    a = g(T, 'step', 'refused', 'log', 'reasonText')
    t.check('second start refused 17, test goes on', (a['refused'], a['step']), eq=(17.0, 3.0))
    e = until(T, ['step', 'reasonText', 'handBack'], lambda x: x['step'] in (4, 9) and not x['handBack'], 900)
    t.check('the test ended in Result', e['step'], eq=4.0)
    t.check('no message on the result', e['reasonText'], eq='')
    close(T)
    c = g(T, 'step', 'reasonText')
    t.data.update(second=a, end=e, closed=c)
    t.check('closed: Idle', c['step'], eq=0.0)
    t.check('no message after closing', c['reasonText'], eq='')
    return t.save()


def G6():
    t = Test('G6', 'Abort just after a refused start: wanted: the next test runs normally')
    T = 'GA'
    t.check('loop settled', prep(T), eq=True)
    B().set(T, 'lvl8', round(g(T, 'act')['act'], 2))
    B().run(1.0)
    B().set(T, 'cmd', 1)
    B().run(1.0)
    v0 = g(T, 'refused')
    B().set(T, 'cmd', 2)
    B().run(1.0)
    v = g(T, 'step', 'refused')
    v['refused_before_abort'] = v0['refused']
    B().set(T, 'lvl8', None)
    t.check('start refused 11, then Abort: Idle', (v0['refused'], v['step']), eq=(11.0, 0.0))
    t.check('loop settled again', prep(T), eq=True)
    r = run_tune(T)
    t.data.update(refused=v, next=r)
    t.check('the next test reaches Result', r['step'], eq=4.0)
    t.check('steps 1 -> 2 -> 3 -> 4', r['seq'], eq=1234.0)
    return t.save()


def G11():
    t = Test('G11', 'Ti negative or 0: integralConstant written negative into the LoopPoint; the edit buttons with '
                    'the tuner limits kpMin / tiMin typed 0 or negative; the PID rule\'s Td. Wanted: nothing '
                    'negative, zero or infinite written by the tuner, a negative value not shown as a valid one')
    T = 'GA'
    t.check('loop settled', prep(T), eq=True)
    B().set(T, 'integralConstant', -1.0)
    B().run(2.0)
    v = g(T, 'ti', 'ki')
    t.data['neg_ki'] = v
    t.check('a negative integralConstant is not shown as Ti 0 (P only)', v['ti'] != 0.0, eq=True)
    # the edit buttons against typed limits: tiMin 0, Ti 10 s, Ti -10
    B().set(T, 'integralConstant', 6.0)
    B().set(T, 'tiMin', 0.0)
    B().run(1.0)
    B().set(T, 'cmd', 23)
    B().run(2.0)
    w = g(T, 'lp.integralConstant', 'ti')
    t.data['tiMin0'] = w
    t.check('tiMin 0, Ti 10 s, Ti -10: integralConstant written stays finite and > 0', isnum(w['lp.integralConstant'])
            and w['lp.integralConstant'] > 0, eq=True)
    B().set(T, 'tiMin', 5.0)
    B().set(T, 'integralConstant', 0.5)
    B().set(T, 'kpMin', -1.0)
    B().set(T, 'proportionalConstant', 0.05)
    B().run(1.0)
    B().set(T, 'cmd', 21)
    B().run(2.0)
    k = g(T, 'lp.proportionalConstant')
    t.data['kpMin_neg'] = k
    t.check('kpMin -1, Kp 0.05, Kp -0.1: Kp stays > 0', (k['lp.proportionalConstant'] or 0) > 0, eq=True)
    B().set(T, 'kpMin', 0.1)
    t.note('PID rule: Td = Tu / 6.3 > 0 always; a LoopPoint has a D part (derivativeConstant), so the rule is offered')
    return t.save()


def G5():
    t = Test('G5', 'Abort, Man and a manual output (override 40 %) in the same tuner tick during the relay: '
                   'wanted: the manual output stands')
    T = 'GC'
    t.check('loop settled', prep(T), eq=True)
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    B().run(10.0)
    B().set(T, 'cmd', 2)
    B().set(T, 'lvl8', 40.0)
    B().run(1.0)
    a = g(T, 'act', 'step', 'reason')
    B().run(30.0)
    a2 = g(T, 'act', 'drvOk', 'mode')
    t.data.update(at_once=a, after30=a2)
    t.check('Aborted', a['step'], eq=9.0)
    t.check('manual 40 % at once', a['act'], 39.99, 40.01)
    t.check('manual 40 % after 30 s, nothing driven', (round(a2['act'], 2), a2['drvOk']), eq=(40.0, False))
    B().set(T, 'lvl8', None)
    close(T)
    return t.save()


def G7():
    t = Test('G7', 'the loop\'s enable (heating on) goes off during its test, the LoopPoint\'s disableAction zero: '
                   'wanted: the valve closed at once (within one LoopPoint and one tuner tick), test ended; also '
                   'during the hand-back')
    T = 'GC'
    t.check('loop settled', prep(T), eq=True)
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    until(T, ['act', 'out0'], lambda x: x['act'] > x['out0'] + 1, 120)       # the high half: the valve open
    B().set(T, 'en', False)
    B().run(1.0)
    a = g(T, 'act', 'step', 'reason', 'drvOk')
    t.data['relay'] = a
    t.check('relay: valve closed 1 s after enable off, %', a['act'], None, 0.01)
    t.check('relay: Aborted 5, nothing driven', (a['step'], a['reason'], a['drvOk']), eq=(9.0, 5.0, False))
    B().set(T, 'en', True)
    t.check('loop settled again', prep(T), eq=True)
    hb = {}

    def at_result(x):
        B().set(T, 'en', False)
        B().run(1.0)
        hb.update(g(T, 'act', 'handBack', 'drvOk'))
    r = run_tune(T, at_result=at_result)
    t.data['handback'] = hb
    t.check('Result reached', r['step'], eq=4.0)
    t.check('hand-back: valve closed 1 s after enable off, nothing driven',
            (hb.get('act', 99) <= 0.01, hb.get('handBack'), hb.get('drvOk')), eq=(True, False, False))
    B().set(T, 'en', True)
    close(T)
    return t.save()


def G9():
    t = Test('G9', 'noise on the PV so that a swing of twice the hysteresis (h = 3 x noise) would pass the guard '
                   '(noise 1.2 %, guard 6 %): wanted: refused before the valve moves')
    T = 'GD'
    t.check('loop settled', prep(T), eq=True)
    B().set(T, 'guard', 6.0)
    B().set(T, 'noise', 1.2)
    B().run(10.0)
    r = run_tune(T)
    t.data['result'] = r
    t.check('no result', r['step'] != 4.0, eq=True)
    t.check('the tuner never drove the valve (change at a relay start, %)', abs(r['rec.j0']), None, 0.01)
    t.check('largest |PV - SP| while driven, % (0 = never driven)', r['rec.eAbsDrv'], None, 0.0)
    B().set(T, 'noise', 0.0)
    B().set(T, 'guard', 10.0)
    close(T)
    return t.save()


def G10():
    t = Test('G10', 'relay cycles that do not agree (plant gain toggled 1 <-> 1.6 at every counted cycle): wanted: '
                    'only cycles that agree count, in the result and in the "cycle n of 3" display')
    T = 'GD'
    t.check('loop settled', prep(T), eq=True)
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    last, gf, maxgood, texts = v['cycle'], 1.0, 0, []
    t0 = B().now()
    while B().now() - t0 < 1500:
        B().run(POLL)
        w = g(T, 'step', 'cycle', 'good', 'cycleText', 'reason')
        if w['step'] != 3:
            break
        maxgood = max(maxgood, w['good'] or 0)
        if w['cycle'] != last:
            last = w['cycle']
            texts.append(w['cycleText'])
            gf = 1.6 if gf == 1.0 else 1.0
            B().set(T, 'gainF', gf)
    B().set(T, 'gainF', 1.0)
    t.data.update(end=w, cycle_texts=texts, max_good=maxgood)
    t.check('no result from cycles that differ', w['step'] != 4.0, eq=True)
    # every counted cycle differs from the one before, so no two in a row agree: the count must stay at 1
    t.check('display: no two cycles in a row agree, so "good" stays at 1 (largest seen)', maxgood, None, 1.0)
    close(T)
    return t.save()


def G12():
    t = Test('G12', 'NaN into the tuning chain: maximumOutput of the LoopPoint, the tuner\'s typed d, Kp of the '
                    'LoopPoint (then an edit button), the guard, the PV, the command point: wanted: refused, nothing NaN '
                    'driven or written by the tuner')
    T = 'GE'
    t.check('loop settled', prep(T), eq=True)
    # (a) maximumOutput NaN, then Start
    B().set(T, 'maximumOutput', NAN)
    B().run(1.0)
    B().set(T, 'cmd', 1)
    B().run(1.0)
    v = until(T, ['step', 'refused', 'reason', 'drv', 'drvOk', 'act'], lambda x: x['step'] in (0, 3, 9) or x['drvOk'], 120)
    if v['step'] == 2:
        v = until(T, ['step', 'refused', 'reason', 'drv', 'drvOk', 'act'], lambda x: x['step'] != 2, 120)
    t.data['maxOut_nan'] = v
    t.check('maximumOutput NaN: start refused, nothing driven', (v['step'], v['drvOk']), eq=(0.0, False))
    close(T)
    B().set(T, 'maximumOutput', 100.0)
    # (b) the tuner's d typed NaN
    B().set(T, 'd', NAN)
    B().run(1.0)
    B().set(T, 'cmd', 1)
    B().run(1.0)
    v = until(T, ['step', 'refused', 'drv', 'drvOk', 'dz'], lambda x: x['step'] in (0, 3, 9) or x['drvOk'], 120)
    t.data['d_nan'] = v
    t.check('d NaN: start refused, nothing driven', (v['step'], v['drvOk']), eq=(0.0, False))
    close(T)
    B().set(T, 'd', 10.0)
    # (c) Kp NaN in the LoopPoint, then Kp +0.1
    B().set(T, 'proportionalConstant', NAN)
    B().run(1.0)
    B().set(T, 'cmd', 22)
    B().run(2.0)
    k = g(T, 'lp.proportionalConstant', 'log')
    t.data['kp_nan'] = k
    t.check('Kp NaN, Kp +0.1: the tuner writes nothing (the LoopPoint keeps the NaN written straight, not a number '
            'from the tuner)', isnum(k['lp.proportionalConstant']), eq=False)
    t.check('the edit refused (log names it)', 'refused' in (k['log'] or ''), eq=True)
    B().set(T, 'proportionalConstant', 2.0)
    # (d) the tuner's guard typed NaN while idle: then Start
    B().set(T, 'guard', NAN)
    B().run(1.0)
    B().set(T, 'cmd', 1)
    B().run(3.0)
    v = g(T, 'step', 'refused')
    t.data['guard_nan'] = v
    t.check('guard NaN: start refused', v['step'], eq=0.0)
    close(T)
    B().set(T, 'guard', 10.0)
    # (f) the PV NaN (status ok), then Start: refused 12, nothing driven
    B().set(T, 'pvnan', True)
    B().run(2.0)
    B().set(T, 'cmd', 1)
    B().run(2.0)
    v = g(T, 'step', 'refused', 'drvOk')
    B().set(T, 'pvnan', False)
    B().run(2.0)
    t.data['pv_nan'] = v
    t.check('PV NaN: start refused 12 (PV bad), nothing driven', (v['step'], v['refused'], v['drvOk']), eq=(0.0, 12.0, False))
    close(T)
    # (e) the command point NaN: ignored
    B().set(T, 'cmd', NAN)
    B().run(2.0)
    v = g(T, 'step', 'kp')
    t.check('Cmd NaN: nothing happens', v['step'], eq=0.0)
    return t.save()


# ---- four more faults of the other build (G13..G16), and the tiny-number hole of Undo (G14 c)
def _apply_unchanged(T, kp0, label, t):
    """Apply pressed on a waiting result: wanted refused 21, LoopPoint unchanged, no proposal shown."""
    v = g(T, 'step', 'valid', 'resHead', 'sPKp')
    B().set(T, 'cmd', 3)
    B().run(2.0)
    w = g(T, 'lp.proportionalConstant', 'step', 'hasOld', 'log')
    t.data[label] = {'before_apply': v, 'apply': w, 'kp_before': kp0}
    t.check('%s: the pop-up shows no proposal (sPKp)' % label, v['sPKp'], eq='-')
    t.check('%s: Apply refused 21, the LoopPoint\'s Kp unchanged, nothing kept for Undo' % label,
            ('apply refused 21' in (w['log'] or ''), w['lp.proportionalConstant'] == kp0, w['hasOld']), eq=(True, True, False))
    if w['hasOld']:                                   # a build that applied: undo it, so the next test starts clean
        B().set(T, 'cmd', 4)
        B().run(1.0)
    return w


def G13():
    t = Test('G13', 'span (pvHi 100 -> 50) or direction (loopAction reverse -> direct) of the controller changed while a '
                    'result waits for Apply. Faulty build: Apply wrote a gain for the old span (twice the loop gain). '
                    'Wanted: the result void: Apply refused (21), the LoopPoint unchanged, no proposal shown')
    T = 'GE'
    # (a) the span halved while the result waits
    t.check('loop settled', prep(T), eq=True)
    r = run_tune(T)
    t.check('Result, hand-back over', (r['step'], r['handBack']), eq=(4.0, False))
    kp0 = g(T, 'lp.proportionalConstant')['lp.proportionalConstant']
    B().set(T, 'pvHi', 50.0)
    B().run(2.0)
    _apply_unchanged(T, kp0, 'span halved', t)
    B().set(T, 'pvHi', 100.0)
    B().run(2.0)
    v = g(T, 'sPKp', 'resHead')
    t.data['span_back'] = v
    t.check('span set back: the result is offered again', (v['sPKp'] != '-', v['resHead']), eq=(True, 'result of this test'))
    close(T)
    # (b) the direction changed while the result waits (offline only: the bench's loopAction)
    if tt.MODE != 'offline':
        t.note('(b) direction: offline only (loopAction is not written by bench.py on the station)')
        return t.save()
    t.check('loop settled again', prep(T), eq=True)
    r2 = run_tune(T)
    t.check('Result, hand-back over (b)', (r2['step'], r2['handBack']), eq=(4.0, False))
    kp0 = g(T, 'lp.proportionalConstant')['lp.proportionalConstant']
    B().set(T, 'reverse', False)
    B().run(1.0)
    _apply_unchanged(T, kp0, 'direction changed', t)
    B().set(T, 'reverse', True)
    t.note('the span is the tuner\'s own pvLo / pvHi (not the LoopPoint\'s facets), the direction the LoopPoint\'s '
           'loopAction; the result keeps both (slots rLo, rHi, rRev)')
    close(T)
    return t.save()


def G14():
    t = Test('G14', 'the kept old tuning not fit to write: (a) Td NaN in the LoopPoint when Apply runs, (b) the kept '
                    'oldKp / oldTi / oldTd written NaN past the pop-up after an Apply, (c) oldTi 1e-310 (60 / Ti = '
                    'infinite) and oldKp 1e300, then Undo; (d) an earlier hand tuning outside today\'s limits, Apply, Undo; (e) '
                    'limits changed while a result waits, Apply. Faulty build: Undo wrote the NaN (or an infinite integral) '
                    'into the controller. Wanted: Undo refused, the controller keeps its values; (d) the earlier tuning back, its log '
                    'line naming today\'s limits; (e) Apply refused')
    # (a) uses Td: Kp NaN takes the same guard (okSet), and on the bench it would turn the LoopPoint's output NaN
    T = 'GE'
    t.check('loop settled', prep(T), eq=True)
    r = run_tune(T)
    t.check('Result, hand-back over', (r['step'], r['handBack']), eq=(4.0, False))
    kp0 = g(T, 'lp.proportionalConstant')['lp.proportionalConstant']
    B().set(T, 'derivativeConstant', NAN)
    B().run(1.0)
    B().set(T, 'cmd', 3)
    B().run(2.0)
    a = g(T, 'hasOld', 'oldTd', 'step', 'log')
    t.data['apply_td_nan'] = a
    t.check('Td NaN at Apply: Apply refused, nothing kept for Undo (hasOld false, the result waits)',
            (a['hasOld'], 'refused' in (a['log'] or ''), a['step']), eq=(False, True, 4.0))
    B().set(T, 'derivativeConstant', 0.0)
    B().run(1.0)
    B().set(T, 'cmd', 3)
    B().run(2.0)
    lp = ('lp.proportionalConstant', 'lp.integralConstant', 'lp.derivativeConstant')
    b_ = g(T, 'hasOld', 'oldKp', 'oldTi', 'oldTd', *lp)
    t.data['apply'] = b_
    t.check('Apply with good values: taken, old values kept as numbers',
            (b_['hasOld'], isnum(b_['oldKp']), isnum(b_['oldTi']), isnum(b_['oldTd'])), eq=(True, True, True, True))
    applied = tuple(b_[k] for k in lp)
    # (b) each kept value written NaN by a client, then Undo; (c) a tiny Ti and a huge Kp. A value that is no number
    # (NaN, infinite, beyond 1e9) is thrown away with the whole old tuning (G17): Undo then has nothing to undo. A tiny
    # Ti is a number: kept, and Undo refused because of what it would write.
    for slot, bad in (('oldKp', NAN), ('oldTi', NAN), ('oldTd', NAN), ('oldTi', 1e-310), ('oldKp', 1e300)):
        if not g(T, 'hasOld')['hasOld']:                  # thrown away by the case before: a new result, applied
            t.check('loop settled (%s %r)' % (slot, bad), prep(T), eq=True)
            r = run_tune(T)
            B().set(T, 'cmd', 3)
            B().run(2.0)
            b_ = g(T, 'hasOld', 'oldKp', 'oldTi', 'oldTd', *lp)
            applied = tuple(b_[k] for k in lp)
        keep = b_[slot]
        B().set(T, slot, bad)
        B().run(1.0)
        B().set(T, 'cmd', 4)
        B().run(2.0)
        c = g(T, 'hasOld', 'log', *lp)
        t.data['%s_%r_undo' % (slot, bad)] = c
        number = bad == bad and abs(bad) <= 1e9
        t.check('%s %r, Undo: refused, the controller keeps the applied values; %s' % (
                slot, bad, 'Undo still offered (a number)' if number else 'the old tuning thrown away (no number)'),
                (tuple(c[k] for k in lp) == applied, c['hasOld'], 'undo refused' in (c['log'] or '')), eq=(True, number, True))
        if number:
            B().set(T, slot, keep)
            B().run(1.0)
    if not g(T, 'hasOld')['hasOld']:
        t.check('loop settled (last)', prep(T), eq=True)
        run_tune(T)
        B().set(T, 'cmd', 3)
        B().run(2.0)
        b_ = g(T, 'hasOld', 'oldKp', 'oldTi', 'oldTd', *lp)
    B().set(T, 'cmd', 4)
    B().run(2.0)
    d = g(T, 'hasOld', *lp)
    t.data['undo_good'] = d
    t.check('the kept values numbers: Undo puts the old Kp back, difference', round(d['lp.proportionalConstant'] - b_['oldKp'], 3),
            -0.0015, 0.0015)
    # (d) an earlier tuning outside today's limits (a hand Kp 2.0 above kpMax 1.5, a hand Ti 0.5 s): Undo puts it back
    # and says so (an Undo that checked the tuner's limits refused it: the loop could not get its tuning back)
    lim = g(T, 'kpMax', 'tiMin', 'tiMax', *lp)
    t.check('loop settled (d)', prep(T), eq=True)
    B().set(T, 'kpMax', 1.5)
    B().run(1.0)
    run_tune(T)
    B().set(T, 'proportionalConstant', 2.0)            # the hand tuning just before Apply: what Undo must give back
    B().set(T, 'integralConstant', 120.0)              # Ti 0.5 s
    B().run(1.0)
    B().set(T, 'cmd', 3)
    B().run(2.0)
    e = g(T, 'hasOld', 'oldKp', 'oldTi', *lp)
    t.data['hand_apply'] = e
    t.check('hand Kp 2.0 / Ti 0.5 s, kpMax 1.5: Apply taken, Kp within kpMax, the hand values kept',
            (e['hasOld'], e['lp.proportionalConstant'] <= 1.5 + 1e-9, round(e['oldKp'], 3), round(e['oldTi'], 3)),
            eq=(True, True, 2.0, 0.5))
    B().set(T, 'cmd', 4)
    B().run(2.0)
    f = g(T, 'hasOld', 'log', *lp)
    t.data['hand_undo'] = f
    t.check('Undo puts the earlier tuning back (Kp 2.0, integral 120 = Ti 0.5 s) and names today\'s limits',
            (f['hasOld'], round(f['lp.proportionalConstant'], 3), round(f['lp.integralConstant'], 3),
             "outside today's limits" in (f['log'] or '')), eq=(False, 2.0, 120.0, True))
    B().set(T, 'kpMax', lim['kpMax'])
    for k in lp:
        B().set(T, k.split('.')[1], lim[k])
    B().run(1.0)
    # (e) Apply's own check: limits changed while a result waits clamp the proposal again (tiMin 0.2, tiMax 0.5:
    # Ti 0.5 s); Apply refuses to write a Ti under 1 s, the controller unchanged
    t.check('loop settled (e)', prep(T), eq=True)
    run_tune(T)
    B().set(T, 'tiMin', 0.2)
    B().set(T, 'tiMax', 0.5)
    B().run(2.0)
    B().set(T, 'cmd', 3)
    B().run(2.0)
    h = g(T, 'hasOld', 'log', *lp)
    t.data['apply_ti_small'] = h
    t.check('tiMax 0.5 while the result waits: Apply refused (would write Ti 0.5 s), the controller unchanged',
            (h['hasOld'], 'apply refused: the proposal would write Ti' in (h['log'] or ''),
             round(h['lp.integralConstant'], 6) == round(lim['lp.integralConstant'], 6)), eq=(False, True, True))
    B().set(T, 'tiMin', lim['tiMin'])
    B().set(T, 'tiMax', lim['tiMax'])
    B().run(1.0)
    close(T)
    return t.save()


def G15():
    t = Test('G15', 'the group lock: (a) set to OTHER (no tuner of that name, no time) while no test of the group runs, '
                    'then Start; (b) OTHER with the time of now (a live holder), then Start; (c) GF and GG in one group, '
                    'GF runs, GG Start. Faulty build: every start refused for ever by a left-over lock. Wanted: a stale '
                    'lock released with a log line and the start goes on; a live holder still refuses 16 and is named')
    T, U = 'GF', 'GG'
    t.check('loop settled', prep(T), eq=True)
    # (a) a stale foreign lock
    B().set(T, 'grp', 1)
    B().run(2.0)
    B().set(T, 'cmd', 1)
    B().run(2.0)
    a = g(T, 'step', 'running', 'refused', 'log', 'lock')
    t.data['stale'] = a
    t.check('stale lock OTHER: released (logged), the start goes on, the lock is GF\'s',
            ('group lock of OTHER released (stale' in (a['log'] or ''), a['running'], a['lock']), eq=(True, True, True))
    B().set(T, 'cmd', 2)
    B().run(2.0)
    close(T)
    # (b) a lock with the time of now: refused 16, the holder named
    t.check('loop settled (b)', prep(T), eq=True)
    if tt.MODE == 'offline':                          # offline only: the bench writes the lock with its own time
        B().set(T, 'grpLive', 1)
        B().run(1.0)
        B().set(T, 'cmd', 1)
        B().run(1.0)
        b_ = g(T, 'step', 'running', 'refused', 'reasonText')
        t.data['live'] = b_
        t.check('lock OTHER@now: refused 16, idle, the holder named',
                (b_['refused'], b_['step'], 'OTHER holds the group lock' in (b_['reasonText'] or '')), eq=(16.0, 0.0, True))
        B().set(T, 'grp', 0)
        close(T)
    # (c) two tuners of one group: GF runs, GG's start refused 16 naming GF, also 30 s later (the lock refreshed)
    t.check('GG settled', prep(U), eq=True)
    v = relay_wait(T)
    t.check('GF in Relay', v['step'], eq=3.0)
    B().set(U, 'cmd', 1)
    B().run(2.0)
    c = g(U, 'step', 'refused', 'reasonText', 'drvOk')
    B().run(30.0)
    B().set(U, 'cmd', 1)
    B().run(2.0)
    c2 = g(U, 'step', 'refused', 'reasonText', 'drvOk', 'log')
    f = g(T, 'step', 'running')
    t.data.update(gg=c, gg30=c2, gf=f)
    t.check('GG start while GF runs: refused 16, idle, not driving, GF named',
            (c['refused'], c['step'], c['drvOk'], 'GF holds the group lock' in (c['reasonText'] or '')), eq=(16.0, 0.0, False, True))
    t.check('30 s later: still refused 16 (a live lock is not stale), GF still runs',
            (c2['refused'], 'released' in (c2['log'] or ''), f['running']), eq=(16.0, False, True))
    B().set(T, 'cmd', 2)
    B().run(2.0)
    close(T)
    close(U)
    return t.save()


def G17c():
    t = Test('G17c', 'a client writes NaN, +inf or 1e300 into the tuner Program\'s output drv while the tuner drives '
                     'nothing (status null): the station\'s outNull (programs/_common.java). Faulty build: the value '
                     'kept behind the null status (a reader of the value, not of the status, saw NaN). Wanted: 0 behind '
                     'the null within one Program tick; a number within 1e9 is kept as it is')
    T = 'GH'
    if tt.MODE != 'station':
        t.note('station only: the offline bench runs its own copy of outNull (offline/Prog.java; G17 checks both texts)')
        t.notrun = True
        return t.save()
    Bn = B()
    path = '/PidTune/Tune_%s' % T

    def drv():
        row = Bn._bql(path, "select name, drv.value, drv.status from program:Program where name = 'Tuner'")[1]
        return row[1], row[2]
    for v in ('nan', '+inf', '1e300', '33'):
        Bn.box.set(path + '/Tuner/drv', v)
        Bn.run(2.0)
        got = drv()
        t.data['drv_' + v] = got
        want = ('33.00' if v == '33' else '0.00', '{null}')
        t.check('drv written %s: reads %s behind the null' % (v, want[0]), tuple(got), eq=want)
    return t.save()


def G17b():
    t = Test('G17b', 'a client writes NaN, +inf or 1e300 into the out slot of each control point of a loop copy and its '
                     'tuner copy (the points and kitControl blocks, not the LoopPoint and the Programs): out is readonly, '
                     'but the station takes an admin\'s write. A kitControl block computes only when an input changes, '
                     'so the number would stay while its inputs hold still. Wanted: each back from its inputs within one '
                     'TICK (5 s; nb.tick links a Ramp to every block\'s execute action), the loop at its set value')
    T = 'GH'
    if tt.MODE != 'station':
        t.note('station only: the offline bench has no kitControl blocks')
        t.notrun = True
        return t.save()
    import xml.etree.ElementTree as ET
    root = ET.parse(os.path.join(HERE, 'PidTune.bog')).getroot()
    pts = []
    for folder in ('Model_' + T, 'Tune_' + T):
        f = [e for e in root.iter('p') if e.get('n') == folder][0]
        for c in f.findall('p'):
            ty = c.get('t', '')
            if ty.split(':')[-1] in ('NumericWritable', 'BooleanWritable', 'And', 'Not', 'Or') and c.get('n'):
                pts.append((folder, c.get('n'), 'b' if ty.split(':')[-1] in ('BooleanWritable', 'And', 'Not', 'Or') else 'n'))
    Bn = B()
    base = '/PidTune'

    def read(folder):
        rows = Bn._bql('%s/%s' % (base, folder), 'select name, out from control:ControlPoint')
        return {r[0]: Bn._val(r[1]) for r in rows[1:] if len(r) > 1}

    prep(T)
    wrong, n, sent, unsent = [], 0, 0, []
    for folder, name, kind in pts:
        before = read(folder).get(name)
        for val in (('nan', '+inf', '1e300') if kind == 'n' else ('flip',)):
            n += 1
            v = ('false' if before in (True, 'Auto', 'true') else 'true') if kind == 'b' else val
            try:
                for i in range(4):                      # a BOX session expires during the test: a new one
                    try:
                        Bn.box.set('%s/%s/%s/out' % (base, folder, name), v)
                        break
                    except Exception as e:
                        if 'Session' not in str(e) or i == 3:
                            raise
                        Bn.run(2)
                        Bn.renew()
            except Exception as e:                      # refused by the station: nothing written, fine; no session: no test
                t.note('%s/%s out %s refused: %s' % (folder, name, val, str(e)[:60]))
                if 'Session' in str(e):
                    unsent.append('%s/%s %s' % (folder, name, val))
                continue
            sent += 1
            Bn.run(7)
            after = read(folder).get(name)
            ok = (after == before and after is not None) if kind == 'b' else (   # a Boolean may read its text (Auto)
                isnum(after) and abs(after) < 1e9)
            if not ok:
                wrong.append('%s/%s out=%s -> %r (before %r)' % (folder, name, val, after, before))
    lp = g(T, 'pv', 'act')
    for w_ in wrong[:20]:
        t.note('not back: ' + w_)
    t.check('every out back from its inputs within 7 s (%d writes, %d points): wrong' % (n, len(pts)), len(wrong), eq=0)
    t.check('writes the station took (each one tested)', sent, lo=1)
    t.check('writes lost to an expired session (not tested)', len(unsent), eq=0)
    t.check('loop still a number (pv, act)', isnum(lp.get('pv')) and isnum(lp.get('act')), eq=True)
    return t.save()


def G16():
    t = Test('G16', 'two browsers open the pop-ups of two loops at the same time. Faulty build: the trend of one showed '
                    'the other\'s curve. Wanted: each browser sees its own loop. OFFLINE READING of the files, not a '
                    'two-browser run: every ord of the pop-up relative to the tuner folder, the trend charts on the '
                    'folder\'s own Err / U, and their histories named per tuner, unique in the station files')
    import re
    import xml.etree.ElementTree as ET
    pxs = [p for p in (os.path.join(HERE, 'px', 'PidTune.px'),
                       os.path.join(HERE, 'station', 'px', 'pidtune', 'PidTune.px')) if os.path.exists(p)]
    t.check('a pop-up file found', len(pxs) >= 1, eq=True)
    for px in pxs:
        txt = open(px, encoding='utf-8').read()
        ords = re.findall(r'\b(?:ord|hyperlink)="([^"]*)"', txt)
        absol = sorted(set(o for o in ords if not o.startswith('slot:') or o.startswith('slot:/')
                           or any(k in o for k in ('station:', 'history:', 'file:', 'local:', 'h:', 'ip:'))))
        charts = re.findall(r'<WbViewBinding ord="([^"]*)"', txt)
        rel = os.path.relpath(px, HERE)
        t.data[rel] = {'ords': len(ords), 'absolute': absol, 'charts': charts}
        t.check('%s: ords that are not relative to the tuner folder (%d ords)' % (rel, len(ords)), absol, eq=[])
        t.check('%s: the trend charts on the folder\'s own Err and U' % rel, charts, eq=['slot:Err', 'slot:U'])
    names, wrong, views = {}, [], set()
    for bog in ('PidTune.bog', os.path.join('dh', 'DHT.bog')):
        p = os.path.join(HERE, bog)
        if not os.path.exists(p):
            continue
        for e in ET.parse(p).getroot().iter('p'):
            n = e.get('n', '')
            if not n.startswith('Tune_'):
                continue
            tag = n[5:]
            for c in e.findall('p'):
                if c.get('n') in ('Err', 'U'):
                    for h in [x.get('v') for x in c.iter('p') if x.get('n') == 'historyName']:
                        names.setdefault(h, []).append('%s:%s/%s' % (bog, n, c.get('n')))
                        if h != 'PidTune_%s_%s' % (tag, c.get('n')):
                            wrong.append((bog, n, c.get('n'), h))
                if c.get('n') == 'Tuning':
                    views.update(x.get('v') for x in c.iter('p') if x.get('v'))
    dup = {h: w for h, w in names.items() if len(w) > 1}
    t.data.update(histories=len(names), wrong=wrong, duplicates=dup, tuning_views=sorted(views))
    t.check('trend histories found in the station files (Err and U of every tuner)', len(names), 2, None)
    t.check('every trend history named after its own tuner (PidTune_<tag>_Err / _U)', wrong, eq=[])
    t.check('no trend history shared by two tuners', dup, eq={})
    t.note('a reading, not a two-browser run. The pop-up is one shared file (%s) whose ords resolve against the folder '
           'it is the view of. A station check would need: two logins in two browsers (or two web sessions), the '
           'Tuning views of two copies (e.g. Tune_GA and Tune_GD) open at once, a test running on one only, and per '
           'browser the chart\'s history ids (from the web chart\'s requests) and its last values compared with that '
           'copy\'s Err / U; also a tag used twice in one station (history names collide: nothing checks it)'
           % ', '.join(sorted(views)))
    return t.save()


# ---- G17: a client writes the memory of the Programs past their pins (every slot), offline
G17_BAD = (NAN, float('inf'), float('-inf'), 1e300, 3e38)
G17_PROGS = (('tun', ('Tune_', 'Tuner')), ('rec', ('Tune_', 'Rec')), ('plant', ('Model_', 'Plant')))
G17_ENDS = {}                                         # how the relay tests ended after a write (prog, end) -> count
G17_LIMIT = 1e9                                       # a slot above this (or not a number) counts as garbage kept


def g17_slots(like='GA'):
    """The Program slots as generated: PidTune.bog, the copy `like` (every copy is the same Program type).
    -> {prog: [(slot, 'n' | 'b', readonly)]}; strings, the code and links left out."""
    import xml.etree.ElementTree as ET
    root = ET.parse(os.path.join(HERE, 'PidTune.bog')).getroot()
    out = {}
    for prog, (folder, name) in G17_PROGS:
        f = [e for e in root.iter('p') if e.get('n') == folder + like][0]
        p = [e for e in f.findall('p') if e.get('n') == name][0]
        sl = []
        for c in p.findall('p'):
            t = c.get('t', '')
            k = 'n' if t in ('b:StatusNumeric', 'b:Double') else 'b' if t == 'b:StatusBoolean' else None
            if k:
                sl.append((c.get('n'), k, 'r' in (c.get('f') or '')))
        out[prog] = sl
    return out


def _g17_names(sl):
    names = []
    for prog, _ in G17_PROGS:
        names += ['%s.%s' % (prog, s) for s, k, ro in sl[prog] if k == 'n']
    return names + ['lp.proportionalConstant', 'lp.integralConstant', 'lp.derivativeConstant', 'lp.minimumOutput',
                    'lp.maximumOutput', 'act', 'lpOut', 'pv']


def _g17_garbage(T, sl, skip=()):
    names = [n for n in _g17_names(sl) if n not in skip]
    v = g(T, *names)
    return sorted(n for n in names if v[n] is None or abs(v[n]) > G17_LIMIT)


def _g17_lp_ok(T):
    v = g(T, 'lp.proportionalConstant', 'lp.integralConstant', 'lp.derivativeConstant', 'lp.minimumOutput', 'lp.maximumOutput')
    return all(isnum(x) for x in v.values())


def _g17_setup(T, ph):
    B().ensure(T, tt.tune_of(T))
    B().reset(T)
    if not prep(T):
        return False
    if ph == 'relay':
        v = relay_wait(T)
        B().run(10.0)
        return v['step'] == 3.0 and g(T, 'step')['step'] == 3.0
    if ph in ('result', 'reload'):
        r = run_tune(T)
        if r['step'] != 4.0:
            return False
        if ph == 'reload':                            # a result applied and closed: valid result and Undo kept
            B().set(T, 'cmd', 3)
            B().run(2.0)
            close(T)
        return True
    B().set(T, 'arm', False)
    B().run(1.0)
    B().set(T, 'arm', True)
    B().run(2.0)
    return True


def _g17_case(T, sl, prog, slot, kind, ro, val, ph):
    """One write: -> None (fine) or a dict saying what went wrong."""
    if not _g17_setup(T, ph):
        return {'why': 'setup: phase %s not reached' % ph}
    sp = tt.LOOPS[T]['pid']['sp']
    base = set(_g17_garbage(T, sl))                   # not there offline (tf: read on the station only)
    orig = g(T, '%s.%s' % (prog, slot))['%s.%s' % (prog, slot)]
    if kind == 'b':
        val = not bool(orig)
    B().raw(T, prog, slot, val)
    lp_bad = 0
    if ph == 'reload':
        if prog == 'tun':
            B().restart_tuner(T)
        else:
            B().restart_prog(T, prog)
    for _ in range(3):                                # the ticks right after the write
        B().run(0.5)
        lp_bad += 0 if _g17_lp_ok(T) else 1
    if not ro and orig is not None:                   # an input or a property: its source writes it again
        B().raw(T, prog, slot, orig)
    bad = []
    if ph == 'idle' or (ph == 'reload' and prog != 'tun'):
        B().run(120.0)
        e = g(T, 'step', 'running', 'drvOk', 'pv')
        if e['step'] != 0.0 or e['running'] or e['drvOk']:
            bad.append('idle: step %s running %s drv %s' % (e['step'], e['running'], e['drvOk']))
    elif ph == 'relay':
        e = until(T, ['step', 'handBack'], lambda x: x['step'] not in (2.0, 3.0) and not x['handBack'], 2400)
        B().run(120.0)
        e = g(T, 'step', 'reason', 'running', 'drvOk', 'handBack', 'pv')
        G17_ENDS[(prog, 'Result' if e['step'] == 4.0 else 'abort %s' % e['reason'])] = G17_ENDS.get(
            (prog, 'Result' if e['step'] == 4.0 else 'abort %s' % e['reason']), 0) + 1
        if e['step'] not in (4.0, 9.0) or e['running'] or e['drvOk'] or e['handBack'] or (e['step'] == 9.0 and not (e['reason'] or 0) > 0):
            bad.append('relay: test not ended or not given back: step %s reason %s running %s drv %s' % (
                e['step'], e['reason'], e['running'], e['drvOk']))
    elif ph == 'result':
        B().run(60.0)
        e = g(T, 'step', 'drvOk', 'pv')
        if e['step'] not in (4.0, 0.0) or e['drvOk']:
            bad.append('result: step %s drv %s' % (e['step'], e['drvOk']))
        if e['step'] == 4.0:
            B().set(T, 'cmd', 3)
            B().run(2.0)
            lp_bad += 0 if _g17_lp_ok(T) else 1
    else:                                             # the tuner reloaded with the value kept: it starts, Undo is safe
        B().run(2.0)
        B().set(T, 'cmd', 1)
        B().run(3.0)
        e = g(T, 'step', 'running', 'refused', 'pv')
        if not e['running']:
            bad.append('reload: start not taken (step %s refused %s)' % (e['step'], e['refused']))
        B().set(T, 'cmd', 2)
        B().run(2.0)
        close(T)
        B().set(T, 'cmd', 4)
        B().run(2.0)
        lp_bad += 0 if _g17_lp_ok(T) else 1
        B().run(60.0)
        e = g(T, 'pv')
    if lp_bad:
        bad.append('the LoopPoint got a value that is no number (%d checks)' % lp_bad)
    gb = [n for n in _g17_garbage(T, sl) if n not in base]
    if gb:
        bad.append('no number kept: ' + ', '.join(gb[:8]) + (' ...' if len(gb) > 8 else ''))
    pv = e.get('pv')
    if not isnum(pv) or abs(pv - sp) > 2.0:
        bad.append('loop not back at its set value: pv %s' % pv)
    return {'why': '; '.join(bad)} if bad else None


def G17():
    t = Test('G17', 'a client writes NaN, +inf, -inf, 1e300 or 3e38 (a Boolean: the other value) into one slot of the '
                    'tuner, the recorder or the plant model Program at a time, past its pins, in Idle, in Relay, while a '
                    'Result waits, and before a reload of that Program (the value kept). Inputs and properties are '
                    'written back by their source after one tick; outputs are left to the Program. Faulty build '
                    '(another one): the number stays for ever, output NaN or frozen, a test that never ends. Wanted: memory '
                    'that is no number thrown away, the block starts again from its inputs, a running test ends with its '
                    'own abort code and gives the loop back, the LoopPoint never gets NaN, nothing stays frozen')
    T = 'GH'
    # outNull runs in two copies: the station's (programs/_common.java) and the bench's (offline/Prog.java). The bench
    # runs only its own, so the station's copy is checked here as text: the same rule, a value that is no number (or
    # beyond 1e9) is not kept behind the null status
    import re
    here = os.path.dirname(os.path.abspath(__file__))
    for f in ('programs/_common.java', 'offline/Prog.java'):
        src = open(os.path.join(here, f)).read()
        body = re.search(r'void outNull\(String \w+\) \{(.*?)\n  \S', src, re.S)
        t.check('%s: outNull drops a value that is no number (bad(v) || Math.abs(v) > 1e9 -> 0)' % f,
                bool(body) and 'bad(v) || Math.abs(v) > 1e9' in body.group(1) and '0.0' in body.group(1), eq=True)
    if tt.MODE != 'offline':
        t.note('offline only: raw writes past the pins and a fresh loop per case are bench functions')
        t.notrun = True
        return t.save()
    sl = g17_slots()
    phases = [a for a in sys.argv[1:] if a.startswith('ph=')]
    phases = phases[0][3:].split(',') if phases else ['idle', 'relay', 'result', 'reload']
    fails, counts = [], {}
    for prog, _ in G17_PROGS:
        for ph in phases:
            n = nf = 0
            for slot, kind, ro in sl[prog]:
                for val in (G17_BAD if kind == 'n' else (None,)):
                    n += 1
                    r = _g17_case(T, sl, prog, slot, kind, ro, val, ph)
                    if r:
                        nf += 1
                        fails.append(dict(prog=prog, phase=ph, slot=slot, readonly=ro, value=repr(val) if kind == 'n' else 'flip', **r))
            counts['%s/%s' % (prog, ph)] = (n, nf)
            print('  %s/%s: %d writes, %d wrong' % (prog, ph, n, nf), flush=True)
    t.data.update(slots={p: [s for s, k, ro in v] for p, v in sl.items()}, counts=counts,
                  relay_ends={'%s: %s' % k: v for k, v in sorted(G17_ENDS.items())}, wrong=fails[:600],
                  wrong_total=len(fails))
    for k, (n, nf) in counts.items():
        t.check('%s: writes that left something wrong (of %d)' % (k, n), nf, eq=0)
    B().ensure(T, tt.tune_of(T))
    t.note('slots from PidTune.bog (Tune_GA, Model_GA: every copy runs the same Programs); the Java fields of the '
           'Programs (step chain, timers, peaks, the plant\'s state) are not slots and cannot be written by a client')
    B().reset(T)
    return t.save()


# ---- the second reader's items on the fixed build, N<n>
def N1():
    t = Test('N1', 'a Start written while the binding is lost: wanted: refused 13 and cleared, no test when the '
                   'binding comes back')
    T = 'GE'
    t.check('loop settled', prep(T), eq=True)
    B().set(T, 'unbind', 1)
    B().run(2.0)
    B().set(T, 'cmd', 1)
    B().run(2.0)
    B().set(T, 'unbind', 0)
    B().run(4.0)
    v = g(T, 'step', 'running', 'log', 'drvOk')
    t.data['after'] = v
    t.check('no test after the binding is back (Idle, not running, nothing driven)',
            (v['step'], v['running'], v['drvOk']), eq=(0.0, False, False))
    t.check('the log names the refusal', 'refused 13' in (v['log'] or ''), eq=True)
    return t.save()


def N4():
    t = Test('N4', 'Cmd held at Kp +0.1 by a level above its fallback: wanted: acted on once, then ignored with a log '
                   'line, not stepped every tick')
    T = 'GE'
    t.check('loop settled', prep(T), eq=True)
    k0 = g(T, 'kp')['kp']
    if tt.MODE == 'offline':
        B().set(T, 'cmdHeld', 1)
        B().set(T, 'cmd', 22)
    else:
        B().set(T, 'cmdHeld', 22)
    B().run(5.0)
    v = g(T, 'kp', 'log')
    if tt.MODE == 'offline':
        B().set(T, 'cmdHeld', 0)
        B().set(T, 'cmd', 0)
    else:
        B().set(T, 'cmdHeld', None)
    B().run(2.0)
    t.data.update(before=k0, held=v)
    t.check('Kp changed by one step only', round(v['kp'] - k0, 3), eq=0.1)
    t.check('the log says Cmd is held', 'held' in (v['log'] or ''), eq=True)
    return t.save()


def N5():
    t = Test('N5', 'the link drv -> actuator.in9 missing: wanted: the relay ends within a few ticks (abort 6), not at '
                   'TMax')
    T = 'GD'
    if tt.MODE != 'offline':
        t.note('offline only: cutting the link on the station is not scripted here')
        t.notrun = True
        return t.save()
    t.check('loop settled', prep(T), eq=True)
    B().set(T, 'nodrv', 1)
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    w = until(T, ['step', 'reason', 'stepT', 'log'], lambda x: x['step'] != 3, 60)
    B().set(T, 'nodrv', 0)
    t.data['end'] = w
    t.check('Aborted 6 within 60 s of the relay start', (w['step'], w['reason']), eq=(9.0, 6.0))
    close(T)
    return t.save()


def N6():
    t = Test('N6', 'Apply, then Abort, while the hand-back drives after a Result: wanted: Apply refused (no bump), '
                   'Abort ends the hand-back only, the result stays and Apply works after it')
    T = 'GA'
    t.check('loop settled', prep(T), eq=True)
    k0 = g(T, 'kp')['kp']
    hb = {}

    def at_result(v):
        hb['seen'] = v
        B().set(T, 'cmd', 3)
        B().run(POLL / 2)
        hb['apply'] = g(T, 'kp', 'handBack', 'step', 'log')
        B().set(T, 'cmd', 2)
        B().run(POLL)
        hb['abort'] = g(T, 'handBack', 'drvOk', 'step', 'lock', 'marker')
    r = run_tune(T, at_result=at_result)
    t.data['handback'] = hb
    a, b_ = hb.get('apply', {}), hb.get('abort', {})
    t.check('hand-back seen', hb.get('seen', {}).get('handBack'), eq=True)
    t.check('Apply during the hand-back: refused, Kp unchanged, hand-back goes on',
            (round(a.get('kp', -1), 3), a.get('handBack'), 'apply refused' in (a.get('log') or '')), eq=(round(k0, 3), True, True))
    t.check('Abort during the hand-back: it ends, nothing driven, lock and marker off, the Result stays',
            (b_.get('handBack'), b_.get('drvOk'), b_.get('lock'), b_.get('marker'), b_.get('step')), eq=(False, False, False, False, 4.0))
    B().set(T, 'cmd', 3)
    B().run(2.0)
    w = g(T, 'kp')
    t.check('Apply after it writes the proposal, difference', round(w['kp'] - r['pKp'], 3), -0.0015, 0.0015)
    return t.save()


def N2():
    t = Test('N2', 'the tuner Program stops (reloaded) in the relay: wanted: it lets go of the valve and the group lock '
                   'at once')
    T = 'GA'
    t.check('loop settled', prep(T), eq=True)
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    B().restart_tuner(T)
    B().run(2.0)
    w = g(T, 'step', 'drvOk', 'lock', 'marker', 'running')
    t.data['after'] = w
    t.check('after the reload: Idle, nothing driven, lock and marker off',
            (w['step'], w['drvOk'], w['lock'], w['marker'], w['running']), eq=(0.0, False, False, False, False))
    return t.save()


def N7():
    t = Test('N7', 'pvHi typed NaN (span unknown): wanted: start refused 18')
    T = 'GE'
    t.check('loop settled', prep(T), eq=True)
    B().set(T, 'pvHi', NAN)
    B().run(1.0)
    B().set(T, 'cmd', 1)
    B().run(2.0)
    v = g(T, 'step', 'refused', 'drvOk')
    B().set(T, 'pvHi', 100.0)
    t.data['after'] = v
    t.check('refused 18, nothing driven', (v['step'], v['refused'], v['drvOk']), eq=(0.0, 18.0, False))
    return t.save()


def N9():
    t = Test('N9', 'an abort, then close: wanted: no old abort text in Idle')
    T = 'GE'
    t.check('loop settled', prep(T), eq=True)
    B().set(T, 'cmd', 1)
    B().run(3.0)
    B().set(T, 'cmd', 2)
    B().run(2.0)
    a = g(T, 'step', 'reason', 'reasonText')
    close(T)
    c = g(T, 'step', 'reasonText')
    t.data.update(aborted=a, closed=c)
    t.check('aborted by the operator', (a['step'], a['reason']), eq=(9.0, 1.0))
    t.check('closed: Idle, no reason text', (c['step'], c['reasonText']), eq=(0.0, ''))
    return t.save()


def N10():
    t = Test('N10', 'Abort and enable off in the same tick during the relay (disableAction zero): wanted: reason 5, '
                    'the valve closed at once, no Out0 tick')
    T = 'GC'
    t.check('loop settled', prep(T), eq=True)
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    until(T, ['act', 'out0'], lambda x: x['act'] > x['out0'] + 1, 120)
    B().set(T, 'cmd', 2)
    B().set(T, 'en', False)
    B().run(1.0)
    a = g(T, 'act', 'step', 'reason', 'drvOk')
    B().set(T, 'en', True)
    t.data['after'] = a
    if tt.MODE == 'offline':                          # both writes land in one tick only on the offline bench
        t.check('Aborted 5, nothing driven, valve closed 1 s after', (a['step'], a['reason'], a['drvOk'], a['act'] <= 0.01),
                eq=(9.0, 5.0, False, True))
    else:
        t.note('station: two https writes, the tuner ticks every 0.5 s; they may fall into two ticks (then reason 1 and '
               'one Out0 tick first). Reason %d recorded, not judged' % a['reason'])
        t.check('Aborted, nothing driven, valve closed 1 s after', (a['step'], a['drvOk'], a['act'] <= 0.01),
                eq=(9.0, False, True))
    close(T)
    return t.save()


def N16():
    t = Test('N16', 'the group lock taken by another tag while this tuner runs: wanted: abort 16')
    T = 'GD'
    t.check('loop settled', prep(T), eq=True)
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    B().set(T, 'grp', 1)
    B().run(2.0)
    a = g(T, 'step', 'reason', 'running')
    B().set(T, 'grp', 0)
    B().run(1.0)
    t.data['after'] = a
    t.check('Aborted 16', (a['step'], a['reason'], a['running']), eq=(9.0, 16.0, False))
    close(T)
    return t.save()


def S1():
    t = Test('S1', 'a tick of the tuner fails (an exception inside its execute) during the relay, every tick for a '
                   'while: wanted: the test ends (abort 20), the valve and the group lock are let go and stay so')
    T = 'GA'
    t.check('loop settled', prep(T), eq=True)
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    B().set(T, 'fail', True)
    B().run(2.0)
    a = g(T, 'step', 'reason', 'running', 'drvOk', 'lock', 'marker')
    B().run(10.0)
    b_ = g(T, 'step', 'drvOk', 'lock')
    B().set(T, 'fail', False)
    B().run(3.0)
    c = g(T, 'step', 'reason', 'running', 'drvOk', 'lock', 'bind')
    t.data.update(failing=a, failing10=b_, after=c)
    t.check('failing: Aborted 20, not running, nothing driven, lock and marker off',
            (a['step'], a['reason'], a['running'], a['drvOk'], a['lock'], a['marker']), eq=(9.0, 20.0, False, False, False, False))
    t.check('10 s later, still failing: still Aborted, nothing driven, no lock', (b_['step'], b_['drvOk'], b_['lock']),
            eq=(9.0, False, False))
    t.check('good ticks again: the test does not resume (Aborted 20, not running, nothing driven)',
            (c['step'], c['reason'], c['running'], c['drvOk'], c['lock']), eq=(9.0, 20.0, False, False, False))
    close(T)
    return t.save()


def S2():
    t = Test('S2', 'the controller\'s limits set crossed (minimumOutput 60 above maximumOutput 40) in one tick during '
                   'the relay: wanted: abort 18 and let go at once, no hand-back tick at a limit')
    T = 'GE'
    if tt.MODE != 'offline':
        t.note('offline only: two https writes cannot be put into one tuner tick')
        t.notrun = True
        return t.save()
    t.check('loop settled', prep(T), eq=True)
    v = relay_wait(T)
    t.check('in Relay', v['step'], eq=3.0)
    B().set(T, 'minimumOutput', 60.0)
    B().set(T, 'maximumOutput', 40.0)
    B().run(0.5)
    a = g(T, 'step', 'reason', 'drvOk', 'rec.jh')
    B().set(T, 'minimumOutput', 0.0)
    B().set(T, 'maximumOutput', 100.0)
    B().run(2.0)
    t.data['after'] = a
    t.check('Aborted 18, nothing driven in the tick it was seen', (a['step'], a['reason'], a['drvOk']), eq=(9.0, 18.0, False))
    close(T)
    return t.save()


def G18():
    t = Test('G18', 'command loss (a press lost between the read and the clear): the Cmd point is cleared by the tuner when seen; two presses sent back '
                    'to back (the second may land inside the tuner\'s tick, between its read and its clear: on Niagara a '
                    'client write lands inside a Program\'s execute, measured) and single presses: the LAST press '
                    'is never lost')
    T = 'GA'
    t.check('loop settled', prep(T), eq=True)
    import random
    rnd = random.Random(18)
    lost, n = [], int(os.environ.get('G18_PAIRS', '150'))
    for k in range(n):
        a, b2 = rnd.sample([11, 12, 13], 2)
        B().set(T, 'cmd', a)
        if rnd.random() < 0.5:
            time.sleep(rnd.uniform(0.0, 0.6))            # sometimes in the same tick, sometimes in the next
        B().set(T, 'cmd', b2)
        B().run(1.5)
        r = g(T, 'rule')['rule']
        if r != b2 - 10:
            lost.append((k, a, b2, r))
    t.data['pairs'] = n
    t.data['lost_last'] = lost
    t.check('pairs of presses: the last one lost (of %d)' % n, len(lost), eq=0)
    single = 0
    for k in range(60):
        c = 11 + k % 3
        B().set(T, 'cmd', c)
        B().run(1.0)
        if g(T, 'rule')['rule'] != c - 10:
            single += 1
    t.check('single presses lost (of 60)', single, eq=0)
    B().set(T, 'cmd', 11)
    B().run(1.0)
    return t.save()


def l28(T):
    """The PID rule (rule 3) on a loop whose dead time is 4 / 6 / 10 times its lag (copies D4, D6, D10: lag
    5 s, K 1). The tuner's proposal applied as the tuner writes it (Td / 60 into derivativeConstant), a set value step
    of +10 %, the PV for 12 Tu; then Td written in SECONDS (what the LoopPoint takes, measured), a step of -10 %, 12 Tu.
    Judged: the largest |error| in each Tu after the step; a loop is stable when the last 3 Tu stay below half the first
    swing and below 2 %."""
    t = Test('L28_' + T, 'PID rule on a dead time %s times the lag: the proposal applied, the loop closed'
             % T[1:])
    t.check('loop settled before the test', prep(T, settle_max=1800), eq=True)
    B().set(T, 'cmd', 13)
    B().run(1.0)
    r = tt.run_tune(T, max_s=3000)
    t.data['result'] = r
    t.check('result reached', r['step'], eq=4.0)
    if r['step'] != 4:
        return t.save()
    B().set(T, 'cmd', 3)
    B().run(2.0)
    v = g(T, 'kp', 'ti', 'td', 'lp.derivativeConstant', 'lp.proportionalConstant', 'lp.integralConstant')
    t.data['applied'] = v
    t.note('Ku %.3f Tu %.1f s; proposal Kp %.3f Ti %.1f s Td %.2f s; written derivativeConstant %s'
           % (r['ku'], r['tu'], r['pKp'], r['pTi'], r['pTd'], v['lp.derivativeConstant']))
    tu = r['tu']
    sp0 = tt.LOOPS[T]['pid']['sp']

    def run_step(label, sp1):
        tt.settle(T, max_s=900)
        B().set(T, 'sp', sp1)
        tr, t0 = [], B().now()
        while B().now() - t0 < 12 * tu:
            x = g(T, 'pv', 'act')
            tr.append((round(B().now() - t0, 1), x['pv'], x['act']))
            B().run(2.0)
        win = []
        for k in range(12):
            w = [abs(p - sp1) for (s, p, a) in tr if k * tu <= s < (k + 1) * tu and p is not None]
            win.append(round(max(w), 2) if w else None)
        t.data[label] = {'sp': sp1, 'max_err_per_Tu': win, 'trace': tr}
        late = max(x for x in win[-3:] if x is not None)
        first = max(x for x in win[1:3] if x is not None)
        t.note('%s: largest |error| per Tu %s' % (label, win))
        return late, first, win

    late, first, win = run_step('as written (Td / 60)', sp0 + 10.0)
    t.check('as written: stable (last 3 Tu below half the first swing and below 2 %), last 3 Tu max %%',
            late, None, min(2.0, 0.5 * first) if first else 2.0)
    B().set(T, 'derivativeConstant', r['pTd'])
    B().run(2.0)
    t.data['td_seconds'] = g(T, 'lp.derivativeConstant')
    late2, first2, win2 = run_step('Td in seconds', sp0)
    t.data['verdict_td_seconds'] = 'stable' if late2 < min(2.0, 0.5 * first2) else 'NOT stable'
    t.note('Td in seconds (%.2f): %s (recorded; the rule as shipped does not write this)' % (r['pTd'], t.data['verdict_td_seconds']))
    B().set(T, 'derivativeConstant', 0.0)
    B().set(T, 'sp', sp0)
    return t.save()


def L28_D4():
    return l28('D4')


def L28_D6():
    return l28('D6')


def L28_D10():
    return l28('D10')


TESTS = {'G1': G1, 'G2': G2, 'G3': G3, 'G4': G4, 'G5': G5, 'G6': G6, 'G7': G7, 'G8': G8, 'G9': G9, 'G10': G10,
         'G11': G11, 'G12': G12, 'N1': N1, 'N2': N2, 'N4': N4, 'N5': N5, 'N6': N6, 'N7': N7, 'N9': N9, 'N10': N10,
         'N16': N16, 'S1': S1, 'S2': S2, 'G13': G13, 'G14': G14, 'G15': G15, 'G16': G16, 'G17': G17, 'G17b': G17b, 'G17c': G17c, 'G18': G18, 'L28_D4': L28_D4, 'L28_D6': L28_D6, 'L28_D10': L28_D10}
COPIES = {'GA': ['G1', 'G3', 'G8', 'G4', 'G6', 'G11', 'N6', 'N2', 'S1'], 'GB': ['G2'], 'GC': ['G5', 'G7', 'N10'],
          'GD': ['G9', 'G10', 'N5', 'N16'], 'GE': ['N1', 'N4', 'N7', 'N9', 'S2', 'G13', 'G14', 'G16', 'G12']}
COPIES['GF'] = ['G15']                  # GF and GG share the group G_GF: one process for both
COPIES['GH'] = ['G17', 'G17b', 'G17c']          # G17: offline only, the loop built again before each case; G17b: station only
COPIES['all'] = sum(COPIES.values(), [])
STATION_NOT_RUN = {'N5', 'S2', 'G17'}   # offline only: cutting a link / two writes in one tuner tick / raw slot writes


def main(argv):
    names = []
    for a in [x for x in argv if not x.startswith('ph=')] or ['all']:   # ph=idle,relay,...: G17's phases
        names += COPIES.get(a, [a])
    # a test not made on the station (STATION_NOT_RUN) writes its file without logging in to it
    if tt.MODE == 'offline' or any(n not in STATION_NOT_RUN for n in names):
        tt.B = bench(list(tt.LOOPS.values()))
    out = {}
    for n in names:
        print('== %s' % n, flush=True)
        try:
            out[n] = TESTS[n]()
        except Exception as e:                           # a test that crashes is a result too
            print('  ERROR %s: %r' % (n, e), flush=True)
            out[n] = 'ERROR'
    print(' '.join('%s %s' % kv for kv in out.items()))
    return 0 if all(v in ('PASS', tt.NOT_RUN) for v in out.values()) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
