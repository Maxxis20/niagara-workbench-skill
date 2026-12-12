#!/usr/bin/env python3
"""check_programs.py - offline checks of the generated yard (copied from examples/energyev) that nbog.check does not make
for Program objects:

  1. every slot a Program's Java reads or writes by a literal name (n("x"), b("x"), out("x"), outB, outS, outNull,
     valid, p, getString, set) exists on every Program of that class;
  2. every link from or into a Program names a slot the Program has;
  3. no link goes into a slot the Program writes;
  4. data-driven slot names: the Java names them as prefix + `id` or `ids[i]` (any index letter), and the Program
     has the string property `ids` (comma list): every prefix + id must exist.
Exit 1 on any finding. Run after make_program.py (apply.sh does).
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public repo layout, or beside skill/
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
import nbog as nb  # noqa: E402

READS = re.compile(r'\b(?:n|b|p|valid|getString)\("([A-Za-z0-9_]+)"\)')
WRITES = re.compile(r'\b(?:out|outB|outS|outNull|outFault)\("([A-Za-z0-9_]+)"\s*[,)]')
FUNCS = r'\b(?:n|b|valid|str|out|outB|outS|outFault|outNull)\("([A-Za-z0-9_]+)"\s*\+\s*'
IDV = r'(?:id|ids\[[a-z]\])\s*[,)]'
SETS = re.compile(r'\bset\("([A-Za-z0-9_]+)"\s*,')


def main():
    doc = nb.parse(os.path.join(HERE, sys.argv[1] if len(sys.argv) > 1 else 'Yard.bog'))
    progs, byh = [], {}
    for n in doc.root.walk():
        if n.handle:
            byh[n.handle] = n
        if n.type == 'program:Program':
            progs.append(n)
    classes = {}
    for line in open(os.path.join(HERE, 'programs.txt')):
        if line.strip() and not line.startswith('#'):
            path, cls = line.split()
            classes[path] = cls
    bad = []
    for p in progs:
        cls = classes.get(p.path())
        if not cls:
            bad.append('%s: not in programs.txt' % p.path())
            continue
        src = open(os.path.join(HERE, 'programs', cls + '.java')).read() + open(os.path.join(HERE, 'programs', '_common.java')).read()
        slots = {c.name for c in p.children}
        for nm in set(READS.findall(src)) | set(WRITES.findall(src)) | set(SETS.findall(src)):
            if nm not in slots:
                bad.append('%s (%s): Java uses slot %r, the Program has none' % (p.path(), cls, nm))
        pres = set(re.findall(FUNCS + IDV, src))
        node = p.get('ids')
        ids = node.value.split(',') if node is not None and node.value else []
        if pres and not ids:
            bad.append('%s (%s): Java names slots by id but the Program has no ids' % (p.path(), cls))
        for pre in pres:
            for x in ids:
                if pre + x not in slots:
                    bad.append('%s (%s): Java uses slot %r, the Program has none' % (p.path(), cls, pre + x))
        outs = set(WRITES.findall(src)) | {pre + x for pre in pres for x in ids
                                           if re.search(r'\bout[A-Za-z]*\("%s"' % pre, src)}
        for c in p.children:
            if c.type == 'baja:Link':
                t = c.get('targetSlotName').value
                if t not in slots:
                    bad.append('%s: link into missing slot %r' % (p.path(), t))
                if t in outs:
                    bad.append('%s: link into %r, which the Program writes' % (p.path(), t))
    for n in doc.root.walk():
        if n.type != 'baja:Link' or n.get('sourceOrd') is None:
            continue
        so = n.get('sourceOrd').value or ''
        if so.startswith('h:'):
            src = byh.get(so[2:])
            if src is not None and src.type == 'program:Program':
                sl = n.get('sourceSlotName').value
                if src.get(sl) is None:
                    bad.append('%s: link from missing slot %s/%s' % (n.parent.path(), src.path(), sl))
    for b in bad:
        print('check_programs:', b)
    print('check_programs: %d Programs, %d findings' % (len(progs), len(bad)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
