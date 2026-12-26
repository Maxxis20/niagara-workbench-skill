#!/usr/bin/env python3
"""tunelib.py - the TUNER copy of one loop, and the model loop of the bench, as nbog nodes.

    tuner(parent, tag, text, pid, act, en, group, tune, span, base)   -> the folder Tune_<tag>
        One copy of the tuner, bound to one kitControl:LoopPoint by its slot path `pid` and to the actuator point
        that LoopPoint drives by `act` (both station slot paths), plus `en` (the node whose out enables the loop, or
        (node, slot)). Contents: Tuner (program:Program running programs/TuneCore + PidTune + io_station), Cmd (the
        command point the pop-up sets), Log (the last event line, history COV = the event log), Err and U (trend
        points of the test, history every 1 s), Rec + Arm (the test recorder; harmless in service), view Tuning
        (the shared pop-up file:^px/pidtune/PidTune.px, its ords relative to this folder).
        Link to make in the loop's sheet: Tuner.drv -> actuator.in9 (link_drv); where the loop can be held, its
        enable AND Tuner.free (the generator of the loop does it).
    model_loop(parent, tag, text, model, pid, tf)  -> the folder Model_<tag> (plant Program, LoopPoint, actuator)
    groups(parent, names)                            -> the folder Groups with one StringWritable per group name
The Java is compiled once per class (scripts/nprog.py) and the node copied per instance with its own constants.
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public layout, or beside skill/
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
import nbog as nb  # noqa: E402
import nprog  # noqa: E402

N, B, S, D, T = 'baja:StatusNumeric', 'baja:StatusBoolean', 'baja:StatusString', 'baja:Double', 'baja:String'

TUNE_OUT_N = ['drv', 'seq', 'step', 'stepT', 'runT', 'cycle', 'good', 'progress', 'reason', 'refused', 'out0', 'dz', 'hz',
              'noise', 'halfMin', 'ku', 'tu', 'amp', 'rule', 'pKpN', 'kp', 'ti', 'td', 'kpN', 'ki', 'pKp', 'pTi', 'pTd',
              'pKi', 'chKp', 'chTi', 'chTd', 'pv', 'sp', 'u', 'err', 'errPct', 'outLo', 'outHi', 'oldKp', 'oldTi',
              'oldTd', 'rDz', 'rLo', 'rHi']
TUNE_OUT_B = ['free', 'handBack', 'marker', 'running', 'valid', 'clamp', 'hasOld', 'lock', 'rRev']
TUNE_OUT_S = ['bind', 'stepLine', 'cycleText', 'stepTime', 'limText', 'ask', 'log', 'stepText', 'condText', 'reasonText', 'ruleText', 'tLast', 'tApply', 'mode',
              'dirText', 'resHead', 'sDz', 'sKu', 'sTu', 'sAmp', 'sPKp', 'sPTi', 'sPTd', 'sChKp', 'sChTi', 'sChTd']
TUNE_PROPS_D = ['d', 'h', 'tSet', 'band', 'tMax', 'guard', 'kpMin', 'kpMax', 'tiMin', 'tiMax', 'pvLo', 'pvHi', 'tdUnitS']
TUNE_PROPS_T = ['tag', 'ltext', 'unit', 'pidOrd', 'actOrd', 'cmdOrd', 'grpOrd']
REC_OUT = ['t', 'seq', 'pvMax', 'pvMin', 'eAbsDrv', 'j0', 'jb', 'eb', 'jh', 'tx', 'ta', 'over', 'tIn', 'rt', 'sp0']

_cache = {}


def src(*parts):
    return '\n'.join(open(os.path.join(HERE, 'programs', p + '.java')).read() for p in parts)


def _prog(name, key, parts, slots, imports=()):
    if key not in _cache:
        _cache[key] = nprog.program(name, src(*parts), slots, imports=list(imports))
    n = copy.deepcopy(_cache[key])
    n.name = name
    return n


def setc(prog, name, value):
    """A constant of one Program copy (a copy carries the first one's values)."""
    old = prog.get(name)
    if old is None:
        raise KeyError('%s has no slot %s' % (prog.name, name))
    if old.type in (N, B, S):
        new = nprog.status_node(name, old.type, old.flags, value)
    else:
        new = nprog.status_node(name, old.type, old.flags, value)
    i = prog.children.index(old)
    new.parent = prog
    prog.children[i] = new


def tune_program(name):
    slots = ([['en', B, 's', True], ['pvBad', B, 's', False], ['tf', N, 's', 1.0]]
             + [[k, D, '', 0.0] for k in TUNE_PROPS_D] + [[k, T, '', ''] for k in TUNE_PROPS_T]
             + [[k, N, 'rs', 0.0] for k in TUNE_OUT_N] + [[k, B, 'rs', False] for k in TUNE_OUT_B]
             + [[k, S, 'rs', ''] for k in TUNE_OUT_S])
    return _prog(name, 'tune', ['_common', 'io_station', 'TuneCore', 'PidTune'], slots)


def rec_program(name):
    slots = ([['pv', N, 's', 0.0], ['sp', N, 's', 0.0], ['act', N, 's', 0.0], ['drv', N, 's', 0.0],
              ['tstep', N, 's', 0.0], ['out0', N, 's', 0.0], ['arm', B, 's', False], ['tf', N, 's', 1.0],
              ['span', D, '', 100.0], ['guard', D, '', 10.0], ['band', D, '', 0.5], ['div', D, '', 1.0],
              ['jbAfter', D, '', 0.45]]
             + [[k, N, 'rs', 0.0] for k in REC_OUT])
    return _prog(name, 'rec', ['_common', 'Rec'], slots)


def plant_program(name):
    slots = [['u', N, 's', 50.0], ['gainF', N, 's', 1.0], ['noise', N, 's', 0.0], ['dist', N, 's', 0.0],
             ['bad', B, 's', False], ['tf', N, 's', 1.0],
             ['K', D, '', 1.0], ['tau', D, '', 60.0], ['L', D, '', 10.0], ['uref', D, '', 50.0], ['load', D, '', 0.0],
             ['seed', D, '', 1.0], ['y', N, 'rs', 0.0], ['yClean', N, 'rs', 0.0]]
    return _prog(name, 'plant', ['_common', 'Fopdt'], slots)


def _src(x):
    return x if isinstance(x, tuple) else (x, 'out')


def tuner(parent, tag, text, pid, act, en, group, tune, span, base, x=2, y=2, pv_bad=None, pv_src=None, sp_src=None,
          unit='%', act_node=None):
    """One tuner copy. base: the station slot path of the folder Tune_<tag> will be in (for its own ords).
    pv_src / sp_src: what the recorder reads (default: the LoopPoint's own controlledVariable and setpoint)."""
    f = parent.add(nb.Folder('Tune_' + tag)).at(x, y, 12)
    me = base.rstrip('/') + '/Tune_' + tag
    cmd = f.add(nb.NumericWritable('Cmd', 0.0, precision=0)).at(2, 2, 10)
    log = f.add(nb.comp('Log', 'control:StringWritable')).at(2, 10, 10)
    fb = nb.status_value('string', '')
    fb.name = 'fallback'
    log.add(fb)
    log.add(nb.comp('LogHistory', 'history:StringCovHistoryExt', enabled='true'))
    log.get('LogHistory').set('historyName', 'PidTune_%s_Log' % tag, 'baja:Format')
    tn = f.add(tune_program('Tuner')).at(16, 2, 14)
    for k in TUNE_PROPS_D:
        setc(tn, k, float(tune.get(k, 0.0)))
    setc(tn, 'pvLo', 0.0)
    setc(tn, 'pvHi', float(span))
    setc(tn, 'rule', float(tune.get('rule', 1)))
    setc(tn, 'tag', tag)
    setc(tn, 'ltext', text)
    setc(tn, 'unit', unit)
    setc(tn, 'pidOrd', 'station:|slot:' + pid)
    setc(tn, 'actOrd', 'station:|slot:' + act)
    setc(tn, 'cmdOrd', 'station:|slot:' + me + '/Cmd')
    setc(tn, 'grpOrd', 'station:|slot:' + group)
    s_, k_ = _src(en)
    nb.link(s_, k_, tn, 'en')
    if pv_bad is not None:
        s_, k_ = _src(pv_bad)
        nb.link(s_, k_, tn, 'pvBad')
    nb.link(tn, 'log', log, 'in10')
    err = f.add(nb.NumericWritable('Err', 0.0, units='percent', precision=2)).at(34, 2, 10)
    u = f.add(nb.NumericWritable('U', 0.0, units='percent', precision=1)).at(34, 10, 10)
    nb.link(tn, 'err', err, 'in10')
    nb.link(tn, 'u', u, 'in10')
    err.add(nb.NumericIntervalHistoryExt('Trend', interval_s=1, history='PidTune_%s_Err' % tag))
    u.add(nb.NumericIntervalHistoryExt('Trend', interval_s=1, history='PidTune_%s_U' % tag))
    arm = f.add(nb.BooleanWritable('Arm', False)).at(2, 18, 10)
    rec = f.add(rec_program('Rec')).at(48, 2, 12)
    setc(rec, 'span', float(span))
    setc(rec, 'guard', float(tune.get('guard', 10.0)))
    setc(rec, 'tf', 5.0)            # a sample every 0.1 s (Rec.java: div keeps its time in seconds)
    setc(rec, 'div', 5.0)
    setc(rec, 'jbAfter', 0.8)       # the LoopPoint (executeTime 0.5 s) has run once after the release
    nb.link(tn, 'pv', rec, 'pv') if pv_src is None else nb.link(*_src(pv_src), rec, 'pv')
    nb.link(tn, 'sp', rec, 'sp') if sp_src is None else nb.link(*_src(sp_src), rec, 'sp')
    if act_node is not None:          # the actuator itself: the tuner's own u is read before its drive (a tick late)
        nb.link(act_node, 'out', rec, 'act')
    else:
        nb.link(tn, 'u', rec, 'act')
    nb.link(tn, 'drv', rec, 'drv')
    nb.link(tn, 'step', rec, 'tstep')
    nb.link(tn, 'out0', rec, 'out0')
    nb.link(arm, 'out', rec, 'arm')
    f.add(nb.PxView('Tuning', 'file:^px/pidtune/PidTune.px'))
    return f, tn


def model_loop(parent, tag, text, model, pid, x=2, y=2):
    """The bench loop: Enable, Sp, Pv, Out (actuator), PidEn = Enable AND Tuner.free (the tuner holds the
    LoopPoint while it drives: disableAction hold), Pid (LoopPoint), Plant (Fopdt Program), test points."""
    f = parent.add(nb.Folder('Model_' + tag)).at(x, y, 12)
    span = pid['pvHi'] - pid['pvLo']
    en = f.add(nb.BooleanWritable('Enable', True, 'Auto', 'Off')).at(2, 2, 10)
    sp = f.add(nb.NumericWritable('Sp', pid['sp'], units='percent', precision=2)).at(2, 10, 10)
    pv = f.add(nb.NumericWritable('Pv', model['K'] * model['uref'] + model['load'], units='percent', precision=2)).at(2, 18, 10)
    nb.null_fallback(pv)            # a fallback VALUE would hide the plant's bad status (the writable skips a fault input)
    pid_en = f.add(nb.Block('And', 'PidEn')).at(16, 2, 10)
    nb.link(en, 'out', pid_en, 'inA')
    lp = nb.pid(f, 'Pid', sp, pv, enable=pid_en, gain=pid['kp'] * 100.0 / span, ti=pid['ti'],
                reverse=pid['reverse'], out_min=pid['outLo'], out_max=pid['outHi'], execute_s=0.5, x=30, y=2)
    if pid.get('hold', True):
        lp.set('disableAction', 'hold')
    out = f.add(nb.NumericWritable('Out', model['uref'], units='percent', precision=1)).at(46, 2, 10)
    nb.link(lp, 'out', out, 'in10')
    pl = f.add(plant_program('Plant')).at(46, 12, 12)
    for k in ('K', 'tau', 'L', 'uref', 'load', 'seed'):
        setc(pl, k, float(model[k]))
    setc(pl, 'u', float(model['uref']))
    nb.link(out, 'out', pl, 'u')
    nb.link(pl, 'y', pv, 'in10')
    tp = {}
    for i, (nm, v) in enumerate((('GainF', 1.0), ('Noise', 0.0), ('Dist', 0.0))):
        tp[nm] = f.add(nb.NumericWritable(nm, v, precision=2)).at(60, 2 + 8 * i, 10)
        nb.link(tp[nm], 'out', pl, nm[0].lower() + nm[1:])
    tp['Bad'] = f.add(nb.BooleanWritable('Bad', False)).at(60, 26, 10)
    nb.link(tp['Bad'], 'out', pl, 'bad')
    if pid.get('pvgate'):           # the loop's bad-PV action through its enable: PidEn.inC = NOT Bad (with hold: holds)
        ok = f.add(nb.Block('Not', 'PvOk')).at(16, 12, 10)
        nb.link(tp['Bad'], 'out', ok, 'in')
        nb.link(ok, 'out', pid_en, 'inC')
    return f, lp, out, pid_en, en


def groups(parent, names):
    g = parent.add(nb.Folder('Groups')).at(2, 2, 10)
    for i, n in enumerate(sorted(set(names))):
        w = g.add(nb.comp(n, 'control:StringWritable')).at(2, 2 + 7 * i, 10)
        fb = nb.status_value('string', '')
        fb.name = 'fallback'
        w.add(fb)
    return g
