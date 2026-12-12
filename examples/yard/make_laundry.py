"""make_laundry.py - part S4: the laundry (2 washers, 1 tumble dryer, 1 drying cabinet on enable contactors, a door
tag reader) and the drying room (fan and 2 kW heater by RH), with their model. Called by make_program.py
(build(ctx)). The booking text and its Booking Program are in Book (make_sauna.book). Parameters: site.json
"laundry".

Folders:
  Laundry     Tag (the reader's apartment id, in10 = the model's test input now), the control Program Ctl
              (LaundryCtl), per machine <id>_Enable / <id>_I / <id>_Run / <id>_kWh (sub-meter register), the drying
              room Dry_RH / Dry_Fan / Dry_Heater (after the budget's Dry_Ok switch on the sheet), booking energy
              (Book_kWh, Last_Apt, Last_kWh, Book_Log), notes and alarms; P_kW (machines + fan) -> ctx.power
              'Laundry', Dry_P_kW -> ctx.power 'Dry_Heat'
  LaundrySim  the model (LaundryModel) and its test inputs: Tag (StringWritable), <id>_Start, <id>_Prog_Min, Hang_Kg,
              RH_Fault; Model_kWh (the model's own integral of every machine: test 14's reference)
"""
import plantlib as L
from plantlib import nb, in10
import make_sauna


def build(ctx):
    cfg = ctx.cfg['site']['laundry']
    pcfg = ctx.cfg['site']['price']
    dry = cfg['dry']
    ms = cfg['machines']
    ids = [m['id'] for m in ms]
    BP = make_sauna.book(ctx, 'laundry')
    # ---------------------------------------------------------------- LaundrySim: test inputs
    M = L.Sheet(ctx.root, 'LaundrySim')
    tag_t = M.sw('Tag', '-')                                  # "-" (or "") = no tag at the reader
    go = {i: M.bw(i + '_Start', False, 'start', '-') for i in ids}
    pm = {i: M.nw(i + '_Prog_Min', 0.0, 'min', 0, 0, 600) for i in ids}
    hang = M.nw('Hang_Kg', 0.0, None, 1, 0, 20)
    rhf = M.bw('RH_Fault', False)
    # ---------------------------------------------------------------- Laundry
    S = L.Sheet(ctx.root, 'Laundry')
    sets = {}
    for n, v, u, pr, lo, hi in (('Run_A', cfg['run_a'], 'A', 1, 0.1, 5), ('Finish_Min', cfg['finish_min'], 'min', 0, 0, 180),
                                ('Stop_S', cfg['stop_s'], 's', 0, 5, 900), ('Run_On_Min', dry['run_on_min'], 'min', 0, 0, 180),
                                ('Dry_Max_H', dry['max_h'], 'h', 1, 0, 12), ('RH_On', dry['rh_on'], None, 1, 20, 95),
                                ('RH_Off', dry['rh_off'], None, 1, 20, 95),
                                ('Price_Max_Min', pcfg['dry_delay_max_min'], 'min', 0, 0, 600)):
        sets[n] = ctx.keep(S.nw(n, float(v), u, pr, lo, hi))
    S.col()
    tag = in10(nb.null_fallback(S.sw('Tag')), tag_t)
    rh = in10(nb.null_fallback(S.nw('Dry_RH', 0.0, None, 1)), None)
    live = ctx.pt(S, 'Live', (BP, 'live'), kind='B')
    apt = ctx.pt(S, 'Apt', (BP, 'apt'), kind='S')
    ctx.pt(S, 'Min_To_End', (BP, 'minToEnd'), 'min', 0)
    price = ctx.pt(S, 'Price', ctx.flex['Price'], None, 0) if 'Price' in ctx.flex else S.nw('Price', 1.0, None, 0)
    dok = ctx.pt(S, 'Dry_Ok', ctx.flex['Dry_Ok'], kind='B') if 'Dry_Ok' in ctx.flex else S.bw('Dry_Ok', True)
    S.col()
    I = {i: in10(nb.null_fallback(S.nw(i + '_I', 0.0, 'A', 2)), None) for i in ids}
    E = {i: in10(nb.null_fallback(S.nw(i + '_kWh', 0.0, 'kWh', 3)), None) for i in ids}
    ins = {'live': ('B', live), 'apt': ('S', apt), 'tag': ('S', tag), 'price': ('N', price), 'rh': ('N', rh),
           'modelS': ('N', (ctx.clock, 'modelS')), 'hour': ('N', (ctx.clock, 'hour')), 'runA': ('N', sets['Run_A']), 'finishMin': ('N', sets['Finish_Min']),
           'stopS': ('N', sets['Stop_S']), 'runOnMin': ('N', sets['Run_On_Min']), 'dryMaxH': ('N', sets['Dry_Max_H']),
           'rhOn': ('N', sets['RH_On']), 'rhOff': ('N', sets['RH_Off']), 'priceMaxMin': ('N', sets['Price_Max_Min'])}
    outs = [('fan', 'B'), ('heatDem', 'B'), ('priceHold', 'B'), ('dryWin', 'B'), ('auth', 'B'), ('wrongTag', 'B'),
            ('bookOpen', 'B'), ('bookKWh', 'N'), ('lastKWh', 'N'), ('lastApt', 'S'), ('log', 'S'), ('sinceEndMin', 'N', -1.0),
            ('state', 'N'), ('stateText', 'S'), ('rhOnAt', 'N', -1.0), ('rhOffAt', 'N', -1.0), ('fanOffH', 'N', -1.0),
            ('dryDem', 'B')]
    for i in ids:
        ins['i_' + i] = ('N', I[i])
        ins['e_' + i] = ('N', E[i])
        outs += [('en_' + i, 'B'), ('run_' + i, 'B'), ('fin_' + i, 'B'), ('offH_' + i, 'N', -1.0)]
    C = S.prog('Ctl', 'LaundryCtl', ins, outs, [('ids', 'T', ','.join(ids))], show=False)
    S.col()
    EN = {}
    for i in ids:
        EN[i] = ctx.pt(S, i + '_Enable', (C, 'en_' + i), kind='B')
        ctx.pt(S, i + '_Run', (C, 'run_' + i), kind='B')
        ctx.pt(S, i + '_Finishing', (C, 'fin_' + i), kind='B')
        ctx.pt(S, i + '_Off_H', (C, 'offH_' + i), 'h', 3)
    S.col()
    for n, sl, k in (('Auth', 'auth', 'B'), ('Book_Open', 'bookOpen', 'B'), ('Dry_Win', 'dryWin', 'B'),
                     ('Price_Hold', 'priceHold', 'B'), ('Dry_Heat_Dem', 'heatDem', 'B'), ('Last_Apt', 'lastApt', 'S'),
                     ('Book_Log', 'log', 'S'), ('State_Text', 'stateText', 'S')):
        ctx.pt(S, n, (C, sl), kind=k)
    for n, sl, u, pr in (('Book_kWh', 'bookKWh', 'kWh', 3), ('Last_kWh', 'lastKWh', 'kWh', 3),
                         ('Since_End_Min', 'sinceEndMin', 'min', 1), ('State', 'state', None, 0),
                         ('RH_At_On', 'rhOnAt', None, 1), ('RH_At_Off', 'rhOffAt', None, 1), ('Fan_Off_H', 'fanOffH', 'h', 3)):
        ctx.pt(S, n, (C, sl), u, pr)
    ctx.alarm(S, 'Wrong_Tag', (C, 'wrongTag'), 'C', 'Yard laundry: a tag of another apartment was shown in a booked slot')
    S.col()
    fan = ctx.pt(S, 'Dry_Fan', (C, 'fan'), kind='B')
    shed = S.not_('Dry_Shed', dok)
    hcmd = S.blk('BooleanSwitch', 'Dry_Heater_Cmd', [('inSwitch', shed), ('inTrue', False), ('inFalse', (C, 'heatDem'))])
    heater = in10(nb.null_fallback(S.bw('Dry_Heater', False, 'on', 'off')), hcmd)
    dpk = ctx.pt(S, 'Dry_P_kW', S.nsw('Dry_P_Calc', heater, float(dry['heater_kw']), 0.0, 'kW', 2), 'kW', 2)
    ctx.power('Dry_Heat', dpk)
    # ---------------------------------------------------------------- the model
    M.col()
    mins = {'hangKg': ('N', hang), 'fan': ('B', fan), 'heat': ('B', heater), 'rhFault': ('B', rhf),
            'hour': ('N', (ctx.clock, 'hour'))}
    mouts = [('pKw', 'N'), ('eSum', 'N'), ('rh', 'N', 40.0), ('wetKg', 'N')]
    for i in ids:
        mins['en_' + i] = ('B', EN[i])
        mins['go_' + i] = ('B', go[i])
        mins['pm_' + i] = ('N', pm[i])
        mouts += [('i_' + i, 'N'), ('e_' + i, 'N'), ('startH_' + i, 'N', -1.0), ('doneH_' + i, 'N', -1.0)]
    mdat = ';'.join('%s:%g:%g:%g:%g' % (m['id'], m['prog_min'], m['high_a'], m['high_min'], m['low_a']) for m in ms)
    mod = M.prog('Model', 'LaundryModel', mins, mouts, [('ids', 'T', ','.join(ids)), ('mdat', 'T', mdat)], show=False)
    for i in ids:
        in10(I[i], (mod, 'i_' + i))
        in10(E[i], (mod, 'e_' + i))
    in10(rh, (mod, 'rh'))
    for i in ids:
        ctx.pt(M, i + '_Start_H', (mod, 'startH_' + i), 'h', 3)
        ctx.pt(M, i + '_Done_H', (mod, 'doneH_' + i), 'h', 3)
    ctx.laundry = {'ctl': C, 'heater': heater}
    ctx.pt(M, 'Model_kWh', (mod, 'eSum'), 'kWh', 4)
    ctx.pt(M, 'Wet_Kg', (mod, 'wetKg'), None, 2)
    ctx.pt(M, 'Machines_kW', (mod, 'pKw'), 'kW', 2)
    # the laundry's own power from the measured currents (230 V, power factor 1) plus the fan
    assert len(ids) <= 4, 'I_Sum takes four machines; add a second Add block for more'
    ia = S.add('I_Sum', *[I[i] for i in ids], u='A', prec=2)
    fkw = S.nsw('Fan_P_Calc', fan, float(dry['fan_kw']), 0.0, 'kW', 2)
    ctx.power('Laundry', ctx.pt(S, 'P_kW', S.add('P_Sum', S.mul('I_kW', ia, 0.23, u='kW', prec=2), fkw, u='kW', prec=2),
                                'kW', 2))
