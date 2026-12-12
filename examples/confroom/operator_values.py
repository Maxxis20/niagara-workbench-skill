#!/usr/bin/env python3
"""operator_values.py - keep what operators changed across an `apply --replace` of the floor (apply.sh).

  operator_values.py diff BEFORE.csv AFTER.csv   prints the commands that put the operators' values back:
      set <path> <value>        a set value (Set/*, AhuReset/*: the writable's fallback) that differs from the
                                freshly generated one
      override <path> <value>   an operator override (in8 active) on any point of a room (IO/*, Set/*)
  operator_values.py check BEFORE.csv NOW.csv     exit 1 (and the differences) if any of them did not come back

The CSVs are `nweb.py bql /Floor1 "select slotPath, fallback.value, in8.value, in8.status from
control:ControlPoint"`. Rooms that are new (no row before) keep their generated values.
"""
import csv
import sys


def load(path):
    rows = {}
    with open(path, encoding='utf-8-sig') as f:
        for r in list(csv.reader(f))[1:]:
            if len(r) >= 4 and r[0].startswith('slot:'):
                rows[r[0][5:]] = (r[1], r[2], r[3])
    return rows


def kept(path):
    return '/Set/' in path or '/AhuReset/' in path or '/Agg/' not in path and '/Use/' not in path and '/IO/' in path


def wanted(before):
    out = []
    for p, (fb, v8, s8) in sorted(before.items()):
        if ('/Set/' in p or '/AhuReset/' in p) and fb not in ('', None):
            out.append(('set', p, fb))
        if 'null' not in s8 and v8 not in ('', None) and ('/IO/' in p or '/Set/' in p):
            out.append(('override', p, v8))
    return out


def same(a, b):
    try:
        return abs(float(a) - float(b)) < 1e-6
    except ValueError:
        return a.strip().lower() == b.strip().lower()


def main(argv):
    cmd, before, after = argv[1], load(argv[2]), load(argv[3])
    bad = 0
    for kind, p, v in wanted(before):
        if p not in after:
            continue                                        # a room that went away
        fb, v8, s8 = after[p]
        if kind == 'set' and not same(fb, v):
            if cmd == 'diff':
                print('set %s %s' % (p, v))
            else:
                bad += 1
                print('not kept: %s set value %s, now %s' % (p, v, fb))
        if kind == 'override' and ('null' in s8 or not same(v8, v)):
            if cmd == 'diff':
                print('override %s %s' % (p, v))
            else:
                bad += 1
                print('not kept: %s override %s, now %s %s' % (p, v, v8, s8))
    if cmd == 'check':
        n = sum(1 for _ in wanted(before))
        print('operator values: %d checked, %d not kept' % (n, bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
