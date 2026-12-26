#!/usr/bin/env python3
"""make_hmi_tune.py - the district heating page with tuning: dh/DH-ex2-tune.px, the view Overview of the copy /DHT.

The page is examples/dh-ex2/make_hmi.py's own (run here, its Page taken before it is written), plus, beside each
controller's set value: a small settings button (the same "i" for every loop) that opens the ONE shared tuning
pop-up on that loop's tuner folder (view Tuning, file:^px/pidtune/PidTune.px), and a TUNE marker that shows while the
loop's tuner runs. The example's trend pop-ups point at /DH: here at the copy, with copies of its two trend pages
and charts (dh/DHT-trend-*.px -> station px/pidtune/, dh/DHT-*.chart -> station charts/pidtune/) on /DHT.
"""
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.join(HERE, '..', '..', 'dh-ex2')
for _d in (('..', '..', '..', 'scripts'), ('..', '..', '..', 'skill', 'scripts')):   # public layout, or beside skill/
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
import npx  # noqa: E402

cap = {}
real = npx.Page.write
npx.Page.write = lambda self, path, check=True: cap.setdefault('p', self)
try:
    g = runpy.run_path(os.path.join(EX, 'make_hmi.py'), run_name='__dhhmi__')
finally:
    npx.Page.write = real
p = cap['p']
p.items = [i.replace('slot:/DH|view:', 'slot:/DHT|view:') for i in p.items]
OX, XE, WE, Y1, Y2 = g['OX'], g['XE'], g['WE'], g['Y1'], g['Y2']
xt = XE + WE + 16
for y0, tag, name in ((Y1, 'T1', 'TC1'), (Y2, 'T2', 'TC2')):
    ys = y0 + 100
    p.popup(xt + 146, ys + 12, 30, 'i', 'station:|slot:/DHT/Tuning/Tune_%s|view:Tuning' % tag,
            title='%s tuning' % name, size=(1250, 780), position=(60, 120), h=28)
    p.flag(xt + 182, ys + 15, 50, 'slot:Tuning/Tune_%s/Tuner/marker' % tag, 'TUNE', '', true_bg='#f29d0c',
           false_bg='#ffffff', h=22, size=10)
# the copy's trend pages and charts: the example's, pointed at /DHT and at the files of this example
for a, b in (('DH-ex2-trend-dhw.px', 'DHT-trend-dhw.px'), ('DH-ex2-trend-heat.px', 'DHT-trend-heat.px'),
             ('DH-dhw.chart', 'DHT-dhw.chart'), ('DH-heat.chart', 'DHT-heat.chart')):
    s = open(os.path.join(EX, a), encoding='utf-8').read()
    s = s.replace('slot:/DH/', 'slot:/DHT/').replace('file:^charts/dh-ex2/DH-', 'file:^charts/pidtune/DHT-')
    assert 'slot:/DH/' not in s and 'charts/DH-' not in s, a
    open(os.path.join(HERE, b), 'w', encoding='utf-8').write(s)
    print('wrote', os.path.join(HERE, b))
out = os.path.join(HERE, 'DH-ex2-tune.px')
p.write(out)
print('wrote', out)
print('\n'.join(p.positions()))
