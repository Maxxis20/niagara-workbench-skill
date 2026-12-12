"""make_sim.py - the bench model of the energy / EV site, stage A (no I/O): Programs in model time, test inputs.

  site_sim(sf, G, cfg)   folders Model (MeterModel, one EvseModel per charger) and Test (what a test sets: building
                         load, meter faults, per charger the car and its faults; the Monitor) under the site
                         folder; binds the chargers' inputs and the main meter to the model.

The model (the full prompt, "Bench" and "Plant model", the car part): building load per phase as a test input with
a step and a phase skew; per charger a charger + car (plug, 1 or 3 phases, max current, 60 kWh battery, start
SOC; follows the offer after 2 s dead time and a 3 s lag, 30 s wake-up after a pause, taper from 80 % SOC);
the main meter = building + every car on its grid phases (the model's own copy of the rotation), a new reading
every second. Stage B adds the building profile, lifts, PV and the clock-driven arrivals.
"""
import plantlib as L
from plantlib import in10

ROT = {'L1L2L3': 0, 'L2L3L1': 1, 'L3L1L2': 2}


def site_sim(sf, G, cfg):
    M = {}
    T = L.Sheet(sf, 'Test')
    bench = cfg.get('bench', {})
    for n, v, u, pr, lo, hi in (('Bldg_A', bench.get('building_a', 110.0), 'A', 1, -400, 400),
                                ('Bldg_Step_A', 0.0, 'A', 1, -400, 400), ('Skew_Pct', 0.0, '%', 1, -50, 50),
                                ('Noise_A', bench.get('noise_a', 0.3), 'A', 2, 0, 20), ('Wdog_S', 10.0, 's', 0, 1, 600),
                                ('Batt_kWh', 60.0, 'kWh', 0, 1, 200), ('Tol_A', 1.0, 'A', 2, 0, 20),
                                ('Grace_S', 5.0, 's', 0, 0, 120)):
        M[n] = T.nw(n, float(v), u, pr, lo, hi)
    for n in ('Meter_Freeze', 'Meter_Bad', 'Meter_Range', 'Arm'):
        M[n] = T.bw(n, False)
    ids = list(G['chargers'])
    for c in ids:
        T.col()
        M[c + '_Plug'] = T.bw(c + '_Plug', False)
        M[c + '_Phases'] = T.nw(c + '_Phases', 3.0, None, 0, 1, 3)
        M[c + '_CarMax'] = T.nw(c + '_CarMax', 16.0, 'A', 0, 0, 32)
        M[c + '_Car_Ph'] = T.nw(c + '_Car_Ph', 1.0, None, 0, 1, 3)
        M[c + '_SOC0'] = T.nw(c + '_SOC0', 20.0, '%', 0, 0, 100)
        M[c + '_Cut'] = T.bw(c + '_Cut', False)
        M[c + '_Fault'] = T.bw(c + '_Fault', False)

    S = L.Sheet(sf, 'Model')
    U = G['chargers']
    ev = {}
    cars = {x['id']: x for x in G.get('site', {}).get('cars', [])}      # stage B: the clock-driven cars (site.json)
    for c in cfg['chargers']:
        k = c['id']
        car = cars.get(k, {})
        ev[k] = S.prog('EV_' + k, 'EvseModel',
                       {'plug': ('B', M[k + '_Plug']), 'phases': ('N', M[k + '_Phases']), 'carPh': ('N', M[k + '_Car_Ph']), 'carMax': ('N', M[k + '_CarMax']),
                        'soc0': ('N', M[k + '_SOC0']), 'batt': ('N', M['Batt_kWh']), 'offer': ('N', U[k]['Offer_Out']),
                        'enable': ('B', U[k]['Enable_Out']), 'cut': ('B', M[k + '_Cut']), 'fault': ('B', M[k + '_Fault']),
                        'failsafe': ('N', U[k]['Failsafe_A']), 'wdog': ('N', M['Wdog_S']), 'volts': ('N', G['volts']),
                        'auto': ('B', None), 'hour': ('N', G['Hour'])},
                       [('plugged', 'B'), ('req', 'N'), ('i1', 'N'), ('i2', 'N'), ('i3', 'N'), ('wh', 'N'), ('alive', 'N'),
                        ('faultOut', 'B'), ('gl1', 'N'), ('gl2', 'N'), ('gl3', 'N'), ('soc', 'N'), ('trueWh', 'N'),
                        ('sessTrueWh', 'N'), ('pilot', 'N')],
                       [('rot', 'D', ROT[c['rotation']]), ('arrH', 'D', car.get('arr_h', -1.0)),
                        ('depH', 'D', car.get('dep_h', -1.0)), ('aPh', 'D', car.get('phases', 3)),
                        ('aSoc', 'D', car.get('soc', 20))], show=False)
        if c.get('binding', 'model') == 'model':
            for pnt, sl in (('Plugged', 'plugged'), ('Req_A', 'req'), ('I1', 'i1'), ('I2', 'i2'), ('I3', 'i3'),
                            ('Energy_Wh', 'wh'), ('Alive', 'alive'), ('Fault_In', 'faultOut')):
                in10(U[k][pnt], (ev[k], sl))
    S.col()
    mins = {'bld': ('N', M['Bldg_A']), 'step': ('N', M['Bldg_Step_A']), 'skew': ('N', M['Skew_Pct']),
            'noise': ('N', M['Noise_A']), 'freeze': ('B', M['Meter_Freeze']), 'badSt': ('B', M['Meter_Bad']),
            'range': ('B', M['Meter_Range']), 'useX': ('B', None), 'x1': ('N', None), 'x2': ('N', None),
            'x3': ('N', None)}
    for k in ids:
        for p in (1, 2, 3):
            mins['gl%d_%s' % (p, k)] = ('N', (ev[k], 'gl%d' % p))
    mm = S.prog('Meter', 'MeterModel', mins,
                [('m1', 'N'), ('m2', 'N'), ('m3', 'N'), ('cnt', 'N'), ('truth1', 'N'), ('truth2', 'N'), ('truth3', 'N'),
                 ('bldg1', 'N'), ('bldg2', 'N'), ('bldg3', 'N'), ('ev1', 'N'), ('ev2', 'N'), ('ev3', 'N')],
                [('chs', 'T', ','.join(ids))], show=False)
    M['Meter'] = mm
    if cfg['meter'].get('binding', 'model') == 'model':
        for p in (1, 2, 3):
            in10(G['Main_L%d' % p], (mm, 'm%d' % p))
        in10(G['Main_Count'], (mm, 'cnt'))
    S.col()
    for p in (1, 2, 3):
        M['Main_True_L%d' % p] = in10(L.nb.null_fallback(S.nw('Main_True_L%d' % p, 0.0, 'A', 2)), (mm, 'truth%d' % p))
        M['Bldg_L%d' % p] = in10(L.nb.null_fallback(S.nw('Bldg_L%d' % p, 0.0, 'A', 2)), (mm, 'bldg%d' % p))
        M['EV_True_L%d' % p] = in10(L.nb.null_fallback(S.nw('EV_True_L%d' % p, 0.0, 'A', 2)), (mm, 'ev%d' % p))
    for k in ids:
        S.col()
        for n, sl, u, pr in (('SOC', 'soc', '%', 2), ('Wh', 'trueWh', 'Wh', 2), ('Sess_Wh', 'sessTrueWh', 'Wh', 2),
                             ('Pilot', 'pilot', 'A', 0)):
            M['%s_%s' % (k, n)] = in10(L.nb.null_fallback(S.nw('%s_%s' % (k, n), 0.0, u, pr)), (ev[k], sl))
    # the test monitor: extremes and counts kept in the station while Arm is true
    T.col()
    mons = {'arm': ('B', M['Arm']), 'iSet': ('N', G['I_Set']), 'tol': ('N', M['Tol_A']), 'grace': ('N', M['Grace_S'])}
    for p in (1, 2, 3):
        mons['tr%d' % p] = ('N', (mm, 'truth%d' % p))
        mons['ev%d' % p] = ('N', (mm, 'ev%d' % p))
    mouts = [('armedS', 'N'), ('maxMain', 'N'), ('maxOver', 'N'), ('lastOverS', 'N', -1.0), ('maxImb', 'N'),
             ('violClass', 'B'), ('overS', 'N'), ('runMax', 'N')]
    for k in ids:
        mons.update({'of_' + k: ('N', U[k]['Offer_Out']), 'st_' + k: ('N', U[k]['State']),
                     'cl_' + k: ('N', U[k]['Class']), 'wh_' + k: ('N', (ev[k], 'trueWh'))})
        mouts += [('chgS_' + k, 'N'), ('dWh_' + k, 'N'), ('nP_' + k, 'N'), ('minP_' + k, 'N', -1.0), ('rev_' + k, 'N'),
                  ('maxUp_' + k, 'N')]
    mon = T.prog('Monitor', 'Monitor', mons, mouts, [('chs', 'T', ','.join(ids))], show=False)
    T.col()
    for n, sl, u, pr in (('Armed_S', 'armedS', 's', 0), ('Max_Main', 'maxMain', 'A', 2), ('Max_Over', 'maxOver', 'A', 2),
                         ('Last_Over_S', 'lastOverS', 's', 1), ('Max_Imb', 'maxImb', 'A', 2)):
        M[n] = in10(L.nb.null_fallback(T.nw(n, 0.0, u, pr)), (mon, sl))
    M['Viol_Class'] = in10(L.nb.null_fallback(T.bw('Viol_Class', False)), (mon, 'violClass'))
    for n, sl in (('Over_S', 'overS'), ('Run_Max_S', 'runMax')):                   # stage B (T9)
        M[n] = in10(L.nb.null_fallback(T.nw(n, 0.0, 's', 0)), (mon, sl))
    for k in ids:
        T.col()
        for n, sl, u, pr in (('Chg_S', 'chgS_', 's', 0), ('dWh', 'dWh_', 'Wh', 0), ('nP', 'nP_', None, 0),
                             ('MinP', 'minP_', 's', 0), ('Rev', 'rev_', None, 0), ('MaxUp', 'maxUp_', 'A', 0)):
            M['%s_%s' % (k, n)] = in10(L.nb.null_fallback(T.nw('%s_%s' % (k, n), 0.0, u, pr)), (mon, sl + k))
    M['_T'], M['EV'] = T, ev                                    # for stage B's model (make_sim_b.py)
    return M
