#!/usr/bin/env python3
"""ncommission.py - commissioning report of one equipment folder of a running station.

Reached through nweb.py (same log-in options):  nia.sh web commission FOLDER [options]

  commission FOLDER [--steps FILE] [--out DIR] [--pdf auto|local|workbench] [--title TEXT] [--by NAME]

What it checks (reads only, unless --steps):
  points     every component with an `out` under FOLDER: value, status, active level; marked: fault, down, stale,
             null, overridden (in8 or an emergency level), alarm, disabled
  links      every link into and out of those components: dead (the other end does not resolve in the station),
             bad (the source's status is not ok), alive
  alarms     every alarm extension: class, algorithm and its limits, delays, enabled transitions, state now, texts;
             a boolean alarm fed by logic names the block that feeds it (the limit lives there); open alarms of the
             folder from the alarm database
  schedules  schedules that drive the folder (followed back over up to three links): value now, next time and
             next value, the points they reach
  steps      (--steps FILE) a functional test, one step per line:
               override PATH VALUE       operator override (in8): numeric / enum value, or true / false
               release PATH              puts back what in8 held before the test
               wait SECONDS
               expect PATH LOW HIGH [within S]   out.value within LOW..HIGH (a boolean / word: expect PATH true true)
               note TEXT
             Every override is put back to what it was before the test (an operator's earlier override included;
             a timed one comes back permanent) at the end: on success, on a failed expect, on an error, on Ctrl-C
             and on SIGTERM. NOT on kill -9, a crash or a lost network. A release that fails is retried once on a
             new log-in; if that fails the run ends RELEASE FAILED and prints each point still overridden with what
             its in8 must go back to. Override values are checked before anything is written (a typo in a boolean
             word stops the run). The steps write without --approved-by and without a change-log entry: the
             report is their record; run them only when the user asked for that test.

Output in DIR (default ./commission-<folder>-<time>): points.csv, links.csv, alarms.csv, schedules.csv, steps.csv,
report.html (one page set that prints: A4, a browser's Print or Save as PDF) and with --pdf report.pdf, made by a
Chromium-family browser in headless mode: 'local' (Chrome, Chromium or Edge on this machine), 'workbench' (Edge on
the Workbench machine, through vm.sh), 'auto' (local first). Python standard library only.
"""

import argparse
import csv
import html
import io
import os
import re
import shutil
import signal
import subprocess
import sys
import time

import nchange
import nweb

LINK_TYPES = ('baja:Link', 'baja:ConversionLink')
BAD = ('fault', 'down', 'stale', 'null', 'disabled')
TRUE_WORDS = ('true', 'on', '1', 'active', 'yes')
FALSE_WORDS = ('false', 'off', '0', 'inactive', 'no')


def check_steps(box, steps):
    """Every override checked BEFORE anything is written: a writable point, a known boolean word, a number for a
    numeric point. -> list of problems (empty: fine)."""
    reader, bad = nchange.Reader(box), []
    for s in steps:
        if s['k'] != 'override':
            continue
        try:
            pt = reader.point(s['path'])
        except nweb.BoxError as e:
            bad.append('line %d: %s: %s' % (s['line'], s['path'], e))
            continue
        t, v = pt['type'] or '', s['value'].lower()
        if not pt['writable']:
            bad.append('line %d: %s is a %s, not a writable point' % (s['line'], s['path'], t))
        elif t.endswith('BooleanWritable'):
            if v not in TRUE_WORDS + FALSE_WORDS:
                bad.append('line %d: %s is a boolean: %r is not one of %s' % (s['line'], s['path'], s['value'],
                                                                             ', '.join(TRUE_WORDS + FALSE_WORDS)))
        elif t.endswith('NumericWritable') and nchange.num(nchange.split_value(s['value'])[0]) is None:
            bad.append('line %d: %s is numeric: %r is not a number' % (s['line'], s['path'], s['value']))
    return bad


def parser():
    ap = argparse.ArgumentParser(prog='nweb.py commission', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('folder')
    ap.add_argument('--steps')
    ap.add_argument('--out')
    ap.add_argument('--pdf', choices=('auto', 'local', 'workbench'))
    ap.add_argument('--title')
    ap.add_argument('--by', help='who runs the commissioning (named in the report)')
    ap.add_argument('--depth', type=int, default=8, help='folder levels to load (8)')
    return ap


def words_of(display):
    """'{fault,stale} @ 8' -> (['fault', 'stale'], 8 | 'def' | None)."""
    m = re.search(r'\{([^}]*)\}', display or '')
    w = [x.strip() for x in m.group(1).split(',')] if m else []
    lv = re.search(r'@\s*(\w+)', display or '')
    lvl = None
    if lv:
        lvl = 'def' if lv.group(1) == 'def' else int(lv.group(1)) if lv.group(1).isdigit() else lv.group(1)
    return [x for x in w if x], lvl


class Model:
    def __init__(self, station, box, folder, depth):
        self.st, self.box, self.folder = station, box, '/' + folder.strip('/')
        self.by_h, self.extra = {}, {}
        rows = list(csv.reader(io.StringIO(station.bql(self.folder, 'select slotPath, handle, type from baja:Component').lstrip('\ufeff'))))[1:]
        for r in rows:
            if len(r) >= 3:
                self.by_h[r[1]] = (r[0].replace('slot:', ''), r[2])
        self.tree = box.load(self.folder, depth)
        self.comps = {}                                  # path -> BSON (components with handles)
        self._walk(self.tree, self.folder)

    def _walk(self, b, path):
        self.comps[path] = b
        for c in b.get('s', []):
            if c.get('h') and c.get('t') not in LINK_TYPES:
                self._walk(c, path.rstrip('/') + '/' + c['n'])

    def resolve(self, h):
        """handle -> (path, type), or None when it is not in the station."""
        h = h[2:] if h.startswith('h:') else h
        if h in self.by_h:
            return self.by_h[h]
        if h not in self.extra:
            r = list(csv.reader(io.StringIO(self.st.bql('/', "select slotPath, type from baja:Component where handle = '%s'" % h).lstrip('\ufeff'))))[1:]
            self.extra[h] = (r[0][0].replace('slot:', ''), r[0][1]) if r and r[0] else None
        return self.extra[h]

    def resolve_ord(self, o):
        """A link's source ord: h:<handle> or an absolute slot ord -> (path, type), or None (not in the station)."""
        if o.startswith('h:'):
            return self.resolve(o)
        p = nweb._src_path(o, {})
        if not p:
            return None
        try:
            return p, self.box.load(p).get('t')
        except nweb.BoxError:
            return None

    def out_display(self, path):
        b = self.comps.get(path)
        if b is None:
            try:
                b = self.box.load(path)
            except nweb.BoxError:
                return None
        o = next((c for c in b.get('s', []) if c.get('n') == 'out'), None)
        return o.get('d') if o else None


def points_and_links(m):
    pts, links = [], []
    for path, b in sorted(m.comps.items()):
        out = next((c for c in b.get('s', []) if c.get('n') == 'out'), None)
        lin = [c for c in b.get('s', []) if c.get('t') in LINK_TYPES]
        if out is None and not lin and not b.get('nk'):
            continue
        for c in lin:
            f = {x['n']: x.get('v') for x in c.get('s', [])}
            src = m.resolve_ord(f.get('sourceOrd') or '')
            if src is None:
                state, sdisp = 'DEAD', 'source %s not in the station' % f.get('sourceOrd')
            else:
                sdisp = m.out_display(src[0]) if f.get('sourceSlotName') == 'out' else None
                w, _ = words_of(sdisp)
                state = 'bad' if any(x in BAD for x in w) else 'alive'
            links.append({'dir': 'in', 'path': path, 'slot': f.get('targetSlotName'),
                          'other': (src[0] if src else f.get('sourceOrd')) + '.' + (f.get('sourceSlotName') or ''),
                          'other_type': src[1] if src else '', 'state': state, 'note': sdisp or ''})
        for k in b.get('nk') or []:
            dst = m.resolve(k.get('to') or '')
            links.append({'dir': 'out', 'path': path, 'slot': k.get('ss'),
                          'other': (dst[0] if dst else k.get('to')) + '.' + (k.get('ts') or ''),
                          'other_type': dst[1] if dst else '', 'state': 'alive' if dst else 'DEAD', 'note': ''})
        if out is None:
            continue
        w, lvl = words_of(out.get('d'))
        marks = [x for x in w if x != 'ok']
        if isinstance(lvl, int) and lvl <= 8 and 'overridden' not in marks:
            marks.append('overridden')
        if isinstance(lvl, int) and lvl <= 7:
            marks.append('EMERGENCY LEVEL %d' % lvl)
        mine = [l for l in links if l['path'] == path]
        pts.append({'path': path, 'type': b.get('t'), 'out': out.get('d', ''), 'level': lvl if lvl is not None else '',
                    'marks': marks, 'links_in': sum(1 for l in mine if l['dir'] == 'in'),
                    'links_out': sum(1 for l in mine if l['dir'] == 'out'),
                    'dead': sum(1 for l in mine if l['state'] == 'DEAD'),
                    'bad': sum(1 for l in mine if l['state'] == 'bad' and l['dir'] == 'in')})
    return pts, links


def alarms(m):
    out = []
    for path, b in sorted(m.comps.items()):
        if b.get('t') != 'alarm:AlarmSourceExt' and not (b.get('t') or '').endswith('AlarmExt'):
            continue
        try:
            ext = m.box.load(path, 1)
        except nweb.BoxError:
            ext = b
        s = {c['n']: c for c in ext.get('s', [])}

        def v(n, dflt=''):
            c = s.get(n)
            return (c.get('d') or c.get('v') or dflt) if c else dflt
        alg = s.get('offnormalAlgorithm') or {}
        limits = []
        for c in alg.get('s', []):
            if c.get('nm', 'p') == 'p' and not c.get('h') and c.get('n') not in ('wsAnnotation',):
                limits.append('%s=%s' % (c['n'], c.get('d') or c.get('v')))
        point = path.rsplit('/', 1)[0]
        feed = ''
        pb = m.comps.get(point) or {}
        for c in pb.get('s', []):
            if c.get('t') in LINK_TYPES:
                f = {x['n']: x.get('v') for x in c.get('s', [])}
                src = m.resolve_ord(f.get('sourceOrd') or '')
                if src:
                    feed = '%s [%s]' % (src[0], src[1])
                    fb = m.comps.get(src[0]) or {}          # a delay block in front: its delays are the alarm's
                    d = ['%s %s' % (x['n'], x.get('d') or x.get('v')) for x in fb.get('s', [])
                         if x.get('n') in ('onDelay', 'offDelay') and x.get('nm', 'p') == 'p']
                    if d:
                        feed += ' (%s)' % ', '.join(d)
                    break
        out.append({'ext': path, 'point': point, 'value': m.out_display(point) or '', 'class': v('alarmClass'),
                    'state': v('alarmState', 'normal'), 'algorithm': (alg.get('t') or '').split(':')[-1],
                    'limits': '; '.join(x for x in (', '.join(limits), 'fed by ' + feed if feed else '') if x) or '-',
                    'delay': v('timeDelay', '0'), 'delay_normal': v('timeDelayToNormal', '0'),
                    'enable': v('alarmEnable', 'default (all)'), 'inhibit': v('alarmInhibit', 'false'),
                    'text': v('toOffnormalText')})
    st, _, body = m.st.ord("station:|alarm:|bql:select timestamp, source, alarmClass, sourceState, ackState, "
                          "alarmData.msgText where (ackState = 'unacked' and ackRequired = true or sourceState != 'normal') "
                          "and source like '*slot:%s/*'|view:file:ITableToCsv" % m.folder)
    open_rows = list(csv.reader(io.StringIO(body.decode('utf-8', 'replace').lstrip('\ufeff'))))[1:] if st == 200 else []
    return out, [r for r in open_rows if r], st == 200


def schedules(m, links):
    found = {}

    def look(path, typ, reaches, hops):
        if typ and typ.startswith('schedule:') and typ.endswith('Schedule'):
            found.setdefault(path, {'type': typ, 'reaches': set()})['reaches'].add(reaches)
            return
        if hops <= 0:
            return
        try:
            b = m.comps.get(path) or m.box.load(path)
        except nweb.BoxError:
            return
        for c in b.get('s', []):
            if c.get('t') in LINK_TYPES:
                f = {x['n']: x.get('v') for x in c.get('s', [])}
                src = m.resolve_ord(f.get('sourceOrd') or '')
                if src:
                    look(src[0], src[1], reaches, hops - 1)
    seen = set()
    for l in links:
        if l['dir'] != 'in':
            continue
        p = l['other'].rsplit('.', 1)[0]
        key = (p, l['path'])
        if key in seen:
            continue
        seen.add(key)
        look(p, l['other_type'], l['path'], 3)
    for path, b in m.comps.items():                     # schedules inside the folder
        t = b.get('t') or ''
        if t.startswith('schedule:') and t.endswith(('BooleanSchedule', 'NumericSchedule', 'EnumSchedule', 'StringSchedule')):
            found.setdefault(path, {'type': t, 'reaches': set()})
    out = []
    for path, f in sorted(found.items()):
        try:
            b = m.box.load(path)
        except nweb.BoxError:
            continue
        s = {c['n']: c for c in b.get('s', [])}
        out.append({'path': path, 'type': f['type'], 'out': (s.get('out') or {}).get('d', ''),
                    'source': (s.get('outSource') or {}).get('v', ''),
                    'next_time': (s.get('nextTime') or {}).get('v', ''), 'next_value': (s.get('nextValue') or {}).get('d', ''),
                    'reaches': ', '.join(sorted(f['reaches'])) or '(in the folder)'})
    return out


# ------------------------------------------------------------------------------------------------ test steps
class Released(Exception):
    pass


def parse_steps(path):
    steps = []
    for n, raw in enumerate(open(path, encoding='utf-8'), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        t = line.split()
        k = t[0]
        if k == 'override' and len(t) >= 3:
            steps.append({'k': k, 'path': t[1], 'value': ' '.join(t[2:]), 'line': n})
        elif k == 'release' and len(t) == 2:
            steps.append({'k': k, 'path': t[1], 'line': n})
        elif k == 'wait' and len(t) == 2:
            steps.append({'k': k, 'seconds': float(t[1]), 'line': n})
        elif k == 'expect' and len(t) in (4, 6) and (len(t) == 4 or t[4] == 'within'):
            steps.append({'k': k, 'path': t[1], 'lo': t[2], 'hi': t[3], 'within': float(t[5]) if len(t) == 6 else 0, 'line': n})
        elif k == 'note':
            steps.append({'k': k, 'text': line[4:].strip(), 'line': n})
        else:
            raise SystemExit('ncommission: steps line %d not understood: %s' % (n, line))
    return steps


def run_steps(box, steps, log=print, reopen=None):
    """-> (rows, releases, verdict). Overrides are put back in a finally (also on SIGINT / SIGTERM; not on kill -9). reopen() gives a new
    Box after a fresh log-in: a release whose session is gone is tried once more on it (seen: after a wait of 300 s
    the station had dropped the BOX session and both releases failed with "Could not find Server Session")."""
    cur = {'box': box, 'reader': nchange.Reader(box)}
    held = []                    # [(path, in8 before)] in the order made
    rows, releases = [], []
    verdict = 'pass'

    def value(path):
        cur['reader'].forget(path)
        o = cur['reader'].point(path)['out']
        return o, (o or {}).get('d', '')

    def put_back(path, before, again=True):
        try:
            _put_back(path, before)
        except (nweb.BoxError, OSError) as e:
            if not (again and reopen):
                raise
            log('release of %s failed (%s): new session, once more' % (path, e))
            cur['box'] = reopen()
            cur['reader'] = nchange.Reader(cur['box'])
            _put_back(path, before)

    def _put_back(path, before):
        cur['reader'].forget(path)
        c = {'op': 'invoke', 'comp': path, 'target': 'in8', 'level': 8, 'old': before, 'new': None, 'n': 0}
        inv = nchange.inverse(c)
        inv['new'] = before
        nchange.write_one(cur['box'], cur['reader'], inv)
        rb = cur['reader'].slot(path, 'in8')
        ok = nchange.same(rb, before)
        releases.append({'path': path, 'back_to': nchange.show(before), 'read_back': nchange.show(rb), 'ok': ok})
        log('released %s: in8 back to %s (read back %s) %s' % (path, nchange.show(before), nchange.show(rb), 'ok' if ok else 'DIFFERS'))

    def on_signal(sig, _):
        raise KeyboardInterrupt('Ctrl-C' if sig == signal.SIGINT else 'SIGTERM' if sig == signal.SIGTERM else 'signal %d' % sig)
    old_term = signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)          # also when started in the background (SIGINT ignored there)
    t0 = time.time()
    try:
        for s in steps:
            t = '%5.0f s' % (time.time() - t0)
            if s['k'] == 'note':
                rows.append((t, 'note', '', s['text'], '', ''))
            elif s['k'] == 'wait':
                log('wait %s s' % s['seconds'])
                end = time.time() + s['seconds']
                while time.time() < end:              # keep the BOX session alive: a quiet one is dropped
                    time.sleep(min(20.0, max(0.0, end - time.time())))
                    try:
                        cur['box'].frame([cur['box']._ss('pollchgs')])
                    except (nweb.BoxError, OSError):
                        pass
                rows.append((t, 'wait', '', '%g s' % s['seconds'], '', ''))
            elif s['k'] == 'override':
                pt = cur['reader'].point(s['path'])
                if not pt['writable']:
                    raise nweb.BoxError('%s is not a writable point: cannot override it' % s['path'])
                before = cur['reader'].slot(s['path'], 'in8')
                if s['path'] not in [h for h, _ in held]:
                    held.append((s['path'], before))
                v = s['value'].lower()
                act = 'override'
                if (pt['type'] or '').endswith('BooleanWritable'):
                    act = 'active' if v in TRUE_WORDS else 'inactive'      # the word was checked before the run
                c = {'op': 'invoke', 'path': s['path'], 'comp': s['path'], 'action': act, 'target': 'in8',
                     'send': None if act != 'override' else nchange.split_value(s['value'])[0]}
                nchange.write_one(cur['box'], cur['reader'], c)
                _, d = value(s['path'])
                log('override %s %s -> %s' % (s['path'], s['value'], d))
                rows.append((t, 'override', s['path'], s['value'], d, 'done'))
            elif s['k'] == 'release':
                before = dict(held).get(s['path'])
                if before is None:
                    raise nweb.BoxError('release %s: not overridden by this test' % s['path'])
                put_back(s['path'], before)
                held[:] = [(h, b) for h, b in held if h != s['path']]
                rows.append((t, 'release', s['path'], '', value(s['path'])[1], 'done'))
            elif s['k'] == 'expect':
                end = time.time() + s['within']
                while True:
                    o, d = value(s['path'])
                    x = str((o or {}).get('value'))
                    try:
                        ok = float(s['lo']) <= float(x) <= float(s['hi'])
                    except ValueError:
                        ok = x.lower() in (s['lo'].lower(), s['hi'].lower())
                    if ok or time.time() >= end:
                        break
                    time.sleep(2)
                log('expect %s in %s..%s: %s  %s' % (s['path'], s['lo'], s['hi'], d, 'PASS' if ok else 'FAIL'))
                rows.append((t, 'expect', s['path'], '%s..%s%s' % (s['lo'], s['hi'], ' within %g s' % s['within'] if s['within'] else ''),
                             d, 'PASS' if ok else 'FAIL'))
                if not ok:
                    verdict = 'FAIL'
                    raise Released('expect failed (line %d)' % s['line'])
    except Released as e:
        rows.append(('', 'stop', '', str(e), '', 'FAIL'))
    except KeyboardInterrupt as e:
        verdict = 'INTERRUPTED'
        rows.append(('', 'stop', '', 'interrupted (%s)' % (e or 'Ctrl-C'), '', 'INTERRUPTED'))
    except nweb.BoxError as e:
        verdict = 'ERROR'
        rows.append(('', 'stop', '', 'error: %s' % e, '', 'ERROR'))
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)     # the releases must not be cut short themselves
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        try:
            for path, before in reversed(held):
                try:
                    put_back(path, before)
                except (nweb.BoxError, OSError) as e:
                    releases.append({'path': path, 'back_to': nchange.show(before), 'read_back': 'ERROR %s' % e, 'ok': False})
                    log('RELEASE FAILED %s: %s' % (path, e))
        finally:
            signal.signal(signal.SIGINT, signal.default_int_handler)
            signal.signal(signal.SIGTERM, old_term)
    if any(not r['ok'] for r in releases):
        verdict = 'RELEASE FAILED'
        log('RELEASE FAILED: these overrides of the test are STILL IN THE STATION. Put each back by hand, e.g. with '
            '`nia.sh web invoke <path> auto` where in8 held nothing, or `override <value>` where it held a value:')
        for r in releases:
            if not r['ok']:
                log('  %s   in8 must go back to: %s' % (r['path'], r['back_to']))
    return rows, releases, verdict


# ------------------------------------------------------------------------------------------------ output
def write_csv(path, header, rows):
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


CSS = """
:root{--ink:#1d2228;--mut:#5b6470;--line:#d5dae0;--bad:#b3261e;--badbg:#fbe9e7;--warn:#8a5a00;--warnbg:#fff4d6;--ok:#1e6b38;--okbg:#e6f4ea;--head:#f3f5f7}
body{font:13px/1.4 -apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:var(--ink);background:#fff;margin:24px}
h1{font-size:20px;margin:0 0 4px} h2{font-size:15px;margin:22px 0 6px;border-bottom:2px solid var(--ink);padding-bottom:2px}
.meta{color:var(--mut);margin-bottom:12px} table{border-collapse:collapse;width:100%;margin:4px 0 10px}
th,td{border:1px solid var(--line);padding:3px 6px;text-align:left;vertical-align:top} th{background:var(--head)}
td.n{text-align:right} .bad{background:var(--badbg);color:var(--bad);font-weight:600} .warn{background:var(--warnbg);color:var(--warn)}
.ok{background:var(--okbg);color:var(--ok)} .kpi{display:inline-block;border:1px solid var(--line);padding:6px 12px;margin:0 8px 8px 0;min-width:110px}
.kpi b{display:block;font-size:18px} code{font-size:12px} .small{color:var(--mut);font-size:11px}
@page{size:A4;margin:14mm} @media print{body{margin:0;font-size:10px} h2{break-after:avoid} tr{break-inside:avoid}}
"""


def esc(x):
    return html.escape(str(x))


def report_html(r):
    o = ['<!doctype html><html lang="en"><head><meta charset="utf-8"><title>%s</title><style>%s</style></head><body>'
         % (esc(r['title']), CSS)]
    o.append('<h1>%s</h1><div class="meta">Folder <code>%s</code> &middot; %s &middot; read by station user %s%s</div>'
             % (esc(r['title']), esc(r['folder']), esc(r['when']), esc(r['user']), (' &middot; commissioned by ' + esc(r['by'])) if r['by'] else ''))
    k = r['kpi']
    for label, val, cls in k:
        o.append('<span class="kpi %s">%s<b>%s</b></span>' % (cls, esc(label), esc(val)))
    if r.get('steps') is not None:
        rows, rel, verdict = r['steps']
        o.append('<h2>Functional test: %s</h2><table><tr><th>t</th><th>step</th><th>point</th><th>value / range</th><th>read</th><th>result</th></tr>' % esc(verdict))
        for x in rows:
            cls = 'bad' if x[5] in ('FAIL', 'ERROR', 'INTERRUPTED') else 'ok' if x[5] == 'PASS' else ''
            o.append('<tr>%s</tr>' % ''.join('<td class="%s">%s</td>' % (cls if i == 5 else '', esc(v)) for i, v in enumerate(x)))
        o.append('</table><table><tr><th>override put back</th><th>in8 back to</th><th>read back</th><th></th></tr>')
        for x in rel:
            o.append('<tr><td>%s</td><td>%s</td><td>%s</td><td class="%s">%s</td></tr>' % (esc(x['path']), esc(x['back_to']), esc(x['read_back']),
                                                                                          'ok' if x['ok'] else 'bad', 'ok' if x['ok'] else 'NOT RELEASED'))
        if not rel:
            o.append('<tr><td colspan="4">no override was made</td></tr>')
        o.append('</table>')
    o.append('<h2>Points needing attention</h2>')
    att = [p for p in r['points'] if p['marks'] or p['dead'] or p['bad']]
    if att:
        o.append('<table><tr><th>point</th><th>out</th><th>marked</th><th>links in / out</th><th>dead</th><th>bad source</th></tr>')
        for p in att:
            o.append('<tr><td>%s</td><td>%s</td><td class="%s">%s</td><td class="n">%d / %d</td><td class="n %s">%d</td><td class="n %s">%d</td></tr>' % (
                esc(p['path'][len(r['folder']):] or '/'), esc(p['out']), 'bad' if p['marks'] else '', esc(', '.join(p['marks'])),
                p['links_in'], p['links_out'], 'bad' if p['dead'] else '', p['dead'], 'warn' if p['bad'] else '', p['bad']))
        o.append('</table>')
    else:
        o.append('<p class="ok">None: every point ok, every link alive.</p>')
    dead = [l for l in r['links'] if l['state'] != 'alive']
    if dead:
        o.append('<h2>Links not alive</h2><table><tr><th>point.slot</th><th>dir</th><th>other end</th><th>state</th><th>source now</th></tr>')
        for l in dead:
            o.append('<tr><td>%s.%s</td><td>%s</td><td>%s</td><td class="%s">%s</td><td>%s</td></tr>' % (
                esc(l['path'][len(r['folder']):]), esc(l['slot']), l['dir'], esc(l['other']), 'bad' if l['state'] == 'DEAD' else 'warn',
                esc(l['state']), esc(l['note'])))
        o.append('</table>')
    o.append('<h2>Alarm set-up</h2><table><tr><th>alarm point</th><th>now</th><th>class</th><th>algorithm / limits</th><th>delay to alarm / normal</th><th>state</th><th>text</th></tr>')
    for a in r['alarms']:
        o.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s<br><span class="small">%s</span></td><td>%s / %s</td><td class="%s">%s</td><td>%s</td></tr>' % (
            esc(a['point'][len(r['folder']):]), esc(a['value']), esc(a['class']), esc(a['algorithm']), esc(a['limits']),
            esc(a['delay']), esc(a['delay_normal']), 'ok' if a['state'] == 'normal' else 'bad', esc(a['state']), esc(a['text'])))
    if not r['alarms']:
        o.append('<tr><td colspan="7">no alarm extension in this folder</td></tr>')
    o.append('</table><table><tr><th>open alarm: time</th><th>source</th><th>class</th><th>state</th><th>ack</th><th>text</th></tr>')
    for x in r['open']:
        o.append('<tr>%s</tr>' % ''.join('<td>%s</td>' % esc(v) for v in x[:6]))
    if not r['open']:
        o.append('<tr><td colspan="6">%s</td></tr>' % ('no open alarm' if r['open_ok'] else 'alarm database not readable'))
    o.append('</table><h2>Schedules that drive it</h2><table><tr><th>schedule</th><th>now</th><th>from</th><th>next change</th><th>next value</th><th>reaches</th></tr>')
    for s in r['schedules']:
        o.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="small">%s</td></tr>' % (
            esc(s['path']), esc(s['out']), esc(s['source']), esc(s['next_time'][:16].replace('T', ' ')), esc(s['next_value']), esc(s['reaches'])))
    if not r['schedules']:
        o.append('<tr><td colspan="6">no schedule found within three links</td></tr>')
    o.append('</table><h2>All points</h2><table><tr><th>point</th><th>type</th><th>out</th><th>in / out links</th></tr>')
    for p in r['points']:
        o.append('<tr><td>%s</td><td>%s</td><td class="%s">%s</td><td class="n">%d / %d</td></tr>' % (
            esc(p['path'][len(r['folder']):] or '/'), esc((p['type'] or '').split(':')[-1]), 'bad' if p['marks'] else '', esc(p['out']),
            p['links_in'], p['links_out']))
    o.append('</table><p class="small">Not checked by this report: wiring and sensors in the field (values are what the '
             'station reads), the meaning of a value (is 21 &deg;C right for this room), delays inside logic blocks, '
             'alarm routing to recipients. CSV files beside this report hold the same tables.</p></body></html>')
    return '\n'.join(o)


def find_browser():
    for c in ('google-chrome', 'chromium', 'chromium-browser', 'chrome', 'msedge', 'microsoft-edge'):
        p = shutil.which(c)
        if p:
            return p
    for p in ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
              '/Applications/Chromium.app/Contents/MacOS/Chromium',
              '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
              r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
              r'C:\Program Files\Google\Chrome\Application\chrome.exe'):
        if os.path.exists(p):
            return p
    return None


def pdf_local(html_path, pdf_path):
    b = find_browser()
    if not b:
        return 'no Chrome, Chromium or Edge on this machine'
    r = subprocess.run([b, '--headless', '--disable-gpu', '--no-pdf-header-footer', '--print-to-pdf=' + pdf_path,
                        'file://' + os.path.abspath(html_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    return None if r.returncode == 0 and os.path.exists(pdf_path) else 'the browser did not write the PDF (exit %s)' % r.returncode


def pdf_workbench(html_path, pdf_path):
    vm = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vm.sh')
    work = os.environ.get('NIA_WORK', r'C:\agentwork\niagara')
    wh, wp = work + r'\report.html', work + r'\report.pdf'
    if subprocess.run([vm, 'put', html_path, wh], stdout=subprocess.DEVNULL).returncode:
        return 'vm.sh put failed'
    # as SYSTEM (vm.sh ps over the guest agent) Edge wrote no PDF; in the logged-on user's session (vm.sh ui), with a
    # profile folder of its own, it does
    ps = ("$e = @('C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe','C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe') | ? { Test-Path $_ } | select -First 1\n"
          "if(-not $e){ 'no Edge'; exit 1 }\nRemove-Item '%s' -ErrorAction SilentlyContinue\n"
          "$p = Start-Process -FilePath $e -ArgumentList @('--headless','--disable-gpu','--no-first-run','--user-data-dir=%s',"
          "'--no-pdf-header-footer','--print-to-pdf=%s','file:///%s') -PassThru -Wait\n"
          "if(Test-Path '%s'){ 'pdf written' } else { 'no pdf'; exit 1 }" % (wp, work + r'\edge-profile', wp, wh.replace('\\', '/'), wp))
    r = subprocess.run([vm, 'ui', ps, '120'], capture_output=True, text=True)
    if r.returncode or 'pdf written' not in r.stdout:
        return 'Edge on the Workbench machine did not write the PDF: %s' % (r.stdout + r.stderr).strip()[-200:]
    if subprocess.run([vm, 'get', wp, pdf_path], stdout=subprocess.DEVNULL).returncode or not os.path.exists(pdf_path):
        return 'vm.sh get failed'
    return None


def main(station, host, user, a):
    folder = '/' + a.folder.strip('/')
    steps = parse_steps(a.steps) if a.steps else None
    outdir = a.out or 'commission-%s-%s' % (folder.strip('/').replace('/', '_') or 'station', time.strftime('%Y%m%d-%H%M'))
    os.makedirs(outdir, exist_ok=True)
    box = nweb.Box(station)
    try:
        step_res = None
        if steps is not None:                             # the functional test first, then the snapshot after it
            def reopen():
                station.relogin()
                return nweb.Box(station)
            bad = check_steps(box, steps)
            if bad:
                raise SystemExit('ncommission: the steps were checked before the run and nothing was written:\n  '
                                 + '\n  '.join(bad))
            step_res = run_steps(box, steps, log=lambda m: print(m, flush=True), reopen=reopen)
            box.close()
            box = reopen()                                # the snapshot on a fresh session
        m = Model(station, box, folder, a.depth)
        pts, links = points_and_links(m)
        alm, open_alarms, open_ok = alarms(m)
        sch = schedules(m, links)
    except nweb.BoxError as e:
        raise SystemExit('ncommission: %s' % e)
    finally:
        box.close()
    write_csv(os.path.join(outdir, 'points.csv'), ('path', 'type', 'out', 'level', 'marks', 'links_in', 'links_out', 'dead_links', 'bad_sources'),
              [(p['path'], p['type'], p['out'], p['level'], ';'.join(p['marks']), p['links_in'], p['links_out'], p['dead'], p['bad']) for p in pts])
    write_csv(os.path.join(outdir, 'links.csv'), ('point', 'slot', 'direction', 'other_end', 'other_type', 'state', 'source_now'),
              [(l['path'], l['slot'], l['dir'], l['other'], l['other_type'], l['state'], l['note']) for l in links])
    write_csv(os.path.join(outdir, 'alarms.csv'), ('alarm_point', 'now', 'class', 'algorithm', 'limits', 'delay', 'delay_to_normal', 'enable', 'inhibit', 'state', 'text'),
              [(x['point'], x['value'], x['class'], x['algorithm'], x['limits'], x['delay'], x['delay_normal'], x['enable'], x['inhibit'], x['state'], x['text']) for x in alm])
    write_csv(os.path.join(outdir, 'schedules.csv'), ('schedule', 'type', 'now', 'from', 'next_time', 'next_value', 'reaches'),
              [(s['path'], s['type'], s['out'], s['source'], s['next_time'], s['next_value'], s['reaches']) for s in sch])
    if step_res:
        write_csv(os.path.join(outdir, 'steps.csv'), ('t', 'step', 'point', 'value_or_range', 'read', 'result'), step_res[0]
                  + [('', 'put back', x['path'], x['back_to'], x['read_back'], 'ok' if x['ok'] else 'NOT RELEASED') for x in step_res[1]])
    marked = [p for p in pts if p['marks']]
    dead = [l for l in links if l['state'] == 'DEAD']
    bad = [l for l in links if l['state'] == 'bad']
    in_alarm = [x for x in alm if x['state'] != 'normal']
    kpi = [('points', len(pts), ''), ('marked', len(marked), 'bad' if marked else 'ok'),
           ('links in', sum(1 for l in links if l['dir'] == 'in'), ''), ('dead links', len(dead), 'bad' if dead else 'ok'),
           ('bad sources', len(bad), 'warn' if bad else 'ok'), ('alarm exts', len(alm), ''),
           ('in alarm', len(in_alarm), 'bad' if in_alarm else 'ok'), ('open alarms', len(open_alarms), 'bad' if open_alarms else 'ok'),
           ('schedules', len(sch), '')]
    if step_res:
        kpi.insert(0, ('functional test', step_res[2], 'ok' if step_res[2] == 'pass' else 'bad'))
    r = {'title': a.title or 'Commissioning report %s' % folder, 'folder': folder, 'when': time.strftime('%Y-%m-%d %H:%M'),
         'user': user, 'by': a.by, 'kpi': kpi, 'points': pts, 'links': links, 'alarms': alm, 'open': open_alarms,
         'open_ok': open_ok, 'schedules': sch, 'steps': step_res}
    hp = os.path.join(outdir, 'report.html')
    with open(hp, 'w', encoding='utf-8') as fh:
        fh.write(report_html(r))
    print('  '.join('%s %s' % (k, v) for k, v, _ in kpi))
    print('report: %s  (+ points.csv links.csv alarms.csv schedules.csv%s)' % (hp, ' steps.csv' if step_res else ''))
    if a.pdf:
        pp = os.path.join(outdir, 'report.pdf')
        err = None
        if a.pdf in ('auto', 'local'):
            err = pdf_local(hp, pp)
        if a.pdf == 'workbench' or (a.pdf == 'auto' and err):
            err = pdf_workbench(hp, pp)
        print('pdf: %s' % (pp if not err else 'not made: ' + err))
    if step_res and step_res[2] != 'pass':
        raise SystemExit(1)
