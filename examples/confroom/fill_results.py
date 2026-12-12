#!/usr/bin/env python3
"""fill_results.py - write the test results into README.md from the result files (never by hand).
  {verb}            -> `verb` PASSED (n checks, date time) | `verb` **FAILED** (k of n checks) | `verb` not run
  {RESULTS_TABLE}   -> one row per verb: result, checks, when, the file
  {B5}, {shots}, {SHOTDATE} are left for the writer (they are not a single verb's result).
Run again after a rerun: it rewrites only what it finds in braces, so keep a copy of the README with the braces
(README.tmpl.md) and fill from that:  python3 fill_results.py README.tmpl.md > README.md"""
import os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))


def result(verb):
    p = os.path.join(HERE, 'results-%s.txt' % verb)
    if not os.path.exists(p):
        return None
    lines = open(p, errors='replace').read().splitlines()
    ok = sum(1 for l in lines if l.startswith('ok:') or l.startswith('ok '))
    bad = sum(1 for l in lines if l.startswith('FAILED'))
    last = lines[-1].strip() if lines else ''
    done = last in ('PASSED', 'SOME CHECKS FAILED')
    when = time.strftime('%d.%m. %H:%M', time.localtime(os.path.getmtime(p)))
    # 'retry': the verb's own verdict is PASSED although a line says FAILED (aggfault takes a second snapshot when
    # the first one, read while values move, differs): shown as such, never as a clean pass
    return {'ok': ok, 'bad': bad, 'passed': done and last == 'PASSED' and bad == 0, 'done': done, 'when': when,
            'retry': done and last == 'PASSED' and bad > 0}


def cell(verb):
    r = result(verb)
    if r is None:
        return '`%s` not run' % verb
    if not r['done']:
        return '`%s` not finished' % verb
    if r['passed']:
        return '`%s` PASSED (%d checks, %s)' % (verb, r['ok'], r['when'])
    if r['retry']:
        return '`%s` PASSED on its second try (%d checks, %d FAILED line(s) in the first try, %s)' % (verb, r['ok'], r['bad'], r['when'])
    return '`%s` **FAILED** (%d of %d checks failed, %s)' % (verb, r['bad'], r['ok'] + r['bad'], r['when'])


def table():
    verbs = re.search(r'^VERBS="([^"]+)"', open(os.path.join(HERE, 'test.sh')).read(), re.M).group(1).split() + ['persist']
    rows = ['| Verb | Result | Checks passed / failed | Run | File |', '|---|---|---|---|---|']
    for v in verbs:
        r = result(v)
        if r is None:
            rows.append('| `%s` | not run | | | |' % v)
        else:
            rows.append('| `%s` | %s | %d / %d | %s | `results-%s.txt` |' % (
                v, 'PASSED' if r['passed'] else 'PASSED on its second try' if r['retry'] else ('**FAILED**' if r['done'] else 'not finished'), r['ok'], r['bad'], r['when'], v))
    return '\n'.join(rows)


if __name__ == '__main__':
    s = open(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'README.tmpl.md')).read()
    s = s.replace('{RESULTS_TABLE}', table())
    verbs = set(re.search(r'^VERBS="([^"]+)"', open(os.path.join(HERE, 'test.sh')).read(), re.M).group(1).split() + ['persist'])
    # only a verb's name in braces is a result cell: `{null}`, `{ok}`, `{fault}` are status words of the text
    s = re.sub(r'\{([a-z0-9]+)\}', lambda m: cell(m.group(1)) if m.group(1) in verbs else m.group(0), s)
    sys.stdout.write(s)
