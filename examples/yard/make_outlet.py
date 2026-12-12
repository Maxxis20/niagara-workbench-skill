"""make_outlet.py - S1/S2 of the housing yard: the OUTLET type (one parking place), its 24 copies from outlets.json,
the outlet feeder's group limit and the bench model of the places.

  /Yard/Outlets/Param   the outlet parameters shared by every place (lead curve, timers, limits; kept over an apply)
  /Yard/Outlets/Group   GroupLimit Program: feeder limit, rank, rotation, start limit; grants g_<id> / gc_<id>
  /Yard/Outlets/P01..   THE OUTLET TYPE: operator values, meter input, Core (Outlet Program), the contactor chain
                        Heat_Out = And(Core.rq, Group grant, not overload, Enabled), Cabin_Out likewise, status
                        points, alarms (overload: class A; no load, max on-time: notes, class C)
  /Yard/OutletSim       OutletModel Program (every place) and the test inputs Plug_<id>, Flt_<id>, Arm
"""
import plantlib as L
from plantlib import nb, in10

DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
DAYN = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
KIND = {'current': 0, 'energy': 1, 'none': 2}
# name, value, unit, precision, reason (README)
PARAMS = [
    ('CT1', 5.0, 'C', 1, 'lead curve breakpoint 1: at and above +5 degC no heating; just below 0.5 h'),
    ('CH1', 0.5, 'h', 2, ''), ('CT2', 0.0, 'C', 1, ''), ('CH2', 0.5, 'h', 2, ''),
    ('CT3', -5.0, 'C', 1, ''), ('CH3', 1.0, 'h', 2, ''), ('CT4', -10.0, 'C', 1, ''), ('CH4', 1.0, 'h', 2, ''),
    ('CT5', -20.0, 'C', 1, ''), ('CH5', 2.0, 'h', 2, 'below -20 degC: 2 h'),
    ('Warm_T', 5.0, 'C', 1, 'no heating at or above, back 1 K below'),
    ('Off_Min', 15.0, 'min', 0, 'off 15 min after the departure'),
    ('Cabin_Min', 30.0, 'min', 0, 'cabin socket only in the last 30 min'), ('Cabin_T', 0.0, 'C', 1, 'cabin only below 0 degC'),
    ('Max_On_H', 3.0, 'h', 1, 'caps a forgotten plug'), ('Est_kW', 0.6, 'kW', 2, 'unmetered: on-time x 0.6 kW'),
    ('Cabin_kW', 1.5, 'kW', 2, 'cabin heater, planned'), ('NoLoad_A', 0.3, 'A', 2, ''), ('NoLoad_S', 60.0, 's', 0, ''),
    ('Ovl_A', 12.0, 'A', 1, '10 A continuous per socket is usual'), ('Ovl_S', 5.0, 's', 0, ''),
    ('Feeder_kW', 18.0, 'kW', 1, 'the outlet feeder'), ('Slice_S', 600.0, 's', 0, 'rotation slice 10 min'),
    ('Max_Starts', 2.0, None, 0, 'starts per window'), ('Start_Win_S', 10.0, 's', 0, ''),
    ('Pr_Bin', 30.0, 'min', 0, 'departures within 30 min share the rotation'),
]
SLOT = {'CT1': 'ct1', 'CT2': 'ct2', 'CT3': 'ct3', 'CT4': 'ct4', 'CT5': 'ct5', 'CH1': 'ch1', 'CH2': 'ch2', 'CH3': 'ch3',
        'CH4': 'ch4', 'CH5': 'ch5', 'Warm_T': 'warmT', 'Off_Min': 'offMin', 'Cabin_Min': 'cabinMin',
        'Cabin_T': 'cabinT', 'Max_On_H': 'maxOnH', 'Est_kW': 'estKw', 'Cabin_kW': 'cabinKw', 'NoLoad_A': 'noLoadA',
        'NoLoad_S': 'noLoadS', 'Ovl_A': 'ovlA', 'Ovl_S': 'ovlS'}
STATES = ['IDLE', 'WAITING', 'HEATING', 'QUEUED', 'NO LOAD', 'OVERLOAD', 'MAX TIME', 'OFF', 'WARM']


def hours(t):
    if t is None:
        return -1.0
    h, m = t.split(':')
    return round(int(h) + int(m) / 60.0, 4)


def build(ctx):
    cfg = ctx.cfg['outlets']['outlets']
    ids = [o['place'] for o in cfg]
    assert len(ids) == len(set(ids)), 'place ids twice in outlets.json'
    top = L.Sheet(ctx.root, 'Outlets')
    # ---- shared parameters
    PS = L.Sheet(top.f, 'Param')
    par = {}
    for nm, v, u, pr, _ in PARAMS:
        par[nm] = ctx.keep(PS.nw(nm, v, u, pr))
    ck = ctx.clock
    # ---- the model first (its outputs feed the places' meter inputs)
    SS = L.Sheet(ctx.root, 'OutletSim')
    plug = {i: SS.bw('Plug_' + i, False) for i in ids}
    flt = {i: SS.nw('Flt_' + i, 0.0, None, 0) for i in ids}
    arm = SS.bw('Arm', False)
    ins = {'arm': ('B', arm)}
    for i in ids:
        ins['plug_' + i] = ('B', plug[i])
        ins['flt_' + i] = ('N', flt[i])
        ins['heat_' + i] = ('B', False)
        ins['cab_' + i] = ('B', False)
    ins['limKw'] = ('N', par['Feeder_kW'])
    outs = [('kw', 'N'), ('maxOverS', 'N'), ('maxKw', 'N')]
    for i in ids:
        outs += [('i_' + i, 'N'), ('e_' + i, 'N'), ('pw_' + i, 'N'), ('tk_' + i, 'N'), ('trip_' + i, 'N', -1.0)]
    model = SS.prog('Model', 'OutletModel', ins, outs,
                    [('ids', 'T', ','.join(ids)), ('engKw', 'D', 0.55), ('cabKw', 'D', 1.5), ('ovlA', 'D', 13.0)],
                    show=False)
    for nm, sl, u, pr in (('Actual_kW', 'kw', 'kW', 2), ('Max_Over_S', 'maxOverS', 's', 1), ('Max_kW', 'maxKw', 'kW', 2)):
        ctx.pt(SS, nm, (model, sl), u, pr)
    for i in ids:
        ctx.pt(SS, 'True_kWh_' + i, (model, 'tk_' + i), 'kWh', 3)
        ctx.pt(SS, 'Trip_S_' + i, (model, 'trip_' + i), 's', 1)
    ctx.power('Outlets', (model, 'kw'))
    # ---- the group limit
    GS = L.Sheet(top.f, 'Group')
    flex = ctx.flex.get('Outlet_kW_Max', 999.0)
    gin = {'feederKw': ('N', par['Feeder_kW']), 'flexKw': ('N', flex), 'sliceS': ('N', par['Slice_S']),
           'maxStarts': ('N', par['Max_Starts']), 'startWinS': ('N', par['Start_Win_S']), 'prBin': ('N', par['Pr_Bin'])}
    for i in ids:
        gin.update({'rq_' + i: ('B', False), 'rc_' + i: ('B', False), 'kwE_' + i: ('N', 0.6), 'kwC_' + i: ('N', 0.0),
                    'pr_' + i: ('N', 9999.0)})
    gin['arm'] = ('B', arm)
    gout = [('limitKw', 'N'), ('plannedKw', 'N'), ('nOn', 'N'), ('nWait', 'N'), ('starts10', 'N'), ('maxStarts10', 'N'),
            ('rotations', 'N'),
            ('log', 'S')]
    for i in ids:
        gout += [('g_' + i, 'B'), ('gc_' + i, 'B')]
    grp = GS.prog('Limit', 'GroupLimit', gin, gout, [('ids', 'T', ','.join(ids))], show=False)
    for nm, sl, u, pr in (('Limit_kW', 'limitKw', 'kW', 1), ('Planned_kW', 'plannedKw', 'kW', 2), ('N_On', 'nOn', None, 0),
                          ('N_Wait', 'nWait', None, 0), ('Starts_10s', 'starts10', None, 0),
                          ('Rotations', 'rotations', None, 0), ('Max_Starts_10s', 'maxStarts10', None, 0)):
        ctx.pt(GS, nm, (grp, sl), u, pr)
    ctx.pt(GS, 'Log', (grp, 'log'), kind='S')
    ctx.pt(GS, 'Actual_kW', (model, 'kw'), 'kW', 2)
    # ---- the places: THE OUTLET TYPE, one copy per json entry
    places = {}
    for o in cfg:
        places[o['place']] = outlet(ctx, top, o, par, grp, model, plug)
    ctx.outlets = {'top': top, 'group': grp, 'model': model, 'places': places, 'ids': ids}
    return ctx


def outlet(ctx, top, o, par, grp, model, plug):
    i = o['place']
    S = L.Sheet(top.f, i)
    kind = KIND[o['meter']]
    deps = [ctx.keep(S.nw('Dep_' + DAYN[k], hours(o['dep'].get(DAYS[k])), 'h', 2)) for k in range(7)]
    one = ctx.keep(S.nw('One_Off', -1.0, 'h', 2))
    en = ctx.keep(S.bw('Enabled', True))
    cab_en = ctx.keep(S.bw('Cabin_En', bool(o.get('cabin'))))
    man = S.bw('Manual_On', False)
    rst = S.bw('Reset', False)
    b = o.get('binding', 'model')
    ia = eg = None
    if kind == 0:
        ia = in10(nb.null_fallback(S.nw('I_A', 0.0, 'A', 2)), (model, 'i_' + i) if b == 'model' else None)
    if kind == 1:
        eg = in10(nb.null_fallback(S.nw('E_Reg', 0.0, 'kWh', 3)), (model, 'e_' + i) if b == 'model' else None)
    ins = {'yearH': ('N', (ctx.clock, 'yearH')), 'hour': ('N', (ctx.clock, 'hour')), 'wday': ('N', (ctx.clock, 'wday')),
           'month': ('N', (ctx.clock, 'month')), 'tout': ('N', ctx.io['Tout'])}
    for k in range(7):
        ins['dep%d' % k] = ('N', deps[k])
    ins.update({'oneOff': ('N', one), 'enabled': ('B', en), 'cabinEn': ('B', cab_en), 'manual': ('B', man),
                'reset': ('B', rst), 'iA': ('N', ia if ia is not None else 0.0),
                'eReg': ('N', eg if eg is not None else 0.0), 'grantE': ('B', (grp, 'g_' + i)),
                'heatOut': ('B', False), 'cabinOut': ('B', False), 'monthsIn': ('S', '')})
    for nm, sl in SLOT.items():
        ins[sl] = ('N', par[nm])
    outs = [('rq', 'B'), ('rc', 'B'), ('kwE', 'N', 0.6), ('kwC', 'N'), ('ttd', 'N', -1.0), ('pr', 'N', 9999.0),
            ('lead', 'N'), ('onAt', 'N', -1.0), ('depAt', 'N', -1.0), ('state', 'N'), ('stateText', 'S'), ('ovl', 'B'),
            ('noLoadNote', 'B'), ('maxNote', 'B'), ('oneOffPending', 'B'), ('oneOffAt', 'N', -1.0), ('lostS', 'N'),
            ('heatedS', 'N'), ('sessOnS', 'N'), ('eMonth', 'N'), ('eLast', 'N'), ('eTotal', 'N'), ('estimated', 'B'),
            ('months', 'S'), ('note', 'S'), ('onEdge', 'N', -1.0), ('offEdge', 'N', -1.0),
            ('cabOnEdge', 'N', -1.0), ('iShow', 'N', -1.0), ('loadSeen', 'B'), ('hasDep', 'B')]
    core = S.prog('Core', 'Outlet', ins, outs, [('meterKind', 'D', kind), ('hasCabin', 'D', 1 if o.get('cabin') else 0)],
                  show=False)
    # the contactor chain: the interlock acts on the final value
    nov = S.not_('Not_Ovl', (core, 'ovl'))
    h_and = S.and_('Heat_And', (core, 'rq'), (grp, 'g_' + i), nov, en)
    heat = in10(nb.null_fallback(S.bw('Heat_Out', False)), h_and)
    c_and = S.and_('Cabin_And', (core, 'rc'), (grp, 'gc_' + i), nov, en)
    cabin = in10(nb.null_fallback(S.bw('Cabin_Out', False)), c_and)
    nb.link(heat, 'out', core, 'heatOut')
    nb.link(cabin, 'out', core, 'cabinOut')
    if b == 'model':
        nb.link(heat, 'out', model, 'heat_' + i)
        nb.link(cabin, 'out', model, 'cab_' + i)
    # group inputs
    for sl, gs in (('rq', 'rq_'), ('rc', 'rc_'), ('kwE', 'kwE_'), ('kwC', 'kwC_'), ('pr', 'pr_')):
        nb.link(core, sl, grp, gs + i)
    # status points (page, tests)
    pts = {}
    for nm, sl, u, pr in (('State', 'state', None, 0), ('TTD_Min', 'ttd', 'min', 1), ('Lead_H', 'lead', 'h', 2),
                          ('On_At', 'onAt', 'h', 2), ('Dep_At', 'depAt', 'h', 2), ('One_Off_At', 'oneOffAt', 'h', 2),
                          ('Lost_S', 'lostS', 's', 0), ('Heated_S', 'heatedS', 's', 0), ('Sess_On_S', 'sessOnS', 's', 0),
                          ('E_Month', 'eMonth', 'kWh', 3), ('E_Last', 'eLast', 'kWh', 3), ('E_Total', 'eTotal', 'kWh', 3),
                          ('Kw_Plan', 'kwE', 'kW', 2), ('On_Edge', 'onEdge', 'h', 3), ('Off_Edge', 'offEdge', 'h', 3),
                          ('Cabin_On_Edge', 'cabOnEdge', 'h', 3), ('Current_A', 'iShow', 'A', 2)):
        pts[nm] = ctx.pt(S, nm, (core, sl), u, pr)
    # "a time is set" for the page: -1 means none, and the pop-up shows the word none instead of -1.00 hr
    for k in range(7):
        S.ge('Has_' + DAYN[k], deps[k], 0.0)
    S.ge('Has_One_Off', one, 0.0)
    S.ge('Has_One_Off_At', pts['One_Off_At'], 0.0)
    for nm, sl in (('State_Text', 'stateText'), ('Note', 'note'), ('Months', 'months')):
        ctx.pt(S, nm, (core, sl), kind='S')
    for nm, sl in (('Load_Seen', 'loadSeen'), ('Has_Dep', 'hasDep'), ('Estimated', 'estimated'), ('One_Off_Pending', 'oneOffPending'), ('Grant', ('g_' + i)),
                   ('Grant_Cabin', 'gc_' + i)):
        ctx.pt(S, nm, (grp, sl) if sl.startswith('g') and sl.endswith(i) else (core, sl), kind='B')
    ctx.alarm(S, 'Ovl_Alm', (core, 'ovl'), 'A', '%s overload: outlet off until reset' % i)
    ctx.alarm(S, 'NoLoad_Note', (core, 'noLoadNote'), 'C', '%s no load: not plugged, heater broken or breaker tripped' % i)
    ctx.alarm(S, 'Max_Note', (core, 'maxNote'), 'C', '%s maximum on-time reached' % i)
    nm = S.f.add(nb.comp('Name', 'kitControl:StringConst'))
    v = nb.status_value('string', '%s  apartment %s  (%s meter)' % (i, o.get('apartment', '-'), o['meter']))
    v.name = 'out'
    nm.add(v)
    S.place(nm, 4)
    S.f.add(nb.PxView('Faceplate', 'file:^px/yard/Outlet.px'))
    return S
