#!/usr/bin/env python3
"""test.py - the housing yard's tests on the RUNNING station (one verb per test; see each tests_*.py head).
  ./test.sh base | state | t1 .. t16          exit 0 = every check passed; results-T<n>.txt / .csv beside this file
One test at a time on the station."""
import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ytest as Y

VERBS = {}
for mod in ('tests_outlet', 'tests_s3', 'tests_s45'):
    try:
        VERBS.update(importlib.import_module(mod).VERBS)
    except ImportError as e:
        if mod not in str(e):
            raise


def base():
    ok, before, bad = Y.base()
    return ok


def state():
    d = Y.snap()
    keys = ['Clock/TF', 'Clock/Text', 'IO/Tout', 'Outlets/Group/N_On', 'Outlets/Group/Planned_kW']
    print('  '.join('%s=%s' % (k, d.get(k, '?')) for k in keys))
    f = Y.forced()
    print('forced: %s' % (', '.join(p for p, _, _ in f) if f else 'nothing'))
    return not f


def main():
    verbs = dict(VERBS, base=base, restore=base, state=state)
    todo = sys.argv[1:]
    if not todo or any(v not in verbs for v in todo):
        print(__doc__, 'verbs:', ' '.join(sorted(verbs)))
        return 2
    ok = True
    for v in todo:
        ok = bool(verbs[v]()) and ok
    print('PASSED' if ok else 'SOME CHECKS FAILED')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
