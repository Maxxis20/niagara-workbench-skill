#!/usr/bin/env python3
"""pictures.py - the trend pictures from the station's result files (results/station): img/T6-before-after.png
(model B, present tuning 2.0 / 120 s, then after tuning and Apply calm PI) and img/T13-dh-T1.png, img/T13-dh-T2.png (both district heating
loops after Apply: a 5 K set value step each; before = the example's own tuning)."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from plot import plot  # noqa: E402

R = os.path.join(HERE, 'results', 'station')
os.makedirs(os.path.join(HERE, 'img'), exist_ok=True)


def panel(title, tr, unit='%', note=''):
    return {'title': title, 't': [r[0] for r in tr], 'pv': [r[1] for r in tr], 'sp': [r[2] for r in tr],
            'out': [r[3] for r in tr], 'unit': unit, 'note': note}


if os.path.exists(os.path.join(R, 'T6.json')):
    d = json.load(open(os.path.join(R, 'T6.json')))['data']
    a = d.get('step', {})
    plot(os.path.join(HERE, 'img', 'T6-before-after.png'),
         [panel('Model B, present tuning 2.0 / 120 s', d['trace_before'],
                note='overshoot %.1f %% of the step' % d['before']['rec.over']),
          panel('after tuning, Apply calm PI (Kp %.2f, Ti %.1f s)' % (d['applied']['kp'], d['applied']['ti']),
                d['trace_after'], note='overshoot %.1f %% of the step' % a.get('rec.over', 0))])
    print('img/T6-before-after.png')
if os.path.exists(os.path.join(R, 'T13.json')):
    d = json.load(open(os.path.join(R, 'T13.json')))['data']
    ps = []
    for T, name in (('T1', 'TC1 hot water'), ('T2', 'TC2 heating')):
        if T + '_trace_before' in d:
            ps.append(panel('%s, example tuning' % name, d[T + '_trace_before'], 'degC',
                            'overshoot %s %%' % (None if d[T + '_before']['over'] is None else round(d[T + '_before']['over'], 1))))
        if T + '_trace_after' in d:
            ps.append(panel('%s, after Apply calm PI' % name, d[T + '_trace_after'], 'degC',
                            'overshoot %.1f %%' % (d[T + '_step']['over'] or 0)))
    for i in range(0, len(ps), 2):
        pair = ps[i:i + 2]
        lo = min(min(p['pv'] + p['sp']) for p in pair) - 1
        hi = max(max(p['pv'] + p['sp']) for p in pair) + 1
        n = 'img/T13-dh-%s.png' % ('T1' if i == 0 else 'T2')
        plot(os.path.join(HERE, n), pair, lo, hi)
        print(n)
