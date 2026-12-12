"""make_sim_b.py - the bench model of stage B (the full prompt's plant model), called by make_program.py after
make_sim.site_sim: the stage B test inputs (in the Test folder, beside stage A's), the SiteModel Program (folder
ModelB) and its links: building profile, PV, the sheddable loads' power, hot water tank, meter registers.

Test inputs (defaults = stage A's bench: Bldg_Mode 0, nothing clock-driven):
  Bldg_Mode     0 the fixed amperes of stage A (tests 1-8), 1 the weekday profile + PV + lifts, 2 a fixed kW + PV
  Bldg_kW, Bldg_Step_kW   mode 2's building, and the step (kW, modes 1 and 2)
  Cloud (0..1, filtered 30 s), PV_kWp       the PV model
  Arrivals      the cars of site.json arrive and leave on the clock (the manual Test/CHxx_Plug works as before)
  Heat_Dem, Vent_Dem      the room control's demand for the electric heaters and the fans (bench stand-in)
  HW_Draw_kW    hot water drawn from the tank
  Reg_Set_Meter, Reg_Set_Wh, Reg_Set       a register jumps (rising Reg_Set): a swap, or the start of a wrap
  Month_Roll    a new month (KPI) on its rising edge
  Tomorrow_Ok, Price_Invalid, Price_Reload the price test profile (Price/Price_Src 1)
"""
import plantlib as L
from plantlib import nb, in10, wire


def site_sim_b(sf, G, cfg, S, M):
    T = M['_T']
    GB = G['B']
    T.col()
    TB = {}
    for n, v, u, pr, lo, hi in (('Bldg_Mode', 0.0, None, 0, 0, 2), ('Bldg_kW', 50.0, 'kW', 1, -100, 500),
                                ('Bldg_Step_kW', 0.0, 'kW', 1, -300, 300), ('Cloud', 0.0, None, 2, 0, 1),
                                ('PV_kWp', S['pv']['kwp'], 'kW', 1, 0, 500), ('HW_Draw_kW', S['hot_water']['draw_kw'], 'kW', 1, 0, 100),
                                ('Reg_Set_Meter', 0.0, None, 0, 0, 50), ('Reg_Set_Wh', 0.0, 'Wh', 0, 0, 2e9)):
        TB[n] = T.nw(n, float(v), u, pr, lo, hi)
    T.col()
    for n, v in (('Arrivals', False), ('Heat_Dem', False), ('Vent_Dem', False), ('Reg_Set', False), ('Month_Roll', False),
                 ('Tomorrow_Ok', True), ('Price_Invalid', False), ('Price_Reload', False)):
        TB[n] = T.bw(n, v)
    for dst, slot, name in G.get('defer', []):                 # links into the control from these inputs
        wire(dst, slot, TB[name])
    for k, ev in M['EV'].items():
        wire(ev, 'auto', TB['Arrivals'])
    # ------------------------------------------------------------------ SiteModel
    MB = L.Sheet(sf, 'ModelB')
    b = S['building']
    prof = [b['night_kw'], b['day_kw'], b['day_from_h'], b['day_to_h'], b['kitchen_kw'], b['kitchen_from_h'],
            b['kitchen_to_h'], b['lift_kw'], b['lift_s'], b['lift_per_h'], b['unmetered_kw'], b['noise_pct'], b['noise_s'],
            b['cos_phi']] + list(b['skew_pct']) + [b['light_day_kw'], b['light_night_kw'], b['kitchen_day_kw'],
                                                   b['kitchen_night_kw']]
    mtr = [m['id'] for m in S['meters']]
    LDS = GB['LDS']
    mm = M['Meter']
    ins = {'mode': ('N', TB['Bldg_Mode']), 'bkw': ('N', TB['Bldg_kW']), 'step': ('N', TB['Bldg_Step_kW']),
           'cloud': ('N', TB['Cloud']), 'kwp': ('N', TB['PV_kWp']), 'draw': ('N', TB['HW_Draw_kW']),
           'regM': ('N', TB['Reg_Set_Meter']), 'regWh': ('N', TB['Reg_Set_Wh']), 'regSet': ('B', TB['Reg_Set']),
           'arm': ('B', M['Arm']), 'hour': ('N', G['Hour']), 'day': ('N', G['Day']), 'weekHour': ('N', G['Week_Hour']),
           'bA1': ('N', (mm, 'bldg1')), 'bA2': ('N', (mm, 'bldg2')), 'bA3': ('N', (mm, 'bldg3')),
           'ev1': ('N', (mm, 'ev1')), 'ev2': ('N', (mm, 'ev2')), 'ev3': ('N', (mm, 'ev3'))}
    for ld in S['loads']:
        ins['o_' + ld['id']] = ('B', LDS[ld['id']]['Out'])
        if 'setback_pct' in ld:
            ins['v_' + ld['id']] = ('N', LDS[ld['id']]['Speed'])
    outs = [('x1', 'N'), ('x2', 'N'), ('x3', 'N'), ('useX', 'B'), ('pw', 'N'), ('bldKw', 'N'), ('pv', 'N'), ('ev', 'N'),
            ('hwT', 'N', S['hot_water']['t0_c']), ('cloudF', 'N'), ('lift', 'B'), ('oldF', 'N'), ('tud', 'N'), ('tupd', 'N'),
            ('evImp', 'N'), ('evWh', 'N')]
    for i in mtr:
        outs += [('rg_' + i, 'N'), ('tp_' + i, 'N'), ('tpd_' + i, 'N')]
    hw, pv = S['hot_water'], S['pv']
    import make_site_b as SB
    sm = MB.prog('SiteModel', 'SiteModel', ins, outs,
                 [('mtr', 'T', ','.join(mtr)), ('mdat', 'T', SB.mdat_text(S)),
                  ('lds', 'T', ';'.join('%s:%g:HVAC' % (ld['id'], ld['kw']) for ld in S['loads'])),
                  ('prof', 'T', ','.join('%g' % x for x in prof)), ('hwT0', 'D', hw['t0_c']), ('hwL', 'D', hw['tank_l']),
                  ('hwLoss', 'D', hw['loss_kw']), ('cloudS', 'D', pv['cloud_s']), ('sunrise', 'D', pv['sunrise_h']),
                  ('dayLen', 'D', pv['day_h']), ('loss', 'D', pv['loss'])], show=False)
    GB['SiteModel'] = sm
    for k in ('useX', 'x1', 'x2', 'x3'):
        wire(mm, k, (sm, k))
    if cfg['meter'].get('binding', 'model') == 'model':
        in10(G['Main_kW'], (sm, 'pw'))
        in10(G['PV_kW'], (sm, 'pv'))
    for m in S['meters']:
        if m.get('binding', 'model') == 'model':
            in10(GB['MT'][m['id']]['Reg'], (sm, 'rg_' + m['id']))
        else:
            nb.link_ext(GB['MT'][m['id']]['Reg'], 'in10', m['binding'])
    in10(GB['HW_T'], (sm, 'hwT'))
    MB.col()
    for n, sl, u, pr in (('Bldg_kW', 'bldKw', 'kW', 2), ('PV_kW', 'pv', 'kW', 2), ('EV_kW', 'ev', 'kW', 2),
                         ('Main_kW_True', 'pw', 'kW', 2), ('HW_T', 'hwT', 'C', 2), ('Cloud_F', 'cloudF', None, 3),
                         ('Reg_Old_Final', 'oldF', 'Wh', 0), ('Unm_Day_Wh', 'tud', 'Wh', 0), ('EV_Imp_Wh', 'evImp', 'Wh', 1),
                         ('EV_Wh', 'evWh', 'Wh', 1)):
        GB['ModelB/' + n] = in10(nb.null_fallback(MB.nw(n, 0.0, u, pr)), (sm, sl))
    GB['ModelB/Lift'] = in10(nb.null_fallback(MB.bw('Lift', False)), (sm, 'lift'))
    sf.get('ModelB').at(62, 16, 10)
    GB['TB'] = TB
    return TB
