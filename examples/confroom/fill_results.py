#!/usr/bin/env python3
"""fill_results.py - write the test results into README.md from the result files (never by hand).
  {verb}            -> `verb` PASSED (n checks, date time) | `verb` **FAILED** (k of n checks) | `verb` not run
  {RESULTS_TABLE}   -> one row per verb: result, checks, when, the file
  {B5}, {shots}, {SHOTDATE} are left for the writer (they are not a single verb's result).
Run again after a rerun: it rewrites only what it finds in braces, so keep a copy of the README with the braces
(README.tmpl.md) and fill from that:  python3 fill_results.py README.tmpl.md > README.md
RUN_TAG may list several tags, newest first (RUN_TAG="3fs 3fr 3f": reruns of one build): a verb's cell is its newest
record; the table also names the older records of that verb, with the bench note `results-BENCH.txt` gives a record
that failed on the bench, not on the program (one line per record: `<file>: <note>`)."""
import os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))


def tags():
    return os.environ.get('RUN_TAG', '').split() or ['']


def path(tag, verb):
    return os.path.join(HERE, 'results-%s%s.txt' % (tag + '-' if tag else '', verb))


def bench_notes():
    p = os.path.join(HERE, 'results-BENCH.txt')
    if not os.path.exists(p):
        return {}
    return {l.split(':', 1)[0].strip(): l.split(':', 1)[1].strip() for l in open(p) if ':' in l and not l.startswith('#')}


def result(verb, only=None):
    """The newest record of verb among the tags (or the one of tag `only`)."""
    for tag in ([only] if only is not None else tags()):
        p = path(tag, verb)
        if os.path.exists(p):
            break
    else:
        return None
    lines = open(p, errors='replace').read().splitlines()
    ok = sum(1 for l in lines if l.startswith('ok:') or l.startswith('ok '))
    bad = sum(1 for l in lines if l.startswith('FAILED'))
    last = lines[-1].strip() if lines else ''
    done = last in ('PASSED', 'SOME CHECKS FAILED')
    # 'bench': test.sh found a precondition of the bench missing (AHU01 latched off) and judged nothing
    bench = next((l[len('BENCH: '):] for l in lines if l.startswith('BENCH: ')), None) if last == 'BENCH' else None
    # the start written in the record's first line ("build ..., 2026-12-31 04:18"): a file's time changes in a clone
    m = re.search(r'(\d{4})-(\d\d)-(\d\d)[ T](\d\d:\d\d)', lines[0]) if lines else None
    when = ('%s.%s. %s' % (m.group(3), m.group(2), m.group(4)) if m
            else time.strftime('%d.%m. %H:%M', time.localtime(os.path.getmtime(p))))
    # 'retry': the verb's own verdict is PASSED although a line says FAILED (aggfault takes a second snapshot when
    # the first one, read while values move, differs): shown as such, never as a clean pass
    return {'ok': ok, 'bad': bad, 'passed': done and last == 'PASSED' and bad == 0, 'done': done, 'when': when,
            'retry': done and last == 'PASSED' and bad > 0, 'bench': bench, 'file': os.path.basename(p), 'tag': tag}


def word(r):
    return ('PASSED' if r['passed'] else 'PASSED on its second try' if r['retry'] else 'not judged (bench)' if r['bench']
            else ('**FAILED**' if r['done'] else 'not finished'))


def cell(verb):
    r = result(verb)
    if r is None:
        return '`%s` not run' % verb
    if r['bench']:
        return '`%s` not judged, bench: %s (%s)' % (verb, r['bench'].split(':')[0], r['when'])
    if not r['done']:
        return '`%s` not finished' % verb
    if r['passed']:
        return '`%s` PASSED (%d checks, %s)' % (verb, r['ok'], r['when'])
    if r['retry']:
        return '`%s` PASSED on its second try (%d checks, %d FAILED line(s) in the first try, %s)' % (verb, r['ok'], r['bad'], r['when'])
    return '`%s` **FAILED** (%d of %d checks failed, %s)' % (verb, r['bad'], r['ok'] + r['bad'], r['when'])


def table():
    verbs = re.search(r'^VERBS="([^"]+)"', open(os.path.join(HERE, 'test.sh')).read(), re.M).group(1).split() + ['persist']
    notes = bench_notes()
    rows = ['| Verb | Result | Checks passed / failed | Run | File | Older records of this build |', '|---|---|---|---|---|---|']
    for v in verbs:
        r = result(v)
        if r is None:
            rows.append('| `%s` | not run | | | | |' % v)
            continue
        older = []
        for tag in tags()[tags().index(r['tag']) + 1:]:
            o = result(v, only=tag)
            if o is not None:
                older.append('`%s` %s%s' % (o['file'], word(o).replace('**', ''),
                                            ' (bench: %s)' % notes[o['file']] if o['file'] in notes else ''))
        rows.append('| `%s` | %s | %d / %d | %s | `%s` | %s |' % (v, word(r), r['ok'], r['bad'], r['when'], r['file'],
                                                               '; '.join(older)))
    return '\n'.join(rows)


if __name__ == '__main__':
    s = open(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'README.tmpl.md')).read()
    s = s.replace('{RESULTS_TABLE}', table())
    verbs = set(re.search(r'^VERBS="([^"]+)"', open(os.path.join(HERE, 'test.sh')).read(), re.M).group(1).split() + ['persist'])
    # only a verb's name in braces is a result cell: `{null}`, `{ok}`, `{fault}` are status words of the text
    s = re.sub(r'\{([a-z0-9]+)\}', lambda m: cell(m.group(1)) if m.group(1) in verbs else m.group(0), s)
    sys.stdout.write(s)
