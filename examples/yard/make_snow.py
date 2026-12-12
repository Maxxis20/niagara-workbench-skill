"""make_snow.py - part S3: snow melting (the full prompt, SNOWZONE), called by make_program.py as build(ctx). Data: zones.json
('snow', 'snow_set', 'slab_model').

One builder for every zone (`zone()`), the zone list from data; the output kind a parameter per zone:
  steps      contactor steps Step1..StepN (BooleanWritables), step k on at Out_Pct >= k x 100/N
  thyristor  Thyristor_Pct 0..100 % (AO)
  valve      Valve_Pct 0..100 % (AO of a hydronic valve; heat taken as proportional to the opening)
Folders: Snow/Set (shared operator values), Snow/<zone> (one wire sheet per zone), SnowSim (the slab models and
their test inputs). Per zone, in wire order:
  Slab_T, Wet, Wet_Fault (inputs: in10 = the model now, a driver point later; null fallback)
  Slab_Bad = Or(StatusDemux fault/down/stale/null, out of -40..+80 C); Wet_Bad = Or(Wet_Fault, its status)
  Cut = the cold cut-out latch in blocks: on below Cut_Lo_C (-15), off above Cut_Hi_C (-14)
  Ctl (Program SnowZone) -> Demand_Pct
  Capped = Minimum(Demand_Pct, Cap_Pct)   Cap_Pct = the site budget's cap (ctx.flex Snow_Cap_Pct, 100 alone)
  Interlock = Or(Cut, Not(Enable), Demand null)  ->  Cmd = NumericSwitch(Interlock, 0, Capped) -> Out_Pct
  output kind -> Power_kW (ctx.power) -> back into Ctl (energy, on-hours) and the slab model
  Alm_Sensor (class B) = Ctl.fault (Slab_Bad, Wet_Bad, valid(wet); 10 s start grace in the Program)
  page booleans Hold, Melt, After_Run, Blocked (cut-out, shed by the site cap or disabled), Heating (Power_kW > 0)
  latched edge times for the tests (model s): Wet_Edge_S, On_Edge_S, Off_Edge_S, Aft_Start_S, Aft_End_S,
  Aft_Last_Min, Fault_Edge_S, Fb_Edge_S; SnowSim/<z>_Stop_S, _Clear_S, _Fault_S
"""
import json
import os

import plantlib as L
from plantlib import nb, in10, wire

HERE = os.path.dirname(os.path.abspath(__file__))
STATES = '0 IDLE, 1 HOLD, 2 MELT, 3 AFTER-RUN, 4 BLOCKED (cold cut-out), 5 FALLBACK (sensor fault)'


def cfg():
    with open(os.path.join(HERE, 'zones.json')) as f:
        return json.load(f)


def addn(S, name, parts, u='kW', prec=2):
    """Sum of any number of values with 4-input Add blocks."""
    while len(parts) > 4:
        parts = [S.add(None, *parts[i:i + 4], u=u, prec=prec) for i in range(0, len(parts), 4)]
    return S.add(name, *parts, u=u, prec=prec) if len(parts) > 1 else parts[0]


SET = (('melt_on_c', 'Melt_On_C', 'C', -5, 10), ('melt_off_c', 'Melt_Off_C', 'C', -5, 15),
       ('after_run_min', 'After_Run_min', 'min', 0, 240), ('cut_lo_c', 'Cut_Lo_C', 'C', -40, 0),
       ('cut_hi_c', 'Cut_Hi_C', 'C', -40, 0), ('hold_c', 'Hold_C', 'C', -10, 2), ('hold_max_c', 'Hold_Max_C', 'C', -10, 10),
       ('fallback_c', 'Fallback_C', 'C', -10, 10))


EDGES = {'wetEdgeS': 'Wet_Edge_S', 'onEdgeS': 'On_Edge_S', 'offEdgeS': 'Off_Edge_S', 'aftStartS': 'Aft_Start_S',
         'aftEndS': 'Aft_End_S', 'aftLastMin': 'Aft_Last_Min', 'faultEdgeS': 'Fault_Edge_S', 'fbEdgeS': 'Fb_Edge_S'}


def snow_set(ctx, F, Z):
    """Snow/Set: the shared operator values (json key, point name, unit, min, max), kept over an apply."""
    S = L.Sheet(F.f, 'Set')
    return {key: ctx.keep(S.nw(name, float(Z['snow_set'][key]), u, 1, lo, hi)) for key, name, u, lo, hi in SET}


def zone(ctx, F, SIM, z, P, Z):
    zid = z['id']
    S = L.Sheet(F.f, zid)
    S.sconst('Name', z['name'])
    slab = nb.null_fallback(S.nw('Slab_T', 0.0, 'C', 2))
    wet = nb.null_fallback(S.bw('Wet', False, 'wet', 'dry'))
    wflt = nb.null_fallback(S.bw('Wet_Fault', False, 'FAULT', 'ok'))
    hold = ctx.keep(S.bw('Hold_Enable', False, 'hold', 'off'))
    en = ctx.keep(S.bw('Enable', True, 'enabled', 'disabled'))
    S.col()
    dm = S.blk('StatusDemux', 'Slab_Status', [('in', slab)])
    rng = S.or_('Slab_Range', S.lt('Slab_Lo', slab, -40.0), S.gt('Slab_Hi', slab, 80.0))
    sbad = S.or_('Slab_Bad', (dm, 'fault'), (dm, 'down'), (dm, 'stale'), (dm, 'nullStatus'), rng)
    wbad = S.or_('Wet_Bad', wflt)       # a boolean contact has no status to lose: the Program also checks valid(wet)
    S.col()
    tout = ctx.io['Tout']
    lo = S.lt('Cut_Lo', tout, P['cut_lo_c'])
    hi = S.gt('Cut_Hi', tout, P['cut_hi_c'])
    cut = S.blk('Or', 'Cut', [('inA', lo)])
    wire(cut, 'inB', S.and_('Cut_Keep', cut, S.not_('Cut_Not_Hi', hi)))
    S.col()
    sm = Z['slab_model']
    ctl = S.prog('Ctl', 'SnowZone', {
        'slabT': ('N', slab), 'slabBad': ('B', sbad), 'wet': ('B', wet), 'wetBad': ('B', wbad), 'tout': ('N', tout),
        'snowing': ('B', ctx.io['Snowing']), 'hold': ('B', hold), 'cut': ('B', cut), 'ms': ('N', (ctx.clock, 'modelS')),
        'price': ('N', ctx.flex.get('Price', 1.0)), 'pKw': ('N', None),
        'onC': ('N', P['melt_on_c']), 'offC': ('N', P['melt_off_c']), 'afterMin': ('N', P['after_run_min']),
        'holdC': ('N', P['hold_c']), 'holdMaxC': ('N', P['hold_max_c']), 'fbC': ('N', P['fallback_c'])},
        [('demand', 'N'), ('state', 'N'), ('stateText', 'S'), ('kWh', 'N'), ('onH', 'N'), ('aftMin', 'N'),
         ('fault', 'B'), ('holding', 'B'), ('melt', 'B'), ('aftRun', 'B')] + [(x, 'N', -1.0) for x in EDGES],
        [('kw', 'D', z['kw']), ('area', 'D', z['area_m2']), ('uval', 'D', sm['u_w_m2k'])])
    S.col()
    dem = ctx.pt(S, 'Demand_Pct', (ctl, 'demand'), '%', 0)
    cap = ctx.pt(S, 'Cap_Pct', ctx.flex.get('Snow_Cap_Pct', 100.0), '%', 0)
    capd = S.min('Capped', dem, cap, u='%', prec=0)
    ddm = S.blk('StatusDemux', 'Demand_Status', [('in', dem)])
    ilk = S.or_('Interlock', cut, S.not_('Disabled', en), (ddm, 'nullStatus'))
    cmd = S.nsw('Cmd', ilk, 0.0, capd, '%', 0)
    outp = ctx.pt(S, 'Out_Pct', cmd, '%', 0)
    S.col()
    kind = z['output']
    if kind == 'steps':
        n = int(z['steps'])
        parts = []
        for k in range(1, n + 1):
            on = S.ge('Step%d_On' % k, outp, k * 100.0 / n - 0.5)
            st = ctx.pt(S, 'Step%d' % k, on, kind='B')
            parts.append(S.nsw('Step%d_kW' % k, st, z['kw'] / n, 0.0, 'kW', 2))
        kw = addn(S, 'Power_Sum', parts)
    elif kind in ('thyristor', 'valve'):
        ctx.pt(S, 'Thyristor_Pct' if kind == 'thyristor' else 'Valve_Pct', outp, '%', 0)
        kw = S.mul('Power_Calc', outp, z['kw'] / 100.0, u='kW', prec=2)
    else:
        raise ValueError('snow zone %s: output %r (steps, thyristor, valve)' % (zid, kind))
    S.col()
    pw = ctx.pt(S, 'Power_kW', kw, 'kW', 2)
    wire(ctl, 'pKw', pw)
    ctx.power(z['power'], pw)
    ctx.pt(S, 'Cut_Out', cut, kind='B')
    ctx.pt(S, 'State', (ctl, 'state'), None, 0)
    ctx.pt(S, 'State_Text', (ctl, 'stateText'), kind='S')
    ctx.pt(S, 'Energy_kWh', (ctl, 'kWh'), 'kWh', 2)
    ctx.pt(S, 'On_H', (ctl, 'onH'), 'h', 2)
    ctx.pt(S, 'After_Min', (ctl, 'aftMin'), 'min', 0)
    S.col()
    # operator page booleans
    ctx.pt(S, 'Hold', (ctl, 'holding'), kind='B')
    ctx.pt(S, 'Melt', (ctl, 'melt'), kind='B')
    ctx.pt(S, 'After_Run', (ctl, 'aftRun'), kind='B')
    shed = S.and_('Shed', S.gt('Dem_On', dem, 0.5), S.lt('Cap_Below', cap, dem))
    ctx.pt(S, 'Blocked', S.or_('Blocked_Or', cut, shed, S.not_('Disabled_2', en)), kind='B')
    ctx.pt(S, 'Heating', S.gt('Heat_On', pw, 0.01), kind='B')
    S.col()
    for x in EDGES:                          # latched edge times (model s) for the tests
        ctx.pt(S, EDGES[x], (ctl, x), None, 0 if x != 'aftLastMin' else 2)
    S.col()
    # the alarm is the Program's fault: Slab_Bad / Wet_Bad / valid(wet) after a 10 s start grace
    ctx.alarm(S, 'Alm_Sensor', (ctl, 'fault'), 'B',
              'Snow melting %s: ground or moisture sensor fault, running on outdoor temperature and snowfall'
              % z['name'])
    # ---- the slab model (SnowSim) and its test inputs
    fs = SIM['S'].bw(zid + '_Slab_Fault', False, 'FAULT', 'ok')
    fw = SIM['S'].bw(zid + '_Wet_Fault', False, 'FAULT', 'ok')
    m = SIM['S'].prog(zid + '_Slab', 'SlabModel', {
        'pKw': ('N', pw), 'tout': ('N', (ctx.wx, 'tout')), 'snowRate': ('N', (ctx.wx, 'snowRate')),
        'rainRate': ('N', (ctx.wx, 'rainRate')), 'reset': ('B', SIM['Reset']), 'slabFault': ('B', fs),
        'wetFault': ('B', fw), 'ms': ('N', (ctx.clock, 'modelS'))},
        [('slabT', 'N'), ('slabTrue', 'N'), ('wet', 'B'), ('wetFlt', 'B'), ('snowMm', 'N'), ('waterMm', 'N'),
         ('clear', 'B'), ('stopS', 'N', -1.0), ('clearS', 'N', -1.0), ('faultS', 'N', -1.0)],
        [('area', 'D', z['area_m2']), ('uval', 'D', sm['u_w_m2k']), ('cap', 'D', sm['c_j_m2k']),
         ('latent', 'D', sm['latent_j_kg']), ('dryMmh', 'D', sm['dry_mm_h']), ('dryAbove', 'D', sm['dry_above_c']),
         ('filmMax', 'D', sm['film_max_mm'])])
    in10(slab, (m, 'slabT'))
    in10(wet, (m, 'wet'))
    in10(wflt, (m, 'wetFlt'))
    for nm, sl, u, pr in (('_Slab_True_C', 'slabTrue', 'C', 2), ('_Snow_mm', 'snowMm', None, 3),
                          ('_Water_mm', 'waterMm', None, 3)):
        ctx.pt(SIM['S'], zid + nm, (m, sl), u, pr)
    ctx.pt(SIM['S'], zid + '_Clear', (m, 'clear'), kind='B')
    for sl, nm in (('stopS', '_Stop_S'), ('clearS', '_Clear_S'), ('faultS', '_Fault_S')):
        ctx.pt(SIM['S'], zid + nm, (m, sl), 's', 0)
    return S


def build(ctx):
    Z = cfg()
    F = L.Sheet(ctx.root, 'Snow')
    P = snow_set(ctx, F, Z)
    SIM = {'S': L.Sheet(ctx.root, 'SnowSim')}
    SIM['Reset'] = SIM['S'].bw('Reset', False, 'RESET', '-')
    for z in Z['snow']:
        zone(ctx, F, SIM, z, P, Z)
