#!/usr/bin/env python3
"""check_offline.py - the checks of DH-ex2 that need no station: the generators in a scratch copy, their output
compared with the files in this folder, and what the generated files must hold. Exit 0 = every check passed.

  O1  the generators run and write exactly the files shipped with the example (DH-ex2.bog, the pages, the charts, in
      this folder or under station/; lags.txt when it is here)
  O2  every sensor point (TE1_IN, TE2A_IN, TE2B_IN) has a NULL fallback, and its fault flag reads its status
      (StatusDemux fault / down / stale / null) and an in-range test that is false on not-a-number
      (GreaterThanEqual AND LessThanEqual)
  O3  the operator's set values and the tapping input have the min / max of the description; SIM_TAP 0..12, and the
      model takes a tapping below 0 as 0
  O4  the page has the buttons of the prompt: outdoor -1 / +1, tapping 0 / 6 / 12, trip and reset of each pump,
      a trend pop-up per loop; the overlap check finds nothing on the page
  O5  the heating trend shows the outdoor temperature measured and filtered; both have a history
  O6  a copy in another folder (make_program.py DHX, make_hmi.py --folder DHX, make_trends.py --folder DHX) names
      only its own folder
  O7  test.sh reaches the station through the skill's scripts by default, never a private wrapper
  O8  every numeric set value and the tapping input reach the logic only through a range test that is false on
      not-a-number and infinity (<name>_V), and their bad flags go into the common alarm (Set/SET_BAD); each valve
      takes its controller's output only through a 0..100 range test (TC1_V, TC2_V), alarm OUT_BAD; the outdoor
      filter restarts when out of range (loopEnable from TE2B_F_Ok) and the curve reads it only when in range;
      every control point but the LoopPoints is linked from TICK to its execute action; each on-delay (BooleanDelay,
      which keeps a written out) is read only through an And with its own condition
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SK = next(os.path.join(HERE, *d) for d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts'))
          if os.path.isdir(os.path.join(HERE, *d)))
sys.path.insert(0, SK)
import nbog as nb  # noqa: E402

GEN = ['make_program.py', 'make_hmi.py', 'make_trends.py']
OUT = ['DH-ex2.bog', 'DH-ex2.px', 'DH-ex2-trend-dhw.px', 'DH-ex2-trend-heat.px', 'DH-dhw.chart', 'DH-heat.chart',
       'lags.txt']
fails = []


def check(name, ok, detail=''):
    print('%-4s %s %s' % ('ok' if ok else 'FAIL', name, detail))
    if not ok:
        fails.append(name)


def scratch():
    """A copy of this folder's generators beside the skill's scripts, as the public layout has them."""
    t = tempfile.mkdtemp(prefix='dhex2-')
    os.makedirs(os.path.join(t, 'examples', 'dh-ex2'))
    shutil.copytree(SK, os.path.join(t, 'scripts'))
    for g in GEN:
        shutil.copy(os.path.join(HERE, g), os.path.join(t, 'examples', 'dh-ex2', g))
    return t, os.path.join(t, 'examples', 'dh-ex2')


def run(d, *args):
    r = subprocess.run([sys.executable] + list(args), cwd=d, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout + r.stderr)
    return r.returncode == 0, r.stdout + r.stderr


t, d = scratch()
try:
    # ---- O1 ---------------------------------------------------------------------------------------------------------
    ok = all(run(d, g)[0] for g in GEN)
    def shipped(f):
        """where the file stands here: beside the generators, or as published under station/ (a public copy)"""
        sub = '' if f.endswith('.bog') else 'px/dh-ex2' if f.endswith('.px') else 'charts/dh-ex2'
        for c in (os.path.join(HERE, f), os.path.join(HERE, 'station', sub, f)):
            if os.path.exists(c):
                return c
    have = [f for f in OUT if shipped(f)]
    diff = [f for f in have if not os.path.exists(os.path.join(d, f))
            or open(os.path.join(d, f), 'rb').read() != open(shipped(f), 'rb').read()]
    diff += [f + ' (not here)' for f in OUT if f != 'lags.txt' and f not in have]
    check('O1', ok and not diff, 'generated files differ from the folder: %s' % diff if diff else '')

    # O2..O5 read the generated files of the scratch copy (those of this folder when the generators did not run)
    gd = d if os.path.exists(os.path.join(d, 'DH-ex2.bog')) else HERE
    doc = nb.parse(os.path.join(d, 'DH-ex2.bog') if gd == d else shipped('DH-ex2.bog'))
    dh = doc.root.find('/DH')

    def at(p):
        n = dh.find(p)
        assert n is not None, p
        return n

    def links_into(n, slot):
        return [(c.get('sourceOrd').value if c.get('sourceOrd') else '?', c.get('sourceSlotName').value)
                for c in n.children if c.type == 'baja:Link' and c.get('targetSlotName').value == slot]

    def src_name(n, slot):
        """the name of the component linked into n.slot (the link's source handle resolved), and its slot"""
        out = []
        for c in n.children:
            if c.type == 'baja:Link' and c.get('targetSlotName').value == slot:
                h = c.get('sourceOrd').value.replace('h:', '')
                s = next((x for x in doc.root.walk() if x.handle == h), None)
                out.append((s.name if s else '?', c.get('sourceSlotName').value))
        return out

    # ---- O2 ---------------------------------------------------------------------------------------------------------
    try:
        for pt, folder, flag in (('TE1_IN', 'TC1_DHW', 'TE1_FAULT'), ('TE2A_IN', 'TC2_HEAT', 'TE2A_FAULT'),
                                 ('TE2B_IN', 'OUTDOOR', 'TE2B_FAULT')):
            p = at(folder + '/' + pt)
            fb = ' '.join('%s=%s' % (c.name, c.value) for c in p.get('fallback').walk() if c.value)
            st = src_name(at(folder + '/' + flag + '_StBad'), 'inA') + src_name(at(folder + '/' + flag + '_StBad'), 'inD')
            rng = [at(folder + '/' + flag + '_Lo').type, at(folder + '/' + flag + '_Hi').type]
            f = src_name(at(folder + '/' + flag), 'inA') + src_name(at(folder + '/' + flag), 'inB')
            check('O2 ' + pt, 'status=%s' % nb.status('null') in fb and ('%s_St' % flag, 'fault') in st and ('%s_St' % flag, 'nullStatus') in st
                  and rng == ['kitControl:GreaterThanEqual', 'kitControl:LessThanEqual']
                  and ('%s_StBad' % flag, 'out') in f and ('%s_OutRng' % flag, 'out') in f,
                  'fallback %r, status %s, range %s, flag %s' % (fb[:40], st, rng, f))
    except (AssertionError, AttributeError, TypeError, ValueError, OSError) as e:
        check('O2', False, '%s: %s' % (type(e).__name__, e))

    def lim(n):
        f = n.get('facets').value
        return tuple(float(re.search(k + r'=d:([^|]+)', f).group(1)) for k in ('min', 'max'))

    # ---- O3 ---------------------------------------------------------------------------------------------------------
    try:
        LIM = {'TOUT_FALLBACK': (-30, 20), 'DHW_SP': (50, 65), 'DHW_HI_LIM': (55, 90), 'DHW_LO_LIM': (30, 58),
               'SUM_START': (0, 30), 'SUM_STOP': (5, 30), 'CRV_N20': (10, 95), 'CRV_0': (10, 95), 'CRV_P20': (10, 95),
               'TS_MIN': (10, 50), 'TS_MAX': (20, 90), 'HEAT_HI_LIM': (40, 110), 'HEAT_LO_LIM': (2, 30)}
        bad = []
        for n, (lo, hi) in sorted(LIM.items()):
            if lim(at('Set/' + n)) != (lo, hi):
                bad.append('%s %s' % (n, lim(at('Set/' + n))))
        fac = lim(at('Sim/SIM_TAP'))
        tap = src_name(at('Plant/TAP1'), 'inA'), src_name(at('Plant/TAP0'), 'inA'), at('Plant/TAP0').type
        check('O3', not bad and fac == (0, 12)
              and tap == ([('TAP0', 'out')], [('SIM_TAP_V', 'out')], 'kitControl:Maximum'),
              'set values without their limits: %s; SIM_TAP %s; model %s' % (bad, fac, tap))
    except (AssertionError, AttributeError, TypeError, ValueError, OSError) as e:
        check('O3', False, '%s: %s' % (type(e).__name__, e))

    # ---- O4 ---------------------------------------------------------------------------------------------------------
    try:
        ok, out = run(d, 'make_hmi.py')
        px = open(os.path.join(d, 'DH-ex2.px') if ok else shipped('DH-ex2.px'), encoding='utf-8').read()
        want = re.findall(r'^\s*\d+\s+\d+\s+(.+?)\s*$', out, re.M)
        need = ['-1 slot:Sim/SIM_TOUT -1', '+1 slot:Sim/SIM_TOUT +1', '0 slot:Sim/SIM_TAP/set 0.0',
                '6 slot:Sim/SIM_TAP/set 6.0', '12 slot:Sim/SIM_TAP/set 12.0', 'Trip slot:Sim/P1_TRIP/set true',
                'Reset slot:Sim/P1_TRIP/set false', 'Trip slot:Sim/P2_TRIP/set true', 'Reset slot:Sim/P2_TRIP/set false',
                'Trend pops up station:|slot:/DH|view:TrendDHW', 'Trend pops up station:|slot:/DH|view:TrendHeat']
        have = [' '.join(w.split()) for w in want]
        miss = [n for n in need if n not in have]
        extra = [h for h in have if h not in need]
        noise = [l for l in out.split('\n') if l.startswith('npx:')]
        check('O4', ok and not miss and not extra and not noise and 'SIM_TOUT' in px,
              'missing %s, not asked for %s, overlap check %s' % (miss, extra, noise))
    except (AssertionError, AttributeError, TypeError, ValueError, OSError) as e:
        check('O4', False, '%s: %s' % (type(e).__name__, e))

    # ---- O5 ---------------------------------------------------------------------------------------------------------
    try:
        ch = open(os.path.join(d, 'DH-heat.chart') if gd == d else shipped('DH-heat.chart'), encoding='utf-8').read()
        hist = [n for n in ('OUTDOOR/TE2B_IN', 'OUTDOOR/TE2B_F') if at(n).get('Trend') is None]
        check('O5', 'OUTDOOR/TE2B_IN' in ch and 'OUTDOOR/TE2B_F' in ch and not hist, 'without history: %s' % hist)
    except (AssertionError, AttributeError, TypeError, ValueError, OSError) as e:
        check('O5', False, '%s: %s' % (type(e).__name__, e))

    # ---- O8 ---------------------------------------------------------------------------------------------------------
    try:
        miss = []
        names = ['Set/' + n for n in LIM] + ['Sim/SIM_TAP']
        for n in names:
            f, nm = n.split('/')
            ok = (at(f + '/' + nm + '_V').type == 'kitControl:NumericSwitch'
                  and src_name(at(f + '/' + nm + '_V'), 'inSwitch') == [(nm + '_Ok', 'out')]
                  and at(f + '/' + nm + '_GeMin').type == 'kitControl:GreaterThanEqual'
                  and at(f + '/' + nm + '_LeMax').type == 'kitControl:LessThanEqual')
            # nothing but its own guard, the page's history and the Set folder's views reads the raw point
            users = [x.parent.name for x in doc.root.walk() if x.type == 'baja:Link' and x.get('sourceOrd')
                     and x.get('sourceOrd').value.replace('h:', '') == at(n).handle]
            if not ok or set(users) - {nm + '_GeMin', nm + '_LeMax', nm + '_V'}:
                miss.append('%s %s' % (n, sorted(set(users))))
        flags = set()
        todo = [at('Set/SET_BAD')]
        while todo:
            o = todo.pop()
            for slot in ('inA', 'inB', 'inC', 'inD'):
                for nm, _ in src_name(o, slot):
                    if nm.startswith('SET_BAD'):
                        todo.append(at('Set/' + nm))
                    else:
                        flags.add(nm)
        want = {n.split('/')[1] + '_Bad' for n in names}
        alarm = ('SET_BAD', 'out') in src_name(at('ALARM/ALARM_SUM'), 'inC')
        for tv, tc in (('TC1_DHW/TV1_OUT', 'TC1'), ('TC2_HEAT/TV2_OUT', 'TC2')):
            if src_name(at(tv), 'in10') != [(tc + '_V', 'out')]:
                miss.append('%s from %s' % (tv, src_name(at(tv), 'in10')))
        alarm = alarm and ('OUT_BAD', 'out') in src_name(at('ALARM/ALARM_SUM'), 'inD')
        for x in doc.root.find('/DH').walk():
            t = x.type or ''
            if ((t.startswith('kitControl:') or t.startswith('control:Numeric') or t.startswith('control:Boolean'))
                    and t not in ('kitControl:LoopPoint', 'kitControl:StatusDemux', 'kitControl:Ramp')
                    and src_name(x, 'execute') != [('TICK', 'out')]):
                miss.append('%s not executed by TICK' % x.name)
        # a BooleanDelay keeps a written out until its input changes (tick does not recompute it): each is read only
        # through an And with its own condition (<name> = <name>_DLY and the condition)
        for x in doc.root.find('/DH').walk():
            if x.type == 'kitControl:BooleanDelay':
                g = x.parent.find(x.name[:-4]) if x.name.endswith('_DLY') else None
                cond = src_name(x, 'in')
                readers = [y.parent.name for y in doc.root.walk() if y.type == 'baja:Link' and y.get('sourceOrd')
                           and y.get('sourceOrd').value.replace('h:', '') == x.handle]
                if (g is None or g.type != 'kitControl:And' or src_name(g, 'inA') != [(x.name, 'out')]
                        or src_name(g, 'inB') != cond or set(readers) != {g.name}):
                    miss.append('%s not read through an And with its condition (read by %s)' % (x.name, sorted(set(readers))))
        if src_name(at('OUTDOOR/TE2B_F'), 'loopEnable') != [('TE2B_F_Ok', 'out')]:
            miss.append('OUTDOOR/TE2B_F does not restart when out of range')
        check('O8', not miss and flags == want and alarm, 'unguarded or read raw: %s; flags missing %s; in the common alarm %s'
              % (miss, sorted(want - flags), alarm))
    except (AssertionError, AttributeError, TypeError, ValueError) as e:
        check('O8', False, '%s: %s' % (type(e).__name__, e))

    # ---- O6 ---------------------------------------------------------------------------------------------------------
    ok = run(d, 'make_program.py', 'DHX')[0] and run(d, 'make_hmi.py', '--folder', 'DHX')[0] \
        and run(d, 'make_trends.py', '--folder', 'DHX')[0]
    files = ['DHX.bog', 'DHX.px', 'DHX-trend-dhw.px', 'DHX-trend-heat.px', 'DHX-dhw.chart', 'DHX-heat.chart']
    leak = []
    for f in files:
        s = open(os.path.join(d, f), 'rb').read().decode('utf-8', 'replace') if os.path.exists(os.path.join(d, f)) else None
        if s is None:
            leak.append(f + ' missing')
        elif re.search(r'slot:/DH[/|]|charts/DH-|px/DH-ex2-trend', s):
            leak.append(f)
    check('O6', ok and not leak, 'names /DH or its files: %s' % leak)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ---- O7 ---------------------------------------------------------------------------------------------------------------
ts = open(os.path.join(HERE, 'test.sh'), encoding='utf-8').read()
check('O7', 'lab' not in ts and 'nia.sh web --password-env' in ts, '')

print('ALL OFFLINE CHECKS PASSED' if not fails else 'FAILED: ' + ' '.join(fails))
sys.exit(1 if fails else 0)
