#!/usr/bin/env python3
"""make_program.py - the office cooling plant as a Niagara 4 station folder, generated from plant.json.

  pump(parent, name, cfg)      one pump folder (P01, P02, P11, P12, P21): the same blocks in every copy
  chiller(parent, name, cfg)   one chiller folder (CH01, CH02): the same blocks in every copy
  plant(root, cfg)             /ChillerPlant: clock, operator set values, sensors, consumers, sequencing, staging,
                               reset, secondary pumps, free cooling and frost, alarms, KPIs, status, the units,
                               and the plant model (make_sim.py)
  make_program.py [plant.json] -> ChillerPlant.bog, AlarmClasses.bog, programs.txt

Folders under /ChillerPlant (each one wire sheet):
  Clock    time factor TF (every Program's `tf`), the model clock, the station schedules, the event selects
  Set      the operator's set values, limits, timers, tuning (kept over an apply by apply.sh)
  IO       the sensors (writable points, in10 = the model / a driver) and the plant outputs V01, Fans
  Sens     one SensorCheck Program per sensor: held good value, bad (instant) and bad (debounced 5 s)
  Cons     one valve point and SensorCheck per consumer (stand-in or bound), AHU01 supply air deviation
  Seq      Demand, Sequencer, Staging, TrimRespond (Programs) and the set value selects
  Sec      DutyPumps, the dp PI (Program, tracking), Exercise
  FC       FCMode, the full-free PI and the fan PI (Programs, tracking), split range, V01 permit, frost trip
  Alarms   the plant's alarms (classes ChillerPlant_A / _B / _C)
  KPI      KPI Program and its points
  Status   the plant's state as points (page, tests)
  P01..P21, CH01, CH02   the units (types)
  Model, Test            the plant model and the test inputs (make_sim.py)

Program objects run the step logic and the model maths (programs/*.java, each small and single-purpose, compiled
here by the skill's scripts/nprog.py); kitControl blocks the selections, interlocks and alarms, so the sheets read.
Every timer that a test must speed up runs in a Program in model time (TF x real time).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import plantlib as L  # noqa: E402
from plantlib import nb, in10, wire  # noqa: E402
import nsched as ns  # noqa: E402
import make_sim  # noqa: E402

CLASS_A, CLASS_B, CLASS_C = 'ChillerPlant_A', 'ChillerPlant_B', 'ChillerPlant_C'
SENSORS = [  # name, unit, lo, hi, noise (model), flat-line eps
    ('TT01', 'C', -40, 60, 0.02, 0.005), ('TT02', 'C', -40, 60, 0.02, 0.005), ('TT03', 'C', -40, 60, 0.02, 0.005),
    ('TT11', 'C', -40, 60, 0.02, 0.005), ('TT12', 'C', -40, 60, 0.02, 0.005), ('TT21', 'C', -40, 60, 0.02, 0.005),
    ('FT01', 'l/s', -0.5, 20, 0.01, 0.002), ('PDT01', 'kPa', -5, 200, 0.1, 0.02)]
FLAT_TIME = 1800.0       # s model: a sensor that does not move by its eps for 30 min is a flat line
DEBOUNCE = 5.0           # s model: a sensor fault must last 5 s before the reactions and the alarm


def alarm(S, name, cond, cls, text, src):
    p = S.bw(name, False, 'ALARM', 'normal')
    in10(p, cond)
    p.add(nb.alarm_ext('AlarmExt', nb.boolean_cos(True), alarm_class=cls, source_name=src,
                       offnormal_text=text, normal_text=text + ': normal'))
    return p


def null_fb(p):
    """Give a numeric writable a null fallback. A writable skips an in10 with a bad status (fault, down, stale) and
    reads its fallback: with a fallback VALUE a dead sensor reads "0.0 ok" (T15's first run: PDT01 with a fault
    status read 0 kPa ok, TT21 0 degC ok, no sensor alarm). With a null fallback the point reads null and the
    SensorCheck behind it says bad."""
    p.children.remove(p.get('fallback'))
    v = nb.status_value('numeric', 0.0, st=nb.status('null'))
    v.name = 'fallback'
    p.add(v)
    return p


def pt(S, name, src, u=None, prec=1, kind='N', null_fallback=False):
    """A read-only looking status point fed from logic (in10): for the page, the tests and the trend."""
    if kind == 'B':
        p = S.bw(name, False)
    elif kind == 'S':
        p = S.sw(name)
    else:
        p = S.nw(name, 0.0, u, prec)
        if null_fallback:
            null_fb(p)
    return in10(p, src)


def words(S, name, sel, pairs, default):
    """A word chosen by a numeric code: chained StringSwitch on Equal blocks."""
    out = default
    for i, (code, text) in enumerate(reversed(pairs)):
        out = S.ssw('%s_%d' % (name, len(pairs) - i) if i < len(pairs) - 1 else name,
                    S.eq('%s_Is%d' % (name, code), sel, float(code)), text, out)
    return out


# ==================================================================================================== the types
def pump(parent, name, cfg):
    """A pump: Auto / Hand / Off with a hand speed, command and speed as writable points (an operator override
    goes there), the final command after the interlock (fail-to-start, drive trip) to the drive, min speed 30 %,
    PumpCore (timers, counters, flow proven), alarms. Inputs bound by the plant: Auto_Cmd, Auto_Speed, Run_Fb,
    Trip, Flow."""
    S = L.Sheet(parent, name)
    P = {'S': S, 'f': S.f}
    S.sconst('Name', '%s  %s' % (name, cfg['label']))
    for n in ('Auto_Cmd', 'Run_Fb', 'Trip'):
        P[n] = S.bw(n, False)
    P['Auto_Speed'] = S.nw('Auto_Speed', 100.0, '%', 0, 0, 100)
    P['Flow'] = S.nw('Flow', 0.0, 'l/s', 2)
    S.col()
    P['HOA'] = S.nw('HOA', 2.0, None, 0, 0, 2)                 # 0 off, 1 hand, 2 auto
    P['Hand_Speed'] = S.nw('Hand_Speed', 50.0, '%', 0, 30, 100)
    P['Proof_Flow'] = S.nw('Proof_Flow', cfg['proof_flow'], 'l/s', 2, 0, 20)
    P['Service_H'] = S.nw('Service_H', 8000.0, 'h', 0, 100, 100000)
    P['Reset_Pulse'] = S.oneshot('Reset_Pulse')
    S.col()
    P['Is_Off'] = S.eq('Is_Off', P['HOA'], 0.0)
    P['Is_Hand'] = S.eq('Is_Hand', P['HOA'], 1.0)
    P['Is_Auto'] = S.eq('Is_Auto', P['HOA'], 2.0)
    req = S.or_('Req', P['Is_Hand'], S.and_('Auto_Run', P['Is_Auto'], P['Auto_Cmd']))
    P['Cmd'] = in10(S.bw('Cmd', False, 'run', 'stop'), req)
    S.col()
    core = S.prog('Core', 'PumpCore',
                  {'cmd': ('B', None), 'runFb': ('B', P['Run_Fb']), 'trip': ('B', P['Trip']), 'flow': ('N', P['Flow']),
                   'proof': ('N', P['Proof_Flow']), 'reset': ('B', P['Reset_Pulse']), 'failTime': ('N', 10.0),
                   'proofTime': ('N', 10.0)},
                  [('lockOut', 'B'), ('failStart', 'B'), ('tripped', 'B'), ('flowProven', 'B'), ('runHours', 'N'),
                   ('starts', 'N'), ('idleHours', 'N'), ('state', 'N')])
    P['Core'] = core
    S.col()
    # the interlock acts on what really goes to the drive: after hand, auto and any override of Cmd
    P['Cmd_Out'] = S.and_('Cmd_Out', P['Cmd'], S.not_('No_Lock', (core, 'lockOut')))
    wire(core, 'cmd', P['Cmd_Out'])
    P['Ilk_Act'] = S.and_('Ilk_Act', P['Cmd'], S.not_('Not_Out', P['Cmd_Out']))
    sel = S.nsw('Spd_Sel', P['Is_Hand'], P['Hand_Speed'], P['Auto_Speed'], '%', 0)
    P['Speed'] = in10(S.nw('Speed', 0.0, '%', 0, 0, 100), sel)
    S.col()
    lim = S.limit('Spd_Lim', P['Speed'], 30.0, 100.0, '%', 0)     # 30 %: motor cooling, a stable dp
    P['Speed_Out'] = S.nsw('Speed_Out', P['Cmd_Out'], lim, 0.0, '%', 0)
    P['State'] = pt(S, 'State', (core, 'state'), None, 0)
    P['Run_Hours'] = pt(S, 'Run_Hours', (core, 'runHours'), 'h', 2)
    P['Starts'] = pt(S, 'Starts', (core, 'starts'), None, 0)
    S.col()
    P['Idle_H'] = pt(S, 'Idle_H', (core, 'idleHours'), 'h', 1)
    P['Flow_Proven'] = pt(S, 'Flow_Proven', (core, 'flowProven'), kind='B')
    P['Lock_Out'] = pt(S, 'Lock_Out', (core, 'lockOut'), kind='B')
    P['Available'] = pt(S, 'Available', S.and_('Avail', P['Is_Auto'], S.not_('Not_Lock', (core, 'lockOut'))), kind='B')
    S.col()
    P['State_Text'] = words(S, 'State_Text', P['State'], [(0, 'OFF'), (1, 'STARTING'), (2, 'RUNNING'),
                                                          (3, 'FAIL TO START'), (4, 'DRIVE TRIP')], 'OFF')
    S.col()
    src = 'ChillerPlant %s' % name
    P['Alm_Fault'] = alarm(S, 'Alm_Fault', S.or_('Fault_Any', (core, 'failStart'), (core, 'tripped')), CLASS_B,
                           '%s pump fault (fail-to-start or drive trip)' % name, src)
    P['Alm_Service'] = alarm(S, 'Alm_Service', S.ge('Service_Due', P['Run_Hours'], P['Service_H']), CLASS_C,
                             '%s service hours due' % name, src)
    P['f'].add(nb.PxView('Faceplate', 'file:^px/chillerplant/Pump.px'))
    return P


def chiller(parent, name, cfg):
    """A chiller: Off / Hand / Auto, operator lockout, ChillerCore (state machine, min run / off, fail-to-start,
    pump run-on, no-flow trip, counters), the enable as a writable point (override) and the final enable after the
    interlock (evaporator flow and glycol flow proven, not locked out) to the unit. Inputs bound by the plant:
    Auto_Req, LWT_Plant, Own_SP, Evap_OK, Gly_OK; by the unit (model): Running, Fault, Load, T_Enter, T_Leave,
    Flow."""
    S = L.Sheet(parent, name)
    C = {'S': S, 'f': S.f}
    S.sconst('Name', '%s  %s' % (name, cfg['label']))
    for n in ('Auto_Req', 'Own_SP', 'Running', 'Fault', 'Evap_OK', 'Gly_OK'):
        C[n] = S.bw(n, False)
    S.col()
    C['LWT_Plant'] = S.nw('LWT_Plant', 7.0, 'C', 1)
    C['Load'] = S.nw('Load', 0.0, '%', 0)
    C['T_Enter'] = S.nw('T_Enter', 12.0, 'C', 2)
    C['T_Leave'] = S.nw('T_Leave', 12.0, 'C', 2)
    C['Flow'] = S.nw('Flow', 0.0, 'l/s', 2)
    S.col()
    C['HOA'] = S.nw('HOA', 2.0, None, 0, 0, 2)                 # 0 off, 1 hand, 2 auto
    C['Lockout'] = S.bw('Lockout', False, 'LOCKED OUT', 'free')
    C['LWT_Own'] = S.nw('LWT_Own', cfg['lwt_own'], 'C', 1, 5, 15)
    for n, v in (('Min_Run', 900.0), ('Min_Off', 600.0), ('Run_On', 120.0), ('Fail_Time', 120.0), ('No_Flow_Time', 5.0)):
        C[n] = S.nw(n, v, 's', 0, 0, 7200)
    C['Service_H'] = S.nw('Service_H', 4000.0, 'h', 0, 100, 100000)
    C['Reset_Pulse'] = S.oneshot('Reset_Pulse')
    C['Viol_Reset'] = S.bw('Viol_Reset', False)
    S.col()
    C['Is_Off'] = S.eq('Is_Off', C['HOA'], 0.0)
    C['Is_Hand'] = S.eq('Is_Hand', C['HOA'], 1.0)
    C['Is_Auto'] = S.eq('Is_Auto', C['HOA'], 2.0)
    req = S.and_('Req', S.or_('Want', C['Is_Hand'], S.and_('Auto_Want', C['Is_Auto'], C['Auto_Req'])),
                 S.not_('Not_Lockout', C['Lockout']))
    S.col()
    core = S.prog('Core', 'ChillerCore',
                  {'req': ('B', req), 'evapOk': ('B', C['Evap_OK']), 'glyOk': ('B', C['Gly_OK']),
                   'running': ('B', C['Running']), 'fault': ('B', C['Fault']), 'reset': ('B', C['Reset_Pulse']),
                   'minRun': ('N', C['Min_Run']), 'minOff': ('N', C['Min_Off']), 'runOn': ('N', C['Run_On']),
                   'failTime': ('N', C['Fail_Time']), 'noFlowTime': ('N', C['No_Flow_Time']),
                   'violReset': ('B', C['Viol_Reset'])},
                  [('enableOut', 'B'), ('pumpReq', 'B'), ('state', 'N'), ('waitOn', 'N'), ('failStart', 'B'),
                   ('faultLatched', 'B'), ('noFlow', 'B'), ('lockOut', 'B'), ('available', 'B'), ('runHours', 'N'),
                   ('starts', 'N'), ('minOffLeft', 'N'), ('minRunLeft', 'N'), ('violMinRun', 'B'), ('violMinOff', 'B')])
    C['Core'] = core
    S.col()
    C['Enable'] = in10(S.bw('Enable', False, 'enabled', 'disabled'), (core, 'enableOut'))
    # the interlock on the value that really goes to the unit: after the core, hand and any override of Enable
    C['Enable_Out'] = S.and_('Enable_Out', C['Enable'], C['Evap_OK'], C['Gly_OK'], S.not_('No_Lock', (core, 'lockOut')))
    C['Ilk_Act'] = S.and_('Ilk_Act', C['Enable'], S.not_('Not_Out', C['Enable_Out']))
    C['LWT_SP'] = in10(S.nw('LWT_SP', 7.0, 'C', 1), S.nsw('LWT_Sel', C['Own_SP'], C['LWT_Own'], C['LWT_Plant'], 'C', 1))
    C['Pump_Req'] = pt(S, 'Pump_Req', (core, 'pumpReq'), kind='B')
    S.col()
    C['Available'] = pt(S, 'Available', S.and_('Avail', C['Is_Auto'], S.not_('Not_Lock2', C['Lockout']),
                                               (core, 'available')), kind='B')
    C['Q'] = pt(S, 'Q', S.mul('Q_Calc', C['Flow'], 4.19, S.sub('DT', C['T_Enter'], C['T_Leave'], 'K', 2), u='kW'), 'kW', 1)
    for n, sl, u, pr in (('State', 'state', None, 0), ('Wait_On', 'waitOn', None, 0), ('Run_Hours', 'runHours', 'h', 2),
                         ('Starts', 'starts', None, 0), ('Min_Off_Left', 'minOffLeft', 's', 0),
                         ('Min_Run_Left', 'minRunLeft', 's', 0)):
        C[n] = pt(S, n, (core, sl), u, pr)
    S.col()
    for n, sl in (('Fail_Start', 'failStart'), ('Fault_Latched', 'faultLatched'), ('No_Flow', 'noFlow'),
                  ('Lock_Out', 'lockOut'), ('Viol_MinRun', 'violMinRun'), ('Viol_MinOff', 'violMinOff')):
        C[n] = pt(S, n, (core, sl), kind='B')
    S.col()
    C['State_Text'] = words(S, 'State_Text', C['State'], [(0, 'OFF'), (1, 'WAITING FOR FLOW'), (2, 'STARTING'),
                                                          (3, 'RUNNING'), (4, 'STOPPING'), (5, 'LOCKED OUT')], 'OFF')
    S.col()
    C['Wait_Text'] = words(S, 'Wait_Text', C['Wait_On'], [(0, '-'), (1, 'no evaporator flow'), (2, 'no glycol flow'),
                                                         (3, 'min off time'), (4, 'fault: reset needed')], '-')
    S.col()
    src = 'ChillerPlant %s' % name
    C['Alm_Fault'] = alarm(S, 'Alm_Fault', (core, 'faultLatched'), CLASS_B, '%s chiller fault' % name, src)
    C['Alm_FailStart'] = alarm(S, 'Alm_FailStart', (core, 'failStart'), CLASS_B, '%s fail to start' % name, src)
    C['Alm_NoFlow'] = alarm(S, 'Alm_NoFlow', (core, 'noFlow'), CLASS_A, '%s no flow at a running chiller' % name, src)
    C['Alm_Service'] = alarm(S, 'Alm_Service', S.ge('Service_Due', C['Run_Hours'], C['Service_H']), CLASS_C,
                             '%s service hours due' % name, src)
    C['f'].add(nb.PxView('Faceplate', 'file:^px/chillerplant/Chiller.px'))
    return C


# ==================================================================================================== the plant
SETS = [  # name, default, unit, precision, lo, hi   (the operator's page; kept over an apply)
    ('CHW_Min', 7.0, 'C', 1, 5, 12), ('CHW_Max', 14.0, 'C', 1, 8, 16), ('DP_Min', 25.0, 'kPa', 0, 10, 60),
    ('DP_Max', 60.0, 'kPa', 0, 20, 120),
    ('TR_Start', 50.0, '%', 0, 0, 100), ('TR_Freeze', 600.0, 's', 0, 0, 3600), ('TR_Interval', 300.0, 's', 0, 30, 3600),
    ('TR_Ignore', 1.0, None, 0, 0, 5), ('TR_Trim', -2.0, '%', 1, -10, 0), ('TR_Respond', 3.0, '%', 1, 0, 10),
    ('TR_MaxResp', 7.0, '%', 1, 0, 20),
    ('Part_In', 8.0, 'K', 1, 2, 20), ('Part_Out', 5.0, 'K', 1, 0, 20), ('Full_In', 8.0, 'K', 1, 2, 20),
    ('Mode_Delay', 900.0, 's', 0, 0, 7200), ('Mode_Min', 1800.0, 's', 0, 0, 7200), ('Fall_K', 1.0, 'K', 1, 0.2, 5),
    ('Fall_Delay', 600.0, 's', 0, 0, 7200), ('Block_Time', 3600.0, 's', 0, 0, 14400), ('Block_Fall', 2.0, 'K', 1, 0, 10),
    ('Lead_Sel', 0.0, None, 0, 0, 2), ('Rot_Thr', 100.0, 'h', 0, 0, 2000), ('Duty_Sel', 0.0, None, 0, 0, 2),
    ('Chg_Day', 0.0, None, 0, 0, 6), ('Chg_Hour', 10.0, 'h', 2, 0, 23.99), ('Rot_Hour', 6.0, 'h', 2, 0, 23.99),
    ('Exe_Day', 2.0, None, 0, 0, 6), ('Exe_Hour', 10.0, 'h', 2, 0, 23.99),
    ('Dem_On_Pct', 10.0, '%', 0, 1, 100), ('Dem_On_Delay', 120.0, 's', 0, 0, 3600), ('Dem_Off_Pct', 5.0, '%', 0, 0, 100),
    ('Dem_Off_Delay', 1200.0, 's', 0, 0, 7200), ('Req_Hi', 95.0, '%', 0, 50, 100), ('Req_Lo', 85.0, '%', 0, 30, 100),
    ('Up_Delay', 600.0, 's', 0, 0, 3600), ('Fast_Delay', 180.0, 's', 0, 0, 3600), ('Down_Delay', 900.0, 's', 0, 0, 3600),
    ('Stage_Gap', 600.0, 's', 0, 0, 3600), ('Step_Timeout', 60.0, 's', 0, 10, 600), ('P21_RunOn', 180.0, 's', 0, 0, 1800),
    ('Sec_RunOn', 300.0, 's', 0, 0, 3600),
    ('DP_Kp', 0.8, '%', 2, 0.01, 10), ('DP_Ti', 60.0, 's', 0, 1, 3600), ('FC_Kp', 8.0, '%', 2, 0.1, 50),
    ('FC_Ti', 180.0, 's', 0, 1, 3600), ('Fan_Kp', 5.0, '%', 2, 0.1, 50), ('Fan_Ti', 120.0, 's', 0, 1, 3600),
    ('Part_Kp', 1.0, '%', 2, 0.1, 50), ('Part_Ti', 30.0, 's', 0, 1, 3600)]


def plant(root, cfg, model=True):
    G = {'units': {}, 'sensors': SENSORS}
    pf = root.add(nb.Folder(cfg['plant']))
    G['f'] = pf
    # ------------------------------------------------------------------ Clock (TF first: every Program links it)
    CK = L.Sheet(pf, 'Clock')
    tf = CK.nw('TF', 1.0, None, 1, 0.1, 120)
    L.TF['node'] = tf
    G['TF'] = tf
    # ------------------------------------------------------------------ Set
    ST = L.Sheet(pf, 'Set')
    G['Plant_Auto'] = ST.bw('Plant_Auto', True, 'auto', 'off')
    G['FC_Enable'] = ST.bw('FC_Enable', True, 'enabled', 'disabled')
    G['Fault_Reset'] = ST.oneshot('Fault_Reset')
    for n, v, u, pr, lo, hi in SETS:
        G[n] = ST.nw(n, v, u, pr, lo, hi)
    # ------------------------------------------------------------------ Clock: model clock, station schedules
    CK.col()
    G['Jump_To'] = CK.nw('Jump_To', -1.0, 'h', 2, -1, 168)
    G['Clock_Station'] = CK.bw('Clock_Station', False, 'station clock', 'model clock')
    mc = CK.prog('ModelClock', 'ModelClock',
                 {'station': ('B', G['Clock_Station']), 'jumpTo': ('N', G['Jump_To']), 'rotHour': ('N', G['Rot_Hour']),
                  'chgDay': ('N', G['Chg_Day']), 'chgHour': ('N', G['Chg_Hour']), 'exeDay': ('N', G['Exe_Day']),
                  'exeHour': ('N', G['Exe_Hour'])},
                 [('weekHour', 'N'), ('day', 'N'), ('hour', 'N'), ('modelS', 'N'), ('evRot', 'B'), ('evChg', 'B'),
                  ('evExe', 'B'), ('text', 'S')])
    G['Clock'] = mc
    CK.col()
    # production source: the station's own schedules (edit their times in the Scheduler); Clock_Station selects
    sch = {
        'Rot': ns.boolean_schedule('Rot_Sched', week={'all': [('06:00', '06:01', True)]}, default=False),
        'Chg': ns.boolean_schedule('Chg_Sched', week={'mon': [('10:00', '10:01', True)]}, default=False),
        'Exe': ns.boolean_schedule('Exe_Sched', week={'wed': [('10:00', '10:01', True)]}, default=False)}
    for k in ('Rot', 'Chg', 'Exe'):
        CK.place(CK.f.add(sch[k]), 6)
    CK.col()
    for k, sl in (('Rot', 'evRot'), ('Chg', 'evChg'), ('Exe', 'evExe')):
        G['Ev_' + k] = CK.blk('BooleanSwitch', 'Ev_' + k, [('inSwitch', G['Clock_Station']), ('inTrue', sch[k]),
                                                            ('inFalse', (mc, sl))])
    G['Time_Text'] = pt(CK, 'Time_Text', (mc, 'text'), kind='S')
    G['Hour'] = pt(CK, 'Hour', (mc, 'hour'), 'h', 2)
    G['Day'] = pt(CK, 'Day', (mc, 'day'), None, 0)
    G['Model_S'] = pt(CK, 'Model_S', (mc, 'modelS'), 's', 0)

    # ------------------------------------------------------------------ units (types), inputs bound below
    U = G['units']
    for p in cfg['pumps']:
        U[p['name']] = pump(pf, p['name'], p)
    for c in cfg['chillers']:
        U[c['name']] = chiller(pf, c['name'], c)
    for i, k in enumerate(list(U)):
        U[k]['f'].at(2 + 12 * i, 30, 10)

    # ------------------------------------------------------------------ IO and Sens: the sensors
    IO = L.Sheet(pf, 'IO')
    SE = L.Sheet(pf, 'Sens')
    for n, u, lo, hi, noise, eps in SENSORS:
        G[n] = null_fb(IO.nw(n, 0.0, u, 2 if u != 'C' else 1))
        chk = SE.prog('Chk_' + n, 'SensorCheck',
                      {'raw': ('N', G[n]), 'lo': ('N', float(lo)), 'hi': ('N', float(hi)), 'flatTime': ('N', FLAT_TIME),
                       'flatEps': ('N', eps), 'debounce': ('N', DEBOUNCE)},
                      [('val', 'N'), ('bad', 'B'), ('badD', 'B'), ('flat', 'B')])
        G[n + '_V'] = (chk, 'val')
        G[n + '_BadNow'] = (chk, 'bad')
        G[n + '_Bad'] = pt(SE, n + '_Bad', (chk, 'badD'), kind='B')
        G[n + '_OK'] = SE.not_(n + '_OK', G[n + '_Bad'])

    # ------------------------------------------------------------------ Cons: consumer valves
    CO = L.Sheet(pf, 'Cons')
    G['cons'] = [c['name'] for c in cfg['consumers']]
    for c in cfg['consumers']:
        n = c['name']
        G['V_' + n] = null_fb(CO.nw('V_' + n, 0.0, '%', 0, 0, 100))
    G['AHU01_SA_Dev'] = CO.nw('AHU01_SA_Dev', 0.0, 'K', 1, -20, 20)    # AHU01 supply air minus its set value
    CO.col()
    for c in cfg['consumers']:
        n = c['name']
        chk = CO.prog('Chk_V_' + n, 'SensorCheck',
                      {'raw': ('N', G['V_' + n]), 'lo': ('N', -5.0), 'hi': ('N', 105.0), 'flatTime': ('N', 0.0),
                       'flatEps': ('N', 0.0), 'debounce': ('N', DEBOUNCE)},
                      [('val', 'N'), ('bad', 'B'), ('badD', 'B'), ('flat', 'B')], show=False)
        G['V_%s_V' % n] = (chk, 'val')
        G['V_%s_Bad' % n] = (chk, 'badD')
    CO.col()
    G['All_V_Bad'] = CO.and_('All_V_Bad', *[G['V_%s_Bad' % n] for n in G['cons']])
    vm = [G['V_' + n] for n in G['cons']]                              # the largest valve, for the page
    k = 0
    while len(vm) > 4:
        k += 1
        vm = [CO.max('V_Max_%d' % k, *vm[:4], u='%', prec=0)] + vm[4:]
    G['V_Max'] = pt(CO, 'V_Max', CO.max('V_Max_Calc', *vm, u='%', prec=0), '%', 0)

    # ------------------------------------------------------------------ Seq: demand, sequence, staging, reset
    SQ = L.Sheet(pf, 'Seq')
    ahu = next((c['name'] for c in cfg['consumers'] if c.get('double_on_supply_air')), '')
    dins = {'ahuDev': ('N', G['AHU01_SA_Dev']), 'onPct': ('N', G['Dem_On_Pct']), 'onDelay': ('N', G['Dem_On_Delay']),
            'offPct': ('N', G['Dem_Off_Pct']), 'offDelay': ('N', G['Dem_Off_Delay']), 'reqHi': ('N', G['Req_Hi']),
            'reqLo': ('N', G['Req_Lo']), 'ahuK': ('N', 1.5), 'ahuDelay': ('N', 300.0)}
    for n in G['cons']:
        dins['v_' + n] = ('N', G['V_%s_V' % n])
        dins['bad_' + n] = ('B', G['V_%s_Bad' % n])
    dem = SQ.prog('Demand', 'Demand', dins,
                  [('demand', 'B'), ('requests', 'N'), ('ahuDouble', 'B'), ('offTimer', 'N')] +
                  [('r_' + n, 'B') for n in G['cons']],
                  [('cons', 'T', ','.join(G['cons'])), ('ahu', 'T', ahu)], show=False)
    G['Demand'] = dem
    SQ.col()
    pumps, chs = U, U
    sec_proven = SQ.or_('Sec_Proven', pumps['P11']['Flow_Proven'], pumps['P12']['Flow_Proven'])
    any_run = SQ.or_('Any_Ch_Run', chs['CH01']['Running'], chs['CH02']['Running'])
    G['Any_Ch_Run'] = any_run
    G['Frost_Trip_In'] = SQ.bw('Frost_Trip_In', False)      # in10 from FC (the latch), declared here for order
    seq = SQ.prog('Sequencer', 'Sequencer',
                  {'demand': ('B', (dem, 'demand')), 'plantAuto': ('B', G['Plant_Auto']), 'secProven': ('B', sec_proven),
                   'p21Proven': ('B', pumps['P21']['Flow_Proven']), 'anyChRun': ('B', any_run),
                   'frostTrip': ('B', G['Frost_Trip_In']), 'stepTimeout': ('N', G['Step_Timeout']),
                   'p21RunOn': ('N', G['P21_RunOn']), 'secRunOn': ('N', G['Sec_RunOn'])},
                  [('step', 'N'), ('stepTime', 'N'), ('secReq', 'B'), ('p21Req', 'B'), ('v01Allow', 'B'),
                   ('stagingEn', 'B'), ('fansAllowed', 'B'), ('stepFail', 'B'), ('sinceStart', 'N'), ('running', 'B')])
    G['Seq'] = seq
    SQ.col()
    tr = SQ.prog('TrimRespond', 'TrimRespond',
                 {'en': ('B', (seq, 'stagingEn')), 'sinceStart': ('N', (seq, 'sinceStart')),
                  'requests': ('N', (dem, 'requests')), 'rStart': ('N', G['TR_Start']), 'freeze': ('N', G['TR_Freeze']),
                  'interval': ('N', G['TR_Interval']), 'ignore': ('N', G['TR_Ignore']), 'trim': ('N', G['TR_Trim']),
                  'respond': ('N', G['TR_Respond']), 'maxResp': ('N', G['TR_MaxResp']), 'chwMin': ('N', G['CHW_Min']),
                  'chwMax': ('N', G['CHW_Max']), 'dpMin': ('N', G['DP_Min']), 'dpMax': ('N', G['DP_Max'])},
                 [('r', 'N', 50.0), ('dpSp', 'N', 45.0), ('chwSp', 'N', 14.0), ('nextIn', 'N')])
    G['TR'] = tr
    SQ.col()
    # all valve signals bad: no requests at all -> fixed 8 degC, 45 kPa
    G['CHW_SP'] = in10(SQ.nw('CHW_SP', 14.0, 'C', 2), SQ.nsw('CHW_Sel', G['All_V_Bad'], 8.0, (tr, 'chwSp'), 'C', 2))
    G['DP_SP'] = in10(SQ.nw('DP_SP', 45.0, 'kPa', 1), SQ.nsw('DP_Sel', G['All_V_Bad'], 45.0, (tr, 'dpSp'), 'kPa', 1))
    lwt = SQ.sub('LWT_Plant', G['CHW_SP'], 0.5, 'C', 2)                # tank mixing: chillers 0.5 K below
    G['Is_Full_In'] = SQ.bw('Is_Full_In', False)                          # in10 from FC (mode 2)
    st_en = SQ.and_('Stage_En', (seq, 'stagingEn'), SQ.not_('Not_Full', G['Is_Full_In']))
    SQ.col()
    stg = SQ.prog('Staging', 'Staging',
                  {'en': ('B', st_en), 'tSup': ('N', G['TT01_V']), 'sp': ('N', G['CHW_SP']), 'tOk': ('B', G['TT01_OK']),
                   'useLoad': ('B', G['FT01_OK']), 'av1': ('B', chs['CH01']['Available']),
                   'av2': ('B', chs['CH02']['Available']), 'run1': ('B', chs['CH01']['Running']),
                   'run2': ('B', chs['CH02']['Running']), 'load1': ('N', chs['CH01']['Load']),
                   'load2': ('N', chs['CH02']['Load']), 'h1': ('N', chs['CH01']['Run_Hours']),
                   'h2': ('N', chs['CH02']['Run_Hours']), 'rot': ('B', G['Ev_Rot']), 'leadSel': ('N', G['Lead_Sel']),
                   'rotThr': ('N', G['Rot_Thr']), 'cap1': ('N', cfg['chillers'][0]['q_nom']),
                   'cap2': ('N', cfg['chillers'][1]['q_nom']), 'upDelay': ('N', G['Up_Delay']),
                   'fastDelay': ('N', G['Fast_Delay']), 'downDelay': ('N', G['Down_Delay']), 'gap': ('N', G['Stage_Gap']),
                   'upK': ('N', 1.0), 'fastK': ('N', 3.0), 'downK': ('N', 0.5), 'upLoad': ('N', 0.9),
                   'downLoad': ('N', 0.8)},
                  [('req1', 'B'), ('req2', 'B'), ('stage', 'N'), ('mask', 'N'), ('stageCap', 'N'), ('lead', 'N', 1.0),
                   ('upTimer', 'N'), ('downTimer', 'N'), ('sinceChange', 'N'), ('changes', 'N'), ('log', 'S'),
                   ('rotLog', 'S')])
    G['Staging'] = stg
    for k, c in (('req1', 'CH01'), ('req2', 'CH02')):
        in10(chs[c]['Auto_Req'], (stg, k))
        in10(chs[c]['LWT_Plant'], lwt)
        in10(chs[c]['Own_SP'], G['TT01_Bad'])                          # supply sensor bad: own set value
        in10(chs[c]['Gly_OK'], pumps['P21']['Flow_Proven'])
    for c in cfg['chillers']:
        in10(chs[c['name']]['Evap_OK'], pumps[c['pump']]['Flow_Proven'])

    # ------------------------------------------------------------------ Sec: secondary pumps, dp PI, exercise
    SC = L.Sheet(pf, 'Sec')
    pnames = [p['name'] for p in cfg['pumps']]
    G['Ex_Strobe'] = None
    ex_in = {'plantRun': ('B', (seq, 'running')), 'ev': ('B', G['Ev_Exe']), 'idleLim': ('N', 168.0),
             'runTime': ('N', 120.0), 'reset': ('B', G['Fault_Reset'])}
    for p in pnames:
        ex_in['idle_' + p] = ('N', pumps[p]['Idle_H'])
        ex_in['run_' + p] = ('B', pumps[p]['Run_Fb'])
    ex = SC.prog('Exercise', 'Exercise', ex_in,
                 [('active', 'B'), ('strokeSec', 'B'), ('v01', 'N'), ('failed', 'B')] + [('ex_' + p, 'B') for p in pnames],
                 [('pumps', 'T', ','.join(pnames))], show=False)
    G['Ex'] = ex
    SC.col()
    sec_act = SC.max('Sec_Act', pumps['P11']['Speed_Out'], pumps['P12']['Speed_Out'], u='%', prec=1)
    sec_req = SC.or_('Sec_Req', (seq, 'secReq'), (ex, 'strokeSec'))
    duty = SC.prog('DutyPumps', 'DutyPumps',
                   {'req': ('B', sec_req), 'av11': ('B', pumps['P11']['Available']),
                    'av12': ('B', pumps['P12']['Available']), 'lock11': ('B', pumps['P11']['Lock_Out']),
                    'lock12': ('B', pumps['P12']['Lock_Out']), 'run11': ('B', pumps['P11']['Run_Fb']),
                    'run12': ('B', pumps['P12']['Run_Fb']), 'speed': ('N', sec_act), 'dp': ('N', G['PDT01_V']),
                    'dpSp': ('N', G['DP_SP']), 'dpOk': ('B', G['PDT01_OK']), 'chg': ('B', G['Ev_Chg']),
                    'dutySel': ('N', G['Duty_Sel']), 'reset': ('B', G['Fault_Reset']), 'lowFrac': ('N', 0.3),
                    'lowSpeed': ('N', 50.0), 'lowTime': ('N', 30.0), 'overlap': ('N', 15.0), 'chgTimeout': ('N', 30.0)},
                   [('cmd11', 'B'), ('cmd12', 'B'), ('duty', 'N', 1.0), ('coFault', 'B'), ('chgFailed', 'B'),
                    ('chgActive', 'B'), ('dpFault11', 'B'), ('dpFault12', 'B')])
    G['Duty'] = duty
    SC.col()
    sec_on = SC.or_('Sec_On', pumps['P11']['Cmd_Out'], pumps['P12']['Cmd_Out'])
    dp_pi = SC.prog('DP_PI', 'PI', {'en': ('B', SC.or_('DP_En', sec_req, sec_on)), 'sp': ('N', G['DP_SP']),
                                    'pv': ('N', G['PDT01_V']),
                                    'kp': ('N', G['DP_Kp']), 'ti': ('N', G['DP_Ti']), 'lo': ('N', 30.0),
                                    'hi': ('N', 100.0), 'direct': ('B', False), 'track': ('B', None),
                                    'trackVal': ('N', None)},
                    [('out', 'N', 30.0)])
    # the PI tracks the speed that really goes out (hand, fixed 80 % on a dp sensor fault, exercise, the 30 % floor).
    # Wanted but no pump commanded (the moment between a duty pump's fault and the standby's command): the output
    # is held, so the standby starts at the speed the duty pump had (T12: dp back within 60 s).
    gap = SC.and_('DP_Hold', sec_req, SC.not_('Sec_Off', sec_on))
    wire(dp_pi, 'trackVal', SC.nsw('DP_TrackVal', gap, (dp_pi, 'out'), sec_act, '%', 1))
    trk = SC.gt('DP_Track', SC.blk('AbsValue', 'DP_Diff', [('inA', SC.sub('DP_Gap', sec_act, (dp_pi, 'out'), '%', 1))]), 0.5)
    wire(dp_pi, 'track', SC.or_('DP_Track_Any', SC.and_('DP_Track_On', trk, sec_on), gap))
    G['DP_PI'] = dp_pi
    SC.col()
    spd = SC.nsw('Sec_Speed', G['PDT01_Bad'], 80.0, SC.nsw('Ex_Speed', (ex, 'active'), 50.0, (dp_pi, 'out'), '%', 1), '%', 1)
    for p, k in (('P11', 'cmd11'), ('P12', 'cmd12')):
        in10(pumps[p]['Auto_Cmd'], SC.or_(p + '_Want', (duty, k), (ex, 'ex_' + p)))
        in10(pumps[p]['Auto_Speed'], spd)
    for c in cfg['chillers']:
        in10(pumps[c['pump']]['Auto_Cmd'], SC.or_(c['pump'] + '_Want', chs[c['name']]['Pump_Req'], (ex, 'ex_' + c['pump'])))
    in10(pumps['P21']['Auto_Cmd'], SC.or_('P21_Want', (seq, 'p21Req'), (ex, 'ex_P21')))
    G['Duty_Pt'] = pt(SC, 'Duty', (duty, 'duty'), None, 0)

    # ------------------------------------------------------------------ FC: free cooling, V01, fans, frost
    FC = L.Sheet(pf, 'FC')
    G['V01'] = IO.nw('V01', 0.0, '%', 0, 0, 100)                       # operator override point of V01
    G['Fans'] = IO.nw('Fans', 0.0, '%', 0, 0, 100)                     # operator override point of the fans
    v01_act = FC.f.add(nb.Block('NumericSwitch', 'V01_Act'))
    fan_act = FC.f.add(nb.Block('NumericSwitch', 'Fans_Act'))
    for b in (v01_act, fan_act):
        b.set('facets', nb.facets(units='percent', precision=1), 'baja:Facets')
    frost_reset = G['Fault_Reset']
    frost_low = FC.and_('Frost_Low', FC.lt('TT03_Low', G['TT03'], 2.0), FC.not_('TT03_Valid', G['TT03_BadNow']))
    frost_d = FC.prog('Frost_Delay', 'Delay', {'in': ('B', frost_low), 'onDelay': ('N', 5.0), 'offDelay': ('N', 0.0)},
                      [('out', 'B'), ('elapsed', 'N')])
    FC.col()
    frost = nb.latch(FC.f, 'Frost_Trip', (frost_d, 'out'), frost_reset, x=FC.x, y=FC.y, dx=0)
    FC.f.get('Frost_Trip_Hold').at(FC.x, FC.y, 10)
    FC.f.get('Frost_Trip_NoReset').at(FC.x, FC.y + 7, 10)
    frost.at(FC.x, FC.y + 14, 10)
    FC.y += 21
    G['Frost_Trip'] = frost
    in10(G['Frost_Trip_In'], frost)
    safe = FC.and_('FC_Safe', G['FC_Enable'], G['TT21_OK'], G['TT02_OK'], G['TT03_OK'], G['TT11_OK'],
                   FC.not_('No_Frost', frost))
    at_max = FC.and_('At_Max', FC.ge('V01_Full_Open', v01_act, 99.0), FC.ge('Fans_Full', fan_act, 99.0))
    FC.col()
    fcm = FC.prog('FCMode', 'FCMode',
                  {'tRet': ('N', G['TT02_V']), 'tOut': ('N', G['TT21_V']), 'tSup': ('N', G['TT01_V']),
                   'sp': ('N', G['CHW_SP']), 'safeOk': ('B', safe), 'fullOk': ('B', G['TT01_OK']), 'atMax': ('B', at_max),
                   'partIn': ('N', G['Part_In']), 'partOut': ('N', G['Part_Out']), 'fullIn': ('N', G['Full_In']),
                   'delay': ('N', G['Mode_Delay']), 'minMode': ('N', G['Mode_Min']), 'fallK': ('N', G['Fall_K']),
                   'fallDelay': ('N', G['Fall_Delay']), 'block': ('N', G['Block_Time']), 'blockFall': ('N', G['Block_Fall'])},
                  [('mode', 'N'), ('timeInMode', 'N'), ('blockLeft', 'N'), ('pending', 'N'), ('reason', 'N'), ('log', 'S')])
    G['FCMode'] = fcm
    FC.col()
    is_full = FC.eq('Is_Full', (fcm, 'mode'), 2.0)
    is_part = FC.eq('Is_Part', (fcm, 'mode'), 1.0)
    G['Is_Full'], G['Is_Part'] = is_full, is_part
    in10(G['Is_Full_In'], is_full)
    # the full-free PI's equivalent of what really goes out (V01 and fans after limits, permit, overrides)
    equiv = FC.nsw('FC_Equiv', FC.and_('FC_Eq_Fans', FC.gt('Fans_On', fan_act, 1.0), FC.ge('V01_Open', v01_act, 99.0)),
                   FC.add('FC_Eq_Hi', 50.0, FC.mul('FC_Eq_F', FC.sub('FC_Eq_F0', fan_act, 15.0, '%', 1), 50.0 / 85.0, u='%'), u='%'),
                   FC.mul('FC_Eq_Lo', v01_act, 0.5, u='%'), '%', 1)
    fc_en = FC.and_('FC_PI_En', is_full, (seq, 'v01Allow'))
    fc_pi = FC.prog('FC_PI', 'PI', {'en': ('B', fc_en), 'sp': ('N', G['CHW_SP']), 'pv': ('N', G['TT01_V']),
                                    'kp': ('N', G['FC_Kp']), 'ti': ('N', G['FC_Ti']), 'lo': ('N', 0.0), 'hi': ('N', 100.0),
                                    'direct': ('B', True), 'track': ('B', None), 'trackVal': ('N', equiv)},
                    [('out', 'N', 100.0)])
    wire(fc_pi, 'track', FC.gt('FC_Track', FC.blk('AbsValue', 'FC_Diff', [('inA', FC.sub('FC_Gap', equiv, (fc_pi, 'out'), '%', 1))]), 0.5))
    FC.col()
    v01_full = FC.ramp('V01_Full', (fc_pi, 'out'), 0.0, 50.0, 0.0, 100.0, '%', 1)       # split range 0..50 %: V01
    fan_full = FC.nsw('Fan_Full', FC.gt('FC_Hi', (fc_pi, 'out'), 50.0),
                      FC.ramp('Fan_Split', (fc_pi, 'out'), 50.0, 100.0, 15.0, 100.0, '%', 1), 0.0, '%', 1)
    tt11_sp = FC.limit('TT11_SP', FC.add('OAT_5', G['TT21_V'], 5.0, u='C'), 18.0, 35.0, 'C', 1)
    G['TT11_SP'] = tt11_sp
    mech = FC.and_('Mech_Fans', FC.not_('Not_Full2', is_full), FC.not_('Not_Part', is_part), (seq, 'fansAllowed'))
    FC.col()
    fan_pi = FC.prog('Fan_PI', 'PI', {'en': ('B', mech), 'sp': ('N', tt11_sp), 'pv': ('N', G['TT11_V']),
                                      'kp': ('N', G['Fan_Kp']), 'ti': ('N', G['Fan_Ti']), 'lo': ('N', 0.0),
                                      'hi': ('N', 100.0), 'direct': ('B', True), 'track': ('B', None),
                                      'trackVal': ('N', fan_act)},
                     [('out', 'N')])
    wire(fan_pi, 'track', FC.gt('Fan_Track', FC.blk('AbsValue', 'Fan_Diff', [('inA', FC.sub('Fan_Gap', fan_act, (fan_pi, 'out'), '%', 1))]), 0.5))
    fan_ll = FC.ramp('Fan_LL', G['TT12_V'], 10.0, 12.0, 0.0, 100.0, '%', 1)    # TT12 >= 12 degC while a chiller runs
    fan_mech = FC.nsw('Fan_Mech', any_run, FC.min('Fan_Min', (fan_pi, 'out'), fan_ll, u='%'), (fan_pi, 'out'), '%', 1)
    FC.col()
    # partial: fans 100 %; V01 by a PI that keeps HX01's leaving water (TT03) at the chillers' leaving set value.
    # It sits at 100 % while the exchanger cannot reach that (the full prompt's partial) and cuts back when it could
    # cool the return below what the chillers deliver (at part load that is at once: supply 5 K low, then frost).
    # It starts from the valve's real position (0 % out of mechanical, 100 % out of full free) without a jump.
    # V01 only while the glycol from the dry cooler is colder than the return: partial holds for its 30 min while
    # the outdoor air may rise past the return (seen: glycol 15.5 degC through HX01 against a 12.1 degC return).
    gly_cold = FC.lt('Gly_Colder', G['TT11_V'], FC.sub('Ret_Margin', G['TT02_V'], 0.5, 'C', 1))
    part_en = FC.and_('Part_PI_En', is_part, (seq, 'v01Allow'), gly_cold)
    part_pi = FC.prog('Part_PI', 'PI', {'en': ('B', part_en), 'sp': ('N', lwt), 'pv': ('N', G['TT03_V']),
                                        'kp': ('N', G['Part_Kp']), 'ti': ('N', G['Part_Ti']), 'lo': ('N', 0.0),
                                        'hi': ('N', 100.0), 'direct': ('B', True), 'track': ('B', None),
                                        'trackVal': ('N', v01_act)},
                      [('out', 'N', 0.0)])
    wire(part_pi, 'track', FC.gt('Part_Track', FC.blk('AbsValue', 'Part_Diff', [('inA', FC.sub('Part_Gap', v01_act, (part_pi, 'out'), '%', 1))]), 0.5))
    fan_mode = FC.nsw('Fan_Mode', is_full, fan_full, FC.nsw('Fan_Mode2', is_part, 100.0, fan_mech, '%', 1), '%', 1)
    v01_mode = FC.nsw('V01_Mode', is_full, v01_full, FC.nsw('V01_Mode2', part_en, (part_pi, 'out'), 0.0, '%', 1), '%', 1)
    in10(G['V01'], FC.nsw('V01_Auto', (seq, 'v01Allow'), v01_mode, (ex, 'v01'), '%', 1))
    in10(G['Fans'], FC.nsw('Fans_Auto', (seq, 'fansAllowed'), fan_mode, 0.0, '%', 1))
    FC.col()
    # V01 opens only with secondary flow proven (the pumps' own flow proven), no frost trip, TT03 and TT11 good;
    # below 4 degC at TT03 its opening is cut by 20 %/K: taken off the command (command - 20 x (4 - TT03)), not a
    # cap on it. A cap (100 % at 4 degC, 0 % at -1) still allows 60 % at 2 degC, and with glycol at -19 degC the
    # 10 kW night load needs under 1 % of V01: T13's first run tripped on frost with the valve at 3 %. Taken off the
    # command, a few % of valve are shut 0.2 K below 4 degC; the mode's PI follows the real valve by its tracking.
    G['Sec_Flow_OK'] = sec_proven
    permit = FC.and_('V01_Permit', sec_proven, FC.not_('No_Frost2', frost), FC.not_('TT03_Valid2', G['TT03_BadNow']),
                     FC.not_('TT11_Valid', G['TT11_BadNow']))
    v01_lim = FC.ramp('V01_Lim', G['TT03_V'], -1.0, 4.0, 0.0, 100.0, '%', 1)
    v01_limited = FC.max('V01_Limited', FC.sub('V01_Less', FC.add('V01_Plus', G['V01'], v01_lim, u='%'), 100.0, '%', 1),
                         0.0, u='%')
    for slot, src in (('inSwitch', permit), ('inTrue', v01_limited), ('inFalse', 0.0)):
        wire(v01_act, slot, src)
    FC.place(v01_act, 6)
    for slot, src in (('inSwitch', FC.not_('No_Frost3', frost)), ('inTrue', G['Fans']), ('inFalse', 0.0)):
        wire(fan_act, slot, src)
    FC.place(fan_act, 6)
    G['V01_Act'], G['Fans_Act'] = v01_act, fan_act
    G['V01_Ilk'] = FC.gt('V01_Ilk', FC.sub('V01_Cut', G['V01'], v01_act, '%', 1), 0.5)   # page: interlock acting

    # ------------------------------------------------------------------ KPI
    KP = L.Sheet(pf, 'KPI')
    kin = {'ft': ('N', G['FT01_V']), 'tt01': ('N', G['TT01_V']), 'tt02': ('N', G['TT02_V']), 'tt03': ('N', G['TT03_V']),
           'tt12': ('N', G['TT12_V']), 'oat': ('N', G['TT21_V']), 'ftOk': ('B', G['FT01_OK']),
           'q1': ('N', chs['CH01']['Q']), 'q2': ('N', chs['CH02']['Q']), 'fan': ('N', fan_act), 'mode': ('N', (fcm, 'mode')),
           'day': ('N', (mc, 'day')), 'fanN': ('N', float(cfg['fans']['count'])), 'fanKw': ('N', cfg['fans']['kw_each'])}
    for p in pnames:
        kin['s_' + p] = ('N', pumps[p]['Speed_Out'])
    kpi = KP.prog('KPI', 'KPI', kin,
                  [('qCool', 'N'), ('eTotal', 'N'), ('eChillers', 'N'), ('ePumps', 'N'), ('eFans', 'N'), ('copChiller', 'N'),
                   ('copNow', 'N'), ('copToday', 'N'), ('fcShare', 'N'), ('fcHours', 'N'), ('fcHoursToday', 'N'),
                   ('kwhCoolToday', 'N'), ('kwhElecToday', 'N'), ('fcKwhToday', 'N'), ('savedKwhToday', 'N'),
                   ('qHx', 'N'), ('valid', 'B')],
                  [('pumps', 'T', ','.join(pnames))] + [('pn_' + p['name'], 'D', p['p_nom']) for p in cfg['pumps']], show=False)
    G['KPI'] = kpi
    KP.col()
    for n, sl, u, pr, nul in (('Q_Cool', 'qCool', 'kW', 1, True), ('E_Total', 'eTotal', 'kW', 2, False),
                              ('E_Chillers', 'eChillers', 'kW', 2, False), ('E_Pumps', 'ePumps', 'kW', 2, False),
                              ('E_Fans', 'eFans', 'kW', 2, False), ('COP_Chiller', 'copChiller', None, 2, False),
                              ('COP_Now', 'copNow', None, 2, True), ('COP_Today', 'copToday', None, 2, True),
                              ('FC_Share', 'fcShare', '%', 1, True), ('FC_Hours', 'fcHours', 'h', 2, False),
                              ('FC_Hours_Today', 'fcHoursToday', 'h', 2, False), ('kWh_Cool', 'kwhCoolToday', 'kWh', 1, False),
                              ('kWh_Elec', 'kwhElecToday', 'kWh', 1, False), ('FC_kWh', 'fcKwhToday', 'kWh', 1, False),
                              ('Saved_kWh', 'savedKwhToday', 'kWh', 1, False), ('Q_HX', 'qHx', 'kW', 1, False)):
        G[n] = pt(KP, n, (kpi, sl), u, pr, null_fallback=nul)

    # ------------------------------------------------------------------ Alarms (plant)
    AL = L.Sheet(pf, 'Alarms')
    src = 'ChillerPlant'
    no_ch = AL.and_('No_Chiller', (seq, 'stagingEn'), AL.not_('Not_Full3', is_full),
                    AL.not_('None_Avail', AL.or_('Any_Avail', chs['CH01']['Available'], chs['CH02']['Available'])))
    no_ch_d = AL.prog('No_Chiller_D', 'Delay', {'in': ('B', no_ch), 'onDelay': ('N', 30.0), 'offDelay': ('N', 0.0)},
                      [('out', 'B'), ('elapsed', 'N')])
    sup_hi = AL.and_('Sup_High', AL.gt('Sup_Above', G['TT01_V'], AL.add('SP_3K', G['CHW_SP'], 3.0, u='C')),
                     (seq, 'stagingEn'), AL.ge('Started_30', (seq, 'sinceStart'), 1800.0), G['TT01_OK'])
    sup_hi_d = AL.prog('Sup_High_D', 'Delay', {'in': ('B', sup_hi), 'onDelay': ('N', 1200.0), 'offDelay': ('N', 0.0)},
                       [('out', 'B'), ('elapsed', 'N')])
    AL.col()
    G['Alm_NoChiller'] = alarm(AL, 'Alm_NoChiller', (no_ch_d, 'out'), CLASS_A, 'no chiller available with demand', src)
    G['Alm_Frost'] = alarm(AL, 'Alm_Frost', frost, CLASS_A, 'HX01 frost trip (TT03 below 2 degC): reset needed', src)
    G['Alm_SupHigh'] = alarm(AL, 'Alm_SupHigh', (sup_hi_d, 'out'), CLASS_A, 'supply above set value + 3 K for 20 min', src)
    G['Alm_StepFail'] = alarm(AL, 'Alm_StepFail', (seq, 'stepFail'), CLASS_B, 'start-up step not proven in time', src)
    G['Alm_PumpCo'] = alarm(AL, 'Alm_PumpCo', (duty, 'coFault'), CLASS_B, 'secondary pump fault, standby running', src)
    G['Alm_Glycol'] = alarm(AL, 'Alm_Glycol', AL.and_('Gly_Cold', AL.lt('TT11_Low', G['TT11_V'], -16.0), G['TT11_OK']),
                            CLASS_B, 'glycol below -16 degC: check the concentration', src)
    AL.col()
    for n, *_ in SENSORS:
        G['Alm_' + n] = alarm(AL, 'Alm_' + n, G[n + '_Bad'], CLASS_B, 'sensor fault %s' % n, src)
    AL.col()
    G['Alm_Valves'] = alarm(AL, 'Alm_Valves', AL.or_('Any_V_Bad', *[G['V_%s_Bad' % n] for n in G['cons']]), CLASS_B,
                            'consumer valve signal fault', src)
    G['Alm_ChgFail'] = alarm(AL, 'Alm_ChgFail', (duty, 'chgFailed'), CLASS_C, 'weekly pump changeover failed', src)
    G['Alm_ExeFail'] = alarm(AL, 'Alm_ExeFail', (ex, 'failed'), CLASS_C, 'pump exercise failed', src)

    # ------------------------------------------------------------------ Status: the plant's state as points
    SS = L.Sheet(pf, 'Status')
    for n, src_, u, pr in (('Step', (seq, 'step'), None, 0), ('Step_Time', (seq, 'stepTime'), 's', 0),
                           ('Since_Start', (seq, 'sinceStart'), 's', 0), ('Mode', (fcm, 'mode'), None, 0),
                           ('Mode_Time', (fcm, 'timeInMode'), 's', 0), ('Mode_Pending', (fcm, 'pending'), 's', 0),
                           ('Block_Left', (fcm, 'blockLeft'), 's', 0), ('Reason', (fcm, 'reason'), None, 0),
                           ('Stage', (stg, 'stage'), None, 0), ('Mask', (stg, 'mask'), None, 0),
                           ('Stage_Cap', (stg, 'stageCap'), 'kW', 0), ('Lead', (stg, 'lead'), None, 0),
                           ('Stage_Changes', (stg, 'changes'), None, 0), ('Up_Timer', (stg, 'upTimer'), 's', 0),
                           ('Down_Timer', (stg, 'downTimer'), 's', 0), ('Since_Change', (stg, 'sinceChange'), 's', 0),
                           ('R', (tr, 'r'), '%', 1), ('TR_Next', (tr, 'nextIn'), 's', 0),
                           ('Requests', (dem, 'requests'), None, 0), ('Dem_Off_Timer', (dem, 'offTimer'), 's', 0)):
        G[n] = pt(SS, n, src_, u, pr)
    SS.col()
    for n, src_ in (('Demand', (dem, 'demand')), ('Running', (seq, 'running')), ('Staging_En', (seq, 'stagingEn')),
                    ('Frost', frost), ('Any_Ch_Run_Pt', any_run), ('Sec_Flow', sec_proven), ('V01_Interlock', G['V01_Ilk']),
                    ('Ex_Active', (ex, 'active')), ('Chg_Active', (duty, 'chgActive')), ('AHU_Double', (dem, 'ahuDouble'))):
        G[n] = pt(SS, n, src_, kind='B')
    G['Mode_Time_H'] = pt(SS, 'Mode_Time_H', SS.mul('Mode_Time_H_Calc', G['Mode_Time'], 1 / 3600.0, u='h', prec=1), 'h', 1)
    G['Sup_Dev'] = pt(SS, 'Sup_Dev', SS.sub('Sup_Dev_Calc', G['TT01'], G['CHW_SP'], 'K', 2), 'K', 2)
    SS.col()
    for n, src_ in (('Stage_Log', (stg, 'log')), ('Rot_Log', (stg, 'rotLog')), ('Mode_Log', (fcm, 'log'))):
        G[n] = pt(SS, n, src_, kind='S')
    banner = SS.ssw('Banner', frost, 'FROST TRIP', SS.ssw('Banner2', SS.eq('Is_Off', (seq, 'step'), 0.0), 'OFF',
                    SS.ssw('Banner3', is_full, 'FREE COOLING', SS.ssw('Banner4', is_part, 'PARTIAL', 'MECHANICAL'))))
    G['Banner'] = banner
    SS.col()
    G['Reason_Text'] = words(SS, 'Reason_Text', G['Reason'], [
        (0, 'mechanical since start'), (1, 'outdoor <= return - 8 K for 15 min'),
        (2, 'outdoor >= return - 5 K for 15 min'), (3, 'outdoor <= set value - 8 K for 15 min'),
        (4, 'supply > set value + 1 K at full free capacity'), (8, 'safety: free cooling off, sensor fault or frost'),
        (9, 'supply sensor fault')], '-')
    SS.col()
    G['Lead_Sel_Text'] = words(SS, 'Lead_Sel_Text', G['Lead_Sel'], [(0, 'Auto'), (1, 'CH01'), (2, 'CH02')], '-')
    G['Duty_Sel_Text'] = words(SS, 'Duty_Sel_Text', G['Duty_Sel'], [(0, 'Auto'), (1, 'P11'), (2, 'P12')], '-')
    SS.col()
    G['Step_Text'] = words(SS, 'Step_Text', G['Step'], [
        (0, 'off'), (1, 'start: secondary pump'), (2, 'start: glycol pump P21'), (3, 'start: V01 by mode'),
        (4, 'running'), (5, 'stop: chillers off'), (6, 'stop: run-on')], '-')

    # ------------------------------------------------------------------ the model
    if model:
        G['model'] = make_sim.plant_sim(pf, G, cfg)
    for i, (k, x, y) in enumerate((('Clock', 2, 2), ('Set', 14, 2), ('IO', 26, 2), ('Sens', 38, 2), ('Cons', 50, 2),
                                   ('Seq', 2, 16), ('Sec', 14, 16), ('FC', 26, 16), ('Alarms', 38, 16), ('KPI', 50, 16),
                                   ('Status', 62, 16), ('Model', 62, 2), ('Test', 74, 2))):
        if pf.get(k) is not None:
            pf.get(k).at(x, y, 10)
    for fo, n in (('IO', 'TT01'), ('Seq', 'CHW_SP'), ('IO', 'TT21'), ('Status', 'Stage'), ('Status', 'Mode'),
                  ('Model', 'Load_Tot')):                           # the page's trend (real time, every 30 s)
        tp = pf.get(fo).get(n) if pf.get(fo) is not None else None
        if tp is not None:
            h = nb.NumericIntervalHistoryExt('Trend', interval_s=30)
            h.set('historyName', 'ChillerPlant_%s' % n, 'baja:Format')
            tp.add(h)
    pf.add(nb.PxView('Plant', 'file:^px/chillerplant/Plant.px'))
    pf.add(nb.PxView('Operator', 'file:^px/chillerplant/Operator.px'))
    pf.add(nb.PxView('Trend', 'file:^px/chillerplant/Trend.px'))
    return G


def alarm_classes():
    d = nb.new_doc()
    a = d.root.add(nb.AlarmClass(CLASS_A, priority=nb.priorities(20, normal=250), ack=('toOffnormal', 'toFault')))
    b = d.root.add(nb.AlarmClass(CLASS_B, priority=nb.priorities(80, normal=250), ack=('toOffnormal', 'toFault')))
    c = d.root.add(nb.AlarmClass(CLASS_C, priority=nb.priorities(150, normal=250), ack=('toOffnormal',)))
    con = d.root.add(nb.ConsoleRecipient('ChillerPlantConsole'))
    for k in (a, b, c):
        nb.route(k, con)
    return d


def load_cfg(path=None):
    with open(path or os.path.join(HERE, 'plant.json')) as f:
        return json.load(f)


def main():
    cfg = load_cfg(sys.argv[1] if len(sys.argv) > 1 else None)
    doc = nb.new_doc()
    G = plant(doc.root, cfg)
    probs = nb.check(doc)
    for p in probs:
        print('check:', p)
    out = os.path.join(HERE, '%s.bog' % cfg['plant'])
    nb.write(doc, out)
    nb.write(alarm_classes(), os.path.join(HERE, 'AlarmClasses.bog'))
    with open(os.path.join(HERE, 'programs.txt'), 'w') as f:
        f.write('# every Program of the plant: slot path, class (programs/<class>.java)\n')
        for p, cls in L.PROGRAMS:
            f.write('%s %s\n' % (p.path(), cls))
    comps, links = L.count(doc)
    print('wrote %s: %d components, %d links, %d Programs (%d classes)' % (
        out, comps, links, len(L.PROGRAMS), len(set(c for _, c in L.PROGRAMS))))
    for n in G['f'].children:
        if n.type == 'baja:Folder':
            print('  %-28s %4d components' % (n.path(), sum(1 for c in n.children if c.handle is not None)))
    return 1 if probs else 0


if __name__ == '__main__':
    sys.exit(main())
