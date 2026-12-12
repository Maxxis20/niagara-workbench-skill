"""make_site_b.py - stage B of the energy / EV site (the full prompt), called by make_program.py: everything beyond
the load management, from site.json (with chargers.json for the chargers).

One generator function per kind of unit, the same block names per unit, the unit list from data:
  charger_b(C, G, MP)      the charger's budgets, sub-folder CHxx/Budget: Cap_Peak / Cap_Sched / Cap_PV (and the
                           charger's own Cap_A) -> Cap_Lim (lowest wins) -> LoadMgmt's cp_X; Cap_Text names the one
                           that limits; PV_Mode, the plan, the session cost, the EV power and energies
  stage(LD, st, ...)       one stage of the shedding ladder (Peak/Ladder): Shed, State, Left_s, Text
  load(LS, ld, ...)        one sheddable load (Loads): Cmd (the command, operator or demand) -> Out after the shed
  never(LS, ld)            one load that is never shed (Loads): Cmd -> Out, no link from the ladder at all
  meter(MS, m, ...)        one register (Meters): Reg (input), the replacement points, the alarm
site_b(sf, G, cfg, S, MP) the folders Loads, Peak (+ Ladder), Price, Sched, PV, Meters, KPI and the site alarms;
                          the Programs PeakLimit, Spot, Scheduler, SessLog, PVSurplus, Metering, KPI
mqtt_bog(S)               the separate Mqtt.bog (applied under /Drivers): network EnergyEV_Mqtt, device SpotBroker,
                          three string subscribe points (spot/<AREA>/today, /tomorrow, /now)
Every point fed by a link has a NULL fallback (MP.pt / nb.null_fallback); every Program is safe on its default
inputs (no shed, no EV cap, price not valid -> EV at once, no booked energy before the first reading).
"""
import json
import os

import plantlib as L
from plantlib import nb, in10, wire

HERE = os.path.dirname(os.path.abspath(__file__))


def load_site(path=None):
    with open(path or os.path.join(HERE, 'site.json')) as f:
        return json.load(f)


def forecast(S):
    """The scheduler's building forecast per hour of a weekday (kW): the model's profile plus the lifts' mean."""
    b = S['building']
    lifts = b['lift_kw'] * b['lift_s'] * b['lift_per_h'] / 3600.0
    out = []
    for h in range(24):
        day = b['day_from_h'] <= h < b['day_to_h']
        kw = (b['day_kw'] if day else b['night_kw']) + lifts * (1 if day else 0.2)
        if b['kitchen_from_h'] <= h < b['kitchen_to_h']:
            kw += b['kitchen_kw']
        out.append(round(kw, 2))
    return out


def lad_text(S):
    return ';'.join('%s:%s:%g:%g:%g:%g' % (s['id'], s['kind'], s['kw'], s['min_off_s'], s['max_off_s'], s['min_on_s'])
                    for s in S['ladder'])


def mdat_text(S):
    return ';'.join('%s:%s:%d:%g:%d' % (m['id'], m['kind'], m['max_wh'], m['max_kw'], m.get('start_wh', 0))
                    for m in S['meters'])


def keep(G, node):
    """An operator value: kept over an apply by keep.py (keep_b.txt)."""
    G.setdefault('keep', []).append(node)
    return node


# ==================================================================================================== the charger
def charger_b(C, G, MP):
    """The charger's stage B part in CHxx/Budget. Inputs (null fallback, linked by site_b): Shed_EV3 / Shed_EV6 (the
    ladder's EV stages), Cap_Sched (Scheduler), Cap_PV (PVSurplus). Cap_Peak = 0 for a class-3 charger while
    stage ev3 is shed, else 6 while ev6 is shed, else 16. Cap_Lim = the lowest of Cap_A (the operator's own cap, in
    the charger folder), Cap_Peak, Cap_Sched, Cap_PV: LoadMgmt takes min(Cap_Lim, its fuse share), so the fuse
    budget always wins. Cap_Text: FUSE (the offer is below Cap_Lim: the fuse share limits), NONE, PEAK, SCHEDULE,
    PV, OPERATOR (the first that equals Cap_Lim)."""
    cid = C['cfg']['id']
    B = L.Sheet(C['f'], 'Budget')
    C['B'] = B
    C['PV_Mode'] = keep(G, B.nw('PV_Mode', 0.0, None, 0, 0, 2))
    C['Shed_EV3'] = nb.null_fallback(B.bw('Shed_EV3', False, 'SHED', 'on'))
    C['Shed_EV6'] = nb.null_fallback(B.bw('Shed_EV6', False, 'SHED', 'on'))
    C['Cap_Sched'] = nb.null_fallback(B.nw('Cap_Sched', 16.0, 'A', 0))
    C['Cap_PV'] = nb.null_fallback(B.nw('Cap_PV', 16.0, 'A', 0))
    B.col()
    c3 = B.and_('Peak_C3', C['Shed_EV3'], B.ge('Is_Class3', C['Class'], 2.5))
    cp = B.nsw('Cap_Peak_Sel', c3, 0.0, B.nsw('Cap_Peak_6', C['Shed_EV6'], 6.0, 16.0, 'A', 0), 'A', 0)
    C['Cap_Peak'] = MP.pt(B, 'Cap_Peak', cp, 'A', 0)
    C['Cap_Lim'] = B.min('Cap_Lim', C['Cap_A'], C['Cap_Peak'], C['Cap_Sched'], C['Cap_PV'], u='A', prec=0)
    B.col()
    fuse = B.and_('Lim_Fuse', B.gt('Lim_Gap_Pos', B.sub('Lim_Gap', C['Cap_Lim'], C['Offer_Out'], 'A', 1), 0.5), C['Cand'])
    txt = B.ssw('Cap_Text_5', B.ge('Lim_PV', C['Cap_Lim'], C['Cap_PV']), 'PV', 'OPERATOR')
    txt = B.ssw('Cap_Text_4', B.ge('Lim_Sched', C['Cap_Lim'], C['Cap_Sched']), 'SCHEDULE', txt)
    txt = B.ssw('Cap_Text_3', B.ge('Lim_Peak', C['Cap_Lim'], C['Cap_Peak']), 'PEAK', txt)
    txt = B.ssw('Cap_Text_2', B.ge('Lim_None', C['Cap_Lim'], 16.0), 'NONE', txt)
    C['Cap_Text'] = B.ssw('Cap_Text', fuse, 'FUSE', txt)
    B.col()
    C['Plan_Text'] = nb.null_fallback(B.sw('Plan_Text'))
    C['At_Risk'] = nb.null_fallback(B.bw('At_Risk', False, 'AT RISK', 'ok'))
    C['Planned_Now'] = nb.null_fallback(B.bw('Planned_Now', False, 'planned', '-'))
    C['PV_State'] = nb.null_fallback(B.nw('PV_State', 0.0, None, 0))
    C['Sess_Spot_c'] = nb.null_fallback(B.nw('Sess_Spot_c', 0.0, None, 1))
    C['Sess_Cost_c'] = nb.null_fallback(B.nw('Sess_Cost_c', 0.0, None, 1))
    B.col()
    kw = B.mul('EV_kW_Calc', B.add('EV_A_Sum', C['Grid_L1'], C['Grid_L2'], C['Grid_L3'], u='A', prec=1), 0.23,
               u='kW', prec=2)
    C['EV_kW'] = MP.pt(B, 'EV_kW', kw, 'kW', 2)
    for n in ('EV_Hour_kWh', 'EV_Day_kWh', 'EV_Month_kWh'):
        C[n] = nb.null_fallback(B.nw(n, 0.0, 'kWh', 2))
    return C


# ==================================================================================================== ladder, loads
def stage(LD, st, P, LS):
    """One stage of the shedding ladder: Shed (B), State (0 on, 1 shed, 2 minimum on running, 3 back at max off),
    Left_s (the running minimum / maximum time), Text (SHED / MIN ON / MAX OFF / ON). A stage of loads gets Avail =
    Or of its loads' commands (something to shed) into PeakLimit's av_<id>."""
    sid = st['id']
    U = {'Name': LD.sconst(sid + '_Name', '%s  %s' % (sid, st['name']))}
    U['Shed'] = in10(nb.null_fallback(LD.bw(sid + '_Shed', False, 'SHED', 'on')), (P, 'sh_' + sid))
    U['State'] = in10(nb.null_fallback(LD.nw(sid + '_State', 0.0, None, 0)), (P, 'st_' + sid))
    U['Left_s'] = in10(nb.null_fallback(LD.nw(sid + '_Left_s', 0.0, 's', 0)), (P, 'lf_' + sid))
    t = LD.ssw(sid + '_Text_3', (P, 'mx_' + sid), 'MAX OFF', 'ON')
    t = LD.ssw(sid + '_Text_2', (P, 'mo_' + sid), 'MIN ON', t)
    U['Text'] = LD.ssw(sid + '_Text', U['Shed'], 'SHED', t)
    if st['kind'] == 'loads':
        U['Avail'] = LD.or_(sid + '_Avail', *[LS[x]['Cmd'] for x in st['loads']])
        wire(P, 'av_' + sid, U['Avail'])
    return U


def load(LS, ld):
    """One sheddable load: Cmd (BooleanWritable: the operator, or in10 = its demand) -> Out = BooleanSwitch(Shed:
    false, else Cmd): a shed load is off, a dead command link (Cmd null) passes null and the consumer reads off.
    A setback load (setback_pct) is not switched off: Speed = setback % while shed, else 100 %."""
    i = ld['id']
    U = {'cfg': ld}
    U['Cmd'] = nb.null_fallback(LS.bw(i + '_Cmd', False, 'on', 'off'))
    U['Shed'] = nb.null_fallback(LS.bw(i + '_Shed', False, 'SHED', 'on'))
    if 'setback_pct' in ld:
        U['Speed'] = LS.nsw(i + '_Speed', U['Shed'], float(ld['setback_pct']), 100.0, '%', 0)
        U['Out'] = in10(nb.null_fallback(LS.bw(i + '_Out', False, 'on', 'off')), U['Cmd'])
    else:
        sw = LS.blk('BooleanSwitch', i + '_Sel', [('inSwitch', U['Shed']), ('inTrue', False), ('inFalse', U['Cmd'])])
        U['Out'] = in10(nb.null_fallback(LS.bw(i + '_Out', False, 'on', 'off')), sw)
    return U


def never(LS, ld):
    """A load that is never shed: its command goes straight out (no link from the ladder exists)."""
    i = ld['id']
    U = {'cfg': ld}
    U['Cmd'] = LS.bw(i + '_Cmd', True, 'on', 'off')          # the operator's (no link: a value fallback)
    U['Out'] = in10(nb.null_fallback(LS.bw(i + '_Out', False, 'on', 'off')), U['Cmd'])
    return U


def meter(MS, m, G, MP, CLASS_B):
    """One register: Reg (the meter's reading, Wh, null fallback, in10 = the model or a driver point), Repl_Old /
    Repl_New (the operator's readings of a replacement), Repl_Apply (OneShot: `fire` books it), Alm (class B)."""
    i = m['id']
    U = {'cfg': m}
    U['Reg'] = nb.null_fallback(MS.nw(i + '_Reg', 0.0, 'Wh', 0))
    U['Repl_Old'] = MS.nw(i + '_Repl_Old', 0.0, 'Wh', 0)
    U['Repl_New'] = MS.nw(i + '_Repl_New', 0.0, 'Wh', 0)
    U['Repl_Apply'] = MS.oneshot(i + '_Repl_Apply', 2.0)
    U['Alm'] = MP.alarm(MS, i + '_Alm', None, CLASS_B, 'EnergyEV meter %s: implausible reading, not booked (enter a '
                        'meter replacement if it was swapped)' % i, 'EnergyEV Meters')
    nb.null_fallback(U['Alm'])
    return U


# ==================================================================================================== the site
def site_b(sf, G, cfg, S, MP):
    U = G['chargers']
    ids = list(U)
    GB = G.setdefault('B', {})
    # ------------------------------------------------------------------ IO: the main meter's power
    G['Main_kW'] = nb.null_fallback(G['IO'].nw('Main_kW', 0.0, 'kW', 2))
    G['PV_kW'] = nb.null_fallback(G['IO'].nw('PV_kW', 0.0, 'kW', 2))         # the PV meter's power (page, KPI)
    for k in ('Main_kW', 'PV_kW'):
        if cfg['meter'].get('binding', 'model') != 'model' and k in cfg['meter']['binding']:
            nb.link_ext(G[k], 'in10', cfg['meter']['binding'][k])
    # ------------------------------------------------------------------ Loads
    LS = L.Sheet(sf, 'Loads')
    LDS = {}
    for ld in S['loads']:
        LDS[ld['id']] = load(LS, ld)
    LS.col()
    for ld in S['never_shed']:
        LDS[ld['id']] = never(LS, ld)
    LS.col()
    hw = S['hot_water']
    T_hw = nb.null_fallback(LS.nw('HW_T', 50.0, 'C', 1))
    hw_set = nb.null_fallback(LS.nw('HW_Set', hw['normal_c'], 'C', 1))
    hyst = keep(G, LS.nw('HW_Hyst', hw['hyst_k'], 'K', 1, 1, 20))
    dmx = LS.blk('StatusDemux', 'HW_T_Status', [('in', T_hw)])
    bad = LS.or_('HW_T_Bad', (dmx, 'fault'), (dmx, 'down'), (dmx, 'stale'), (dmx, 'nullStatus'))
    LS.col()
    low = LS.lt('HW_Low', T_hw, LS.sub('HW_On_Lvl', hw_set, hyst, 'C', 1))
    high = LS.ge('HW_High', T_hw, hw_set)
    hold = LS.blk('Or', 'HW_Hold', [('inA', low)])
    dem = LS.and_('HW_Dem', hold, LS.not_('HW_Not_High', high), LS.not_('HW_T_Ok', bad))
    wire(hold, 'inB', dem)                                     # the latch: on below set - hyst, off at set
    for ld in S['loads']:
        if ld.get('demand') == 'hw':
            in10(LDS[ld['id']]['Cmd'], dem)
        elif ld.get('demand') in ('heat', 'vent'):      # the bench: the room control's demand is a test input
            G.setdefault('defer', []).append((LDS[ld['id']]['Cmd'], 'in10', ld['demand'].capitalize() + '_Dem'))
    GB['LDS'], GB['HW_T'], GB['HW_Set'], GB['HW_Dem'] = LDS, T_hw, hw_set, dem
    # ------------------------------------------------------------------ Peak
    pk = S['peak']
    PK = L.Sheet(sf, 'Peak')
    sets = {}
    for n, v, u, pr, lo, hi in (('Limit_kW', pk['limit_kw'], 'kW', 1, 1, 1000), ('Period_min', pk['period_min'], 'min', 0, 15, 60),
                                ('Shed_Pct', pk['shed_pct'], '%', 1, 0, 50), ('Shed_S', pk['shed_s'], 's', 0, 1, 3600),
                                ('Restore_Pct', pk['restore_pct'], '%', 1, 0, 50), ('Restore_S', pk['restore_s'], 's', 0, 1, 3600),
                                ('Block_S', pk['block_s'], 's', 0, 0, 900)):
        sets[n] = keep(G, PK.nw(n, float(v), u, pr, lo, hi))
    sets['Raise'] = keep(G, PK.bw('Raise_To_Month_Peak', bool(pk['raise_to_month_peak']), 'raise', 'fixed'))
    PK.col()
    stg = [s['id'] for s in S['ladder']]
    pins = {'pw': ('N', G['Main_kW']), 'weekHour': ('N', G['Week_Hour']), 'modelS': ('N', G['Model_S']),
            'limit': ('N', sets['Limit_kW']), 'periodMin': ('N', sets['Period_min']), 'raise': ('B', sets['Raise']),
            'mPeak': ('N', None), 'shedPct': ('N', sets['Shed_Pct']), 'shedS': ('N', sets['Shed_S']),
            'restPct': ('N', sets['Restore_Pct']), 'restS': ('N', sets['Restore_S']), 'blockS': ('N', sets['Block_S'])}
    pouts = [('e', 'N'), ('pid', 'N', -1.0), ('ePrev', 'N'), ('p1', 'N'), ('fc', 'N'), ('lim', 'N', float(pk['limit_kw'])), ('tRem', 'N'),
             ('nShed', 'N'), ('over', 'B'), ('block', 'B'), ('alm', 'B'), ('log', 'S')]
    for s in stg:
        pins['av_' + s] = ('B', None)
        pouts += [('sh_' + s, 'B'), ('st_' + s, 'N'), ('lf_' + s, 'N'), ('mo_' + s, 'B'), ('mx_' + s, 'B')]
    for c in ids:
        pins['of_' + c] = ('N', U[c]['Offer_Out'])
        pins['cl_' + c] = ('N', U[c]['Class'])
    pouts += [('sf%02d' % k, 'B') for k in range(48)]                    # HMI: hours with a shed stage
    P = PK.prog('PeakLimit', 'PeakLimit', pins, pouts,
                [('stg', 'T', ','.join(stg)), ('lad', 'T', lad_text(S)), ('chs', 'T', ','.join(ids))], show=False)
    GB['PeakLimit'] = P
    PK.col()
    for n, sl, u, pr in (('E_kWh', 'e', 'kWh', 2), ('E_Prev_kWh', 'ePrev', 'kWh', 2), ('P1_kW', 'p1', 'kW', 1),
                         ('Fc_kW', 'fc', 'kW', 1), ('Limit_Eff_kW', 'lim', 'kW', 1), ('T_Rem_s', 'tRem', 's', 0),
                         ('N_Shed', 'nShed', None, 0)):
        GB['Peak/' + n] = MP.pt(PK, n, (P, sl), u, pr)
    for n, sl in (('Over', 'over'), ('Blocked', 'block')):
        GB['Peak/' + n] = MP.pt(PK, n, (P, sl), kind='B')
    GB['Peak/Peak_Log'] = MP.pt(PK, 'Peak_Log', (P, 'log'), kind='S')
    # the ladder's stage units
    LD = L.Sheet(PK.f, 'Ladder')
    ST = {}
    for st in S['ladder']:
        ST[st['id']] = stage(LD, st, P, LDS)
        if st['kind'] == 'loads':
            for x in st['loads']:
                in10(LDS[x]['Shed'], ST[st['id']]['Shed'])
    GB['ST'] = ST
    ev3 = [s['id'] for s in S['ladder'] if s['kind'] == 'ev3']
    ev6 = [s['id'] for s in S['ladder'] if s['kind'] == 'ev6']
    for c in ids:
        if ev3:
            in10(U[c]['Shed_EV3'], ST[ev3[0]]['Shed'])
        if ev6:
            in10(U[c]['Shed_EV6'], ST[ev6[0]]['Shed'])
    # ------------------------------------------------------------------ Price
    pr_ = S['price']
    tar = S['tariff']
    PR = L.Sheet(sf, 'Price')
    mq = S['mqtt']
    J = {}
    for k, topic in mq['points'].items():
        name = 'Json_' + k.split('_', 1)[1]
        J[topic] = nb.null_fallback(PR.sw(name))
        if G.get('mqtt', True):
            nb.link_ext(J[topic], 'in10', '/Drivers/%s/%s/points/%s' % (mq['network'], mq['device'], k))
    psets = {}
    psets['Price_Src'] = keep(G, PR.nw('Price_Src', 0.0, None, 0, 0, 1))
    for n, v in (('Margin_c', tar['margin_c']), ('Fee_c', tar['network_fee_c']), ('Tax_c', tar['tax_c']),
                 ('Export_Fee_c', tar['export_fee_c'])):
        psets[n] = keep(G, PR.nw(n, float(v), None, 2, -100, 100))
    PR.col()
    D = G.setdefault('defer', [])                              # links from test inputs: made by make_sim_b
    sins = {'src': ('N', psets['Price_Src']), 'jT': ('S', J['today']), 'jM': ('S', J['tomorrow']), 'jN': ('S', J['now']),
            'tomOk': ('B', None), 'invalid': ('B', None), 'reload': ('B', None),
            'hour': ('N', G['Hour']), 'day': ('N', G['Day']), 'lo': ('N', float(pr_['lo_c'])), 'hi': ('N', float(pr_['hi_c'])),
            'margin': ('N', psets['Margin_c']), 'fee': ('N', psets['Fee_c']), 'tax': ('N', psets['Tax_c']),
            'expFee': ('N', psets['Export_Fee_c']), 'beatS': ('N', float(pr_['beat_s'])),
            'missH': ('N', float(pr_['missing_at_h'])), 'cIn': ('N', float(pr_['cheap_in'])),
            'cOut': ('N', float(pr_['cheap_out'])), 'eIn': ('N', float(pr_['exp_in'])), 'eOut': ('N', float(pr_['exp_out'])),
            'spreadMin': ('N', float(pr_['spread_min_c'])), 'hwN': ('N', float(hw['normal_c'])),
            'hwC': ('N', float(hw['cheap_c'])), 'hwE': ('N', float(hw['expensive_c'])),
            'coolC': ('N', float(S['precool']['cheap_k'])), 'coolE': ('N', float(S['precool']['expensive_k']))}
    souts = [('valid', 'B'), ('planOk', 'B'), ('okT', 'B'), ('okM', 'B'), ('almInv', 'B'), ('almMiss', 'B'),
             ('pNow', 'N'), ('cNow', 'N'), ('eNow', 'N'), ('rank', 'N'), ('known', 'N'), ('spread', 'N'), ('sig', 'N'),
             ('hwSet', 'N', float(hw['normal_c'])), ('coolOff', 'N'), ('beatAge', 'N'), ('csv', 'S'), ('text', 'S')]
    for k in range(48):
        souts += [('p%02d' % k, 'N'), ('k%02d' % k, 'N', -1.0)]
    souts += [('%s%02d' % (x, k), 'B') for k in range(48) for x in ('kc', 'kn', 'kx')]      # HMI: class per hour
    sp = PR.prog('Spot', 'Spot', sins, souts,
                 [('area', 'T', mq['area']), ('profT', 'T', ','.join('%g' % x for x in pr_['test_today'])),
                  ('profM', 'T', ','.join('%g' % x for x in pr_['test_tomorrow']))], show=False)
    GB['Spot'] = sp
    D += [(sp, 'tomOk', 'Tomorrow_Ok'), (sp, 'invalid', 'Price_Invalid'), (sp, 'reload', 'Price_Reload')]
    PR.col()
    for n, sl in (('Valid', 'valid'), ('Plan_Ok', 'planOk'), ('Today_Ok', 'okT'), ('Tomorrow_Ok', 'okM')):
        GB['Price/' + n] = MP.pt(PR, n, (sp, sl), kind='B')
    for n, sl, u, p_ in (('Spot_Now_c', 'pNow', None, 2), ('Cost_Now_c', 'cNow', None, 2), ('Export_Credit_c', 'eNow', None, 2),
                         ('Rank', 'rank', None, 0), ('Spread_c', 'spread', None, 2), ('Signal', 'sig', None, 0)):
        GB['Price/' + n] = MP.pt(PR, n, (sp, sl), u, p_)
    PR.col()
    for n, sl, u, p_ in (('HW_Set_C', 'hwSet', 'C', 1), ('Cool_Offset_K', 'coolOff', 'K', 1), ('Beat_Age_s', 'beatAge', 's', 0)):
        GB['Price/' + n] = MP.pt(PR, n, (sp, sl), u, p_)
    GB['Price/Price_Text'] = MP.pt(PR, 'Price_Text', (sp, 'text'), kind='S')
    GB['Price/Prices_Csv'] = MP.pt(PR, 'Prices_Csv', (sp, 'csv'), kind='S')
    GB['Price/Signal_Text'] = MP.words(PR, 'Signal_Text', GB['Price/Signal'], [(1, 'CHEAP'), (2, 'EXPENSIVE')], 'NORMAL')
    in10(hw_set, GB['Price/HW_Set_C'])
    # ------------------------------------------------------------------ Sched: the EV scheduler and the session log
    SC = L.Sheet(sf, 'Sched')
    ssets = {'Plan_Margin_Pct': keep(G, SC.nw('Plan_Margin_Pct', float(pk['plan_margin_pct']), '%', 1, 0, 50)),
             'EV_kW_3ph': keep(G, SC.nw('EV_kW_3ph', float(S['ev']['kw_3ph']), 'kW', 1, 1, 50)),
             'EV_kW_1ph': keep(G, SC.nw('EV_kW_1ph', float(S['ev']['kw_1ph']), 'kW', 1, 1, 50)),
             'Stop_Lead_S': keep(G, SC.nw('Stop_Lead_S', 5.0, 's', 1, 0, 60)),
             'Log_Page': SC.nw('Log_Page', 0.0, None, 0, 0, 19)}
    SC.col()
    qins = {'prices': ('S', (sp, 'csv')), 'planOk': ('B', (sp, 'planOk')), 'sig': ('N', (sp, 'sig')),
            'hour': ('N', G['Hour']), 'day': ('N', G['Day']), 'weekHour': ('N', G['Week_Hour']),
            'limit': ('N', (P, 'lim')), 'margin': ('N', ssets['Plan_Margin_Pct']), 'kw3': ('N', ssets['EV_kW_3ph']),
            'kw1': ('N', ssets['EV_kW_1ph']), 'leadS': ('N', ssets['Stop_Lead_S'])}
    qouts = [('evPlan', 'S'), ('nPlan', 'N'), ('nRisk', 'N'), ('replans', 'N'), ('log', 'S')]
    lins = {'spot': ('N', (sp, 'pNow')), 'cost': ('N', (sp, 'cNow')), 'weekHour': ('N', G['Week_Hour']),
            'page': ('N', ssets['Log_Page'])}
    louts = [('count', 'N'), ('newest', 'S'), ('pgText', 'S')]
    for c in ids:
        C, core = U[c], U[c]['Core']
        qins.update({'pl_' + c: ('B', C['Plugged']), 'cl_' + c: ('N', C['Class']), 'dh_' + c: ('N', C['Departure_h']),
                     'rk_' + c: ('N', C['Req_kWh']), 'sw_' + c: ('N', (core, 'sessWh')), 'sm_' + c: ('N', (core, 'smask')),
                     'pv_' + c: ('N', C['PV_Mode'])})
        qouts += [('cs_' + c, 'N', 16.0), ('pn_' + c, 'B'), ('rs_' + c, 'B'), ('pt_' + c, 'S')]
        lins.update({'pl_' + c: ('B', C['Plugged']), 'sw_' + c: ('N', (core, 'sessWh')), 'pa_' + c: ('N', (core, 'pauses')),
                     'dh_' + c: ('N', C['Departure_h']), 'rk_' + c: ('N', C['Req_kWh'])})
        louts += [('sc_' + c, 'N'), ('sk_' + c, 'N')]
    qouts += [('ev%02d' % k, 'N') for k in range(48)]                    # HMI: planned EV kWh per hour
    q = SC.prog('Scheduler', 'Scheduler', qins, qouts,
                [('chs', 'T', ','.join(ids)), ('fc', 'T', ','.join('%g' % x for x in forecast(S)))], show=False)
    for c in ids:
        lins['rs_' + c] = ('B', (q, 'rs_' + c))
    sl_ = SC.prog('SessLog', 'SessLog', lins, louts, [('chs', 'T', ','.join(ids))], show=False)
    GB['Scheduler'], GB['SessLog'] = q, sl_
    SC.col()
    for n, src, u, p_ in (('N_Planned', (q, 'nPlan'), None, 0), ('N_At_Risk', (q, 'nRisk'), None, 0),
                          ('Replans', (q, 'replans'), None, 0), ('Log_Count', (sl_, 'count'), None, 0)):
        GB['Sched/' + n] = MP.pt(SC, n, src, u, p_)
    for n, src in (('EV_Plan', (q, 'evPlan')), ('Sched_Log', (q, 'log')), ('Log_Newest', (sl_, 'newest')),
                   ('Log_Page_Text', (sl_, 'pgText'))):
        GB['Sched/' + n] = MP.pt(SC, n, src, kind='S')
    for c in ids:
        C = U[c]
        in10(C['Cap_Sched'], (q, 'cs_' + c))
        in10(C['Plan_Text'], (q, 'pt_' + c))
        in10(C['At_Risk'], (q, 'rs_' + c))
        in10(C['Planned_Now'], (q, 'pn_' + c))
        in10(C['Sess_Spot_c'], (sl_, 'sc_' + c))
        in10(C['Sess_Cost_c'], (sl_, 'sk_' + c))
    # ------------------------------------------------------------------ PV
    pv = S['pv']
    PV = L.Sheet(sf, 'PV')
    vsets = {}
    for n, v, u, p_ in (('Start_kW', pv['start_kw'], 'kW', 1), ('Start_kW_1ph', pv['start_kw_1ph'], 'kW', 1),
                        ('Stop_kW', pv['stop_kw'], 'kW', 1), ('Stop_kW_1ph', pv['stop_kw_1ph'], 'kW', 1),
                        ('Start_S', pv['start_s'], 's', 0), ('Stop_S', pv['stop_s'], 's', 0)):
        vsets[n] = keep(G, PV.nw(n, float(v), u, p_, 0, 7200))
    PV.col()
    vins = {'pw': ('N', G['Main_kW']), 'startKw': ('N', vsets['Start_kW']), 'startKw1': ('N', vsets['Start_kW_1ph']),
            'stopKw': ('N', vsets['Stop_kW']), 'stopKw1': ('N', vsets['Stop_kW_1ph']), 'startS': ('N', vsets['Start_S']),
            'stopS': ('N', vsets['Stop_S'])}
    vouts = [('sur', 'N'), ('nPv', 'N')]
    for c in ids:
        C, core = U[c], U[c]['Core']
        vins.update({'pm_' + c: ('N', C['PV_Mode']), 'cd_' + c: ('B', (core, 'cand')), 'sm_' + c: ('N', (core, 'smask')),
                     'kw_' + c: ('N', C['EV_kW']), 'pn_' + c: ('B', (q, 'pn_' + c))})
        vouts += [('cp_' + c, 'N', 16.0), ('ps_' + c, 'N'), ('pt_' + c, 'N')]
    vp = PV.prog('PVSurplus', 'PVSurplus', vins, vouts, [('chs', 'T', ','.join(ids))], show=False)
    GB['PVSurplus'] = vp
    PV.col()
    GB['PV/Surplus_kW'] = MP.pt(PV, 'Surplus_kW', (vp, 'sur'), 'kW', 2)
    GB['PV/N_PV'] = MP.pt(PV, 'N_PV', (vp, 'nPv'), None, 0)
    PV.col()                                                   # the power flow for a page: grid, PV, EV, building
    ev_kw = PV.mul('EV_kW_Calc', PV.add('EV_A_Sum', G['EV_L1'], G['EV_L2'], G['EV_L3'], u='A', prec=1), 0.23, u='kW', prec=2)
    GB['PV/EV_kW'] = MP.pt(PV, 'EV_kW', ev_kw, 'kW', 2)
    bl = PV.sub('Bldg_kW_Calc', PV.add('Main_Plus_PV', G['Main_kW'], G['PV_kW'], u='kW', prec=2), GB['PV/EV_kW'], 'kW', 2)
    GB['PV/Bldg_kW'] = MP.pt(PV, 'Bldg_kW', bl, 'kW', 2)
    for c in ids:
        in10(U[c]['Cap_PV'], (vp, 'cp_' + c))
        in10(U[c]['PV_State'], (vp, 'ps_' + c))
    # ------------------------------------------------------------------ Meters
    MS = L.Sheet(sf, 'Meters')
    MT = {}
    for m in S['meters']:
        MT[m['id']] = meter(MS, m, G, MP, MP.CLASS_B)
        MS.col()
    mtr = [m['id'] for m in S['meters']]
    kp = L.Sheet(sf, 'KPI')                                    # made here: Metering reads its month
    mins = {'weekHour': ('N', G['Week_Hour']), 'day': ('N', G['Day']), 'month': ('N', None), 'modelS': ('N', G['Model_S']),
            'graceS': ('N', 60.0)}
    mouts = [('ch', 'N'), ('cp', 'N'), ('cd', 'N'), ('cpd', 'N'), ('uh', 'N'), ('up', 'N'), ('ud', 'N'), ('upd', 'N'),
             ('log', 'S')]
    for i in mtr:
        mins.update({'rg_' + i: ('N', MT[i]['Reg']), 'ra_' + i: ('B', MT[i]['Repl_Apply']),
                     'ro_' + i: ('N', MT[i]['Repl_Old']), 'rn_' + i: ('N', MT[i]['Repl_New'])})
        mouts += [('tot_' + i, 'N'), ('hr_' + i, 'N'), ('ph_' + i, 'N'), ('dy_' + i, 'N'), ('pd_' + i, 'N'), ('mo_' + i, 'N'),
                  ('lr_' + i, 'N'), ('fl_' + i, 'B'), ('fp_' + i, 'B'), ('al_' + i, 'B'), ('ar_' + i, 'B')]
    me = MS.prog('Metering', 'Metering', mins, mouts, [('mtr', 'T', ','.join(mtr)), ('mdat', 'T', mdat_text(S))],
                 show=False)
    GB['Metering'], GB['MT'] = me, MT
    GB['Meters/Meter_Log'] = MP.pt(MS, 'Meter_Log', (me, 'log'), kind='S')
    for i in mtr:
        in10(MT[i]['Alm'], (me, 'al_' + i))
    # ------------------------------------------------------------------ KPI
    ksets = {'CO2_g_kWh': keep(G, kp.nw('CO2_g_kWh', float(tar['co2_g_kwh']), None, 0, 0, 2000))}
    kp.col()
    kins = {'tImp': ('N', (me, 'tot_MAIN_IMP')), 'tExp': ('N', (me, 'tot_MAIN_EXP')),
            'dImp': ('N', (me, 'dy_MAIN_IMP')), 'dExp': ('N', (me, 'dy_MAIN_EXP')), 'dPv': ('N', (me, 'dy_PV')),
            'mImp': ('N', (me, 'mo_MAIN_IMP')), 'mExp': ('N', (me, 'mo_MAIN_EXP')), 'mPv': ('N', (me, 'mo_PV')),
            'spot': ('N', (sp, 'pNow')), 'cNow': ('N', (sp, 'cNow')), 'eNow': ('N', (sp, 'eNow')),
            'co2': ('N', ksets['CO2_g_kWh']), 'weekHour': ('N', G['Week_Hour']), 'day': ('N', G['Day']),
            'station': ('B', G['Clock_Station']), 'monthRoll': ('B', None), 'flImp': ('B', (me, 'fl_MAIN_IMP'))}
    kouts = [('scDay', 'N'), ('ssDay', 'N'), ('scMonth', 'N'), ('ssMonth', 'N'), ('hImp', 'N'), ('mPeak', 'N'),
             ('mPeakT', 'S'), ('top3', 'S'), ('top3Mean', 'N'), ('costH', 'N'), ('costP', 'N'), ('costD', 'N'),
             ('costM', 'N'), ('unpriced', 'N'), ('co2D', 'N'), ('month', 'N'), ('dayCount', 'N')]
    for c in ids:
        kins['kw_' + c] = ('N', U[c]['EV_kW'])
        kouts += [('eh_' + c, 'N'), ('ed_' + c, 'N'), ('em_' + c, 'N')]
    kpi = kp.prog('KPI', 'KPI', kins, kouts, [('chs', 'T', ','.join(ids)), ('mDays', 'D', S['month']['model_days'])],
                  show=False)
    GB['KPI'] = kpi
    D.append((kpi, 'monthRoll', 'Month_Roll'))
    wire(me, 'month', (kpi, 'month'))
    wire(P, 'mPeak', (kpi, 'mPeak'))
    kp.col()
    for n, sl, u, p_ in (('Import_Hour_kWh', 'hImp', 'kWh', 2), ('Self_Cons_Pct', 'scDay', '%', 1),
                         ('Self_Suff_Pct', 'ssDay', '%', 1), ('Self_Cons_Month_Pct', 'scMonth', '%', 1),
                         ('Self_Suff_Month_Pct', 'ssMonth', '%', 1), ('Month_Peak_kWh', 'mPeak', 'kWh', 2),
                         ('Top3_Mean_kWh', 'top3Mean', 'kWh', 2), ('Cost_Hour_c', 'costH', None, 1),
                         ('Cost_Prev_Hour_c', 'costP', None, 1), ('Cost_Today_EUR', 'costD', None, 2),
                         ('Cost_Month_EUR', 'costM', None, 2), ('CO2_Today_kg', 'co2D', None, 1), ('Month', 'month', None, 0)):
        GB['KPI/' + n] = MP.pt(kp, n, (kpi, sl), u, p_)
    for n, sl in (('Month_Peak_Time', 'mPeakT'), ('Top3', 'top3')):
        GB['KPI/' + n] = MP.pt(kp, n, (kpi, sl), kind='S')
    for n, sl in (('Cons_Hour_Wh', 'ch'), ('Cons_Day_Wh', 'cd'), ('Unmetered_Day_Wh', 'ud')):
        GB['KPI/' + n] = MP.pt(kp, n, (me, sl), 'Wh', 0)
    kp.col()
    for i in mtr:
        GB['KPI/%s_Day_Wh' % i] = MP.pt(kp, i + '_Day_Wh', (me, 'dy_' + i), 'Wh', 0)
        GB['KPI/%s_Month_kWh' % i] = MP.pt(kp, i + '_Month_kWh', (me, 'mo_' + i), 'kWh', 1)
        GB['KPI/%s_Flag' % i] = MP.pt(kp, i + '_Flag', (me, 'fl_' + i), kind='B')
    for c in ids:
        for n, sl in (('EV_Hour_kWh', 'eh_'), ('EV_Day_kWh', 'ed_'), ('EV_Month_kWh', 'em_')):
            in10(U[c][n], (kpi, sl + c))
    # ------------------------------------------------------------------ site alarms (the Alarms folder of stage A)
    AL = G['AL']
    AL.col()
    G['Alm_Peak'] = MP.alarm(AL, 'Alm_Peak', (P, 'alm'), MP.CLASS_B, 'peak limit not reachable: the ladder is '
                             'exhausted, safety loads stay on', 'EnergyEV')
    G['Alm_Price'] = MP.alarm(AL, 'Alm_Price', (sp, 'almInv'), MP.CLASS_B, 'spot prices not valid: shiftable loads '
                              'normal, EV charging at once', 'EnergyEV')
    G['Alm_Tomorrow'] = MP.alarm(AL, 'Alm_Tomorrow', (sp, 'almMiss'), MP.CLASS_C, "tomorrow's spot prices missing at "
                                 '18:00: shiftable loads normal, EV charging at once', 'EnergyEV')
    for k in ('Alm_Peak', 'Alm_Price', 'Alm_Tomorrow'):
        nb.null_fallback(G[k])
    for k, x, y in (('Loads', 50, 16), ('Peak', 2, 30), ('Price', 14, 30), ('Sched', 26, 30), ('PV', 38, 30),
                    ('Meters', 50, 30), ('KPI', 62, 30)):
        sf.get(k).at(x, y, 10)
    return GB


# ==================================================================================================== Mqtt.bog
def mqtt_bog(S):
    """The separate driver BOG: apply under /Drivers. Host from EEV_MQTT_HOST, else the placeholder in site.json."""
    mq = S['mqtt']
    host = os.environ.get(mq.get('host_env', 'EEV_MQTT_HOST')) or mq['host']
    d = nb.new_doc()
    net = d.root.add(nb.mqtt_network(mq['network']))
    dev = nb.mqtt_device(net, mq['device'], host, int(mq['port']), connection='Anonymous')
    for k, topic in mq['points'].items():
        nb.mqtt_subscribe(dev, k, '%s/%s/%s' % (mq['prefix'], mq['area'], topic))
    return d, host
