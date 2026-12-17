#!/usr/bin/env python3
"""nchange.py - changes to a RUNNING station as a list first: propose, apply after a yes, undo from the log.

Reached through nweb.py (same log-in options, password on stdin or --password-env), e.g.
  nia.sh web change propose ...     or     nweb.py --password-env PW change propose ...

  change propose [OP] [--file F] [--bql BASE QUERY] [--why TEXT] [--asked-by WHO] [--request TEXT]
                 [--level-reason TEXT] [--out FILE]
      READS the current value of every target, prints one list (path, level written, old, new, flags, why) and
      saves it as a proposal file (JSON). Writes nothing.
      OP:  set PATH/SLOT VALUE          a property (a status value's number: .../fallback 21)
           invoke PATH ACTION [VALUE]   an action (set, override, auto, emergencyOverride, active, ...)
      --file: one OP per line, then '| why' and optionally '| level: reason';  # comments.
      --bql BASE QUERY: the query lists components (its first column a slot path); the OP is made once per row,
           '{}' in its PATH stands for the row's path (bulk change: all rooms, all pumps ...).
      VALUE may carry a unit (23.5C, 23.5 °C, 74F, 40%): checked against the point's unit, sent as the number.
      Flags: outside the facets' min / max, a unit that does not match, a number implausible for the unit, a
      large step, no effect now (a higher level holds the point), priority level 1-7, no undo possible.
  change apply PROPOSAL --approved-by WHO [--force]
      writes exactly that list: checks the file is unchanged since it was made (digest), the station is the one it
      was made on, and every old value is still the current one (else nothing is written; --force writes anyway);
      reads every value back; appends one line per change to the change log. Without --approved-by: prints the
      list and writes nothing.
  change undo ID --approved-by WHO [--force]
      puts the old values back: ID is a run (every change of one apply, last first) or one entry. Refuses when the
      value was changed again since (--force: undo anyway), when the entry is undone already (--again: once more),
      and when it writes level 1-7 again without --level-reason. Logged as well.
  change log [N] [--run ID]
      the last N entries (20) of the change log.

Priority levels (measured, Niagara 4.15, writable points): the action 'set' writes `fallback` (level 'def', the
lowest: every linked or overridden input wins over it); 'override' / 'active' / 'inactive' write in8, 'auto'
releases in8; 'emergencyOverride' / 'emergencyActive' / 'emergencyInactive' write in1, 'emergencyAuto' releases
it. A change that writes in1..in7 (the emergency levels, BACnet 1-7) is refused by apply unless the proposal gives
a reason for it (--level-reason, or '| level: reason' in a file line); so is an action on a writable point whose
level is not known (not in the list above), and a set inside a priority input (/P/in1/value: set /P/in1 whole).

Change log: --log FILE (before or after the verb), or NIA_CHANGE_LOG, or <NIA_HOME>/changes.jsonl (NIA_HOME: ~/.niagara). One JSON object per
line; never edited, only appended. Proposals: --out, or <NIA_HOME>/proposals/<id>.json.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time

import nweb

# action -> (input slot it writes, priority level, release?)  measured on 4.15 for numeric writables
ACTIONS = {'set': ('fallback', 17, False),
           'override': ('in8', 8, False), 'active': ('in8', 8, False), 'inactive': ('in8', 8, False),
           'auto': ('in8', 8, True),
           'emergencyOverride': ('in1', 1, False), 'emergencyActive': ('in1', 1, False),
           'emergencyInactive': ('in1', 1, False), 'emergencyAuto': ('in1', 1, True)}
FIXED = {'active': 'true', 'inactive': 'false', 'emergencyActive': 'true', 'emergencyInactive': 'false'}
LEVEL_TEXT = {17: 'fallback (def)', 8: 'in8 (override)', 1: 'in1 (EMERGENCY)'}
STATUS_BITS = ((0x01, 'disabled'), (0x02, 'fault'), (0x04, 'down'), (0x08, 'alarm'), (0x10, 'stale'),
               (0x20, 'overridden'), (0x40, 'null'), (0x80, 'unackedAlarm'))
UNIT_WORDS = {'c': 'celsius', '°c': 'celsius', 'degc': 'celsius', 'f': 'fahrenheit', '°f': 'fahrenheit',
              'degf': 'fahrenheit', '%': 'percent', 'pa': 'pascal', 'ppm': 'parts per million', 'k': 'kelvin'}
PLAUSIBLE = {'celsius': (-40, 60), 'fahrenheit': (-40, 140), 'percent': (0, 100)}


def nia_home():
    return os.environ.get('NIA_HOME') or os.path.join(os.path.expanduser('~'), '.niagara')


def status_words(v):
    """'0;activeLevel=e:17@...' / '40' -> (['null'], 17)."""
    v = v or '0'
    bits = int(v.split(';', 1)[0] or '0', 16)
    m = re.search(r'activeLevel=e:(\d+)', v)
    return [w for b, w in STATUS_BITS if bits & b], int(m.group(1)) if m else None


def parse_facets(v):
    out = {}
    for part in (v or '').split('|'):
        if '=' not in part:
            continue
        k, tv = part.split('=', 1)
        t, _, val = tv.partition(':')
        if k == 'units' and t == 'u':
            f = val.split(';')
            out['unit'], out['symbol'] = f[0], f[1] if len(f) > 1 else ''
        elif k in ('min', 'max') and t == 'd':
            try:
                x = float(val.replace('Infinity', 'inf'))
                if x not in (float('inf'), float('-inf')):
                    out[k] = x
            except ValueError:
                pass
        elif k in ('trueText', 'falseText'):
            out[k] = val
    return out


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def split_value(text):
    """'23.5 °C' -> ('23.5', '°C'); 'true' -> ('true', '')."""
    m = re.match(r'^\s*([-+]?\d+(?:\.\d+)?)\s*([^\d\s].*?)?\s*$', str(text))
    if m:
        return m.group(1), (m.group(2) or '')
    return str(text).strip(), ''


class Reader:
    """Current values through BOX: a point's inputs, out, facets; any property."""

    def __init__(self, box):
        self.box = box
        self.cache = {}

    def comp(self, path):
        if path not in self.cache:
            self.cache[path] = self.box.load(path)
        return self.cache[path]

    def forget(self, path):
        self.cache.pop(path, None)

    @staticmethod
    def sv(c):
        """A status value slot (BSON) -> {'value', 'status' [words], 'level', 'd'}; a plain slot -> value only."""
        if c is None:
            return {'value': None, 'status': ['null'], 'd': '- {null}'}
        if 's' in c and c.get('t', '').startswith('baja:Status'):
            kids = {k['n']: k.get('v') for k in c.get('s', [])}
            words, lvl = status_words(kids.get('status'))
            r = {'value': kids.get('value'), 'status': words or ['ok'], 'd': c.get('d', '')}
            if lvl is not None:
                r['level'] = lvl
            return r
        return {'value': c.get('v'), 'd': c.get('d', c.get('v'))}

    def slot(self, comp_path, name):
        if '/' in name:                                  # a slot inside a struct: walk the loaded slots
            node = self.comp(comp_path)
            for part in name.split('/'):
                node = next((c for c in node.get('s', []) if c.get('n') == part), None)
                if node is None:
                    return {'value': None, 'd': '(default)'}
            return self.sv(node)
        b = self.comp(comp_path)
        for c in b.get('s', []):
            if c.get('n') == name:
                return self.sv(c)
        for c in self.box.contract(b.get('t')) if b.get('t') else ():      # at its default: not in the load
            if c.get('n') == name and c.get('st') == 'p':
                v = c.get('v') or {}
                if (v.get('t') or '').startswith('baja:Status'):
                    return {'value': None, 'status': ['null'], 'd': '- {null}'}
                return {'value': v.get('v'), 'd': v.get('v')}
        raise nweb.BoxError('%s has no slot %s' % (comp_path, name))

    def point(self, path):
        b = self.comp(path)
        slots = {c.get('n'): c for c in b.get('s', [])}
        return {'type': b.get('t'), 'facets': parse_facets((slots.get('facets') or {}).get('v')),
                'out': self.sv(slots.get('out')) if 'out' in slots else None,
                'writable': 'in8' in slots or (b.get('t') or '').endswith('Writable')}


def show(sv):
    if sv is None:
        return '-'
    if 'status' not in sv:
        return str(sv.get('value'))
    if 'null' in sv['status']:
        return 'null'
    s = str(sv.get('value'))
    extra = [w for w in sv['status'] if w != 'ok']
    return s + (' {%s}' % ','.join(extra) if extra else '')


def same(a, b):
    """Two status values (or plain values) equal for the purpose of drift and read-back."""
    an, bn = 'null' in (a.get('status') or []), 'null' in (b.get('status') or [])
    if an or bn:
        return an == bn
    x, y = num(a.get('value')), num(b.get('value'))
    if x is not None and y is not None:
        return abs(x - y) <= 1e-6 * max(1.0, abs(x), abs(y))
    return str(a.get('value')).lower() == str(b.get('value')).lower()


# ---------------------------------------------------------------------------------------------- propose
def parse_op(tokens):
    if not tokens:
        raise SystemExit('nchange: an OP is needed: set PATH/SLOT VALUE | invoke PATH ACTION [VALUE]')
    op = tokens[0]
    if op == 'set' and len(tokens) >= 3:                     # '23.5 °C': the unit may stand apart
        return {'op': 'set', 'path': tokens[1], 'value': ' '.join(tokens[2:])}
    if op == 'invoke' and len(tokens) >= 3:
        return {'op': 'invoke', 'path': tokens[1], 'action': tokens[2],
                'value': ' '.join(tokens[3:]) if len(tokens) > 3 else None}
    raise SystemExit('nchange: not an OP: %s  (set PATH/SLOT VALUE | invoke PATH ACTION [VALUE])' % ' '.join(tokens))


def parse_file(path):
    out = []
    for raw in open(path, encoding='utf-8'):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        parts = [p.strip() for p in line.split('|')]
        c = parse_op(parts[0].split())
        c['why'] = parts[1] if len(parts) > 1 else ''
        for p in parts[2:]:
            if p.lower().startswith('level:'):
                c['level_reason'] = p.split(':', 1)[1].strip()
        out.append(c)
    return out


def target_of(reader, c):
    """-> (component path, slot name, level number or None, release?, level unknown?) for a change.
    The component is found in the station (not guessed from the path), so /P/in1 and a deeper /P/in1/value both
    name the input in1 of the point /P. On a writable point: inN is level N, fallback level 17 (def); a sub-slot of
    an input or of the fallback is refused (write the whole slot); any other property is configuration, no level.
    An action on a writable point that is not in ACTIONS: level unknown, apply needs a reason as for 1-7."""
    if c['op'] == 'set':
        _, comp, _, rest = reader.box.walk(c['path'])
        names = [n for n, _ in rest]
        if not names:
            raise SystemExit('nchange: %s is a component: name the slot to set' % c['path'])
        lvl = None
        if reader.point(comp)['writable']:
            m = re.match(r'^in(\d+)$', names[0])
            lvl = int(m.group(1)) if m else (17 if names[0] == 'fallback' else None)
            if lvl is not None and len(names) > 1:
                raise SystemExit('nchange: %s writes inside the priority input %s: set %s/%s as a whole (value and '
                                 'status together)' % (c['path'], names[0], comp, names[0]))
        return comp, '/'.join(names), lvl, str(c['value']).lower() == 'null', False
    if reader.point(c['path'])['writable']:
        if c['action'] in ACTIONS:
            slot, lvl, rel = ACTIONS[c['action']]
            return c['path'], slot, lvl, rel, False
        return c['path'], None, None, False, True
    return c['path'], None, None, False, False


def check(reader, c):
    """Fill old value, level, facets and flags of one change."""
    comp, slot, lvl, release, unknown = target_of(reader, c)
    c.update(comp=comp, target=slot, level=lvl, level_unknown=unknown, flags=[])
    pt = reader.point(comp)
    f = pt['facets']
    c['unit'] = f.get('symbol') or f.get('unit') or ''
    c['out_before'] = show(pt['out']) + ('' if not pt['out'] or pt['out'].get('level') is None
                                        else ' @%s' % ('def' if pt['out']['level'] == 17 else pt['out']['level']))
    c['old'] = reader.slot(comp, slot) if slot else None
    if slot is None:
        c['flags'].append('no undo: the action keeps no value to put back')
    if c['op'] == 'invoke' and c['action'] in FIXED:
        c['value'] = FIXED[c['action']]
    if release:
        c['new'] = {'value': None, 'status': ['null']}
    else:
        number, unit = split_value(c.get('value'))
        c['send'] = number
        c['new'] = {'value': number, 'status': ['ok']} if c.get('value') is not None else None
        x = num(number)
        if unit:
            u = unit.lower()
            known = (f.get('symbol', '').lower(), f.get('unit', '').lower())
            if u not in known and UNIT_WORDS.get(u) not in known:
                c['flags'].append('UNIT: value given in %s, the point is in %s' % (unit, c['unit'] or 'no unit'))
        if x is not None:
            if 'min' in f and x < f['min'] or 'max' in f and x > f['max']:
                c['flags'].append('OUT OF RANGE: %s outside %s..%s %s' % (number, f.get('min', '-inf'), f.get('max', 'inf'), c['unit']))
            elif 'min' not in f and 'max' not in f and slot in ('fallback',) + tuple('in%d' % i for i in range(1, 17)):
                c['flags'].append('no min/max in the facets: range not checked')
            lo_hi = PLAUSIBLE.get(f.get('unit'))
            if lo_hi and not lo_hi[0] <= x <= lo_hi[1]:
                c['flags'].append('IMPLAUSIBLE for %s: %s' % (c['unit'], number))
            old = num((c['old'] or {}).get('value')) if c['old'] and 'null' not in c['old'].get('status', []) else None
            if old is not None and not any(x.startswith('OUT OF RANGE') for x in c['flags']) and 'min' in f and 'max' in f and f['max'] > f['min'] \
                    and abs(x - old) > 0.25 * (f['max'] - f['min']):
                c['flags'].append('large step: %s -> %s (over a quarter of the range)' % (old, number))
    if unknown:
        c['flags'].append('LEVEL UNKNOWN: action %s of a writable point is not in the measured list; apply refuses it '
                          'without a reason%s' % (c['action'], ' (reason: %s)' % c['level_reason'] if c.get('level_reason') else ''))
    if lvl is not None and lvl <= 7:
        c['flags'].append('PRIORITY %d: emergency level%s' % (lvl, ' (reason: %s)' % c['level_reason']
                                                             if c.get('level_reason') else ', apply refuses it without a reason'))
    act = (pt['out'] or {}).get('level')
    if lvl is not None and act is not None and act < lvl and act != 17:
        c['flags'].append('no effect now: the point is held at level %s, this writes level %s' % (act, 'def' if lvl == 17 else lvl))
    return c


def table(rows, cols):
    w = [max(len(h), *(len(str(r[i])) for r in rows)) if rows else len(h) for i, h in enumerate(cols)]
    w[-1] = 0
    lines = ['  '.join(h.ljust(w[i]) for i, h in enumerate(cols)).rstrip()]
    lines += ['  '.join(str(v).ljust(w[i]) for i, v in enumerate(r)).rstrip() for r in rows]
    return '\n'.join(lines)


def what(c):
    if c['op'] == 'set':
        return 'set ' + (c.get('target') or '')
    return c['action'] + ('' if c.get('value') is None or c['action'] in FIXED else ' ' + str(c.get('send', c['value'])))


def print_proposal(p, out=sys.stdout, footer='nothing written.'):
    out.write('proposal %s   asked by %s   %s\n' % (p['id'], p.get('asked_by') or '?', p.get('made')))
    if p.get('request'):
        out.write('request: %s\n' % p['request'])
    rows = []
    for c in p['changes']:
        rows.append((c['n'], c['comp'], what(c), LEVEL_TEXT.get(c['level'], c['target'] or 'action'),
                     show(c['old']) if c['old'] else '-', show(c['new']) if c.get('new') else '-',
                     c['unit'], c.get('why') or ''))
    out.write(table(rows, ('#', 'path', 'change', 'level', 'old', 'new', 'unit', 'why')) + '\n')
    nf = 0
    for c in p['changes']:
        for f in c['flags']:
            out.write('  ! #%d %s\n' % (c['n'], f))
            nf += 1
    out.write('%d change(s), %d flag(s); %s  digest %s\n' % (len(p['changes']), nf, footer, p['digest'][:12]))


def digest(p):
    # everything that reaches the change log: an edit by accident or by an agent shows; it is NOT a signature
    core = {k: p.get(k) for k in ('id', 'station', 'made', 'asked_by', 'request', 'changes')}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()


def propose(station, box, host, a):
    changes = []
    if a.file:
        changes += parse_file(a.file)
    if a.op:
        c = parse_op(a.op)
        if a.bql:
            if '{}' not in c['path']:
                raise SystemExit('nchange: with --bql the PATH needs {} (each row\'s path goes there)')
            import csv
            import io
            rows = list(csv.reader(io.StringIO(station.bql(a.bql[0], a.bql[1]).lstrip('﻿'))))[1:]
            paths = [r[0].replace('slot:', '') for r in rows if r]
            if not paths:
                raise SystemExit('nchange: the query found nothing: %s' % a.bql[1])
            for pth in paths:
                changes.append(dict(c, path=c['path'].replace('{}', pth)))
        else:
            changes.append(c)
    if not changes:
        raise SystemExit('nchange propose: nothing to propose (an OP, --file or --bql with an OP)')
    reader = Reader(box)
    for i, c in enumerate(changes, 1):
        c['n'] = i
        if a.why and not c.get('why'):
            c['why'] = a.why
        if a.level_reason and not c.get('level_reason'):
            c['level_reason'] = a.level_reason
        if not c.get('why'):
            raise SystemExit('nchange propose: change %d has no reason (--why, or "| why" in the file)' % i)
        check(reader, c)
    pid = 'P' + time.strftime('%Y%m%d-%H%M%S')
    p = {'kind': 'niagara-change-proposal', 'version': 1, 'id': pid, 'station': host,
         'made': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'asked_by': a.asked_by, 'request': a.request,
         'changes': changes}
    p['digest'] = digest(p)
    path = a.out or os.path.join(nia_home(), 'proposals', pid + '.json')
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(p, fh, indent=1, ensure_ascii=False)
    print_proposal(p)
    print('saved: %s' % path)
    print('next: show this list to the person who asked; on their yes: change apply %s --approved-by <name>' % path)


# ---------------------------------------------------------------------------------------------- write, log
def log_path(a):
    return a.log or os.environ.get('NIA_CHANGE_LOG') or os.path.join(nia_home(), 'changes.jsonl')


def read_log(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as fh:
        return [json.loads(x) for x in fh if x.strip()]


def append_log(path, entry):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + '\n')


def write_one(box, reader, c):
    """Do one change; -> read-back value."""
    if c['op'] == 'set':
        box.set(c['path'], 'null' if c['new'] and 'null' in c['new']['status'] else c['send'])
    else:
        v = None if c['action'] in FIXED or c['action'] in ('auto', 'emergencyAuto') else c.get('send')
        h = box.handle(c['path'])
        d = box.call('getActionParameterDefault', {'h': h, 'a': c['action']})
        if v is None and d is not None:          # active / inactive take an override argument: its default (permanent)
            box.call('invokeAction', {'h': h, 'a': c['action'], 'b': nweb.strip(d)})
        else:
            box.invoke(c['path'], c['action'], v)
    reader.forget(c['comp'])
    if c['target']:
        return reader.slot(c['comp'], c['target'])
    return None


def inverse(c):
    """The change that puts c['old'] back."""
    old, comp, t = c['old'], c['comp'], c['target']
    if t is None:
        return None
    isnull = 'null' in (old.get('status') or [])
    base = {'comp': comp, 'target': t, 'level': c['level'], 'level_unknown': c.get('level_unknown'), 'old': c['new'], 'new': old, 'unit': c.get('unit', ''),
            'flags': [], 'why': 'undo of %s' % c.get('id', '#%s' % c['n'])}
    if t in ('in8', 'in1') and c['op'] == 'invoke':
        emerg = t == 'in1'
        if isnull:
            return dict(base, op='invoke', path=comp, action='emergencyAuto' if emerg else 'auto', value=None)
        v = str(old.get('value'))
        if v.lower() in ('true', 'false'):
            act = ('emergencyActive' if emerg else 'active') if v.lower() == 'true' else ('emergencyInactive' if emerg else 'inactive')
            return dict(base, op='invoke', path=comp, action=act, value=None)
        return dict(base, op='invoke', path=comp, action='emergencyOverride' if emerg else 'override', value=v, send=v)
    return dict(base, op='set', path=comp.rstrip('/') + '/' + t, value='null' if isnull else old.get('value'),
                send=None if isnull else old.get('value'))


def run_writes(box, station_user, host, changes, meta, logf, kind):
    """Write each change, read it back, log it. Stops at the first refusal (what was done stays logged)."""
    reader = Reader(box)
    run = 'R' + time.strftime('%Y%m%d-%H%M%S')
    rows, ok_all, written = [], True, 0
    for i, c in enumerate(changes, 1):
        eid = '%s-%02d' % (run, i)
        entry = dict(meta, id=eid, run=run, kind=kind, station=host, user=station_user,
                     when=time.strftime('%Y-%m-%dT%H:%M:%S%z'), path=c['comp'], op=c['op'],
                     change=what(c), target=c['target'], level=c['level'], level_unknown=c.get('level_unknown'),
                     level_reason=c.get('level_reason'), old=c['old'], new=c.get('new'),
                     why=c.get('why', ''), undoes=c.get('undoes'))
        try:
            rb = write_one(box, reader, c)
        except nweb.BoxError as e:
            if re.search(r'too (high|low)', str(e)):
                e = nweb.BoxError('%s (the value is outside the point\'s facets: the station refuses it; change the '
                                  'facets first or write another value through a new proposal)' % e)
            entry.update(readback=None, ok=False, error=str(e))
            append_log(logf, entry)
            rows.append((eid, c['comp'], what(c), show(c['old']), show(c.get('new')), '-', 'REFUSED: %s' % e))
            ok_all = False
            break
        good = rb is None or c.get('new') is None or same(rb, c['new'])
        entry.update(readback=rb, ok=good)
        append_log(logf, entry)
        ok_all &= good
        written += 1
        o = reader.point(c['comp'])['out']
        outd = (show(o) + ('' if o.get('level') is None else ' @%s' % ('def' if o['level'] == 17 else o['level']))) if o else '-'
        rows.append((eid, c['comp'], what(c), show(c['old']), show(rb) if rb else '-', outd, 'ok' if good else 'READ-BACK DIFFERS'))
    print(table(rows, ('entry', 'path', 'change', 'before', 'read back', 'out now', 'result')))
    print('run %s: %d of %d change(s) written%s; log %s' % (run, written, len(changes), '' if ok_all else ', NOT ALL OK', logf))
    if written:
        print('undo: change undo %s --approved-by <name>' % run)
    return ok_all


def drift(box, changes, key_old='old'):
    reader = Reader(box)
    bad = []
    for c in changes:
        if not c.get('target'):
            continue
        now = reader.slot(c['comp'], c['target'])
        if not same(now, c[key_old]):
            bad.append((c.get('id') or c['n'], c['comp'] + '/' + c['target'], show(c[key_old]), show(now)))
    return bad


def needs_reason(c):
    return c.get('level_unknown') or (c.get('level') is not None and c['level'] <= 7)


def apply_proposal(box, user, host, a):
    try:
        p = json.load(open(a.proposal, encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise SystemExit('nchange apply: cannot read the proposal %s: %s' % (a.proposal, e))
    if p.get('kind') != 'niagara-change-proposal':
        raise SystemExit('nchange apply: %s is not a proposal file' % a.proposal)
    if digest(p) != p.get('digest'):
        raise SystemExit('nchange apply: the proposal was edited after it was made (digest differs): propose again')
    if p.get('station') != host:
        raise SystemExit('nchange apply: the proposal was made on %s, this is %s: nothing written' % (p.get('station'), host))
    print_proposal(p, footer='the list to apply.')
    no_reason = [c['n'] for c in p['changes'] if needs_reason(c) and not c.get('level_reason')]
    if no_reason:
        raise SystemExit('nchange apply: change(s) %s write priority level 1-7, or a level that cannot be told, without '
                         'a reason: nothing written (propose again with --level-reason, if the person who approves '
                         'wants that level)' % no_reason)
    if not a.approved_by:
        raise SystemExit('nchange apply: nothing written. Show the list above; on a yes give --approved-by <name>')
    moved = drift(box, p['changes'])
    if moved:
        print(table(moved, ('#', 'slot', 'old in proposal', 'now')))
        if not a.force:
            raise SystemExit('nchange apply: %d value(s) changed since the proposal: nothing written (propose again, '
                             'or --force)' % len(moved))
        print('--force: writing although they changed')
    meta = {'proposal': p['id'], 'digest': p['digest'], 'asked_by': p.get('asked_by'), 'approved_by': a.approved_by,
            'request': p.get('request')}
    return run_writes(box, user, host, p['changes'], meta, log_path(a), 'apply')


def undo(box, user, host, a):
    logf = log_path(a)
    entries = read_log(logf)
    pick = [e for e in entries if (e['id'] == a.id or e['run'] == a.id) and not e.get('error')]   # written ones
    if not pick:
        raise SystemExit('nchange undo: no written entry %s in %s' % (a.id, logf))
    if any(e['station'] != host for e in pick):
        raise SystemExit('nchange undo: %s was written on another station: nothing written' % a.id)
    done = {e.get('undoes') for e in entries if e.get('kind') == 'undo' and e.get('ok')}
    again = [e['id'] for e in pick if e['id'] in done]
    if again and not a.again:
        raise SystemExit('nchange undo: already undone: %s (--again to write the old values once more)' % again)
    changes = []
    for e in reversed(pick):
        c = {'n': len(changes) + 1, 'comp': e['path'], 'target': e['target'], 'level': e['level'], 'op': e['op'],
             'level_unknown': e.get('level_unknown'),
             'old': e['old'], 'new': e['readback'] or e['new'], 'id': e['id'], 'action': (e['change'] or '').split()[0]}
        inv = inverse(c)
        if inv is None:
            print('no undo for %s (%s): the action keeps no value' % (e['id'], e['change']))
            continue
        inv.update(n=c['n'], undoes=e['id'], id=e['id'])
        changes.append(inv)
    for c in changes:
        print('%-20s %-34s %-22s now %-10s back to %s%s' % (c['undoes'], c['comp'], what(c), show(c['old']), show(c['new']),
              '   ! writes EMERGENCY LEVEL %d again' % c['level'] if needs_reason(c) and c.get('level') else ''))
    reader = Reader(box)
    for c in changes:                                  # the station refuses a value outside the facets (measured)
        f = reader.point(c['comp'])['facets']
        x = num((c['new'] or {}).get('value')) if 'null' not in (c['new'] or {}).get('status', []) else None
        if x is not None and ('min' in f and x < f['min'] or 'max' in f and x > f['max']):
            print('  ! %s: the old value %s is outside the point\'s range now (%s..%s): the station will refuse it'
                  % (c['undoes'], x, f.get('min', '-inf'), f.get('max', 'inf')))
    emerg = [c['undoes'] for c in changes if needs_reason(c)]
    if emerg and not a.level_reason:
        raise SystemExit('nchange undo: %s write(s) priority level 1-7 again: nothing written (give --level-reason, '
                         'if the person who approves wants that level restored)' % emerg)
    for c in changes:
        if needs_reason(c):
            c['level_reason'] = a.level_reason
    if not a.approved_by:
        raise SystemExit('nchange undo: nothing written. Show the list above; on a yes give --approved-by <name>')
    moved = drift(box, changes)
    if moved:
        print(table(moved, ('entry', 'slot', 'value after the change', 'now')))
        if not a.force:
            raise SystemExit('nchange undo: changed again since: nothing written (--force to undo anyway)')
    meta = {'proposal': pick[0].get('proposal'), 'asked_by': pick[0].get('asked_by'), 'approved_by': a.approved_by,
            'request': 'undo of %s' % a.id}
    return run_writes(box, user, host, changes, meta, logf, 'undo')


def show_log(a):
    entries = read_log(log_path(a))
    if a.run:
        entries = [e for e in entries if e['run'] == a.run]
    entries = entries[-a.n:]
    rows = [(e['id'], e['when'][:19], e.get('kind', ''), e.get('asked_by') or '', e.get('approved_by') or '', e['path'], e['change'],
             show(e['old']) if e.get('old') else '-', show(e['readback']) if e.get('readback') else '-',
             'ok' if e.get('ok') else ('ERROR ' + e.get('error', '') if e.get('error') else 'DIFFERS'))
            for e in entries]
    print(table(rows, ('entry', 'when', 'kind', 'asked by', 'approved by', 'path', 'change', 'old', 'read back', 'result')))


def parser():
    ap = argparse.ArgumentParser(prog='nweb.py change', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--log')
    sub = ap.add_subparsers(dest='verb', required=True)
    _add = sub.add_parser

    def add_parser(name):                                # --log before or after the verb
        q = _add(name)
        q.add_argument('--log', default=argparse.SUPPRESS)
        return q
    sub.add_parser = add_parser
    p = sub.add_parser('propose')
    p.add_argument('op', nargs='*')
    p.add_argument('--file')
    p.add_argument('--bql', nargs=2, metavar=('BASE', 'QUERY'))
    p.add_argument('--why')
    p.add_argument('--level-reason')
    p.add_argument('--asked-by')
    p.add_argument('--request')
    p.add_argument('--out')
    p = sub.add_parser('apply')
    p.add_argument('proposal')
    p.add_argument('--approved-by')
    p.add_argument('--force', action='store_true')
    p = sub.add_parser('undo')
    p.add_argument('id')
    p.add_argument('--approved-by')
    p.add_argument('--force', action='store_true', help='undo although the value changed again since')
    p.add_argument('--again', action='store_true', help='undo an entry that was undone already')
    p.add_argument('--level-reason')
    p = sub.add_parser('log')
    p.add_argument('n', nargs='?', type=int, default=20)
    p.add_argument('--run')
    return ap


def needs_station(argv):
    a = parser().parse_args(argv)
    return a.verb != 'log', a


def main(station, host, user, a):
    if a.verb == 'log':
        return show_log(a)
    box = nweb.Box(station)
    try:
        if a.verb == 'propose':
            propose(station, box, host, a)
        elif a.verb == 'apply':
            if not apply_proposal(box, user, host, a):
                raise SystemExit(1)
        elif a.verb == 'undo':
            if not undo(box, user, host, a):
                raise SystemExit(1)
    except nweb.BoxError as e:
        raise SystemExit('nchange %s: %s' % (a.verb, e))
    finally:
        box.close()
