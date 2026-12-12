#!/usr/bin/env python3
"""make_program.py - stage A of the building energy / EV site as a Niagara 4 station folder, from chargers.json.

  charger(parent, cfg, G)   one charger folder (CH01, CH02, ...): THE CHARGER TYPE. The same blocks and the same
                            ChargerCore Program in every copy; only the json entry differs (id, name, phase
                            rotation, max and failsafe current, class, bindings)
  site(root, cfg)           /EnergyEV: clock, operator set values, main meter check, the load management
                            (LoadMgmt Program over every charger of the json), status, alarms, the chargers, and
                            the bench model and test inputs (make_sim.py)
  make_program.py [chargers.json] [--no-mqtt] -> EnergyEV.bog, AlarmClasses.bog, Mqtt.bog, programs.txt, links.txt,
                            keep_b.txt
  Stage B (make_site_b.py, make_sim_b.py, site.json): the charger's budgets (CHxx/Budget), Loads, Peak, Price,
  Sched, PV, Meters, KPI, the stage B model (ModelB) and test inputs. --no-mqtt: the Price folder's three JSON
  inputs without their links to /Drivers/EnergyEV_Mqtt (a station without Mqtt.bog).

Folders under /EnergyEV (each one wire sheet):
  Clock    time factor TF (every Program's `tf`), the model clock
  Set      the operator's limits, timers and the strategy (kept over an apply by keep.py)
  IO       the main meter's phase currents and its update counter (writable points, in10 = model or driver)
  Meter    MeterCheck: lost (bad status, NaN, out of range, no new value), dynamic / static budget, held values
  LM       LoadMgmt: budgets per grid phase, water-fill, pause order, rotation, ramps, phase balance
  Status   the site's state as points (page, tests)
  Alarms   site alarms (classes EnergyEV_A / _B / _C)
  CH01..   the chargers (the type)
  Model, Test   the bench model and the test inputs (make_sim.py)

Program objects (programs/*.java, compiled here by the skill's scripts/nprog.py) do what needs state, loops over a
variable number of chargers or timers in model time: ChargerCore, MeterCheck, LoadMgmt, the model, the test
monitor. kitControl keeps what an operator should be able to read on the sheet: the offer chain with its
interlock (the fuse allocation wins after any override), the enable, alarm conditions and texts.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import plantlib as L  # noqa: E402
from plantlib import nb, in10, wire  # noqa: E402
import make_sim  # noqa: E402
import make_site_b  # noqa: E402
import make_sim_b  # noqa: E402

CLASS_A, CLASS_B, CLASS_C = 'EnergyEV_A', 'EnergyEV_B', 'EnergyEV_C'
ROT = {'L1L2L3': 0, 'L2L3L1': 1, 'L3L1L2': 2}
INPUTS = ('Plugged', 'Req_A', 'I1', 'I2', 'I3', 'Energy_Wh', 'Alive', 'Fault_In')   # what a charger reports
OUTPUTS = ('Offer_Out', 'Enable_Out')                                                # what goes to it


def alarm(S, name, cond, cls, text, src):
    p = S.bw(name, False, 'ALARM', 'normal')
    in10(p, cond)
    p.add(nb.alarm_ext('AlarmExt', nb.boolean_cos(True), alarm_class=cls, source_name=src,
                       offnormal_text=text, normal_text=text + ': normal'))
    return p


def pt(S, name, src, u=None, prec=1, kind='N'):
    """A status point fed from logic (in10): for the page, the tests and the trend."""
    if kind == 'B':
        p = S.bw(name, False)
    elif kind == 'S':
        p = S.sw(name)
    else:
        p = S.nw(name, 0.0, u, prec)
    return in10(nb.null_fallback(p), src)       # fed by a link: a dead link reads null, never a healthy 0


def words(S, name, sel, pairs, default):
    """A word chosen by a numeric code: chained StringSwitch on Equal blocks."""
    out = default
    for i, (code, text) in enumerate(reversed(pairs)):
        out = S.ssw('%s_%d' % (name, len(pairs) - i) if i < len(pairs) - 1 else name,
                    S.eq('%s_Is%d' % (name, code), sel, float(code)), text, out)
    return out


STATES = [(0, 'AVAILABLE'), (1, 'WAITING'), (2, 'CHARGING'), (3, 'PAUSED'), (4, 'FULL'), (5, 'FAULT'),
          (6, 'COMMS LOST')]


# ==================================================================================================== the type
def charger(parent, cfg, G, dflt):
    """THE CHARGER TYPE. Inputs as the charger reports them (writable points, in10 = binding): Plugged, Req_A (the
    car's requested current), I1..I3 (actual per charger phase), Energy_Wh (session register), Alive (heartbeat),
    Fault_In. Operator points (kept over an apply): Enabled, Class, Max_A, Failsafe_A, Departure_h (hour of the
    model week, -1 unknown), Req_kWh, Cap_A (the stage B budgets: peak limit, schedule / PV; 16 until then).
    ChargerCore (state, comms, phase mapping, session, log). The offer chain: Offer (writable: the operator's
    override level, in10 = the load management's allocation) -> Offer_Lim = lowest of Offer, the allocation
    itself and Max_A (the fuse budget wins after any override) -> Offer_Out = Offer_Lim if it is >= 6 A and the
    charger is enabled and not faulted, else 0 -> Enable_Out = Offer_Out >= 6 A. Offer_Out and Enable_Out go to
    the charger. The load management's links (allocation, paused) are made by site()."""
    cid = cfg['id']
    S = L.Sheet(parent, cid)
    C = {'S': S, 'f': S.f, 'cfg': cfg}
    S.sconst('Name', '%s  %s  %s' % (cid, cfg['name'], cfg['rotation']))
    # what the charger reports: NULL fallbacks, so a dead driver point or a link that was never made reads null
    # (ChargerCore: data not valid for Comms_S -> comms lost, failsafe reserved), never "0 A, free, ok"
    C['Plugged'] = S.bw('Plugged', False, 'plugged', 'free')
    for n in ('Req_A', 'I1', 'I2', 'I3'):
        C[n] = S.nw(n, 0.0, 'A', 1)
    C['Energy_Wh'] = S.nw('Energy_Wh', 0.0, 'Wh', 0)
    C['Alive'] = S.nw('Alive', 0.0, None, 0)
    C['Fault_In'] = S.bw('Fault_In', False, 'FAULT', 'ok')
    for n in INPUTS:
        nb.null_fallback(C[n])
    S.col()
    C['Enabled'] = S.bw('Enabled', True, 'enabled', 'disabled')
    C['Class'] = S.nw('Class', float(cfg.get('class', dflt['class'])), None, 0, 1, 3)
    C['Max_A'] = S.nw('Max_A', float(cfg.get('max_a', dflt['max_a'])), 'A', 0, 6, 16)
    # "set in the charger, default 6 A, 16 A if unknown" (the full prompt, "Lost charger")
    C['Failsafe_A'] = S.nw('Failsafe_A', float(cfg.get('failsafe_a', 16.0)), 'A', 0, 0, 16)
    C['Departure_h'] = S.nw('Departure_h', -1.0, 'h', 2, -1, 168)
    C['Req_kWh'] = S.nw('Req_kWh', 0.0, 'kWh', 1, 0, 200)
    C['Cap_A'] = S.nw('Cap_A', 16.0, 'A', 0, 0, 16)
    S.col()
    core = S.prog('Core', 'ChargerCore',
                  {'plugged': ('B', C['Plugged']), 'req': ('N', C['Req_A']), 'i1': ('N', C['I1']),
                   'i2': ('N', C['I2']), 'i3': ('N', C['I3']), 'wh': ('N', C['Energy_Wh']), 'alive': ('N', C['Alive']),
                   'faultIn': ('B', C['Fault_In']), 'enabled': ('B', C['Enabled']), 'offerOut': ('N', None),
                   'paused': ('B', None), 'commsT': ('N', G['Comms_S']), 'weekHour': ('N', G['Week_Hour']),
                   'modelS': ('N', G['Model_S']), 'depH': ('N', C['Departure_h']), 'volts': ('N', G['volts'])},
                  [('state', 'N'), ('cand', 'B'), ('lost', 'B'), ('fault', 'B'), ('g1', 'N'), ('g2', 'N'), ('g3', 'N'),
                   ('mask', 'N'), ('smask', 'N', 7.0), ('req1', 'N'), ('arr', 'N', -1.0), ('depLeft', 'N', -1.0),
                   ('sessWh', 'N'), ('estWh', 'N'), ('sessions', 'N'), ('pauses', 'N'), ('age', 'N'), ('log', 'S'),
                   ('lastWh', 'N'), ('lastEstWh', 'N'), ('trail', 'S'), ('almLost', 'B')],
                  [('rot', 'D', ROT[cfg['rotation']]), ('cid', 'T', cid)])
    C['Core'] = core
    S.col()
    C['Offer'] = S.nw('Offer', 0.0, 'A', 0, 0, 16)               # the operator's override level of the offer
    C['Offer_Lim'] = S.min('Offer_Lim', C['Offer'], 0.0, C['Max_A'], u='A', prec=0)   # inB: the allocation (site)
    ok = S.and_('Offer_Ok', S.ge('Offer_Min6', C['Offer_Lim'], 6.0), C['Enabled'],
                S.not_('No_Fault', (core, 'fault')))
    C['Offer_Out'] = S.nsw('Offer_Out', ok, C['Offer_Lim'], 0.0, 'A', 0)
    wire(core, 'offerOut', C['Offer_Out'])
    C['Enable_Out'] = S.ge('Enable_Out', C['Offer_Out'], 6.0)
    # interlock acting: the operator's level asks for more than goes out
    C['Ilk_Act'] = S.gt('Ilk_Act', S.sub('Ilk_Diff', C['Offer'], C['Offer_Out'], 'A', 1), 0.5)
    S.col()
    C['State'] = pt(S, 'State', (core, 'state'), None, 0)
    C['State_Text'] = words(S, 'State_Text', C['State'], STATES, 'AVAILABLE')
    S.col()
    for n, sl, u, pr in (('Grid_L1', 'g1', 'A', 1), ('Grid_L2', 'g2', 'A', 1), ('Grid_L3', 'g3', 'A', 1),
                         ('Phases', 'mask', None, 0), ('Session_Phases', 'smask', None, 0), ('Arrival_S', 'arr', 's', 0),
                         ('Dep_Left_h', 'depLeft', 'h', 2), ('Session_Wh', 'sessWh', 'Wh', 0), ('Est_Wh', 'estWh', 'Wh', 1),
                         ('Sessions', 'sessions', None, 0), ('Pauses', 'pauses', None, 0), ('Comms_Age', 'age', 's', 1),
                         ('Last_Wh', 'lastWh', 'Wh', 0), ('Last_Est_Wh', 'lastEstWh', 'Wh', 0)):
        C[n] = pt(S, n, (core, sl), u, pr)
    S.col()
    for n, sl in (('Cand', 'cand'), ('Comms_Lost', 'lost'), ('Fault', 'fault')):
        C[n] = pt(S, n, (core, sl), kind='B')
    C['Log'] = pt(S, 'Log', (core, 'log'), kind='S')
    C['State_Trail'] = pt(S, 'State_Trail', (core, 'trail'), kind='S')
    C['Fuse_A'] = nb.null_fallback(S.nw('Fuse_A', 0.0, 'A', 0))             # in10: the allocation (site)
    C['Paused'] = nb.null_fallback(S.bw('Paused', False))                    # in10: LM (site)
    C['Charged_Min'] = nb.null_fallback(S.nw('Charged_Min', 0.0, 'min', 0))  # in10: LM (site)
    S.col()
    src = 'EnergyEV %s' % cid
    C['Alm_Comms'] = alarm(S, 'Alm_Comms', (core, 'almLost'), CLASS_B,
                           '%s charger comms lost: its failsafe current is reserved' % cid, src)
    C['Alm_Fault'] = alarm(S, 'Alm_Fault', (core, 'fault'), CLASS_B, '%s charger fault' % cid, src)
    S.col()
    # texts for the pages (kitControl only, nothing reads them): the grid phases in use as words, and whether a
    # departure is set (Departure_h -1 = none)
    C['Phases_Text'] = words(S, 'Phases_Text', C['Phases'], [(1, 'L1'), (2, 'L2'), (4, 'L3'), (3, 'L1 L2'),
                                                              (5, 'L1 L3'), (6, 'L2 L3'), (7, 'L1 L2 L3')], '-')
    C['Has_Dep'] = S.ge('Has_Dep', C['Departure_h'], 0.0)
    C['f'].add(nb.PxView('Faceplate', 'file:^px/energyev/Charger.px'))
    # trends of the charger pop-up: actual current (charger phase 1) and the offer; one history name per copy
    for n in ('I1', 'Offer_Out'):
        C[n].add(nb.NumericIntervalHistoryExt('Trend', interval_s=10, history='%s_%s' % (cid, n)))
    make_site_b.charger_b(C, G, sys.modules[__name__])          # stage B: the budgets (CHxx/Budget)
    return C


# ==================================================================================================== the site
SETS = [  # name, default, unit, precision, lo, hi   (the operator's values; kept over an apply)
    ('I_Set', None, 'A', 0, 10, 250), ('Static_A', None, 'A', 0, 0, 250), ('Imb_Limit', 20.0, 'A', 0, 0, 100),
    ('Strategy', 0.0, None, 0, 0, 1),
    ('Slot_S', 900.0, 's', 0, 60, 7200), ('Min_Run_S', 300.0, 's', 0, 0, 3600), ('Min_Pause_S', 120.0, 's', 0, 0, 3600),
    ('Max_Pause_S', 1800.0, 's', 0, 60, 14400), ('Episode_End_S', 300.0, 's', 0, 0, 3600),
    ('Up_Headroom_A', 2.0, 'A', 1, 0, 50), ('Up_Hold_S', 30.0, 's', 0, 0, 600), ('Ramp_Step_A', 2.0, 'A', 0, 1, 10),
    ('Ramp_S', 10.0, 's', 0, 1, 600), ('Restart_A', 6.0, 'A', 0, 6, 16),
    ('Meter_Stale_S', 5.0, 's', 0, 1, 600), ('Meter_Good_S', 30.0, 's', 0, 0, 600), ('Meter_Lo_A', -400.0, 'A', 0, -2000, 0),
    ('Meter_Hi_A', 400.0, 'A', 0, 0, 2000), ('Comms_S', 10.0, 's', 0, 1, 600), ('Imb_Delay_S', 10.0, 's', 0, 0, 600),
    ('Skew_S', 3.0, 's', 0, 0, 30)]


def site(root, cfg, model=True):
    grid = cfg['grid']
    dflt = cfg.get('defaults', {'max_a': 16.0, 'failsafe_a': 6.0, 'class': 2})
    G = {'chargers': {}, 'volts': float(grid['volts']), 'links': [], 'site': SITE['cfg'], 'mqtt': SITE['mqtt']}
    sf = root.add(nb.Folder(cfg['site']))
    G['f'] = sf
    # ------------------------------------------------------------------ Clock (TF first: every Program links it)
    CK = L.Sheet(sf, 'Clock')
    tf = CK.nw('TF', 1.0, None, 1, 0.1, 120)
    L.TF['node'] = tf
    G['TF'] = tf
    G['Jump_To'] = CK.nw('Jump_To', -1.0, 'h', 2, -1, 168)
    G['Clock_Station'] = CK.bw('Clock_Station', False, 'station clock', 'model clock')
    CK.col()
    mc = CK.prog('ModelClock', 'ModelClock', {'station': ('B', G['Clock_Station']), 'jumpTo': ('N', G['Jump_To'])},
                 [('weekHour', 'N'), ('day', 'N'), ('hour', 'N'), ('modelS', 'N'), ('text', 'S')])
    CK.col()
    G['Time_Text'] = pt(CK, 'Time_Text', (mc, 'text'), kind='S')
    G['Week_Hour'] = pt(CK, 'Week_Hour', (mc, 'weekHour'), 'h', 4)
    G['Hour'] = pt(CK, 'Hour', (mc, 'hour'), 'h', 3)
    G['Day'] = pt(CK, 'Day', (mc, 'day'), None, 0)
    G['Model_S'] = pt(CK, 'Model_S', (mc, 'modelS'), 's', 0)
    # ------------------------------------------------------------------ Set
    ST = L.Sheet(sf, 'Set')
    for n, v, u, pr, lo, hi in SETS:
        if v is None:
            v = float(grid['i_set_a'] if n == 'I_Set' else grid['static_a'])
        G[n] = ST.nw(n, v, u, pr, lo, hi)
    # ------------------------------------------------------------------ the chargers (the type), LM wired below
    U = G['chargers']
    for c in cfg['chargers']:
        U[c['id']] = charger(sf, c, G, dflt)
    for i, k in enumerate(U):
        U[k]['f'].at(2 + 12 * (i % 6), 30 + 10 * (i // 6), 10)
    ids = list(U)
    # ------------------------------------------------------------------ IO: the main meter
    IO = L.Sheet(sf, 'IO')
    G['IO'] = IO
    for p in (1, 2, 3):
        G['Main_L%d' % p] = nb.null_fallback(IO.nw('Main_L%d' % p, 0.0, 'A', 1))   # a dead link reads null: meter lost
    G['Main_Count'] = nb.null_fallback(IO.nw('Main_Count', 0.0, None, 0))
    if cfg['meter'].get('binding', 'model') != 'model':
        for k, path in cfg['meter']['binding'].items():       # {'Main_L1': '/Drivers/...', ...}
            nb.link_ext(G[k], 'in10', path)
    # ------------------------------------------------------------------ Meter: the check
    MT = L.Sheet(sf, 'Meter')
    chk = MT.prog('Chk', 'MeterCheck',
                  {'raw1': ('N', G['Main_L1']), 'raw2': ('N', G['Main_L2']), 'raw3': ('N', G['Main_L3']),
                   'cnt': ('N', G['Main_Count']), 'useCnt': ('B', True), 'staleT': ('N', G['Meter_Stale_S']),
                   'lo': ('N', G['Meter_Lo_A']), 'hi': ('N', G['Meter_Hi_A']), 'goodT': ('N', G['Meter_Good_S'])},
                  [('v1', 'N'), ('v2', 'N'), ('v3', 'N'), ('bad', 'B'), ('stale', 'B'), ('lost', 'B', True),
                   ('dyn', 'B'), ('age', 'N'), ('goodFor', 'N'), ('alm', 'B')])
    G['Chk'] = chk
    MT.col()
    for n, sl in (('Meter_Lost', 'lost'), ('Meter_Bad', 'bad'), ('Meter_Stale', 'stale'), ('Dynamic', 'dyn')):
        G[n] = pt(MT, n, (chk, sl), kind='B')
    for n, sl, u, pr in (('Meter_Age', 'age', 's', 1), ('Good_For', 'goodFor', 's', 0), ('Main_V1', 'v1', 'A', 1),
                         ('Main_V2', 'v2', 'A', 1), ('Main_V3', 'v3', 'A', 1)):
        G[n] = pt(MT, n, (chk, sl), u, pr)
    # ------------------------------------------------------------------ LM: the load management
    LM = L.Sheet(sf, 'LM')
    lins = {'dyn': ('B', (chk, 'dyn')), 'm1': ('N', (chk, 'v1')), 'm2': ('N', (chk, 'v2')), 'm3': ('N', (chk, 'v3')),
            'iSet': ('N', G['I_Set']), 'staticA': ('N', G['Static_A']), 'imbLim': ('N', G['Imb_Limit']),
            'strategy': ('N', G['Strategy']), 'slotS': ('N', G['Slot_S']), 'minRun': ('N', G['Min_Run_S']),
            'minPause': ('N', G['Min_Pause_S']), 'maxPause': ('N', G['Max_Pause_S']), 'endS': ('N', G['Episode_End_S']),
            'upHead': ('N', G['Up_Headroom_A']), 'upHold': ('N', G['Up_Hold_S']), 'rampStep': ('N', G['Ramp_Step_A']),
            'rampS': ('N', G['Ramp_S']), 'restartA': ('N', G['Restart_A']), 'skewS': ('N', G['Skew_S'])}
    louts = []
    for c in ids:
        C, core = U[c], U[c]['Core']
        lins.update({'cd_' + c: ('B', (core, 'cand')), 'ls_' + c: ('B', (core, 'lost')), 'cl_' + c: ('N', C['Class']),
                     'ar_' + c: ('N', (core, 'arr')), 'dl_' + c: ('N', (core, 'depLeft')), 'rq_' + c: ('N', (core, 'req1')),
                     'mx_' + c: ('N', C['Max_A']), 'cp_' + c: ('N', C['Cap_Lim']), 'fs_' + c: ('N', C['Failsafe_A']),
                     'sm_' + c: ('N', (core, 'smask')), 'g1_' + c: ('N', (core, 'g1')), 'g2_' + c: ('N', (core, 'g2')),
                     'g3_' + c: ('N', (core, 'g3'))})
        louts += [('of_' + c, 'N'), ('pz_' + c, 'B'), ('cm_' + c, 'N')]
    lm = LM.prog('LoadMgmt', 'LoadMgmt', lins,
                 louts + [('a1', 'N'), ('a2', 'N'), ('a3', 'N'), ('r1', 'N'), ('r2', 'N'), ('r3', 'N'), ('h1', 'N'),
                          ('h2', 'N'), ('h3', 'N'), ('ev1', 'N'), ('ev2', 'N'), ('ev3', 'N'), ('imbMeas', 'N'),
                          ('imbAct', 'B'), ('stat', 'B', True), ('epi', 'B'), ('slotLeft', 'N'), ('nChg', 'N'),
                          ('nPause', 'N'), ('share', 'N'), ('events', 'N'), ('log', 'S')],
                 [('chs', 'T', ','.join(ids))], show=False)
    G['LM'] = lm
    for c in ids:
        C = U[c]
        in10(C['Offer'], (lm, 'of_' + c))
        wire(C['Offer_Lim'], 'inB', (lm, 'of_' + c))              # the fuse allocation itself, after the override
        in10(C['Fuse_A'], (lm, 'of_' + c))
        in10(C['Paused'], (lm, 'pz_' + c))
        in10(C['Charged_Min'], (lm, 'cm_' + c))
        wire(C['Core'], 'paused', (lm, 'pz_' + c))
    # ------------------------------------------------------------------ Status
    SS = L.Sheet(sf, 'Status')
    for n, sl, u, pr in (('A_L1', 'a1', 'A', 1), ('A_L2', 'a2', 'A', 1), ('A_L3', 'a3', 'A', 1),
                         ('Reserve_L1', 'r1', 'A', 0), ('Reserve_L2', 'r2', 'A', 0), ('Reserve_L3', 'r3', 'A', 0),
                         ('Headroom_L1', 'h1', 'A', 1), ('Headroom_L2', 'h2', 'A', 1), ('Headroom_L3', 'h3', 'A', 1),
                         ('EV_L1', 'ev1', 'A', 1), ('EV_L2', 'ev2', 'A', 1), ('EV_L3', 'ev3', 'A', 1)):
        G[n] = pt(SS, n, (lm, sl), u, pr)
    SS.col()
    for n, sl, u, pr in (('Imb_A', 'imbMeas', 'A', 1), ('Slot_Left', 'slotLeft', 's', 0), ('N_Charging', 'nChg', None, 0),
                         ('N_Paused', 'nPause', None, 0), ('Share_A', 'share', 'A', 2), ('LM_Events', 'events', None, 0)):
        G[n] = pt(SS, n, (lm, sl), u, pr)
    for n, sl in (('Imb_Act', 'imbAct'), ('Static', 'stat'), ('Episode', 'epi')):
        G[n] = pt(SS, n, (lm, sl), kind='B')
    G['LM_Log'] = pt(SS, 'LM_Log', (lm, 'log'), kind='S')
    SS.col()
    G['Budget_Text'] = SS.ssw('Budget_Text', G['Static'], 'STATIC (main meter lost)', 'DYNAMIC')
    G['Strategy_Text'] = SS.ssw('Strategy_Text', SS.ge('Is_EDF', G['Strategy'], 0.5), 'earliest departure first',
                                'first come')
    # ------------------------------------------------------------------ Alarms (site)
    AL = L.Sheet(sf, 'Alarms')
    G['AL'] = AL
    src = 'EnergyEV'
    imb_c = AL.or_('Imb_Cond', AL.gt('Imb_Over', G['Imb_A'], G['Imb_Limit']), G['Imb_Act'])
    imb_d = AL.prog('Imb_Delay', 'Delay', {'in': ('B', imb_c), 'onDelay': ('N', G['Imb_Delay_S']), 'offDelay': ('N', 0.0)},
                    [('out', 'B'), ('elapsed', 'N')])
    AL.col()
    G['Alm_Meter'] = alarm(AL, 'Alm_Meter', (chk, 'alm'), CLASS_A,
                           'main meter lost: static EV budget per phase', src)
    G['Alm_Imbalance'] = alarm(AL, 'Alm_Imbalance', (imb_d, 'out'), CLASS_B,
                               'EV phase imbalance above its limit (or cars paused for it)', src)
    # ------------------------------------------------------------------ bindings of the chargers
    for c in cfg['chargers']:
        b = c.get('binding', 'model')
        if b == 'model':
            continue
        for k in INPUTS:                                        # {'Plugged': '/Drivers/...', ...}
            if k in b:
                nb.link_ext(U[c['id']][k], 'in10', b[k])
        for k in OUTPUTS:
            if k in b:
                G['links'].append(('/%s/%s/%s' % (cfg['site'], c['id'], k), b[k]))
    # ------------------------------------------------------------------ stage B: the site (make_site_b.py)
    make_site_b.site_b(sf, G, cfg, G['site'], sys.modules[__name__])
    # ------------------------------------------------------------------ the model
    if model:
        G['model'] = make_sim.site_sim(sf, G, cfg)
        make_sim_b.site_sim_b(sf, G, cfg, G['site'], G['model'])
    for k, x, y in (('Clock', 2, 2), ('Set', 14, 2), ('IO', 26, 2), ('Meter', 38, 2), ('LM', 50, 2),
                    ('Status', 2, 16), ('Alarms', 14, 16), ('Model', 26, 16), ('Test', 38, 16)):
        if sf.get(k) is not None:
            sf.get(k).at(x, y, 10)
    sf.add(nb.PxView('Site', 'file:^px/energyev/Site.px'))
    for v in ('CarPark', 'Prices', 'PeakPage'):                 # operator pages (make_hmi.py); not 'Peak': a folder
        sf.add(nb.PxView(v, 'file:^px/energyev/%s.px' % v))
    return G


def alarm_classes():
    d = nb.new_doc()
    a = d.root.add(nb.AlarmClass(CLASS_A, priority=nb.priorities(20, normal=250), ack=('toOffnormal', 'toFault')))
    b = d.root.add(nb.AlarmClass(CLASS_B, priority=nb.priorities(80, normal=250), ack=('toOffnormal', 'toFault')))
    c = d.root.add(nb.AlarmClass(CLASS_C, priority=nb.priorities(150, normal=250), ack=('toOffnormal',)))
    con = d.root.add(nb.ConsoleRecipient('EnergyEVConsole'))
    for k in (a, b, c):
        nb.route(k, con)
    return d


SITE = {'cfg': None, 'mqtt': True}


def load_cfg(path=None):
    with open(path or os.path.join(HERE, 'chargers.json')) as f:
        return json.load(f)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    SITE['mqtt'] = '--no-mqtt' not in sys.argv
    cfg = load_cfg(args[0] if args else None)
    SITE['cfg'] = make_site_b.load_site()
    ids = [c['id'] for c in cfg['chargers']]
    assert len(ids) == len(set(ids)), 'charger ids twice in chargers.json'
    for c in cfg['chargers']:
        assert c['rotation'] in ROT, '%s: rotation %r (L1L2L3, L2L3L1 or L3L1L2)' % (c['id'], c['rotation'])
    doc = nb.new_doc()
    G = site(doc.root, cfg)
    probs = nb.check(doc)
    for p in probs:
        print('check:', p)
    out = os.path.join(HERE, '%s.bog' % cfg['site'])
    nb.write(doc, out)
    nb.write(alarm_classes(), os.path.join(HERE, 'AlarmClasses.bog'))
    mq, host = make_site_b.mqtt_bog(SITE['cfg'])
    probs += ['Mqtt.bog: %s' % p for p in nb.check(mq)]
    nb.write(mq, os.path.join(HERE, 'Mqtt.bog'))
    with open(os.path.join(HERE, 'keep_b.txt'), 'w') as f:
        f.write('# stage B operator values keep.py carries over an apply (generated): slot path\n')
        for n in G.get('keep', []):
            f.write('%s\n' % n.path())
    with open(os.path.join(HERE, 'programs.txt'), 'w') as f:
        f.write('# every Program of the site: slot path, class (programs/<class>.java)\n')
        for p, cls in L.PROGRAMS:
            f.write('%s %s\n' % (p.path(), cls))
    with open(os.path.join(HERE, 'links.txt'), 'w') as f:
        f.write('# outputs to driver points (apply.sh links them after the apply): source slot path, target slot path\n')
        for s, t in G['links']:
            f.write('%s %s\n' % (s, t))
    comps, links = L.count(doc)
    print('wrote %s: %d components, %d links, %d Programs (%d classes), %d chargers; Mqtt.bog broker %s%s' % (
        out, comps, links, len(L.PROGRAMS), len(set(c for _, c in L.PROGRAMS)), len(ids),
        'from EEV_MQTT_HOST' if host != SITE['cfg']['mqtt']['host'] else '%s (placeholder)' % host,
        '' if SITE['mqtt'] else ', Price inputs NOT linked (--no-mqtt)'))
    for n in G['f'].walk():
        if n.type == 'baja:Folder' and n is not G['f'] and n.path().count('/') <= 3:
            if n.path().count('/') == 3 and not n.path().endswith(('/CH01/Budget', '/Peak/Ladder')):
                continue
            print('  %-28s %4d components' % (n.path(), sum(1 for c in n.children if c.handle is not None)))
    return 1 if probs else 0


if __name__ == '__main__':
    sys.exit(main())
