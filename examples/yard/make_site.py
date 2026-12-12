"""make_site.py - part S5: the site power budget, the price signal, the main meter model and four EV points
(minimal). Parameters: site.json "site", "price", "ev". Called twice by make_program.py:

  early(ctx)  FIRST, before every other part: the Site folder with its set values, the price inputs, the main meter
              point and the budget Program Site/Budget (SiteBudget); fills ctx.flex with the points the other parts
              link from: Snow_Cap_Pct, Outlet_kW_Max, Sauna_Ok, Dry_Ok, EV_A, Price (each (point, 'out')).
  build(ctx)  LAST: the EV points, the stand-ins for loads nobody registered (offline runs of this part alone), one
              holder point per load (Site/P_<name>_kW, from ctx.powers; a name nobody registered reads a constant 0),
              the budget's load inputs, the main meter model (SiteSim/Main_Meter: P_site = the sum of every
              registered load + the base load test input SiteSim/Base_kW), status points and alarms.

Folders: Site (budget, price, holders, alarms), EV (EV1..EV4: Plugged, A_Set, kW, State), SiteSim (Base_kW,
Meter_Fault, EV<n>_Plug, stand-ins <name>_Dem_kW, the models Main_Meter, EV_Cars, <name>_Stub).
"""
import plantlib as L
from plantlib import nb, in10, wire

FLEX_IN = {'Outlets': 'pOut', 'Snow_Ramp': 'pSnowR', 'Snow_Entr': 'pSnowE', 'Sauna': 'pSauna', 'Dry_Heat': 'pDry',
           'EV': 'pEv'}
STUBS = ('Outlets', 'Snow_Ramp', 'Snow_Entr')          # flexible loads owned by other parts: stand-in if missing


def early(ctx):
    sc = ctx.cfg['site']
    cs, pc, ev = sc['site'], sc['price'], sc['ev']
    S = L.Sheet(ctx.root, 'Site')
    sets = {}
    for n, v, u, pr, lo, hi in (('P_Max_kW', cs['p_max_kw'], 'kW', 1, 5, 1000), ('Shed_S', cs['shed_s'], 's', 0, 1, 600),
                                ('Restore_S', cs['restore_s'], 's', 0, 1, 900), ('Min_Off_S', cs['min_off_s'], 's', 0, 0, 3600),
                                ('Snow_Max_S', cs['snow_max_s'], 's', 0, 60, 7200), ('Margin_kW', cs['margin_kw'], 'kW', 1, 0, 50),
                                ('Price_Stale_S', pc['stale_s'], 's', 0, 60, 86400)):
        sets[n] = ctx.keep(S.nw(n, float(v), u, pr, lo, hi))
    reset = S.bw('Budget_Reset', False, 'reset', '-')            # operator: a rising edge ends the snow lock
    S.col()
    # the price, written from outside (a building's energy service): the value and a beat counter (+1 per write)
    pin = ctx.keep(S.nw('Price_In', float(pc['normal']), None, 0, 0, 2))
    beat = ctx.keep(S.nw('Price_Beat', 0.0, None, 0))
    main = nb.null_fallback(S.nw('Main_kW', 0.0, 'kW', 2))           # the main meter (in10: the model, in build)
    S.col()
    ins = {'pw': ('N', main), 'pmax': ('N', sets['P_Max_kW']), 'shedS': ('N', sets['Shed_S']),
           'restS': ('N', sets['Restore_S']), 'minOffS': ('N', sets['Min_Off_S']), 'snowMaxS': ('N', sets['Snow_Max_S']),
           'margin': ('N', sets['Margin_kW']), 'staleS': ('N', sets['Price_Stale_S']), 'priceIn': ('N', pin),
           'priceBeat': ('N', beat), 'modelS': ('N', (ctx.clock, 'modelS')), 'evMax': ('N', float(ev['max_a'])),
           'evMin': ('N', float(ev['min_a'])), 'noLimit': ('N', float(cs['no_limit_kw'])),
           'memS': ('N', float(cs['mem_s'])), 'reset': ('B', reset), 'dSauna': ('B', None), 'dDry': ('B', None),
           'kSauna': ('N', float(sc['sauna']['heater_kw'])), 'kDry': ('N', float(sc['laundry']['dry']['heater_kw']))}
    for v in FLEX_IN.values():
        ins[v] = ('N', None)                                          # linked in build(), once every part is there
    lad = cs['ladder']
    outs = [('snowCap', 'N', 100.0), ('outMax', 'N', float(cs['no_limit_kw'])), ('saunaOk', 'B', True), ('dryOk', 'B', True),
            ('evA', 'N', float(ev['max_a'])), ('price', 'N', 1.0), ('stale', 'B', True), ('ageMin', 'N', -1.0),
            ('flex', 'N'), ('avail', 'N'), ('base', 'N'), ('over', 'B'), ('alm', 'B'), ('meterBad', 'B'), ('nShed', 'N'),
            ('level', 'S'), ('log', 'S'), ('priceText', 'S', 'STALE'), ('lockMin', 'N')] + [('sh_' + s, 'B') for s in lad]
    P = S.prog('Budget', 'SiteBudget', ins, outs, [('ids', 'T', ','.join(lad)), ('hasDS', 'D', 0.0), ('hasDD', 'D', 0.0)],
               show=False)
    S.col()
    fl = {}
    for n, sl, u, pr, k in (('Snow_Cap_Pct', 'snowCap', '%', 0, 'N'), ('Outlet_kW_Max', 'outMax', 'kW', 1, 'N'),
                            ('Sauna_Ok', 'saunaOk', None, 0, 'B'), ('Dry_Ok', 'dryOk', None, 0, 'B'),
                            ('EV_A', 'evA', 'A', 0, 'N'), ('Price', 'price', None, 0, 'N')):
        fl[n] = ctx.pt(S, n, (P, sl), u, pr, kind=k)
        ctx.flex[n] = (fl[n], 'out')
    ctx.site = {'S': S, 'P': P, 'sets': sets, 'main': main, 'flex': fl}


def build(ctx):
    sc = ctx.cfg['site']
    cs, ev = sc['site'], sc['ev']
    G = ctx.site
    S, P = G['S'], G['P']
    M = L.Sheet(ctx.root, 'SiteSim')
    base_t = M.nw('Base_kW', float(cs['base_kw']), 'kW', 1, 0, 500)
    mfault = M.bw('Meter_Fault', False)
    plug_t = {i: M.bw(i + '_Plug', False, 'plugged', '-') for i in ev['points']}
    # ---------------------------------------------------------------- EV points (minimal)
    E = L.Sheet(ctx.root, 'EV')
    eva = G['flex']['EV_A']
    pl, aset = {}, {}
    for i in ev['points']:
        pl[i] = in10(nb.null_fallback(E.bw(i + '_Plugged', False, 'plugged', '-')), plug_t[i])
        aset[i] = ctx.pt(E, i + '_A_Set', E.nsw(i + '_A_Sel', pl[i], eva, 0.0, 'A', 0), 'A', 0)
    E.col()
    M.col()
    cars = M.prog('EV_Cars', 'EvModel', dict([('pl_' + i, ('B', pl[i])) for i in ev['points']] +
                                             [('a_' + i, ('N', aset[i])) for i in ev['points']]),
                  [('kw', 'N')] + [('kw_' + i, 'N') for i in ev['points']] + [('i_' + i, 'N') for i in ev['points']],
                  [('ids', 'T', ','.join(ev['points']))], show=False)
    for i in ev['points']:
        kw = in10(nb.null_fallback(E.nw(i + '_kW', 0.0, 'kW', 2)), (cars, 'kw_' + i))
        t = E.ssw(i + '_St_16', E.ge(i + '_At_Max', aset[i], float(ev['max_a'])), 'charging 16 A', 'reduced 6 A')
        t = E.ssw(i + '_St_0', E.lt(i + '_At_0', aset[i], 1.0), 'paused (power budget)', t)
        t = E.ssw(i + '_St_Free', E.not_(i + '_Not_Plugged', pl[i]), 'free', t)
        ctx.pt(E, i + '_State', t, kind='S')
        _ = kw
    E.col()
    ctx.power('EV', ctx.pt(E, 'EV_kW', (cars, 'kw'), 'kW', 2))
    # ---------------------------------------------------------------- stand-ins for loads of parts not built here
    M.col()
    for n in STUBS:
        if n in ctx.powers:
            continue
        dem = M.nw(n + '_Dem_kW', 0.0, 'kW', 1, 0, 200)
        cap = G['flex']['Outlet_kW_Max'] if n == 'Outlets' else 999.0
        pct = 100.0 if n == 'Outlets' else G['flex']['Snow_Cap_Pct']
        st = M.prog(n + '_Stub', 'LoadStub', {'dem': ('N', dem), 'cap': ('N', cap), 'pct': ('N', pct)}, [('p', 'N')])
        ctx.power(n, ctx.pt(M, n + '_Stub_kW', (st, 'p'), 'kW', 2))
    if 'Base' not in ctx.powers:
        ctx.power('Base', base_t)
        extra = []
    else:                                                  # somebody models a base load: the test input adds to it
        extra = [('Base_Test', base_t)]
    # ---------------------------------------------------------------- holders: one point per load
    H = L.Sheet(S.f, 'Holders')
    names = list(cs['powers']) + [n for n in ctx.powers if n not in cs['powers']]
    hp = {}
    for n in names:
        if n in ctx.powers:
            hp[n] = ctx.pt(H, 'P_%s_kW' % n, ctx.powers[n], 'kW', 2)
        else:                                              # nobody registered it in this build: no such load, 0 kW
            hp[n] = H.nw('P_%s_kW' % n, 0.0, 'kW', 2)
    for n, slot in FLEX_IN.items():
        wire(P, slot, hp[n])
    # the demand of the cycling loads (a thermostat / RH cycle off at the shed instant is still a load to shed)
    for slot, prop, part, out in (('dSauna', 'hasDS', 'sauna', 'session'), ('dDry', 'hasDD', 'laundry', 'dryDem')):
        g = getattr(ctx, part, None)
        if g is not None:
            wire(P, slot, (g['ctl'], out))
            P.get(prop).value = nb.jdouble(1.0)
    # per holder: shed by the site (the budget bar hatches these)
    steps = {'EV': ('EV6', 'EVP'), 'Dry_Heat': ('DRY',), 'Sauna': ('SAUNA',), 'Outlets': ('OUT',),
             'Snow_Ramp': ('SNOW',), 'Snow_Entr': ('SNOW',)}
    H.col()
    for n, st in steps.items():
        src = H.or_('Shed_%s_Any' % n, *[(P, 'sh_' + x) for x in st]) if len(st) > 1 else (P, 'sh_' + st[0])
        ctx.pt(H, 'Shed_' + n, src, kind='B')
    # ---------------------------------------------------------------- the main meter model
    mids = names + [x[0] for x in extra]
    src = dict(hp)
    src.update(dict(extra))
    mm = M.prog('Main_Meter', 'MeterModel', dict([('p_' + n, ('N', src[n])) for n in mids] + [('fault', ('B', mfault))]),
                [('pw', 'N')], [('ids', 'T', ','.join(mids))], show=False)
    in10(G['main'], (mm, 'pw'))
    # ---------------------------------------------------------------- status points and alarms
    S.col()
    for n, sl, u, pr in (('Avail_kW', 'avail', 'kW', 1), ('Flex_kW', 'flex', 'kW', 1), ('Base_kW', 'base', 'kW', 1),
                         ('N_Shed', 'nShed', None, 0), ('Price_Age_Min', 'ageMin', 'min', 1),
                         ('Snow_Lock_Min', 'lockMin', 'min', 1)):
        ctx.pt(S, n, (P, sl), u, pr)
    for n, sl, k in (('Over', 'over', 'B'), ('Price_Stale', 'stale', 'B'), ('Level', 'level', 'S'), ('Log', 'log', 'S'),
                     ('Price_Text', 'priceText', 'S')):
        ctx.pt(S, n, (P, sl), kind=k)
    S.col()
    for s in cs['ladder']:
        ctx.pt(S, 'Shed_' + s, (P, 'sh_' + s), kind='B')
    S.col()
    ctx.alarm(S, 'Alm_Budget', (P, 'alm'), 'B', 'Yard site: over the power budget with nothing left to shed')
    ctx.alarm(S, 'Alm_Meter', (P, 'meterBad'), 'B', 'Yard site: main meter reading not valid, the budget holds its state')
    ctx.alarm(S, 'Price_Note', (P, 'stale'), 'C', 'Yard site: no price written for 2 h, running on normal price')
