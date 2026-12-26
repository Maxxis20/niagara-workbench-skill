#!/usr/bin/env python3
"""make_trends.py - the trends of DH-ex2: one small page per loop, opened as a pop-up window from the operator page.

  DH-ex2-trend-dhw.px   view TrendDHW of /DH:  TE1, its set value, valve TV1         (chart file DH-dhw.chart)
  DH-ex2-trend-heat.px  view TrendHeat of /DH: TE2A, its set value, valve TV2, outdoor measured and filtered (DH-heat.chart)

The points have a history extension (make_program.py). Into the station:
  station.sh put DH-dhw.chart charts/dh-ex2/DH-dhw.chart ; station.sh put DH-heat.chart charts/dh-ex2/DH-heat.chart
  station.sh put DH-ex2-trend-dhw.px px/dh-ex2/DH-ex2-trend-dhw.px ; station.sh put DH-ex2-trend-heat.px px/dh-ex2/DH-ex2-trend-heat.px
The view slots TrendDHW and TrendHeat are part of the generated program.
  make_trends.py --folder NAME   the same for a copy in the folder NAME: NAME-trend-*.px, NAME-*.chart
"""
import os
import sys

D = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public repo layout, or beside skill/
    if os.path.isdir(os.path.join(D, *_d)):
        sys.path.insert(0, os.path.join(D, *_d)); break
import npx  # noqa: E402

FOLDER = sys.argv[sys.argv.index('--folder') + 1] if '--folder' in sys.argv else 'DH'
PG, CH = ('DH-ex2', 'DH') if FOLDER == 'DH' else (FOLDER, FOLDER)     # file names: page and chart
B = 'station:|slot:/%s/' % FOLDER
W, H = 520, 330                      # the page; its pop-up window is 64 wider and 98 higher (frame, title bar): no scroll bars
for name, title, series in (
        ('dhw', 'Domestic hot water TC1', [(B + 'TC1_DHW/TE1_IN', '#1f5fd0'), (B + 'Set/DHW_SP', '#2b2f33'),
                                           (B + 'TC1_DHW/TV1_OUT', '#3aa655')]),
        ('heat', 'Heating TC2', [(B + 'TC2_HEAT/TE2A_IN', '#d9534f'), (B + 'TC2_HEAT/HEAT_SP', '#2b2f33'),
                                 (B + 'TC2_HEAT/TV2_OUT', '#3aa655'), (B + 'OUTDOOR/TE2B_IN', '#9aa0a6'),
                                 (B + 'OUTDOOR/TE2B_F', '#6b7178')])):     # outdoor: measured and filtered
    npx.chart_file(os.path.join(D, '%s-%s.chart' % (CH, name)), series)
    p = npx.Page(W, H, background='white', fit=True)     # scales to its pop-up window, no scroll bars
    p.label(10, 4, 400, 22, title, size=12, bold=True)
    p.chart(4, 28, W - 8, H - 32, 'file:^charts/dh-ex2/%s-%s.chart' % (CH, name))
    p.write(os.path.join(D, '%s-trend-%s.px' % (PG, name)))
    print('wrote %s-trend-%s.px, %s-%s.chart' % (PG, name, CH, name))
