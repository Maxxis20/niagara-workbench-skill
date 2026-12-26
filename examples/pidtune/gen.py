#!/usr/bin/env python3
"""gen.py - the model loops of loops.json (canonical A, B, R and the bench copies) each with its
tuner copy, as one BOG: PidTune.bog. Load: nia.sh web apply PidTune.bog / --replace (the skill.s scripts).
Per loop: /PidTune/Model_<tag> (the loop) and /PidTune/Tune_<tag> (the tuner copy), groups in /PidTune/Groups.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tunelib as tl  # noqa: E402
nb = tl.nb

CFG = json.load(open(os.path.join(HERE, 'loops.json')))


def all_loops(cfg=CFG):
    canon = {lp['tag']: lp for lp in cfg['loops']}
    out = list(cfg['loops'])
    for b in cfg.get('bench', []):
        lp = json.loads(json.dumps(canon[b['like']]))
        lp['tag'] = b['tag']
        lp['text'] = canon[b['like']]['text'] + ' (test copy %s)' % b['tag']
        lp['pid'].update(b.get('pid_over', {}))          # bench-only loop options (pvgate)
        if 'group' in b:                                 # the group lock of another copy (G15: two tuners, one group)
            lp['group'] = b['group']
        for k, v in b.get('over', {}).items():
            for sec in ('model', 'pid'):
                if k in lp[sec]:
                    lp[sec][k] = v
                    break
            else:
                lp.setdefault('tune', {})[k] = v
        out.append(lp)
    return out


def main():
    doc = nb.new_doc()
    top = doc.root.add(nb.Folder(CFG['folder']))
    base = '/' + CFG['folder']
    loops = all_loops()
    tl.groups(top, list(dict.fromkeys('G_' + lp.get('group', lp['tag']) for lp in loops)))
    for i, lp in enumerate(loops):
        tag, pid = lp['tag'], lp['pid']
        tune = dict(CFG['tune_defaults'], **lp.get('tune', {}))
        col, row = 16 + 28 * (i % 6), 2 + 10 * (i // 6)
        mf, lpnode, act, pid_en, en = tl.model_loop(top, tag, lp['text'], lp['model'], pid, x=col, y=row)
        tf, tn = tl.tuner(top, tag, lp['text'], '%s/Model_%s/Pid' % (base, tag), '%s/Model_%s/Out' % (base, tag),
                          en, '%s/Groups/G_%s' % (base, lp.get('group', tag)), tune, pid['pvHi'] - pid['pvLo'], base, x=col + 14, y=row, act_node=act)
        nb.link(tn, 'drv', act, 'in9')
        nb.link(tn, 'free', pid_en, 'inB')
    nb.tick(top)                    # every block computed again from its inputs every 5 s (G17: a number written into out)
    problems = nb.check(doc)
    for p in problems:
        print('check:', p)
    out = os.path.join(HERE, 'PidTune.bog')
    nb.write(doc, out)
    print('wrote %s: %d loops, %d components' % (out, len(loops), sum(1 for n in doc.root.walk() if n.handle is not None)))


if __name__ == '__main__':
    main()
