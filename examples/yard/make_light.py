"""make_light.py - part S3: lighting (the full prompt, LIGHTGROUP, with the astronomical clock and the lux
logic), called by make_program.py as build(ctx). Data: lights.json (site lat / lon, the 8 groups).

Folders:
  Light/Set     operator values (offsets, lux levels and times, night dim, stair timer, lamp fault): kept over an apply
  Light/Astro   AstroClock (Program): sunrise / sunset / elevation from the clock's doy, hour, utc and lat / lon;
                Clock_Dark = after sunset + On_Offset_min or before sunrise - Off_Offset_min
  Light/Lux     Lux (in10 = IO/Lux) -> Lux_Bad (status, range) -> LuxSense (Program): Lux_Dark, Lux_Fault;
                Dark = Or(Clock_Dark, And(Lux_Dark, Not(Lux_Fault)))  (the darker wins, the clock alone on a fault)
  Light/<id>    one LIGHTGROUP per lights.json entry (one builder `group()`): Ctl (LightGroup) -> Demand_Pct ->
                Hand_On / Hand_Off switches (NumericSwitch) -> Level (the dimmer AO) -> Relay (contactor), Current_A
                (input) -> Power_kW; Alm_Lamp (class B)
  Light/Total   Lights_kW (ctx.power 'Lights')
  LightSim      per group a LampModel (current from the level, lamp fault test input), PIR / button test inputs
"""
import plantlib as L
from plantlib import nb, in10, wire
from make_snow import addn

KINDS = {'plain': 0, 'yard': 1, 'stair': 2}
GEDGES = {'onEdgeH': ('On_Edge_H', 'h', 3), 'offEdgeH': ('Off_Edge_H', 'h', 3), 'onEdgeS': ('On_Edge_S', 's', 0),
          'offEdgeS': ('Off_Edge_S', 's', 0), 'chgH': ('Chg_H', 'h', 3), 'chgFrom': ('Chg_From', '%', 0),
          'chgTo': ('Chg_To', '%', 0), 'trigOffS': ('Trig_Off_S', 's', 0), 'holdEndS': ('Hold_End_S', 's', 0),
          'lowStartS': ('Low_Start_S', 's', 0), 'faultEdgeS': ('Fault_Edge_S', 's', 0)}
XEDGES = {'lowEdgeS': 'Low_Edge_S', 'darkEdgeS': 'Dark_Edge_S', 'highEdgeS': 'High_Edge_S',
          'lightEdgeS': 'Light_Edge_S', 'stuckStartS': 'Stuck_Start_S', 'faultEdgeS': 'Fault_Edge_S'}
STATES = '0 OFF, 1 ON, 2 NIGHT DIM, 3 ORIENTATION, 4 HELD (PIR / button), 5 HAND ON, 6 HAND OFF'
SET = (('On_Offset_min', 15.0, 'min', 0, 120), ('Off_Offset_min', 15.0, 'min', 0, 120),
       ('Dark_Lx', 20.0, None, 0, 1000), ('Dark_S', 120.0, 's', 0, 3600), ('Light_Lx', 40.0, None, 0, 1000),
       ('Light_S', 300.0, 's', 0, 3600), ('Fault_Lx', 5.0, None, 0, 100), ('Fault_H', 2.0, 'h', 0.1, 24),
       ('Fault_El', 10.0, None, 0, 60), ('Night_From_h', 23.0, 'h', 0, 24), ('Night_To_h', 5.0, 'h', 0, 24),
       ('Yard_Night_Pct', 30.0, '%', 0, 100), ('Yard_PIR_S', 300.0, 's', 0, 3600), ('Stair_Hold_S', 180.0, 's', 0, 3600),
       ('Stair_Night_Pct', 10.0, '%', 0, 100), ('Lamp_Ratio', 0.7, None, 0.1, 1.0), ('Lamp_S', 60.0, 's', 0, 3600),
       ('Learn_H', 10.0, 'h', 0.1, 100))


def group(ctx, F, SIM, g, P, dark):
    gid = g['id']
    kind = KINDS[g['kind']]
    S = L.Sheet(F.f, gid)
    S.sconst('Name', '%s (%s)' % (g['name'], g['kind']))
    pir = nb.null_fallback(S.bw('PIR', False, 'presence', '-')) if kind in (1, 2) else None
    btn = nb.null_fallback(S.bw('Button', False, 'pressed', '-')) if kind == 2 else None
    man_on = ctx.keep(S.bw('Hand_On', False, 'HAND ON', 'auto'))
    man_off = ctx.keep(S.bw('Hand_Off', False, 'HAND OFF', 'auto'))
    cur = nb.null_fallback(S.nw('Current_A', 0.0, 'A', 2))
    S.col()
    ctl = S.prog('Ctl', 'LightGroup', {
        'dark': ('B', dark), 'hour': ('N', (ctx.clock, 'hour')), 'pir': ('B', pir if pir is not None else False),
        'button': ('B', btn if btn is not None else False), 'amps': ('N', cur), 'levelOut': ('N', None),
        'manOn': ('B', man_on), 'manOff': ('B', man_off), 'nightFrom': ('N', P['Night_From_h']),
        'nightTo': ('N', P['Night_To_h']), 'yardPct': ('N', P['Yard_Night_Pct']), 'yardPirS': ('N', P['Yard_PIR_S']),
        'stairPct': ('N', P['Stair_Night_Pct']), 'holdS': ('N', P['Stair_Hold_S']), 'lampRatio': ('N', P['Lamp_Ratio']),
        'lampS': ('N', P['Lamp_S']), 'learnH': ('N', P['Learn_H']), 'ms': ('N', (ctx.clock, 'modelS'))},
        [('level', 'N'), ('state', 'N'), ('stateText', 'S'), ('burnH', 'N'), ('nomA', 'N'), ('learned', 'B'),
         ('lampFault', 'B'), ('heldS', 'N')] + [(x, 'N', -1.0) for x in GEDGES],
        [('kind', 'D', kind)])
    S.col()
    dem = ctx.pt(S, 'Demand_Pct', (ctl, 'level'), '%', 0)
    hand = S.nsw('Lvl_Hand_On', man_on, 100.0, dem, '%', 0)
    lvl = S.nsw('Lvl_Hand_Off', man_off, 0.0, hand, '%', 0)
    level = ctx.pt(S, 'Level', lvl, '%', 0)
    wire(ctl, 'levelOut', level)
    lit = S.gt('Lit', level, 0.5)
    ctx.pt(S, 'Relay', lit, kind='B')
    ctx.pt(S, 'On', lit, kind='B')
    ctx.pt(S, 'Dimmed', S.and_('Dim_And', lit, S.lt('Below_100', level, 99.5)), kind='B')
    pw = ctx.pt(S, 'Power_kW', S.mul('Power_Calc', cur, 0.23, u='kW', prec=3), 'kW', 3)
    S.col()
    ctx.pt(S, 'State', (ctl, 'state'), None, 0)
    ctx.pt(S, 'State_Text', (ctl, 'stateText'), kind='S')
    ctx.pt(S, 'Burn_H', (ctl, 'burnH'), 'h', 2)
    ctx.pt(S, 'Nom_A', (ctl, 'nomA'), 'A', 3)
    ctx.pt(S, 'Learned', (ctl, 'learned'), kind='B')
    ctx.pt(S, 'Held_S', (ctl, 'heldS'), 's', 0)
    S.col()
    for x, (nm, u, pr) in GEDGES.items():     # latched edges for the tests (-1 = none since the last clock jump)
        ctx.pt(S, nm, (ctl, x), u, pr)
    ctx.alarm(S, 'Alm_Lamp', (ctl, 'lampFault'), 'B',
              'Lighting %s: lamp fault (current below 70 %% of the learned nominal)' % g['name'])
    # ---- the model (LightSim)
    Q = SIM
    lf = Q.bw(gid + '_Lamp_Fault', False, 'FAULT', 'ok')
    m = Q.prog(gid + '_Lamp', 'LampModel', {'level': ('N', level), 'lampFault': ('B', lf)}, [('amps', 'N')],
               [('nomW', 'D', g['nominal_w'])])
    in10(cur, (m, 'amps'))
    if pir is not None:
        in10(pir, Q.bw(gid + '_PIR', False, 'presence', '-'))
    if btn is not None:
        in10(btn, Q.bw(gid + '_Button', False, 'pressed', '-'))
    return pw


def build(ctx):
    cfg = ctx.cfg['lights']
    site = cfg['site']
    F = L.Sheet(ctx.root, 'Light')
    SS = L.Sheet(F.f, 'Set')
    P = {k: ctx.keep(SS.nw(k, v, u, 2 if v < 1 else 1, lo, hi)) for k, v, u, lo, hi in SET}
    # ---- astronomical clock
    A = L.Sheet(F.f, 'Astro')
    ast = A.prog('Astro', 'AstroClock', {'doy': ('N', (ctx.clock, 'doy')), 'hour': ('N', (ctx.clock, 'hour')),
                                         'utc': ('N', (ctx.clock, 'utc')), 'onOff': ('N', P['On_Offset_min']),
                                         'offOff': ('N', P['Off_Offset_min'])},
                 [('sunrise', 'N'), ('sunset', 'N'), ('noon', 'N'), ('sunEl', 'N'), ('polar', 'N'), ('clockDark', 'B'),
                  ('riseText', 'S'), ('setText', 'S'), ('onText', 'S'), ('offText', 'S')],
                 [('lat', 'D', site['lat']), ('lon', 'D', site['lon'])])
    A.col()
    for nm, sl, u, pr in (('Sunrise_H', 'sunrise', 'h', 3), ('Sunset_H', 'sunset', 'h', 3), ('Noon_H', 'noon', 'h', 3),
                          ('Sun_El', 'sunEl', None, 2), ('Polar', 'polar', None, 0)):
        ctx.pt(A, nm, (ast, sl), u, pr)
    A.col()
    for nm, sl in (('Sunrise_Text', 'riseText'), ('Sunset_Text', 'setText'), ('On_Text', 'onText'),
                   ('Off_Text', 'offText')):
        ctx.pt(A, nm, (ast, sl), kind='S')
    cdark = ctx.pt(A, 'Clock_Dark', (ast, 'clockDark'), kind='B')
    # ---- lux sensor and the dark decision
    X = L.Sheet(F.f, 'Lux')
    lux = in10(nb.null_fallback(X.nw('Lux', 0.0, None, 1)), ctx.io['Lux'])
    dm = X.blk('StatusDemux', 'Lux_Status', [('in', lux)])
    lbad = X.or_('Lux_Bad', (dm, 'fault'), (dm, 'down'), (dm, 'stale'), (dm, 'nullStatus'), X.lt('Lux_Neg', lux, -1.0))
    X.col()
    ls = X.prog('Sense', 'LuxSense', {'lux': ('N', lux), 'luxBad': ('B', lbad), 'sunEl': ('N', (ast, 'sunEl')),
                                      'darkLx': ('N', P['Dark_Lx']), 'darkS': ('N', P['Dark_S']),
                                      'lightLx': ('N', P['Light_Lx']), 'lightS': ('N', P['Light_S']),
                                      'faultLx': ('N', P['Fault_Lx']), 'faultH': ('N', P['Fault_H']),
                                      'faultEl': ('N', P['Fault_El']), 'ms': ('N', (ctx.clock, 'modelS'))},
                [('luxDark', 'B'), ('luxFault', 'B'), ('stuckMin', 'N'), ('stateText', 'S')] +
                [(x, 'N', -1.0) for x in XEDGES])
    X.col()
    ldark = ctx.pt(X, 'Lux_Dark', (ls, 'luxDark'), kind='B')
    lflt = ctx.pt(X, 'Lux_Fault', (ls, 'luxFault'), kind='B')
    ctx.pt(X, 'Stuck_Min', (ls, 'stuckMin'), 'min', 0)
    X.col()
    for x, nm in XEDGES.items():
        ctx.pt(X, nm, (ls, x), 's', 0)
    ctx.pt(X, 'State_Text', (ls, 'stateText'), kind='S')
    X.col()
    dark = ctx.pt(X, 'Dark', X.or_('Dark_Or', cdark, X.and_('Lux_Says', ldark, X.not_('Lux_Ok', lflt))), kind='B')
    ctx.alarm(X, 'Alm_Lux', lflt, 'B', 'Lighting: lux sensor fault (stuck dark or bad), the clock alone switches')
    # ---- groups and their models
    SIM = L.Sheet(ctx.root, 'LightSim')
    pws = [group(ctx, F, SIM, g, P, dark) for g in cfg['groups']]
    T = L.Sheet(F.f, 'Total')
    tot = ctx.pt(T, 'Lights_kW', addn(T, 'Lights_Sum', pws, 'kW', 3), 'kW', 3)
    ctx.power('Lights', tot)
