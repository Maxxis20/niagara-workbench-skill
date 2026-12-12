#!/usr/bin/env python3
"""make_program.py - the housing yard as a Niagara 4 station folder /Yard, from outlets.json, lights.json,
bookings.json and site.json. Core part: the root, Clock, Wx (weather model and its test inputs), IO (shared sensors),
Set, Alarms; then every part's build(ctx) (ctx: the Ctx class below - the json data, the
shared points, alarms, kept values and the power registry).

  make_program.py [--only core,outlet,...]   -> Yard.bog, AlarmClasses.bog, programs.txt, keep.txt

Parts, in build order: make_site.early (the site budget's outputs, so the others can link from them), make_outlet
(S1/S2), make_snow, make_light, make_garage (S3), make_sauna, make_laundry (S4), make_site.build (S5). A part whose
module does not exist yet is skipped with a note.
"""
import importlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import plantlib as L  # noqa: E402
from plantlib import nb, in10  # noqa: E402

CLASSES = {'A': 'Yard_A', 'B': 'Yard_B', 'C': 'Yard_C'}
PARTS = ['make_outlet', 'make_snow', 'make_light', 'make_garage', 'make_sauna', 'make_laundry']


def load(name):
    with open(os.path.join(HERE, name)) as f:
        return json.load(f)


class Ctx:
    def __init__(self, root):
        self.root = root
        self.cfg = {'outlets': load('outlets.json'), 'lights': load('lights.json'),
                    'bookings': load('bookings.json')}
        if os.path.exists(os.path.join(HERE, 'site.json')):
            self.cfg['site'] = load('site.json')
        self.kept, self.powers, self.flex = [], {}, {}
        self.clock = self.wx = self.set = None
        self.io = {}

    def alarm(self, S, name, cond, cls, text):
        p = S.bw(name, False, 'ALARM', 'normal')
        in10(nb.null_fallback(p), cond)
        p.add(nb.alarm_ext('AlarmExt', nb.boolean_cos(True), alarm_class=CLASSES[cls], source_name=p.name,
                           offnormal_text=text, normal_text=text + ': normal'))
        return p

    def pt(self, S, name, src, u=None, prec=1, kind='N'):
        if kind == 'B':
            p = S.bw(name, False)
        elif kind == 'S':
            p = S.sw(name)
        else:
            p = S.nw(name, 0.0, u, prec)
        return in10(nb.null_fallback(p), src)

    def keep(self, node):
        self.kept.append(node)
        return node

    def power(self, name, src):
        assert name not in self.powers, 'power %s registered twice' % name
        self.powers[name] = src


def core(root, ctx):
    lt = ctx.cfg['lights']['site']
    # ---- Clock
    S = L.Sheet(root, 'Clock')
    tf = S.nw('TF', 1.0, None, 1, 0.1, 600)
    L.TF['node'] = tf
    jump = S.nw('Jump_To', -1.0, 'h', 2)
    st = S.bw('Clock_Station', False)
    ck = S.prog('Clock', 'ModelClock', {'jumpTo': ('N', jump), 'station': ('B', st), 'zone': ('N', float(lt['zone_h'])),
                                        'dst': ('B', bool(lt['dst']))},
                [('yearH', 'N', 7.0 * 24), ('doy', 'N', 1.0), ('wday', 'N'), ('hour', 'N'), ('month', 'N', 1.0),
                 ('mday', 'N', 1.0), ('utc', 'N', 2.0), ('modelS', 'N'), ('text', 'S')])
    ctx.clock = ck
    for nm, sl, u, pr in (('Model_S', 'modelS', 's', 0), ('Year_H', 'yearH', 'h', 3), ('Doy', 'doy', None, 0),
                          ('Wday', 'wday', None, 0), ('Hour', 'hour', 'h', 3), ('Month', 'month', None, 0),
                          ('Mday', 'mday', None, 0), ('Utc', 'utc', 'h', 0)):
        ctx.pt(S, nm, (ck, sl), u, pr)
    ctx.pt(S, 'Text', (ck, 'text'), kind='S')
    # ---- Wx: weather model and its test inputs
    S = L.Sheet(root, 'Wx')
    t = {k: S.nw(k, v, u, 1) for k, v, u in (('Tout_Set', -5.0, 'C'), ('Snow_Mmh', 0.0, None), ('Precip', 0.0, None),
                                              ('Cloud', 0.0, None), ('Lux_Add', 0.0, None))}
    lf = S.bw('Lux_Fault', False)
    sky = S.prog('Sky', 'Sky', {'doy': ('N', (ck, 'doy')), 'hour': ('N', (ck, 'hour')), 'utc': ('N', (ck, 'utc')),
                                'toutSet': ('N', t['Tout_Set']), 'snowMmh': ('N', t['Snow_Mmh']),
                                'precip': ('N', t['Precip']), 'cloud': ('N', t['Cloud']), 'luxAdd': ('N', t['Lux_Add']),
                                'luxFault': ('B', lf)},
                 [('sunEl', 'N'), ('lux', 'N'), ('tout', 'N'), ('snow', 'B'), ('rain', 'B'), ('snowRate', 'N'),
                  ('rainRate', 'N')],
                 [('lat', 'D', lt['lat']), ('lon', 'D', lt['lon'])])
    ctx.wx = sky
    ctx.pt(S, 'Sun_El', (sky, 'sunEl'), None, 2)
    # ---- IO: shared sensors (in10 = the binding: the weather model now)
    S = L.Sheet(root, 'IO')
    ctx.io['Tout'] = in10(nb.null_fallback(S.nw('Tout', 0.0, 'C', 1)), (sky, 'tout'))
    ctx.io['Lux'] = in10(nb.null_fallback(S.nw('Lux', 0.0, None, 1)), (sky, 'lux'))
    ctx.io['Snowing'] = in10(nb.null_fallback(S.bw('Snowing', False)), (sky, 'snow'))
    ctx.io['Raining'] = in10(nb.null_fallback(S.bw('Raining', False)), (sky, 'rain'))
    ctx.io['Snow_Mmh'] = in10(nb.null_fallback(S.nw('Snow_Mmh', 0.0, None, 2)), (sky, 'snowRate'))
    # ---- Set (shared operator values; parts add their own)
    ctx.set = L.Sheet(root, 'Set')
    ctx.alarms = L.Sheet(root, 'Alarms')
    return ctx


def alarm_classes():
    d = nb.new_doc()
    a = d.root.add(nb.AlarmClass(CLASSES['A'], priority=nb.priorities(20, normal=250), ack=('toOffnormal', 'toFault')))
    b = d.root.add(nb.AlarmClass(CLASSES['B'], priority=nb.priorities(80, normal=250), ack=('toOffnormal', 'toFault')))
    c = d.root.add(nb.AlarmClass(CLASSES['C'], priority=nb.priorities(150, normal=250), ack=('toOffnormal',)))
    con = d.root.add(nb.ConsoleRecipient('YardConsole'))
    for k in (a, b, c):
        nb.route(k, con)
    return d


def main():
    only = None
    for a in sys.argv[1:]:
        if a.startswith('--only='):
            only = set(a.split('=', 1)[1].split(','))
    doc = nb.new_doc()
    root = doc.root.add(nb.Folder('Yard'))
    ctx = core(root, Ctx(root))
    site = None
    if os.path.exists(os.path.join(HERE, 'make_site.py')) and (only is None or 'site' in only):
        site = importlib.import_module('make_site')
        site.early(ctx)
    for part in PARTS:
        if only is not None and part.replace('make_', '') not in only:
            continue
        if not os.path.exists(os.path.join(HERE, part + '.py')):
            print('note: %s.py not there yet, skipped' % part)
            continue
        importlib.import_module(part).build(ctx)
    if site is not None:
        site.build(ctx)
    # operator pages (make_hmi.py): views of /Yard; names differ from every child folder (a view named like a folder
    # replaces it: reference/px.md). SiteV2 / SiteV3: the other two style versions, for the comparison.
    for v, f in (('SitePlan', 'Site'), ('Booking', 'Booking'), ('SiteV2', 'Site_v2'), ('SiteV3', 'Site_v3')):
        assert root.get(v) is None, v
        root.add(nb.PxView(v, 'file:^px/yard/%s.px' % f))
    probs = nb.check(doc)
    for p in probs:
        print('check:', p)
    nb.write(doc, os.path.join(HERE, 'Yard.bog'))
    nb.write(alarm_classes(), os.path.join(HERE, 'AlarmClasses.bog'))
    with open(os.path.join(HERE, 'programs.txt'), 'w') as f:
        f.write('# every Program of the yard: slot path, class (programs/<class>.java)\n')
        for p, cls in L.PROGRAMS:
            f.write('%s %s\n' % (p.path(), cls))
    with open(os.path.join(HERE, 'keep.txt'), 'w') as f:
        f.write('# operator values keep.py carries over an apply (generated): slot path\n')
        for n in ctx.kept:
            f.write('%s\n' % n.path())
    comps, links = L.count(doc)
    print('wrote Yard.bog: %d components, %d links, %d Programs (%d classes)' % (
        comps, links, len(L.PROGRAMS), len(set(c for _, c in L.PROGRAMS))))
    for n in root.children:
        if n.type == 'baja:Folder':
            print('  %-22s %4d components' % (n.path(), sum(1 for c in n.walk() if c.handle is not None) - 1))
    return 1 if probs else 0


if __name__ == '__main__':
    sys.exit(main())
