#!/usr/bin/env python3
"""npxclick.py - click every button of a Px page in a real browser and check on the station that each acted.

  W="<nweb command>" NIA_PW_ENV=<variable with the password> NIA_STATION_HOST=<host> \\
    npxclick.py PAGE.px BASE VIEW_ORD [--only TEXT,TEXT] [--skip TEXT,TEXT] [--no-restore] [--out FILE]

PAGE.px    the page as generated (it lists the buttons: text, binding, ord, argument, in document order)
BASE       slot path of the component the view is on (relative ords resolve against it), e.g. /ChillerPlant/P01
VIEW_ORD   what the browser opens, e.g. 'station:|slot:/ChillerPlant/P01|view:Faceplate'

For each ImageButton with an ActionBinding or an IncrementSetPointBinding: read the target point's fallback, click
the button in headless Chrome (nclick.mjs, one session), read the station's audit: the button passes when a new line
says the action was invoked on that point (with the button's argument, or the old value plus the increment). Then the
old value is written back (`set`), unless --no-restore. A button that opens a confirm dialog (an action without
argument) is answered with Ok. Buttons that open a view (hyperlink, pop-up) are not clicked. Exit 0 when every
clicked button passed. Every click is a real write on the station: run it on a plant that may take it.
"""
import re, json
import os
import shlex
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
W = shlex.split(os.environ.get('W', '%s web --password-env %s' % (os.path.join(HERE, 'nia.sh'),
                                                                  os.environ.get('NIA_PW_ENV', 'NIA_STATION_PW'))))


def web(*args):
    r = subprocess.run(W + [str(a) for a in args], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def buttons(px):
    out = []
    root = ET.parse(px).getroot()
    for b in root.iter('ImageButton'):
        text = b.get('text') or ''
        for k in b:
            if k.tag == 'ActionBinding':
                arg = k.get('actionArg')
                typed = k.find("*[@name='actionArg']")
                if typed is not None:
                    arg = typed.get('value')
                out.append({'text': text, 'kind': 'action', 'ord': k.get('ord'), 'arg': arg})
            elif k.tag == 'IncrementSetPointBinding':
                out.append({'text': text, 'kind': 'inc', 'ord': k.get('ord'), 'inc': float(k.get('increment'))})
    seen = {}
    for b in out:
        b['nth'] = seen.get(b['text'], 0)
        seen[b['text']] = b['nth'] + 1
    return out


def target(base, ordv, kind):
    o = ordv
    if o.startswith('station:|slot:'):
        path = o[len('station:|slot:'):]
    elif o.startswith('slot:'):
        path = base.rstrip('/') + '/' + o[len('slot:'):]
    else:
        raise ValueError('ord not handled: ' + o)
    path = path.replace('|slot:', '/')
    if kind == 'action':
        point, action = path.rsplit('/', 1)
    else:
        point, action = path, 'set'
    return point, action


def fallback(point):
    """The point's fallback as the station holds it ("true", "61.0"; a boolean's facet text is not taken), None if not read."""
    parent, name = point.rsplit('/', 1)
    rc, out = web('bql', parent or '/', "select slotPath, fallback.value from control:ControlPoint where name = '%s'" % name)
    for line in out.splitlines():
        f = line.lstrip('\ufeff').split(',')
        if len(f) >= 2 and f[0] == 'slot:' + point:
            v = f[1].strip()
            return None if v in ('', 'null', '-') else v
    return None


def limits(point):
    """min, max of the point's facets (None where not set)."""
    import csv, io
    parent, name = point.rsplit('/', 1)
    rc, out = web('bql', parent or '/', "select slotPath, facets from control:ControlPoint where name = '%s'" % name)
    for row in csv.reader(io.StringIO(out.lstrip('\ufeff'))):
        if len(row) >= 2 and row[0] == 'slot:' + point:
            d = dict(kv.split('=', 1) for kv in row[1].split(',') if '=' in kv)
            num = lambda k: float(d[k]) if k in d and d[k].replace('.', '', 1).replace('-', '', 1).isdigit() else None
            return num('min'), num('max')
    return None, None


def audit():
    rc, out = web('audit', 25)
    return [l.strip() for l in out.splitlines() if ',' in l]


def same(a, b):
    if a is None or b is None:
        return False
    try:                                                    # the audit writes a unit after a number: "40 %"
        return abs(float(str(a).replace(',', '').split()[0]) - float(str(b).replace(',', '').split()[0])) < 1e-6
    except (ValueError, IndexError):
        return str(a).strip().lower() == str(b).strip().lower()


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    px, base, view = argv[0], argv[1], argv[2]
    opt = {k: v for k, v in zip(argv[3::2], argv[4::2])} if len(argv) > 3 else {}
    only = set(t for t in opt.get('--only', '').split(',') if t)
    skip = set(t for t in opt.get('--skip', '').split(',') if t)
    restore = '--no-restore' not in argv
    lines = []

    def say(s):
        lines.append(s)
        print(s, flush=True)

    bs = [b for b in buttons(px) if (not only or b['text'] in only) and b['text'] not in skip]
    say('npxclick %s  %s  view %s  (%d buttons)' % (time.strftime('%Y-%m-%d %H:%M:%S'), os.path.basename(px), view, len(bs)))
    node = subprocess.Popen(['node', os.path.join(HERE, 'nclick.mjs'), '--host', os.environ['NIA_STATION_HOST']],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def cmd(c):
        node.stdin.write(json.dumps(c) + '\n')
        node.stdin.flush()
        return json.loads(node.stdout.readline())

    r = cmd({'open': view})
    say('  opened %s' % re.sub(r'^https?://[^/]+', '<station>', str(r.get('url', r))))   # no address in a result file
    ok_n = 0
    for b in bs:
        point, action = target(base, b['ord'], b['kind'])
        old = fallback(point)
        want = b.get('arg') if b['kind'] == 'action' else None
        if b['kind'] == 'inc':
            try:
                want = float(old) + b['inc']
            except (TypeError, ValueError):
                want = None
        moved = None
        if b['kind'] == 'action' and action == 'set' and want not in (None, 'true', 'false') and same(old, want):
            lo, hi = limits(point)                                       # already at the button's value: no audit line
            other = float(want) + 1                                      # would show the click; move it away first
            if hi is not None and other > hi:
                other = float(want) - 1
            web('invoke', point, 'set', other)
            moved = other
        before = set(audit())
        r = cmd({'click': b['text'], 'nth': b['nth']})
        if not r.get('ok') and 'not found' in r.get('error', ''):     # the page rebuilt itself: open it again, once
            cmd({'open': view})
            r = cmd({'click': b['text'], 'nth': b['nth']})
        time.sleep(1.0)
        new = [l for l in audit() if l not in before]
        hit = [l for l in new if (',Invoked,%s,%s' % (point, action)) in l]
        got = hit[-1].split(',')[4] if hit and len(hit[-1].split(',')) > 4 else None
        # a boolean's audit line shows its facet text ("LOCKED OUT", "auto"), not true / false: the invoke is the proof
        good = bool(hit) and (want is None or str(want) in ('true', 'false') or same(got, want))
        outside = ''
        if b['kind'] == 'inc' and want is not None:                     # a step past the point's limit must not act
            lo, hi = limits(point)
            if (lo is not None and want < lo - 1e-9) or (hi is not None and want > hi + 1e-9):
                good, outside = not hit, ' (outside %s..%s: must not act)' % (lo, hi)
        how = 'reloaded the page' if r.get('reload') else 'confirm dialog, Ok' if r.get('dialog') else r.get('error', 'no reload')
        say('  %-4s %-16s #%d  %s %s%s  -> %s; audit: %s' % ('ok' if good else 'FAIL', b['text'][:16], b['nth'], point, action,
            ('' if want is None else ' ' + str(want)) + outside, how, hit[-1].split(',', 1)[1][:90] if hit else 'nothing invoked'))
        ok_n += good
        if restore and action == 'set' and old not in (None, '-') and (hit or moved is not None) and not same(got, old):
            web('invoke', point, 'set', old)
        if r.get('reload'):                                              # a reloaded page is opened again before the next click
            cmd({'open': view})
    node.stdin.write(json.dumps({'quit': True}) + '\n')
    node.stdin.close()
    node.wait(timeout=30)
    say('%s: %d of %d buttons acted' % ('PASS' if ok_n == len(bs) else 'FAIL', ok_n, len(bs)))
    if opt.get('--out'):
        open(opt['--out'], 'w').write('\n'.join(lines) + '\n')
    return 0 if ok_n == len(bs) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
