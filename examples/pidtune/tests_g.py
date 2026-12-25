#!/usr/bin/env python3
"""tests_g.py - twelve faults G1..G12 found in another build of the same tuner (on another platform, by a second
reader of its finished blocks; the README lists them), one test each, on the same benches as tests.py
(PIDTUNE_BENCH=offline | station). Result files results/<bench>/G<n>.json like the T tests.

    python3 tests_g.py G1 G2 ...     some        python3 tests_g.py all

Copies (loops.json): GA model A (G1 G3 G8 G4 G6 G11, one after the other), GB model A whose LoopPoint is disabled by a
bad PV and holds (G2), GC model A with disableAction zero (G5 G7), GD (G9 G10), GE (G12). On the station run one
process per copy: run_station.sh-like, `tests_g.py GA` runs the GA tests in their order.
Each test states the stimulus, what the faulty build did, and what is wanted; a check that fails = the fault is
present.
"""
import math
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


TESTS = {'G1': G1, 'G2': G2, 'G3': G3, 'G4': G4, 'G5': G5, 'G6': G6, 'G7': G7, 'G8': G8, 'G9': G9, 'G10': G10,
         'G11': G11, 'G12': G12, 'N1': N1, 'N2': N2, 'N4': N4, 'N5': N5, 'N6': N6, 'N7': N7, 'N9': N9, 'N10': N10,
         'N16': N16, 'S1': S1, 'S2': S2}
COPIES = {'GA': ['G1', 'G3', 'G8', 'G4', 'G6', 'G11', 'N6', 'N2', 'S1'], 'GB': ['G2'], 'GC': ['G5', 'G7', 'N10'],
          'GD': ['G9', 'G10', 'N5', 'N16'], 'GE': ['N1', 'N4', 'N7', 'N9', 'S2', 'G12']}
COPIES['all'] = sum(COPIES.values(), [])
STATION_NOT_RUN = {'N5', 'S2'}          # offline only: cutting a link / two writes in one tuner tick


def main(argv):
    names = []
    for a in argv or ['all']:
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
