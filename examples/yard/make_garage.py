"""make_garage.py - part S3: garage ventilation (the full prompt, GARAGE), called by make_program.py as build(ctx). Data:
zones.json ('garage', 'garage_set', 'garage_model').

One builder for both zones (`zone()`). Folders:
  Garage/Set    thresholds, hysteresis, minimum stage time, alarm delay, speeds, air change window (kept)
  Garage/<id>   CO_ppm, NO2_ppm (inputs: in10 = the model now, a driver point later; null fallback) ->
                CO_Bad / NO2_Bad = Or(StatusDemux fault/down/stale/null, out of range: CO 0..500, NO2 0..20 ppm) ->
                Ctl (Program GarageZone) -> Demand_Pct; the interlock in blocks after it:
                Fan_Speed = Maximum(Demand_Pct, NumericSwitch(Sensor_Bad, 100, 0))  (a fault gives 100 % even if
                the Program stops); Fan_Run, Flow_ls, Fan_kW (fan law, cube of the speed); Alm_Gas (class A),
                Alm_Sensor (class B); Stage, State_Text, Air_Change, Stage_Min
  Garage/Lamp   the entrance alarm lamp: flashing at a gas alarm, steady on a sensor fault (Flasher Program, 1 Hz)
  Garage/Total  Garage_kW (ctx.power 'Garage')
  GarageSim     per zone a GarageModel and its test inputs (movements, hold, injection, sensor faults)
"""
import plantlib as L
from plantlib import nb, in10
from make_snow import cfg, addn

ZEDGES = {'stgEdgeS': 'Stg_Edge_S', 'stgFrom': 'Stg_From', 'stgTo': 'Stg_To', 'lastStageS': 'Last_Stage_S',
          'highStartS': 'High_Start_S', 'almEdgeS': 'Alm_Edge_S', 'faultEdgeS': 'Fault_Edge_S'}
STATES = 'Stage 0 / 1 / 2; State_Text GOOD, AIR CHANGE, STAGE 1, STAGE 2, SENSOR FAULT (CO|NO2), ALARM; Lamp_Mode 0 off, 1 steady (fault), 2 flashing (gas alarm)'
SET = (('CO1_ppm', 'co1_ppm', None, 0, 500), ('CO2_ppm', 'co2_ppm', None, 0, 500), ('COA_ppm', 'coa_ppm', None, 0, 500),
       ('NO2_1_ppm', 'no2_1_ppm', None, 0, 20), ('NO2_2_ppm', 'no2_2_ppm', None, 0, 20),
       ('NO2A_ppm', 'no2a_ppm', None, 0, 20), ('Down_Ratio', 'down_ratio', None, 0.5, 1.0),
       ('Min_Stage_min', 'min_stage_min', 'min', 0, 60), ('Alarm_S', 'alarm_s', 's', 0, 600),
       ('Spd1_Pct', 'spd1_pct', '%', 0, 100), ('Spd2_Pct', 'spd2_pct', '%', 0, 100),
       ('Air_From_h', 'air_from_h', 'h', 0, 24), ('Air_To_h', 'air_to_h', 'h', 0, 24), ('Air_Min', 'air_min', 'min', 0, 60))


def gas_in(S, name, hi):
    p = nb.null_fallback(S.nw(name, 0.0, None, 2))
    dm = S.blk('StatusDemux', name + '_Status', [('in', p)])
    rng = S.or_(name + '_Range', S.lt(name + '_Lo', p, -0.5), S.gt(name + '_Hi', p, hi))
    bad = S.or_(name.split('_')[0] + '_Bad', (dm, 'fault'), (dm, 'down'), (dm, 'stale'), (dm, 'nullStatus'), rng)
    return p, bad


def zone(ctx, F, SIM, z, P, Z):
    zid = z['id']
    S = L.Sheet(F.f, zid)
    S.sconst('Name', z['name'])
    co, cbad = gas_in(S, 'CO_ppm', 500.0)
    S.col()
    no2, nbad = gas_in(S, 'NO2_ppm', 20.0)
    S.col()
    ctl = S.prog('Ctl', 'GarageZone', {
        'co': ('N', co), 'no2': ('N', no2), 'coBad': ('B', cbad), 'no2Bad': ('B', nbad),
        'hour': ('N', (ctx.clock, 'hour')), 'co1': ('N', P['CO1_ppm']), 'co2': ('N', P['CO2_ppm']),
        'coa': ('N', P['COA_ppm']), 'n1': ('N', P['NO2_1_ppm']), 'n2': ('N', P['NO2_2_ppm']), 'na': ('N', P['NO2A_ppm']),
        'down': ('N', P['Down_Ratio']), 'minStage': ('N', P['Min_Stage_min']), 'alarmS': ('N', P['Alarm_S']),
        'spd1': ('N', P['Spd1_Pct']), 'spd2': ('N', P['Spd2_Pct']), 'airFrom': ('N', P['Air_From_h']),
        'airTo': ('N', P['Air_To_h']), 'airMin': ('N', P['Air_Min']), 'ms': ('N', (ctx.clock, 'modelS'))},
        [('stage', 'N'), ('gasStage', 'N'), ('speed', 'N'), ('alarm', 'B'), ('airChange', 'B'), ('fault', 'B'),
         ('stageMin', 'N'), ('stateText', 'S'), ('lampMode', 'N')] + [(x, 'N', -1.0) for x in ZEDGES])
    S.col()
    dem = ctx.pt(S, 'Demand_Pct', (ctl, 'speed'), '%', 0)
    sbad = S.or_('Sensor_Bad', cbad, nbad)
    spd = ctx.pt(S, 'Fan_Speed', S.max('Speed_Max', dem, S.nsw('Fault_Speed', sbad, 100.0, 0.0, '%', 0), u='%', prec=0),
                 '%', 0)
    ctx.pt(S, 'Fan_Run', S.gt('Run', spd, 0.5), kind='B')
    ctx.pt(S, 'Flow_ls', S.mul('Flow_Calc', spd, 40.0, u=None, prec=0), None, 0)
    kw = ctx.pt(S, 'Fan_kW', S.mul('Fan_kW_Calc', spd, spd, spd, z['fan_kw'] / 1e6, u='kW', prec=2), 'kW', 2)
    S.col()
    stg = ctx.pt(S, 'Stage', (ctl, 'stage'), None, 0)
    ctx.pt(S, 'Stage1', S.and_('Is_Stage1', S.gt('Stg_Ge1', stg, 0.5), S.lt('Stg_Lt2', stg, 1.5)), kind='B')
    ctx.pt(S, 'Stage2', S.gt('Is_Stage2', stg, 1.5), kind='B')
    ctx.pt(S, 'Gas_Stage', (ctl, 'gasStage'), None, 0)
    ctx.pt(S, 'State_Text', (ctl, 'stateText'), kind='S')
    ctx.pt(S, 'Air_Change', (ctl, 'airChange'), kind='B')
    ctx.pt(S, 'Stage_Min', (ctl, 'stageMin'), 'min', 0)
    lamp = ctx.pt(S, 'Lamp_Mode', (ctl, 'lampMode'), None, 0)
    S.col()
    ag = ctx.alarm(S, 'Alm_Gas', (ctl, 'alarm'), 'A', '%s: CO >= 75 ppm or NO2 >= 2.0 ppm for 60 s' % z['name'])
    for x, nm in ZEDGES.items():             # latched for the tests (model s, -1 = not yet)
        ctx.pt(S, nm, (ctl, x), 's' if nm.endswith('_S') else None, 0)
    S.col()
    # the sensor alarm is the Program's fault (10 s start grace); the 100 % interlock stays on the blocks' Sensor_Bad
    asn = ctx.alarm(S, 'Alm_Sensor', (ctl, 'fault'), 'B',
                    '%s: CO or NO2 sensor fault, fan at stage 2' % z['name'])
    # ---- the model (GarageSim)
    gm = Z['garage_model']
    Q = SIM
    t = {k: Q.nw('%s_%s' % (zid, k), v, None, 2) for k, v in (('Moves_h', 0.0), ('CO_Hold', -1.0), ('NO2_Hold', -1.0),
                                                                 ('CO_Add', 0.0), ('NO2_Add', 0.0))}
    f = {k: Q.bw('%s_%s' % (zid, k), False, 'FAULT', 'ok') for k in ('CO_Fault', 'NO2_Fault')}
    m = Q.prog(zid + '_Air', 'GarageModel', {
        'speed': ('N', spd), 'moves': ('N', t['Moves_h']), 'coHold': ('N', t['CO_Hold']), 'no2Hold': ('N', t['NO2_Hold']),
        'coAdd': ('N', t['CO_Add']), 'no2Add': ('N', t['NO2_Add']), 'coFault': ('B', f['CO_Fault']),
        'no2Fault': ('B', f['NO2_Fault']), 'ms': ('N', (ctx.clock, 'modelS'))},
        [('co', 'N'), ('no2', 'N'), ('flow', 'N'), ('coSetS', 'N', -1.0), ('no2SetS', 'N', -1.0), ('faultS', 'N', -1.0)],
        [('vol', 'D', z['area_m2'] * z['height_m']), ('q100', 'D', gm['q100_m3s']), ('leakAch', 'D', gm['leak_ach']),
         ('coG', 'D', gm['co_g_move']), ('no2G', 'D', gm['no2_g_move']), ('coMg', 'D', gm['co_mg_ppm']),
         ('no2Mg', 'D', gm['no2_mg_ppm']), ('coOut', 'D', gm['co_out_ppm']), ('no2Out', 'D', gm['no2_out_ppm'])])
    in10(co, (m, 'co'))
    in10(no2, (m, 'no2'))
    for sl, nm in (('coSetS', '_CO_Set_S'), ('no2SetS', '_NO2_Set_S'), ('faultS', '_Fault_S')):
        ctx.pt(Q, zid + nm, (m, sl), 's', 0)
    return {'kw': kw, 'gas': ag, 'bad': asn, 'lamp': lamp}


def build(ctx):
    Z = cfg()
    F = L.Sheet(ctx.root, 'Garage')
    SS = L.Sheet(F.f, 'Set')
    gs = Z['garage_set']
    P = {nm: ctx.keep(SS.nw(nm, float(gs[k]), u, 2 if gs[k] < 1 else 1, lo, hi)) for nm, k, u, lo, hi in SET}
    SIM = L.Sheet(ctx.root, 'GarageSim')
    U = [zone(ctx, F, SIM, z, P, Z) for z in Z['garage']]
    A = L.Sheet(F.f, 'Lamp')
    fl = A.prog('Flasher', 'Flasher', {}, [('blink', 'B')])
    flash = A.or_('Any_Gas', *[u['gas'] for u in U])
    steady = A.or_('Any_Fault', *[u['bad'] for u in U])
    A.col()
    lamp = A.or_('Lamp_Or', A.and_('Lamp_Flash', flash, (fl, 'blink')),
                 A.and_('Lamp_Steady', steady, A.not_('No_Gas', flash)))
    ctx.pt(A, 'Lamp', lamp, kind='B')
    ctx.pt(A, 'Lamp_Mode', A.max('Lamp_Mode_Max', *[u['lamp'] for u in U], u=None, prec=0), None, 0)
    T = L.Sheet(F.f, 'Total')
    ctx.power('Garage', ctx.pt(T, 'Garage_kW', addn(T, 'Garage_Sum', [u['kw'] for u in U], 'kW', 2), 'kW', 2))
