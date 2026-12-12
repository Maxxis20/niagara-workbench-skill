"""make_sim.py - the plant model of the chiller plant (no I/O): Programs in model time, and the test inputs.

  plant_sim(pf, G, cfg)   folders Model (the model Programs) and Test (what a test sets: outdoor, load, faults,
                          sensor faults, the monitor) under the plant folder; binds the units' inputs and the
                          sensors to the model.

The model (PROMPT.md, the plant model): Weather (outdoor, ramps), Load (daily profile, split
by weight, stand-in valves), PumpModel per pump, Hydraulics (secondary pump curve, consumers, index dp, return),
ChillerModel per chiller, Tank (4 layers plug flow), Glycol (dry cooler, HX01, glycol loop), Sensors (noise, test
faults). Everything integrates in model seconds (TF x real time, step <= 1 s).
"""
import plantlib as L
from plantlib import nb, in10, wire

SENS = ['TT01', 'TT02', 'TT03', 'TT11', 'TT12', 'TT21', 'FT01', 'PDT01']
# sensor damping, s: temperature sensors in wells 5 s, flow and dp transmitters 2 s (their damping setting)
TAU = {'TT01': 5.0, 'TT02': 5.0, 'TT03': 5.0, 'TT11': 5.0, 'TT12': 5.0, 'TT21': 5.0, 'FT01': 2.0, 'PDT01': 2.0}


def plant_sim(pf, G, cfg):
    M = {}
    T = L.Sheet(pf, 'Test')
    for n, v, u, pr, lo, hi in (('OAT', 20.0, 'C', 1, -40, 45), ('OAT_RampTo', 20.0, 'C', 1, -40, 45),
                                ('OAT_RampKph', 5.0, 'K', 2, 0, 100), ('Load_Mode', 0.0, None, 0, 0, 1),
                                ('Load_kW', 40.0, 'kW', 1, 0, 400), ('Load_Scale', 1.0, None, 2, 0, 2),
                                ('Tank_Preset_T', 12.0, 'C', 1, 0, 40)):
        M[n] = T.nw(n, v, u, pr, lo, hi)
    for n in ('OAT_Ramp', 'Tank_Preset', 'Gly_Preset', 'Sec_Flow_Fault', 'Arm'):
        M[n] = T.bw(n, False)
    T.col()
    for p in cfg['pumps']:
        M[p['name'] + '_Trip'] = T.bw(p['name'] + '_Trip', False)
        M[p['name'] + '_NoFb'] = T.bw(p['name'] + '_NoFb', False)
    for c in cfg['chillers']:
        M[c['name'] + '_Trip'] = T.bw(c['name'] + '_Trip', False)
    T.col()
    for s in SENS:
        M['F_' + s] = T.nw('F_' + s, 0.0, None, 0, 0, 4)      # 0 good 1 out of range 2 bad status 3 frozen 4 forced
        M['FV_' + s] = T.nw('FV_' + s, 0.0, None, 2, -100, 300)

    S = L.Sheet(pf, 'Model')
    U = G['units']
    wx = S.prog('Weather', 'Weather', {'oatSet': ('N', M['OAT']), 'ramp': ('B', M['OAT_Ramp']),
                                       'rampTo': ('N', M['OAT_RampTo']), 'rampKph': ('N', M['OAT_RampKph'])},
                [('oat', 'N', 20.0)])
    S.col()
    pm = {}
    for p in cfg['pumps']:
        n = p['name']
        pm[n] = S.prog('M_' + n, 'PumpModel',
                       {'cmd': ('B', U[n]['Cmd_Out']), 'speed': ('N', U[n]['Speed_Out']), 'trip': ('B', M[n + '_Trip']),
                        'noFb': ('B', M[n + '_NoFb']), 'design': ('N', p['design_flow']), 'fixed': ('B', bool(p['fixed_speed']))},
                       [('runFb', 'B'), ('fault', 'B'), ('sAct', 'N'), ('flow', 'N')])
        in10(U[n]['Run_Fb'], (pm[n], 'runFb'))
        in10(U[n]['Trip'], (pm[n], 'fault'))
    cons = cfg['consumers']
    names = [c['name'] for c in cons]
    S.col()
    load_ins = {'hour': ('N', G['Hour']), 'day': ('N', G['Day']), 'mode': ('N', M['Load_Mode']),
                'manual': ('N', M['Load_kW']), 'scale': ('N', M['Load_Scale']), 'tSup': ('N', None)}
    load = S.prog('Load', 'Load', load_ins, [('qTot', 'N')] + [('q_' + n, 'N') for n in names] + [('v_' + n, 'N') for n in names],
                  [('cons', 'T', ','.join(names))] + [('w_' + c['name'], 'D', c['weight']) for c in cons] +
                  [('qd_' + c['name'], 'D', c['q_des']) for c in cons], show=False)
    M['Load'] = load
    for c in cons:                                  # stand-in valves (a bound consumer: its real valve instead)
        if c.get('binding', 'standin') == 'standin':
            in10(G['V_' + c['name']], (load, 'v_' + c['name']))
        else:
            nb.link_ext(G['V_' + c['name']], 'in10', c['binding'])
    hins = {'s11': ('N', (pm['P11'], 'sAct')), 's12': ('N', (pm['P12'], 'sAct')), 'tSup': ('N', None),
            'flowFault': ('B', M['Sec_Flow_Fault'])}
    for n in names:
        hins['v_' + n] = ('N', G['V_' + n])          # the value that really reaches the valve (after override)
        hins['qd_' + n] = ('N', (load, 'q_' + n))
    hyd = S.prog('Hydraulics', 'Hydraulics', hins,
                 [('q', 'N'), ('dp', 'N'), ('q11', 'N'), ('q12', 'N'), ('tRet', 'N', 12.0), ('served', 'N'), ('unserved', 'N')],
                 [('cons', 'T', ','.join(names))] +
                 [('qdes_' + c['name'], 'D', round(c['q_des'] / (4.19 * 6.0), 4)) for c in cons], show=True)
    M['Hyd'] = hyd
    in10(U['P11']['Flow'], (hyd, 'q11'))
    in10(U['P12']['Flow'], (hyd, 'q12'))
    for n in ('P01', 'P02', 'P21'):
        in10(U[n]['Flow'], (pm[n], 'flow'))
    S.col()
    gly = S.prog('Glycol', 'Glycol', {'oat': ('N', (wx, 'oat')), 'f21': ('N', (pm['P21'], 'flow')),
                                      'v01': ('N', G['V01_Act']), 'fan': ('N', G['Fans_Act']), 'qSec': ('N', (hyd, 'q')),
                                      'tRet': ('N', (hyd, 'tRet')), 'qCond': ('N', None), 'preset': ('B', M['Gly_Preset'])},
                 [('tt11', 'N', 15.0), ('tt12', 'N', 15.0), ('tt03', 'N', 12.0), ('qHx', 'N'), ('tDcIn', 'N'), ('qDc', 'N')])
    M['Glycol'] = gly
    S.col()
    tank = S.prog('Tank', 'Tank', {'qSec': ('N', (hyd, 'q')), 'tIn': ('N', (gly, 'tt03')),
                                   'f1': ('N', (pm['P01'], 'flow')), 'f2': ('N', (pm['P02'], 'flow')),
                                   'tl1': ('N', None), 'tl2': ('N', None), 'preset': ('B', M['Tank_Preset']),
                                   'presetT': ('N', M['Tank_Preset_T']), 'layer': ('N', cfg['design']['tank_l'] / 4)},
                  [('t1', 'N', 12.0), ('t2', 'N', 12.0), ('t3', 'N', 12.0), ('t4', 'N', 12.0), ('tSup', 'N', 12.0),
                   ('tTop', 'N', 12.0)])
    M['Tank'] = tank
    wire(load, 'tSup', (tank, 'tSup'))
    wire(hyd, 'tSup', (tank, 'tSup'))
    S.col()
    cm = {}
    for i, c in enumerate(cfg['chillers']):
        n = c['name']
        cm[n] = S.prog('M_' + n, 'ChillerModel',
                       {'en': ('B', U[n]['Enable_Out']), 'sp': ('N', U[n]['LWT_SP']), 'tIn': ('N', (tank, 'tTop')),
                        'flow': ('N', (pm[c['pump']], 'flow')), 'tCond': ('N', (gly, 'tt12')), 'trip': ('B', M[n + '_Trip']),
                        'qNom': ('N', c['q_nom']), 'startDelay': ('N', 60.0), 'tau': ('N', 120.0)},
                       [('running', 'B'), ('fault', 'B'), ('q', 'N'), ('load', 'N'), ('tLeave', 'N', 12.0),
                        ('tEnter', 'N', 12.0), ('cop', 'N'), ('qCond', 'N'), ('elec', 'N')])
        in10(U[n]['Running'], (cm[n], 'running'))
        in10(U[n]['Fault'], (cm[n], 'fault'))
        in10(U[n]['Load'], (cm[n], 'load'))
        in10(U[n]['T_Enter'], (cm[n], 'tEnter'))
        in10(U[n]['T_Leave'], (cm[n], 'tLeave'))
        in10(U[n]['Flow'], (pm[c['pump']], 'flow'))
        wire(tank, 'tl%d' % (i + 1), (cm[n], 'tLeave'))
    qc = S.add('Q_Cond', (cm['CH01'], 'qCond'), (cm['CH02'], 'qCond'), u='kW')
    wire(gly, 'qCond', qc)
    S.col()
    x = {'TT01': (tank, 'tSup'), 'TT02': (hyd, 'tRet'), 'TT03': (gly, 'tt03'), 'TT11': (gly, 'tt11'),
         'TT12': (gly, 'tt12'), 'TT21': (wx, 'oat'), 'FT01': (hyd, 'q'), 'PDT01': (hyd, 'dp')}
    noise = {n: nz for n, _, _, _, nz, _ in G['sensors']}
    sins = {}
    for s in SENS:
        sins['x_' + s] = ('N', x[s])
        sins['fm_' + s] = ('N', M['F_' + s])
        sins['fv_' + s] = ('N', M['FV_' + s])
    sens = S.prog('Sensors', 'Sensors', sins, [('y_' + s, 'N') for s in SENS],
                  [('sens', 'T', ','.join(SENS))] + [('noise_' + s, 'D', noise[s]) for s in SENS] +
                  [('tau_' + s, 'D', TAU[s]) for s in SENS], show=False)
    for s in SENS:
        in10(G[s], (sens, 'y_' + s))
    M['Sensors'] = sens
    # the monitor of the tests: extremes kept in the station while Arm is true
    T.col()
    mon = T.prog('Monitor', 'Monitor', {'arm': ('B', M['Arm']), 'tt01': ('N', G['TT01']), 'sp': ('N', G['CHW_SP']),
                                        'tt03': ('N', G['TT03']), 'dp': ('N', G['PDT01']), 'dpSp': ('N', G['DP_SP'])},
                 [('maxDev', 'N'), ('minDev', 'N'), ('minTT03', 'N'), ('maxDpErr', 'N'), ('armedS', 'N')])
    T.col()
    for n, sl, u in (('Max_Dev', 'maxDev', 'K'), ('Min_Dev', 'minDev', 'K'), ('Min_TT03', 'minTT03', 'C'),
                     ('Max_DpErr', 'maxDpErr', '%'), ('Armed_S', 'armedS', 's')):
        M[n] = in10(T.nw(n, 0.0, u, 2), (mon, sl))
    # model values for the page and the KPI test
    for n, src, u in (('Served', (hyd, 'served'), 'kW'), ('Load_Tot', (load, 'qTot'), 'kW'), ('T_Top', (tank, 't1'), 'C'),
                      ('T_L2', (tank, 't2'), 'C'), ('T_L3', (tank, 't3'), 'C'), ('T_Bot', (tank, 't4'), 'C'),
                      ('Q_HX_Model', (gly, 'qHx'), 'kW'), ('Q_DC', (gly, 'qDc'), 'kW'),
                      ('CH01_Elec', (cm['CH01'], 'elec'), 'kW'), ('CH02_Elec', (cm['CH02'], 'elec'), 'kW'),
                      ('CH01_Q', (cm['CH01'], 'q'), 'kW'), ('CH02_Q', (cm['CH02'], 'q'), 'kW')):
        M[n] = in10(S.nw(n, 0.0, u, 2), src)
    return M
