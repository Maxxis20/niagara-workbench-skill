#!/usr/bin/env python3
"""tests_c.py - the chiller plant's stage C and D tests on the RUNNING station, built on the helpers of tests.py.

  tests_c.py t10   free cooling: 60 kW, outdoor 20 -> -10 -> 20 degC as a ramp (10 K/h), modes in order -> results-T10.txt
  tests_c.py t13   frost: -25 degC, 10 kW, full free; secondary flow lost; TT03 forced 1.5 degC   -> results-T13.txt
  tests_c.py t15   sensor faults PDT01, TT01, TT21: reaction, class B alarm, back to normal        -> results-T15.txt
  tests_c.py t16   KPIs at a steady 100 kW: cooling Q against the model, plant COP against the formula -> results-T16.txt

Same rules as tests.py: every test sets its own stage (from `base`), restores through `base` at the end and reads
every restore back; a verb exits 0 only if every check passed; one station test at a time.

These tests do not judge timing precision. A delay check shows that the delay exists and roughly fits
(generous bounds, said in the check); what counts is that the function happens: modes change in order, the trip
latches, a sensor fault's reaction comes and goes.
"""
import json
import os
import sys
import time

import tests as T
from tests import (P, CHILLERS, snap, N, B, setv, invoke, until, hold, trace, event, delay, stim, set_tf, M,
                   plant_stage, alarm_records, ch_text, rows, say)

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, 'plant.json')) as _f:
    CFG = json.load(_f)
PNOM = {p['name']: float(p['p_nom']) for p in CFG['pumps']}
FAN_N, FAN_KW = float(CFG['fans']['count']), float(CFG['fans']['kw_each'])
MODES = {0: 'mechanical', 1: 'partial', 2: 'full free'}
TF_FC = 10.0              # temperature loops are fine at TF 10 (measured); the dp loop is calm up to about 5


class ResultC(T.Result):
    def write(self):
        path = super().write()
        with open(path) as f:
            txt = f.read()
        with open(path, 'w') as f:
            f.write(txt.replace('by tests.py ', 'by tests_c.py '))
        return path


# ------------------------------------------------------------------------------------------------ pure helpers
def mode_log(d):
    """Status/Mode_Log (FCMode `log`) as [(FCMode model s, from, to, safety)]; entries "model-s:from>to[s]"."""
    out = []
    for e in d['Status/Mode_Log'].split(','):
        e = e.strip()
        if ':' in e and '>' in e:
            t, ft = e.split(':', 1)
            f, to = ft.split('>', 1)
            out.append((float(t), int(f), int(to.rstrip('s')), to.endswith('s')))
    return out


def new_modes(d0, d):
    """Mode log entries written between two reads: everything after the last entry the first read had.
    Returns (entries, the last old entry or None)."""
    old, new = mode_log(d0), mode_log(d)
    if not old:
        return new, None
    last = old[-1]
    for i in range(len(new) - 1, -1, -1):
        if new[i] == last:
            return new[i + 1:], last
    return new, None                                   # the old entry fell off (log cut at 400 chars) or a restart


def log_text(entries):
    return ', '.join('%.0f:%d>%d%s' % (t, f, to, 's' if s else '') for t, f, to, s in entries) or '-'


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float('nan')


def pct(a, b):
    """a against b in % of b."""
    return (a - b) / b * 100.0 if b else float('nan')


def first_bounds(w, s, pred):
    """In burst/poll reads [(start, return, read)]: the first read with pred, as lo..hi s from the write w."""
    hit = [x for x in s if pred(x[2])]
    if not hit:
        return None, float('nan'), float('nan')
    x = min(hit, key=lambda y: y[1])
    lo, hi = T.bounds(w, x[:2])
    return x, lo, hi


def poll(seconds, every=0.3):
    """Reads of the plant for `seconds` real s: [(start, return, read)]."""
    out, end = [], time.time() + seconds
    while time.time() < end:
        a = time.time()
        try:
            d = snap(retry=0)
        except Exception:                              # a lost read is a missing sample
            continue
        out.append((a, time.time(), d))
        time.sleep(every)
    return out


def sensor_fault(name, mode):
    """Test/F_<name>: 0 good, 1 out of range (-99), 2 bad status, 3 frozen, 4 forced to Test/FV_<name>."""
    return setv('Test/F_' + name, float(mode))


def b_record(alarm, since, cls='ChillerPlant_B'):
    recs = alarm_records('/Alarms/' + alarm, since, cls)
    ok = len(recs) >= 1 and recs[-1][5].lower() == 'offnormal'
    return ok, ('%d new %s record(s)%s' % (len(recs), cls, (': "%s" %s, priority %s' % (recs[-1][11], recs[-1][5],
                                                                                         recs[-1][4])) if recs else ''))


# ------------------------------------------------------------------------------------------------ T10 free cooling
def t10_body(r):
    tf = TF_FC
    kph = 10.0
    plant_stage(r, 60.0, 20.0, 2, 300, 5000, tf=tf, extra=lambda x: N(x, 'Status/Mode') == 0)
    r.note('DEVIATION from the full prompt: outdoor 20 -> -10 degC as a ramp of %g K/h (3 h model) and back (3 h), not '
           'over 6 h each way, with Test/OAT_Ramp (Weather ramps in model time); TF %g, so about 40 min real. Each mode '
           'still gets its 15 min delay and 30 min minimum (Set/Mode_Delay, Mode_Min as generated). At -10 degC the '
           'ramp turns when full free is reached (or after 2400 model s); after +20 degC the test waits up to 3600 '
           'model s for mechanical.' % (kph, tf))
    sm = stim(lambda: (setv('Test/OAT_RampTo', -10.0), setv('Test/OAT_RampKph', kph), setv('Test/OAT_Ramp', True)))
    d0 = sm[3]
    setv('Test/Arm', True)                             # Monitor: supply minus set value over the whole sweep
    keys = ('Status/Mode', 'Status/Mode_Time', 'Status/Reason', 'IO/TT21', 'IO/TT02', 'IO/TT01', 'IO/TT03', 'IO/TT11',
            'Seq/CHW_SP', 'Status/Sup_Dev', 'IO/V01', 'IO/Fans', 'FC/V01_Act', 'FC/Fans_Act', 'CH01/Running',
            'CH02/Running', 'Status/Mask')
    down = 3 * 3600 + 2400
    ok1, h1, d = trace(keys, lambda x: N(x, 'IO/TT21') <= -9.8 and (N(x, 'Status/Mode') == 2 or M(x) - sm[1] >= down),
                       down / tf + 60, 5.0)
    setv('Test/OAT_RampTo', 20.0)                      # the ramp turns from where it is
    up = 3 * 3600 + 3600
    m_turn = M(d)
    ok2, h2, d = trace(keys, lambda x: N(x, 'IO/TT21') >= 19.8 and N(x, 'Status/Mode') == 0, up / tf + 60, 5.0)
    dm = snap()
    setv('Test/Arm', False)
    setv('Test/OAT', 20.0)                             # Weather jumps to OAT when the ramp is switched off
    setv('Test/OAT_Ramp', False)
    h = h1 + h2
    new, last_old = new_modes(d0, dm)
    r.note('turned at -10 degC after %.0f model s (mode %s); end of the sweep after %.0f model s; %d reads' % (
        m_turn - sm[0], h1[-1]['Status/Mode'] if h1 else '-', M(dm) - sm[0], len(h)))

    # 1. the modes in order, each transition once per direction
    want = [(0, 1), (1, 2), (2, 1), (1, 0)]
    seen = []
    for t, f, to, s in new:
        i = event(h, lambda x, to=to: N(x, 'Status/Mode') == to, (seen[-1][0] + 1) if seen and seen[-1][0] is not None else 0)
        seen.append((i[0], t, f, to, s))
    at = '; '.join('%d>%d at OAT %s, return %s, set value %s' % (f, to, h[i]['IO/TT21'], h[i]['IO/TT02'], h[i]['Seq/CHW_SP'])
                   if i is not None else '%d>%d (not in a read)' % (f, to) for i, t, f, to, s in seen)
    r.check('modes in order: mechanical -> partial -> full and back, each once per direction',
            'Test/OAT ramp 20 -> -10 -> 20 degC at %g K/h, 60 kW, plant Auto, TF %g' % (kph, tf),
            'new entries of Status/Mode_Log (FCMode\'s own log) exactly 0>1, 1>2, 2>1, 1>0, none by safety ("s"); '
            'the sweep ends at +20 degC in mode 0',
            ok2 and [(f, to) for _, f, to, _ in new] == want and not any(s for *_, s in new),
            'log: %s | at the first read in the new mode: %s | end: OAT %s, mode %s' % (
                log_text(new), at or '-', d['IO/TT21'], d['Status/Mode']))

    # 2. none within 30 min of the last (gaps in FCMode's own clock, the transition before the test included)
    chain = ([last_old] if last_old else []) + new
    gaps = [chain[j + 1][0] - chain[j][0] for j in range(len(chain) - 1)]
    r.check('no transition within 30 min of the last', 'as above',
            'every gap between consecutive Mode_Log entries (the last one before the test included) >= 1800 model s',
            len(new) >= 2 and all(g >= 1800 for g in gaps),
            'gaps %s model s%s' % (', '.join('%.0f' % g for g in gaps) or '-',
                                   '' if last_old else ' (no entry before the test)'))

    # 3. each mode does what it should (reads 10 min or more into a mode; generous, no timing)
    bad = []
    def judged(x):                                    # mode 2: a chiller started late keeps its min run (900 s)
        return N(x, 'Status/Mode_Time') >= (1000 if N(x, 'Status/Mode') == 2 else 600)
    for x in h:
        if not judged(x):
            continue
        m = N(x, 'Status/Mode')
        if m == 0 and N(x, 'IO/V01') > 0.5:
            bad.append('mode 0 with V01 %s' % x['IO/V01'])
        cold = N(x, 'IO/TT11') < N(x, 'IO/TT02') - 1.0        # the glycol can cool the return (guard at 0.5 K)
        if m == 1 and (N(x, 'IO/Fans') < 99 or (cold and N(x, 'IO/V01') <= 0) or
                       (cold and N(x, 'IO/V01') < 99 and N(x, 'IO/TT03') > N(x, 'Seq/CHW_SP') - 0.5 + 1.0)):
            bad.append('mode 1 with V01 %s, fans %s, TT03 %s at set value %s' % (
                x['IO/V01'], x['IO/Fans'], x['IO/TT03'], x['Seq/CHW_SP']))
        if m == 2 and (B(x, 'CH01/Running') or B(x, 'CH02/Running')):
            bad.append('mode 2 with a chiller running (mask %s)' % x['Status/Mask'])
    r.check('each mode drives its outputs', 'as above',
            'in every read 600 model s or more into a mode (full free: 1000 s, a chiller keeps its 900 s min run): '
            'mechanical V01 command 0 %; partial fans command 100 % and, while the glycol (TT11) is more than 1 K '
            'colder than the return (TT02), V01 open, at 100 % unless HX01 already '
            'delivers the chillers\' leaving set value (TT03 <= Seq/CHW_SP - 0.5 + 1 K: the partial PI is cutting back); '
            'full free no chiller running',
            not bad, '%d read(s) judged, %d off%s' % (sum(1 for x in h if judged(x)), len(bad),
                                                      (': ' + '; '.join(bad[:4])) if bad else ''))

    # 4. supply within set value +-1.5 K (the Monitor, every tick in the station, over the whole sweep)
    worst = max(h, key=lambda x: abs(N(x, 'Status/Sup_Dev'))) if h else None
    r.check('supply within set value +-1.5 K', 'as above',
            'Test/Monitor armed from the start of the ramp to the end of the sweep: Max_Dev <= 1.5 K and Min_Dev >= '
            '-1.5 K (TT01 minus Seq/CHW_SP)',
            ok1 and ok2 and N(dm, 'Test/Max_Dev') <= 1.5 and N(dm, 'Test/Min_Dev') >= -1.5,
            'Max_Dev %s K, Min_Dev %s K over %s model s; largest sampled Sup_Dev %s K in mode %s at OAT %s, set value '
            '%s, TT03 %s' % (dm['Test/Max_Dev'], dm['Test/Min_Dev'], dm['Test/Armed_S'],
                             worst['Status/Sup_Dev'] if worst else '-', worst['Status/Mode'] if worst else '-',
                             worst['IO/TT21'] if worst else '-', worst['Seq/CHW_SP'] if worst else '-',
                             worst['IO/TT03'] if worst else '-'))


def t10():
    return T.run_test(ResultC('T10', 'free cooling modes over an outdoor sweep, 60 kW',
                              '60 kW, outdoor 20 -> -10 degC over 6 h and back: mechanical -> partial -> full and back, '
                              'each transition once per direction, none within 30 min of the last, supply within set '
                              'value +-1.5 K'), t10_body)


# ------------------------------------------------------------------------------------------------ T10b partial guard
def t10b_body(r):
    tf = TF_FC
    plant_stage(r, 40.0, 20.0, 1, 120, 3600, extra=lambda x: N(x, 'Status/Mode') == 0)
    set_tf(tf)
    setv('Test/OAT', 0.0)
    keys = ('Status/Mode', 'Status/Mode_Time', 'FC/V01_Act', 'FC/Fans_Act', 'IO/TT11', 'IO/TT02', 'IO/TT03',
            'FC/Part_PI_En', 'Status/Frost', 'Status/Sup_Dev', 'Seq/CHW_SP')
    ok, h, d = trace(keys, lambda x: N(x, 'Status/Mode') == 1 and N(x, 'FC/V01_Act') > 5
                     and N(x, 'IO/TT11') < N(x, 'IO/TT02') - 1, 3000 / tf + 30, 3.0)
    r.check('partial with cold glycol: V01 opens by its PI', 'Test/OAT 20 -> 0 at 40 kW, plant Auto, TF %g' % tf,
            'within 3000 model s: Status/Mode 1, FC/V01_Act > 5 %, TT11 more than 1 K below TT02; no frost trip',
            ok and not any(B(x, 'Status/Frost') for x in h),
            'mode %s (in mode %s s), V01_Act %s %%, fans %s %%, TT11 %s, TT02 %s, TT03 %s at set value %s' % (
                d['Status/Mode'], d['Status/Mode_Time'], d['FC/V01_Act'], d['FC/Fans_Act'], d['IO/TT11'], d['IO/TT02'],
                d['IO/TT03'], d['Seq/CHW_SP']))
    if not ok:
        raise RuntimeError('partial with an open V01 not reached: nothing more to test')
    setv('Test/OAT', 16.0)                             # warm air: the glycol follows within minutes (fans 100 %)
    ok, _, _, d = until(lambda x: N(x, 'FC/V01_Act') == 0 and not B(x, 'FC/Part_PI_En')
                        and N(x, 'IO/TT11') > N(x, 'IO/TT02') - 0.5, 500 / tf + 10, 2.0)
    okh, n, d2 = hold(lambda x: N(x, 'Status/Mode') == 1 and N(x, 'FC/V01_Act') == 0 and N(x, 'FC/Fans_Act') >= 99,
                      200 / tf, 2.0)
    r.check('glycol warmer than the return: V01 closes, mode stays partial', 'Test/OAT 0 -> 16 degC as a step',
            'within 500 model s: TT11 above TT02 - 0.5 K, FC/Part_PI_En false, FC/V01_Act 0 %; then for 200 model s '
            'in every read still Status/Mode 1 (its 30 min minimum), V01_Act 0 %, fans 100 %',
            ok and okh, 'TT11 %s, TT02 %s, V01_Act %s, PI enabled %s; hold %d reads, last: mode %s, V01_Act %s, fans %s' % (
                d['IO/TT11'], d['IO/TT02'], d['FC/V01_Act'], d['FC/Part_PI_En'], n, d2['Status/Mode'],
                d2['FC/V01_Act'], d2['FC/Fans_Act']))
    setv('Test/OAT', 0.0)
    ok, _, _, d = until(lambda x: N(x, 'Status/Mode') == 1 and N(x, 'FC/V01_Act') > 1 and B(x, 'FC/Part_PI_En')
                        and not B(x, 'Status/Frost'), 600 / tf + 10, 2.0)
    r.check('glycol cold again: V01 opens again from 0 %', 'Test/OAT 16 -> 0 degC as a step',
            'within 600 model s: still Status/Mode 1, FC/Part_PI_En true, FC/V01_Act > 1 %, no frost trip', ok,
            'mode %s, V01_Act %s, TT11 %s, TT02 %s, TT03 %s' % (d['Status/Mode'], d['FC/V01_Act'], d['IO/TT11'],
                                                              d['IO/TT02'], d['IO/TT03']))


def t10b():
    return T.run_test(ResultC('T10b', 'partial free cooling: V01 only while the glycol is colder than the return',
                              '(not in the full prompt; added after T10 showed warm glycol through HX01 in partial) partial: '
                              'V01 by its PI with cold glycol, closed while the glycol is warmer than the return, '
                              'open again after'), t10b_body)


# ------------------------------------------------------------------------------------------------ T13 frost
def t13_body(r):
    plant_stage(r, 10.0, 20.0, 1, 120, 3600, extra=lambda x: N(x, 'Status/Mode') == 0)
    r.note('Set/CHW_Max 14 -> 10 degC for this test (base puts it back): at 10 kW the reset trims to R 0 %, i.e. set '
           'value 14 degC, and the stand-in consumers take nothing above 13 degC supply, so HX01 would carry no load '
           'and the frost checks would show nothing. With 10 degC about 8 kW is served.')
    setv('Set/CHW_Max', 10.0)
    set_tf(TF_FC)
    setv('Test/OAT', 0.0)
    setv('Test/Arm', True)                             # Monitor: lowest TT03 from here on
    keys = ('Status/Mode', 'Status/Mode_Time', 'Status/Frost', 'IO/TT03', 'IO/TT11', 'FC/V01_Act', 'FC/Fans_Act',
            'CH01/Running', 'CH02/Running', 'Status/Sup_Dev')
    ok, h, d = trace(keys, lambda x: N(x, 'Status/Mode') == 2 and not B(x, 'CH01/Running') and not B(x, 'CH02/Running'),
                     7200 / TF_FC + 60, 5.0)
    m_full = M(d)
    r.check('full free reached (over partial, at 0 degC)', 'Test/OAT 20 -> 0 at 10 kW, plant Auto, TF %g' % TF_FC,
            'Status/Mode 2 with no chiller running within 7200 model s (15 min delay each, 30 min minimum in partial); '
            'no frost trip on the way',
            ok and not any(B(x, 'Status/Frost') for x in h),
            'mode %s after %.0f model s; %s; TT03 min %.2f degC on the way' % (
                d['Status/Mode'], m_full - M(h[0]) if h else float('nan'), ch_text(d),
                min(N(x, 'IO/TT03') for x in h) if h else float('nan')))
    if not ok:
        setv('Test/Arm', False)
        raise RuntimeError('full free not reached: nothing more to test')
    setv('Test/Arm', False)
    time.sleep(1.0)
    tf_cold = T.TF_PLANT                               # the frost limit on TT03 is a fast loop: TF 5 at most, like dp
    set_tf(tf_cold)
    setv('Test/OAT', -25.0)                            # the step: the glycol follows with the dry cooler's own lag
    setv('Test/Arm', True)
    m_step = M(snap())
    keys2 = keys + ('IO/V01', 'IO/FT01', 'IO/TT02', 'IO/TT01', 'Seq/CHW_SP')
    ok2, h2, d = trace(keys2, lambda x: M(x) - m_step >= 3600, 3600 / tf_cold + 60, 5.0)
    dm = snap()
    setv('Test/Arm', False)
    with open(os.path.join(HERE, 'results-T13-cold-phase.csv'), 'w') as f:   # the reads of the hour at -25 degC
        f.write('model_s,' + ','.join(keys2) + '\n')
        for x in h2:
            f.write('%.0f,' % (M(x) - m_step) + ','.join(x[k] for k in keys2) + '\n')
    hh = h2
    trips = [x for x in hh if B(x, 'Status/Frost')]
    r.check('TT03 never below 2 degC', 'in full free: Test/OAT 0 -> -25 degC as a step, then 3600 model s at TF %g '
            '(reads in results-T13-cold-phase.csv)' % tf_cold,
            'Test/Monitor armed from the step for 3600 model s: Min_TT03 >= 2.0 degC (IO/TT03, every tick in the '
            'station); Status/Frost false and mode 2 kept in every read',
            ok2 and N(dm, 'Test/Min_TT03') >= 2.0 and not trips and all(N(x, 'Status/Mode') == 2 for x in h2),
            'Min_TT03 %s degC over %s model s; %d read(s) with a frost trip; sampled TT03 min %.2f, V01 %s..%s %%, '
            'TT11 min %.1f degC' % (dm['Test/Min_TT03'], dm['Test/Armed_S'], len(trips),
                                    min(N(x, 'IO/TT03') for x in hh), min(N(x, 'FC/V01_Act') for x in hh),
                                    max(N(x, 'FC/V01_Act') for x in hh), min(N(x, 'IO/TT11') for x in hh)))

    # secondary flow lost -> V01 0 % within 5 s (TF 1)
    set_tf(1.0)
    ok, _, _, d = until(lambda x: N(x, 'FC/V01_Act') > 0.2, 120, 1.0)
    v_before = d['FC/V01_Act']
    w = setv('Test/Sec_Flow_Fault', True)
    s = poll(8.0, 0.3)
    x, lo, hi = first_bounds(w, s, lambda y: N(y, 'FC/V01_Act') == 0)
    r.check('secondary flow lost -> V01 0 % within 5 s',
            'Test/Sec_Flow_Fault false -> true in full free (no secondary flow at all), TF 1; V01 %s %% before' % v_before,
            'V01 > 0.2 %% before; a read with FC/V01_Act 0 and hi <= 7.0 s (5 s + 2 s allowed for the read latency '
            'over BOX, no edge bracketing); FC/V01_Permit false then',
            ok and x is not None and hi <= 7.0 and not B(x[2], 'FC/V01_Permit'),
            ('V01_Act 0 after %.1f..%.1f s (Sec_Flow %s, V01 command %s, permit %s)' % (
                lo, hi, x[2]['Status/Sec_Flow'], x[2]['IO/V01'], x[2]['FC/V01_Permit'])) if x else
            'not seen in %d reads over 8 s' % len(s))
    setv('Test/Sec_Flow_Fault', False)
    set_tf(tf_cold)                                    # the PI followed the closed valve to 0 and comes back on the supply
    ok, a, b, d = until(lambda y: N(y, 'FC/V01_Act') > 0.2 and B(y, 'Status/Sec_Flow'), 3600 / tf_cold + 20, 2.0)
    set_tf(1.0)
    r.check('flow back: V01 opens again, no frost trip from it', 'Test/Sec_Flow_Fault true -> false, TF %g' % tf_cold,
            'Status/Sec_Flow true and FC/V01_Act > 0.2 % within 3600 model s (the full-free PI restarts from 0 % and '
            'opens as the supply warms through the tank); Status/Frost false',
            ok and not B(d, 'Status/Frost'),
            'Sec_Flow %s, V01_Act %s, Frost %s, mode %s' % (d['Status/Sec_Flow'], d['FC/V01_Act'], d['Status/Frost'],
                                                             d['Status/Mode']))

    # TT03 forced 1.5 degC -> frost trip, latched, fans off (against an override of 100 %), secondary pump runs
    invoke('IO/Fans', 'override', 'value=100')
    ok, _, _, d = until(lambda y: N(y, 'FC/Fans_Act') >= 99, 15, 0.5)
    r.note('IO/Fans override 100 %% before the trip, so "fans off" is shown against an operator override: Fans_Act %s'
           % d['FC/Fans_Act'])
    setv('Test/FV_TT03', 1.5)
    w = setv('Test/F_TT03', 4.0)
    s = poll(10.0, 0.3)
    early = [y for y in s if y[1] - w[0] <= 3.0]
    x, lo, hi = first_bounds(w, s, lambda y: B(y, 'Status/Frost'))
    r.check('TT03 1.5 degC -> frost trip after its 5 s', 'Test/F_TT03 4 with FV_TT03 1.5 (IO/TT03 forced), full free, TF 1',
            'no trip in the reads that returned <= 3.0 s after the write (the delay exists); Status/Frost true with hi '
            '<= 8.0 s (5 s + allowance for read latency and two ticks)',
            bool(early) and not any(B(y[2], 'Status/Frost') for y in early) and x is not None and hi <= 8.0,
            '%d early read(s) clear; Frost true after %.1f..%.1f s; IO/TT03 %s' % (
                len(early), lo, hi, x[2]['IO/TT03'] if x else '-'))
    t_trip = w[0]
    okh, n, d = hold(lambda y: B(y, 'Status/Frost') and N(y, 'FC/V01_Act') == 0 and N(y, 'FC/Fans_Act') == 0
                     and (B(y, 'P11/Run_Fb') or B(y, 'P12/Run_Fb')) and B(y, 'Alarms/Alm_Frost'), 15, 1.0)
    okr, rec = b_record('Alm_Frost', t_trip, 'ChillerPlant_A')
    r.check('trip: V01 0 %, fans off, secondary pump keeps running, alarm A', 'as above',
            'for 15 s in every read: Status/Frost, FC/V01_Act 0, FC/Fans_Act 0 (IO/Fans overridden to 100), P11 or '
            'P12 running, Alarms/Alm_Frost true; a new ChillerPlant_A record from Alm_Frost, Offnormal',
            okh and okr, '%d reads; last: Frost %s, V01_Act %s, Fans_Act %s (IO/Fans %s), P11 %s, P12 %s, banner "%s", '
            'mode %s reason %s; %s' % (n, d['Status/Frost'], d['FC/V01_Act'], d['FC/Fans_Act'], d['IO/Fans'],
                                       d['P11/Run_Fb'], d['P12/Run_Fb'], d['Status/Banner'], d['Status/Mode'],
                                       d['Status/Reason'], rec))
    sensor_fault('TT03', 0)
    okh, n, d = hold(lambda y: B(y, 'Status/Frost') and N(y, 'FC/V01_Act') == 0 and N(y, 'FC/Fans_Act') == 0
                     and N(y, 'IO/TT03') > 2.0, 20, 1.0)
    r.check('trip latched', 'Test/F_TT03 4 -> 0 (TT03 back to its model value), no reset',
            'for 20 s in every read: IO/TT03 > 2 degC and still Status/Frost true, V01_Act 0, Fans_Act 0', okh,
            '%d reads; last: TT03 %s, Frost %s, V01_Act %s, Fans_Act %s' % (n, d['IO/TT03'], d['Status/Frost'],
                                                                            d['FC/V01_Act'], d['FC/Fans_Act']))
    invoke('Set/Fault_Reset', 'fire')
    ok, _, _, d = until(lambda y: not B(y, 'Status/Frost') and not B(y, 'Alarms/Alm_Frost') and N(y, 'FC/Fans_Act') >= 99,
                        15, 0.5)
    r.check('manual reset clears the trip', 'Set/Fault_Reset fire',
            'within 15 s: Status/Frost false, Alarms/Alm_Frost false, FC/Fans_Act back to the override 100 %', ok,
            'Frost %s, Alm_Frost %s, Fans_Act %s, banner "%s"' % (d['Status/Frost'], d['Alarms/Alm_Frost'],
                                                                 d['FC/Fans_Act'], d['Status/Banner']))
    invoke('IO/Fans', 'auto')


def t13():
    return T.run_test(ResultC('T13', 'frost protection of HX01 at -25 degC, 10 kW',
                              '-25 degC, 10 kW, full free: TT03 never < 2 degC; secondary flow fault -> V01 0 % within '
                              '5 s; forced TT03 1.5 degC -> trip latched, fans off'), t13_body)


# ------------------------------------------------------------------------------------------------ T15 sensor faults
def t15_body(r):
    tf = T.TF_PLANT
    plant_stage(r, 40.0, 20.0, 1, 120, 3600,
                extra=lambda x: N(x, 'Status/Lead') == 1 and N(x, 'Sec/Duty') == 1 and N(x, 'Status/Mode') == 0)

    # (a) PDT01 -> secondary pump fixed 80 %
    d = snap()
    sp0 = d['P11/Speed_Out']
    w = sensor_fault('PDT01', 2)
    ok, _, _, d = until(lambda x: B(x, 'Sens/PDT01_Bad'), 30, 1.0)
    okh, n, d = hold(lambda x: abs(N(x, 'P11/Speed_Out') - 80) <= 0.5 and N(x, 'Sec/Duty') == 1
                     and not B(x, 'Alarms/Alm_PumpCo') and B(x, 'Alarms/Alm_PDT01'), 120 / tf, 2.0)
    okr, rec = b_record('Alm_PDT01', w[0])
    r.check('PDT01 fault: pump fixed 80 %, alarm B', 'Test/F_PDT01 0 -> 2 (bad status), P11 duty on dp control '
            '(Speed_Out %s %% before), TF %g' % (sp0, tf),
            'Sens/PDT01_Bad true within 30 s; then for 120 model s in every read P11/Speed_Out 80 +-0.5 %, duty still '
            'P11, Alm_PumpCo false, Alarms/Alm_PDT01 true; a new ChillerPlant_B record from Alm_PDT01, Offnormal',
            ok and okh and okr, '%d reads; last: Speed_Out %s, duty %s, Alm_PumpCo %s, Alm_PDT01 %s; %s' % (
                n, d['P11/Speed_Out'], d['Sec/Duty'], d['Alarms/Alm_PumpCo'], d['Alarms/Alm_PDT01'], rec))
    sensor_fault('PDT01', 0)
    moved = []

    def back(x):
        if abs(N(x, 'P11/Speed_Out') - 80) > 0.3:
            moved.append(x['P11/Speed_Out'])
        return (not B(x, 'Sens/PDT01_Bad') and not B(x, 'Alarms/Alm_PDT01') and bool(moved)
                and abs(N(x, 'IO/PDT01') - N(x, 'Seq/DP_SP')) <= 0.1 * N(x, 'Seq/DP_SP'))
    ok, _, _, d = until(back, 600 / tf + 20, 2.0)
    r.check('PDT01 fault removed: dp control again', 'Test/F_PDT01 2 -> 0',
            'within 600 model s: PDT01_Bad false, Alm_PDT01 false, P11/Speed_Out off 80 % in some read, PDT01 within '
            '+-10 % of Seq/DP_SP', ok, 'Speed_Out %s, PDT01 %s, DP_SP %s, Bad %s, alarm %s' % (
                d['P11/Speed_Out'], d['IO/PDT01'], d['Seq/DP_SP'], d['Sens/PDT01_Bad'], d['Alarms/Alm_PDT01']))

    # (b) TT01 -> hold the stage, chillers on their own set value
    d = snap()
    st0, ch0 = N(d, 'Status/Mask'), N(d, 'Status/Stage_Changes')
    lwt0 = d['CH01/LWT_SP']
    w = sensor_fault('TT01', 1)
    ok, _, _, d = until(lambda x: B(x, 'Sens/TT01_Bad') and all(
        abs(N(x, c + '/LWT_SP') - N(x, c + '/LWT_Own')) < 0.05 for c in CHILLERS), 30, 1.0)
    time.sleep(1.5)
    okr, rec = b_record('Alm_TT01', w[0])
    r.check('TT01 fault: chillers on their own set value, alarm B',
            'Test/F_TT01 0 -> 1 (out of range, -99), stage 1 on CH01 at 40 kW (CH01 LWT_SP %s before)' % lwt0,
            'within 30 s: Sens/TT01_Bad true, CH01 and CH02 LWT_SP = their LWT_Own (Own_SP true); Alarms/Alm_TT01 '
            'true; a new ChillerPlant_B record from Alm_TT01, Offnormal',
            ok and B(d, 'Alarms/Alm_TT01') and okr,
            'TT01_Bad %s; CH01 LWT_SP %s (own %s), CH02 LWT_SP %s (own %s); %s' % (
                d['Sens/TT01_Bad'], d['CH01/LWT_SP'], d['CH01/LWT_Own'], d['CH02/LWT_SP'], d['CH02/LWT_Own'], rec))
    setv('Test/Load_kW', 58.0)                         # >= 90 % of CH01's 60 kW: with TT01 good this stages up
    okh, n, d = hold(lambda x: N(x, 'Status/Mask') == st0 and N(x, 'Status/Stage_Changes') == ch0
                     and N(x, 'Status/Up_Timer') == 0, 900 / tf, 2.0)
    r.check('TT01 fault: the stage holds', 'Test/Load_kW 40 -> 58 during the fault (CH01 at >= 90 %% load: a stage-up '
            'on load after 10 min with the sensor good), TF %g' % tf,
            'for 900 model s in every read: Status/Mask %d and Stage_Changes unchanged, Up_Timer 0' % st0, okh,
            '%d reads; last: mask %s, changes %s, Up_Timer %s, CH01 load %s %%, Q %s kW' % (
                n, d['Status/Mask'], d['Status/Stage_Changes'], d['Status/Up_Timer'], d['CH01/Load'], d['CH01/Q']))
    sensor_fault('TT01', 0)
    ok, _, _, d = until(lambda x: not B(x, 'Sens/TT01_Bad') and not B(x, 'Alarms/Alm_TT01')
                        and abs(N(x, 'CH01/LWT_SP') - (N(x, 'Seq/CHW_SP') - 0.5)) < 0.05
                        and (N(x, 'Status/Up_Timer') > 0 or N(x, 'Status/Stage_Changes') > ch0), 700 / tf + 20, 2.0)
    r.check('TT01 fault removed: plant set value and staging again', 'Test/F_TT01 1 -> 0, load still 58 kW',
            'within 700 model s: TT01_Bad false, Alm_TT01 false, CH01 LWT_SP = Seq/CHW_SP - 0.5 K, and staging counts '
            'again (Up_Timer > 0 or a new stage change)', ok,
            'TT01_Bad %s, alarm %s, LWT_SP %s, CHW_SP %s, Up_Timer %s, changes %s -> %s, mask %s' % (
                d['Sens/TT01_Bad'], d['Alarms/Alm_TT01'], d['CH01/LWT_SP'], d['Seq/CHW_SP'], d['Status/Up_Timer'],
                ch0, d['Status/Stage_Changes'], d['Status/Mask']))
    setv('Test/Load_kW', 40.0)

    # (c) TT21 -> mechanical only
    set_tf(TF_FC)
    setv('Test/OAT', 0.0)
    ok, _, _, d = until(lambda x: N(x, 'Status/Mode') >= 1, 2400 / TF_FC + 30, 2.0)
    if not ok:
        r.check('TT21 fault: mechanical only', 'Test/OAT 0 degC', 'free cooling (mode >= 1) first', False,
                'mode %s after 2400 model s' % d['Status/Mode'])
        return
    set_tf(tf)
    d = snap()
    m0 = d['Status/Mode']
    sm = stim(lambda: sensor_fault('TT21', 2))
    ok, h, d = trace(('Status/Mode', 'Status/Reason', 'Sens/TT21_Bad', 'Alarms/Alm_TT21', 'Status/Frost'),
                     lambda x: N(x, 'Status/Mode') == 0 and B(x, 'Sens/TT21_Bad'), 60 / tf + 20, 1.0)
    ev = event(h, lambda x: N(x, 'Status/Mode') == 0)
    lo, hi = delay(sm, ev)
    time.sleep(1.5)
    okr, rec = b_record('Alm_TT21', sm[2][0])
    r.check('TT21 fault: mechanical at once, alarm B', 'Test/F_TT21 0 -> 2 (bad status) at OAT 0 degC in mode %s, '
            'TF %g' % (m0, tf),
            'Status/Mode 0 with Reason 8 (safety) and Sens/TT21_Bad true, hi <= 30 model s (debounce 5 s, generous); '
            'no frost trip (the same reason word); Alarms/Alm_TT21 true; a new ChillerPlant_B record from Alm_TT21, '
            'Offnormal',
            ok and hi <= 30 and N(d, 'Status/Reason') == 8 and not any(B(x, 'Status/Frost') for x in h)
            and B(snap(), 'Alarms/Alm_TT21') and okr,
            'mode %s -> 0 after %.0f..%.0f model s, reason %s; %s' % (m0, lo, hi, d['Status/Reason'], rec))
    okh, n, d = hold(lambda x: N(x, 'Status/Mode') == 0 and N(x, 'IO/V01') == 0, 600 / tf, 2.0)
    r.check('TT21 fault: stays mechanical', 'as above, outdoor still 0 degC',
            'for 600 model s in every read: Status/Mode 0, V01 command 0 %', okh,
            '%d reads; last: mode %s, V01 %s, %s' % (n, d['Status/Mode'], d['IO/V01'], ch_text(d)))
    set_tf(TF_FC)
    sm2 = stim(lambda: sensor_fault('TT21', 0))
    ok, h, d = trace(('Status/Mode', 'Sens/TT21_Bad', 'FC/FC_Safe', 'Alarms/Alm_TT21'),
                     lambda x: N(x, 'Status/Mode') >= 1, 2400 / TF_FC + 30, 2.0)
    e_ok = event(h, lambda x: not B(x, 'Sens/TT21_Bad') and not B(x, 'Alarms/Alm_TT21') and B(x, 'FC/FC_Safe'))
    e_m = event(h, lambda x: N(x, 'Status/Mode') >= 1)
    r.check('TT21 fault removed: free cooling allowed again', 'Test/F_TT21 2 -> 0, TF %g' % TF_FC,
            'TT21_Bad false, Alm_TT21 false and FC/FC_Safe true within 90 model s (reads are 25..30 model s apart at '
            'this TF); free cooling again (mode >= 1) within 2400 model s (min 30 min in mechanical from the fault, '
            '15 min delay)',
            ok and e_ok[0] is not None and delay(sm2, e_ok)[1] <= 90,
            'sensor good again after %.0f..%.0f model s; mode %s after %.0f..%.0f model s' % (
                delay(sm2, e_ok) + (d['Status/Mode'],) + delay(sm2, e_m)))


def t15():
    return T.run_test(ResultC('T15', 'sensor faults PDT01, TT01, TT21',
                              'TT21, TT01, PDT01 faults react as stated (TT21 -> mechanical only; TT01 -> hold the stage, '
                              'chillers on their own set value; PDT01 -> pump fixed 80 %), each with a class B alarm; '
                              'fault removed -> back to normal'), t15_body)


# ------------------------------------------------------------------------------------------------ T16 KPIs
def pump_speeds():
    """The drives' real speeds from the model (PumpModel sAct, %), one BQL per pump: independent of the KPI inputs."""
    out = {}
    for p in PNOM:
        m = rows("select slotPath, sAct.value from program:Program where name = 'M_%s'" % p)
        out[p] = float(m[0][1]) if m and len(m) > 0 and len(m[0]) > 1 else float('nan')
    return out


def e_model(d, s):
    """Electric power by the full prompt's formula from model values: chiller Q / COP (the chiller model's own), pumps
    P_nom x speed^3, fans n x kW x speed^3."""
    ech = N(d, 'Model/CH01_Elec') + N(d, 'Model/CH02_Elec')
    epu = sum(PNOM[p] * (s[p] / 100.0) ** 3 for p in PNOM)
    efa = FAN_N * FAN_KW * (N(d, 'FC/Fans_Act') / 100.0) ** 3
    return ech + epu + efa, ech, epu, efa


def t16_body(r):
    tf = T.TF_PLANT
    d0 = plant_stage(r, 100.0, 25.0, (2, 3), 600, 5000,
                extra=lambda x: N(x, 'Status/Mode') == 0 and abs(N(x, 'Model/Served') - N(x, 'Model/Load_Tot')) <= 3
                and abs(N(x, 'Status/Sup_Dev')) <= 1.0)
    samples = []
    for i in range(8):                                 # about 320 model s at TF 5
        d = snap()
        s = pump_speeds()
        e, ech, epu, efa = e_model(d, s)
        samples.append((d, s, e, ech, epu, efa))
        time.sleep(40.0 / tf)
    q_kpi = mean(N(d, 'KPI/Q_Cool') for d, *_ in samples)
    q_mod = mean(N(d, 'Model/Served') for d, *_ in samples)
    q_ch = mean(N(d, 'Model/CH01_Q') + N(d, 'Model/CH02_Q') for d, *_ in samples)
    load = mean(N(d, 'Model/Load_Tot') for d, *_ in samples)
    r.note('%d samples over about %.0f model s at TF %g, steady: mode 0, served within 3 kW of the load, supply within '
           '1 K, settled 600 model s first' % (len(samples), 8 * 40, tf))
    r.check('cooling Q within +-3 % of the model', 'steady 100 kW at OAT 25 degC, mechanical, %s' % ch_text(d0),
            'mean of KPI/Q_Cool (FT01 x 4.19 x (TT02 - TT01), from the sensors) within +-3 % of the mean of '
            'Model/Served (what the model\'s consumers take)',
            abs(pct(q_kpi, q_mod)) <= 3.0,
            'KPI %.1f kW, model served %.1f kW: %+.2f %%; (load %.1f kW, chillers\' Q %.1f kW)' % (
                q_kpi, q_mod, pct(q_kpi, q_mod), load, q_ch))
    e_kpi = mean(N(d, 'KPI/E_Total') for d, *_ in samples)
    e_mod = mean(x[2] for x in samples)
    cop_f = q_mod / e_mod if e_mod > 0 else float('nan')
    cop_k = mean(N(d, 'KPI/COP_Now') for d, *_ in samples)
    last = samples[-1]
    r.check('plant COP within +-5 % of the formula', 'as above',
            'mean of KPI/COP_Now (1 min mean in the station) within +-5 %% of the formula COP = model served Q / '
            '(model chiller electric (Q / COP(TT12)) + pumps P_nom x speed^3 with the drives\' speeds from the model + '
            'fans %g x %g kW x speed^3)' % (FAN_N, FAN_KW),
            abs(pct(cop_k, cop_f)) <= 5.0,
            'KPI COP_Now %.2f, formula %.2f: %+.2f %%; electric KPI %.2f kW, formula %.2f kW (chillers %.2f, pumps %.2f, '
            'fans %.2f at the last sample; speeds %s); COP_Chiller %s, TT12 %s' % (
                cop_k, cop_f, pct(cop_k, cop_f), e_kpi, e_mod, last[3], last[4], last[5],
                ', '.join('%s %.0f' % (p, v) for p, v in last[1].items()), last[0]['KPI/COP_Chiller'],
                last[0]['IO/TT12']))


def t16():
    return T.run_test(ResultC('T16', 'KPIs at a steady 100 kW',
                              'steady 100 kW: Q within +-3 % of the model, COP within +-5 % of the formula'), t16_body)


# ------------------------------------------------------------------------------------------------ verbs
def main():
    verbs = {'t10': t10, 't10b': t10b, 't13': t13, 't15': t15, 't16': t16}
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
