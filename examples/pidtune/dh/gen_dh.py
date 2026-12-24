#!/usr/bin/env python3
"""gen_dh.py - the district heating copy: a copy of the district heating example (examples/dh-ex2) with one tuner bound to each of
its two control loops, as dh/DHT.bog. Load: nia.sh web apply dh/DHT.bog / --replace (the skill.s scripts)

The copy is made by dh-ex2's own make_program.py (folder name DHT): its node graph is taken as it is, not written
again by hand, so its blocks and logic are the example's. Changed in the copy, and only there:
  - the PV wiring of each loop runs through a Delay Program (programs/Delay.java) between the plant model and the
    control blocks: Plant/TE1 -> TC1_DHW/DelayTE1 -> TE1_IN, Plant/TE2A -> TC2_HEAT/DelayTE2A -> TE2A_IN. With
    L = 0 it passes the value through (T13 a: the example as it is); with 3 s (hot water) and 10 s (heating) it is
    the sensor and transport delay of the requirements (T13 b). The PID and the tuner read the same delayed value.
  - folder Tuning: the group point G_DH (both loops share the district heating plant: never tuned at the same
    time) and the tuner copies Tune_T1 (TC1 hot water) and Tune_T2 (TC2 heating), bound by ords to TC1 / TV1_OUT
    and TC2 / TV2_OUT; their drv into TV1_OUT.in9 / TV2_OUT.in9; en from TC1_EN / TC2_EN; pvBad from the range
    checks TE1_FAULT / TE2A_FAULT. The LoopPoints are NOT held (their enable stays the example's): they integrate
    on during the test, and the hand-back at the set value crossing lets them take over near e = 0.
  - the views: Overview = dh/DH-ex2-tune.px (the example's page plus a settings button by each controller and a
    TUNE marker), the trend views of the example, Tuning on each tuner folder.
"""
import json
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.dirname(HERE)
sys.path.insert(0, EX)
import tunelib as tl  # noqa: E402
nb = tl.nb

CFG = json.load(open(os.path.join(HERE, 'loops.json')))
NAME = CFG['folder']
DHEX = os.path.join(EX, '..', 'dh-ex2', 'make_program.py')


def build(delays=None):
    """-> (doc, globals of make_program). delays: {pv node name: seconds}; default from loops.json."""
    captured = {}
    real_write = nb.write
    nb.write = lambda doc, path, zipped=None: captured.setdefault('doc', doc)
    argv = sys.argv
    try:
        sys.argv = [DHEX, NAME]
        g = runpy.run_path(DHEX, run_name='__dhex2__')
    finally:
        nb.write = real_write
        sys.argv = argv
    doc = captured['doc']
    DH = g['DH']
    base = '/' + NAME
    # ---- the delays in the PV wiring (the example's blocks unchanged)
    for lp in CFG['loops']:
        b = lp['bind']
        src, dst = g[b['plant_pv']], g[b['pv_in']]
        old = [c for c in dst.children if c.type == 'baja:Link' and getattr(c, 'ref', None) is src
               and c.get('targetSlotName').value == 'in10']
        assert len(old) == 1, 'link %s -> %s.in10 not found' % (b['plant_pv'], b['pv_in'])
        dst.children.remove(old[0])
        folder = dst.parent
        dl = folder.add(tl._prog('Delay' + b['plant_pv'], 'delay', ['_common', 'Delay'],
                                 [['in', tl.N, 's', 0.0], ['tf', tl.N, 's', 1.0], ['L', tl.D, '', 0.0],
                                  ['out', tl.N, 'rs', 0.0]])).at(2, 12, 10)
        tl.setc(dl, 'L', float((delays or {}).get(b['plant_pv'], lp['delay_s'])))
        nb.link(src, 'out', dl, 'in')
        nb.link(dl, 'out', dst, 'in10')
    # ---- the tuners
    tf = DH.add(nb.Folder('Tuning')).at(58, 26, 10)
    tl.groups(tf, ['G_' + CFG['group']])
    tbase = base + '/Tuning'
    for i, lp in enumerate(CFG['loops']):
        b = lp['bind']
        pid, act = g[b['pid']], g[b['act']]
        tune = dict(CFG['tune_defaults'], **lp.get('tune', {}))
        f, tn = tl.tuner(tf, lp['tag'], lp['text'], '%s/%s/%s' % (base, pid.parent.name, pid.name),
                         '%s/%s/%s' % (base, act.parent.name, act.name), g[b['en']],
                         '%s/Groups/G_%s' % (tbase, CFG['group']), tune, b['pvHi'] - b['pvLo'], tbase, unit='°C', act_node=act,
                         x=16, y=2 + 14 * i, pv_bad=g[b['pv_bad']])
        nb.link(tn, 'drv', act, 'in9')
    # ---- views: the example's page with the tuning buttons
    # (the example's trend pages show /DH: the copy gets its own, written by make_hmi_tune.py, all in px/pidtune/)
    VIEWS = {'Overview': 'file:^px/pidtune/DH-ex2-tune.px', 'TrendDHW': 'file:^px/pidtune/DHT-trend-dhw.px',
             'TrendHeat': 'file:^px/pidtune/DHT-trend-heat.px'}
    for v in list(DH.children):
        if v.type == 'baja:PxView' and v.name in VIEWS:
            DH.children.remove(v)
    for k, o in VIEWS.items():
        DH.add(nb.PxView(k, o))
    return doc, g


def main():
    doc, g = build()
    for p in nb.check(doc):
        print('check:', p)
    out = os.path.join(HERE, NAME + '.bog')
    nb.write(doc, out)
    print('wrote %s: %d components' % (out, sum(1 for n in doc.root.walk() if n.handle is not None)))


if __name__ == '__main__':
    main()
