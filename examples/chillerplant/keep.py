#!/usr/bin/env python3
"""keep.py - operator set values and counters survive an `apply --replace` (apply.sh calls it).

  W="<nweb command>" keep.py save FILE      read them from the running station into FILE
  W="<nweb command>" keep.py restore FILE   write back every value that differs from the freshly applied one,
                                            then read all of them again: exit 1 if any differs (asserted)

What is kept: every writable under /ChillerPlant/Set; in each unit the operator's points (HOA, hand speed,
lockout, own set value, timers, service interval); the Program counters (run hours, starts, idle hours of the
units' Core, free-cooling hours of the KPI). Writables are written through their fallback (`set .../fallback`),
counters straight into the Program slot. Not kept: test inputs, the time factor, the model's state.
"""
import csv
import io
import os
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = next(p for p in (os.path.join(HERE, '..', '..', 'scripts'), os.path.join(HERE, '..', '..', 'skill', 'scripts'))
          if os.path.isdir(p))                                   # the skill's scripts: public repo layout, or beside skill/
W = shlex.split(os.environ.get('W', '%s web --password-env %s' % (os.path.join(SK, 'nia.sh'),
                                                                  os.environ.get('NIA_STATION_PW_ENV', 'NIA_STATION_PW'))))
BASE = '/ChillerPlant'
UNIT_POINTS = ('HOA', 'Hand_Speed', 'Proof_Flow', 'Service_H', 'Lockout', 'LWT_Own', 'Min_Run', 'Min_Off', 'Run_On',
               'Fail_Time', 'No_Flow_Time')
COUNTERS = {'Core': ('runHours', 'starts', 'idleHours'), 'KPI': ('fcHours',)}


def nweb(*args):
    r = subprocess.run(W + list(args), capture_output=True, text=True)
    if r.returncode:
        raise SystemExit('keep: nweb %s failed: %s' % (args[0], (r.stdout + r.stderr).strip()[-300:]))
    return r.stdout


def rows(base, query):
    out = nweb('bql', base, query).lstrip('﻿')
    return [r for r in csv.reader(io.StringIO(out))][1:]


def num(s):
    s = (s or '').strip().split(' ')[0].split('{')[0]   # BQL prints a negative number with a leading space
    try:
        return float(s)
    except ValueError:
        return s.strip().lower()


def read():
    vals = {}
    for typ in ('control:NumericWritable', 'control:BooleanWritable'):
        for r in rows(BASE, 'select slotPath, fallback.value from %s' % typ):
            if len(r) < 2:
                continue
            path = r[0].replace('slot:', '')
            parts = path.split('/')
            if (len(parts) == 4 and parts[2] == 'Set') or (len(parts) == 4 and parts[3] in UNIT_POINTS):
                vals[path + '/fallback'] = num(r[1])
    for r in rows(BASE, 'select slotPath, name from program:Program'):
        if len(r) < 2:
            continue
        path = r[0].replace('slot:', '')
        for sl in COUNTERS.get(path.rsplit('/', 1)[-1], ()):
            got = rows(BASE, "select slotPath, %s.value from program:Program where slotPath = 'slot:%s'" % (sl, path))
            if got and len(got[0]) > 1 and got[0][1].strip().lower() not in ('', 'null'):   # no such slot: 'null'
                vals[path + '/' + sl] = num(got[0][1])
    return vals


def same(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= max(0.02, abs(a) * 1e-4)
    return a == b


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ('save', 'restore'):
        print(__doc__)
        return 2
    path = sys.argv[2]
    if sys.argv[1] == 'save':
        vals = read()
        odd = sorted(k for k, v in vals.items() if isinstance(v, str) and v not in ('true', 'false'))
        if odd:                                      # e.g. "1,200.0": never guess, never write it back as a boolean
            raise SystemExit('keep: cannot read %d value(s) as a number or boolean (nothing applied): %s' % (
                len(odd), ', '.join('%s = %r' % (k, vals[k]) for k in odd[:5])))
        ncount = len([k for k in vals if not k.endswith('/fallback')])
        if not ncount:
            raise SystemExit('keep: no Program counter was read (run hours, starts): nothing applied')
        with open(path, 'w') as f:
            for k, v in sorted(vals.items()):
                f.write('%s %s\n' % (k, v if not isinstance(v, bool) else str(v).lower()))
        print('keep: %d values saved to %s' % (len(vals), path))
        return 0
    want = {}
    for line in open(path):
        k, v = line.split(None, 1)
        want[k] = num(v.strip())
    now = read()
    todo = {k: v for k, v in want.items() if k in now and not same(now[k], v)}
    for k, v in sorted(todo.items()):
        val = ('true' if v == 'true' else 'false') if isinstance(v, str) else repr(v)
        nweb('set', k, val)
        print('keep: restored %s = %s (applied %s)' % (k, val, now[k]))
    after = read()
    bad = [(k, v, after.get(k)) for k, v in want.items() if k in after and not same(after[k], v)
           and not k.endswith(('/runHours', '/idleHours'))]
    # counters run on while we write: hours may have grown by the time of the read
    bad += [(k, v, after.get(k)) for k, v in want.items() if k.endswith(('/runHours', '/idleHours')) and k in after
            and not (v - 0.02 <= after[k] <= v + 1.0)]
    for k, v, a in bad:
        print('keep: FAILED %s: wanted %s, reads %s' % (k, v, a))
    gone = [k for k in want if k not in after]
    print('keep: %d values checked, %d restored, %d not in the new plant, %d failed' % (len(want), len(todo), len(gone), len(bad)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
