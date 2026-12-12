"""make_sauna.py - part S4: the weekly booking table (shared with the laundry) and the common sauna, with its model.
Called by make_program.py as build(ctx). Numbers from the full prompt, SAUNA and LAUNDRY; parameters from
site.json "sauna".

Folders:
  Book       Sauna_Book / Laundry_Book (StringWritable, runtime-editable booking text generated from bookings.json,
             format "<day><hour>=<apt>" e.g. "mon18=A3 tue18=B1"), the Booking Programs Sauna_Slots / Laundry_Slots
             and their notes; for the page Live_<Kind>_Slot ("tue18", "" none), Live_<Kind>_Apt and one text point
             per slot Book/<Kind>/<Day>_<hh> (the apartment or "")
  Sauna      operator values, the room sensor and door contact (in10 = the model now, a driver point later), the
             control Program Ctl (SaunaCtl), the visible interlock chain Dem -> Shed switch -> Trip switch ->
             Heater, alarms (Trip class A latched, Sensor_Fault B, No_Start and Max_On notes C), P_kW -> ctx.power
  SaunaSim   the room model (SaunaModel) and its test inputs Hold_T, Force_T, Sensor_Fault, Door_Open
"""
import plantlib as L
from plantlib import nb, in10

DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
SAUNA_SLOTS = [(d, h) for d in DAYS[:6] for h in range(17, 22)]
LAUNDRY_SLOTS = [(d, h) for d in DAYS for h in (7, 10, 13, 16, 19)]


def slot_ids(slots):
    return ['%s%02d' % (d, h) for d, h in slots]


def book_text(table):
    """bookings.json's {"mon": {"18": "A3", ...}} -> "mon18=A3 ..." (day order, then hour)."""
    out = []
    for d in DAYS:
        for h, apt in sorted((table.get(d) or {}).items(), key=lambda x: int(x[0])):
            if apt:
                out.append('%s%d=%s' % (d, int(h), apt))
    return ' '.join(out)


def book(ctx, kind):
    """The Book folder (made once) and the kind's booking text point + Booking Program. Returns the Program."""
    if getattr(ctx, 'book', None) is None:
        ctx.book = L.Sheet(ctx.root, 'Book')
        ctx.book_progs = {}
    if kind in ctx.book_progs:
        return ctx.book_progs[kind]
    S = ctx.book
    name = kind.capitalize()
    slots, mins = (SAUNA_SLOTS, 60.0) if kind == 'sauna' else (LAUNDRY_SLOTS, 180.0)
    txt = ctx.keep(S.sw(name + '_Book', book_text(ctx.cfg['bookings'][kind])))
    ids = slot_ids(slots)
    P = S.prog(name + '_Slots', 'Booking',
               {'text': ('S', txt), 'wday': ('N', (ctx.clock, 'wday')), 'hour': ('N', (ctx.clock, 'hour'))},
               [('live', 'B'), ('apt', 'S'), ('sid', 'S'), ('minToEnd', 'N'), ('minToNext', 'N', -1.0), ('nextApt', 'S'),
                ('nBook', 'N'), ('nBad', 'N'), ('ok', 'B', True), ('note', 'S')] + [('a_' + i, 'S') for i in ids],
               [('ids', 'T', ','.join(ids)), ('slotMin', 'D', mins)], show=False)
    ctx.pt(S, name + '_Note', (P, 'note'), kind='S')
    ctx.pt(S, name + '_Bad', (P, 'nBad'), None, 0)
    # the booking page's points (a Px binding on a Program slot is untested): the live slot and one text per slot
    ctx.pt(S, 'Live_%s_Slot' % name, (P, 'sid'), kind='S')
    ctx.pt(S, 'Live_%s_Apt' % name, (P, 'apt'), kind='S')
    T = L.Sheet(S.f, name)
    for d, h in slots:
        ctx.pt(T, '%s_%02d' % (d.capitalize(), h), (P, 'a_%s%02d' % (d, h)), kind='S')
    ctx.alarm(S, name + '_Book_Bad', S.not_(name + '_Book_Not_Ok', (P, 'ok')), 'C',
              'Yard %s booking: an entry of the booking text was not understood (see %s_Note)' % (kind, name))
    ctx.book_progs[kind] = P
    return P


def build(ctx):
    cfg = ctx.cfg['site']['sauna'] if 'site' in ctx.cfg else {}
    md = cfg.get('model', {})
    BP = book(ctx, 'sauna')
    # ---------------------------------------------------------------- SaunaSim: the room model's test inputs
    M = L.Sheet(ctx.root, 'SaunaSim')
    hold = M.nw('Hold_T', 20.0, 'C', 1, -99, 150)
    force = M.nw('Force_T', -99.0, 'C', 1, -99, 200)
    fault = M.bw('Sensor_Fault', False)
    door_t = M.bw('Door_Open', False, 'open', 'closed')
    # ---------------------------------------------------------------- Sauna
    S = L.Sheet(ctx.root, 'Sauna')
    sets = {}
    for n, v, u, pr, lo, hi in (('Set_T', cfg.get('set_c', 80.0), 'C', 1, 40, 95), ('Hyst_K', cfg.get('hyst_k', 2.0), 'K', 1, 0.5, 10),
                                ('Heat_Up_Min', cfg.get('heatup_min', 50.0), 'min', 0, 0, 180),
                                ('Max_On_H', cfg.get('max_on_h', 6.0), 'h', 1, 1, 12), ('Trip_T', cfg.get('trip_c', 100.0), 'C', 1, 60, 110)):
        sets[n] = ctx.keep(S.nw(n, float(v), u, pr, lo, hi))
    reset = S.bw('Reset', False, 'reset', '-')
    S.col()
    room = in10(nb.null_fallback(S.nw('Room_T', 0.0, 'C', 1)), None)
    room.add(nb.NumericIntervalHistoryExt('History', interval_s=60, history='Yard_Sauna_Room_T'))   # heat-up trend
    door = in10(nb.null_fallback(S.bw('Door_Open', False, 'open', 'closed')), door_t)
    live = ctx.pt(S, 'Live', (BP, 'live'), kind='B')
    ctx.pt(S, 'Apt', (BP, 'apt'), kind='S')
    mtn = ctx.pt(S, 'Min_To_Next', (BP, 'minToNext'), 'min', 0)
    ctx.pt(S, 'Next_Apt', (BP, 'nextApt'), kind='S')
    if 'Sauna_Ok' in ctx.flex:
        bok = ctx.pt(S, 'Budget_Ok', ctx.flex['Sauna_Ok'], kind='B')
    else:                                                     # no site part in this build: never shed
        bok = S.bw('Budget_Ok', True)
    S.col()
    C = S.prog('Ctl', 'SaunaCtl',
               {'live': ('B', live), 'minToNext': ('N', mtn), 'temp': ('N', room), 'door': ('B', door),
                'setT': ('N', sets['Set_T']), 'hyst': ('N', sets['Hyst_K']), 'heatMin': ('N', sets['Heat_Up_Min']),
                'maxOnH': ('N', sets['Max_On_H']), 'tripT': ('N', sets['Trip_T']), 'reset': ('B', reset),
                'budgetOk': ('B', bok), 'hour': ('N', (ctx.clock, 'hour')), 'heater': ('B', None)},
               [('dem', 'B'), ('trip', 'B'), ('noStart', 'B'), ('maxOn', 'B'), ('window', 'B'), ('sensBad', 'B'),
                ('state', 'N'), ('stateText', 'S'), ('onMin', 'N'), ('lastHeatMin', 'N'), ('session', 'B'),
                ('onH', 'N', -1.0), ('offH', 'N', -1.0), ('tStart', 'N', -99.0)])
    S.col()
    dem = ctx.pt(S, 'Dem', (C, 'dem'), kind='B')
    trip = ctx.alarm(S, 'Trip', (C, 'trip'), 'A', 'Yard sauna: over-temperature or sensor fault, heater off (latched: '
                     'check the room, then Sauna/Reset)')
    ctx.alarm(S, 'Sensor_Fault', (C, 'sensBad'), 'B', 'Yard sauna: room temperature sensor fault')
    ctx.alarm(S, 'No_Start', (C, 'noStart'), 'C', 'Yard sauna: no timed start, the door was open at the start')
    ctx.alarm(S, 'Max_On', (C, 'maxOn'), 'C', 'Yard sauna: maximum on-time reached, heater off until the slot ends')
    ctx.pt(S, 'Window', (C, 'window'), kind='B')
    ctx.pt(S, 'State', (C, 'state'), None, 0)
    ctx.pt(S, 'State_Text', (C, 'stateText'), kind='S')
    ctx.pt(S, 'On_Min', (C, 'onMin'), 'min', 1)
    ctx.pt(S, 'Last_Heat_Min', (C, 'lastHeatMin'), 'min', 1)
    ctx.pt(S, 'Session', (C, 'session'), kind='B')
    ctx.pt(S, 'On_At_H', (C, 'onH'), 'h', 3)
    ctx.pt(S, 'Off_At_H', (C, 'offH'), 'h', 3)
    ctx.pt(S, 'T_At_Start', (C, 'tStart'), 'C', 1)
    S.col()
    # the interlock chain on the sheet: a shed and a trip switch the heater off whatever the Program says
    shed = S.not_('Shed', bok)
    sel = S.blk('BooleanSwitch', 'Heater_Budget', [('inSwitch', shed), ('inTrue', False), ('inFalse', dem)])
    cmd = S.blk('BooleanSwitch', 'Heater_Cmd', [('inSwitch', trip), ('inTrue', False), ('inFalse', sel)])
    heater = in10(nb.null_fallback(S.bw('Heater', False, 'on', 'off')), cmd)
    L.wire(C, 'heater', heater)                               # read back: the latched on / off hours
    pk = ctx.pt(S, 'P_kW', S.nsw('P_Calc', heater, float(cfg.get('heater_kw', 9.0)), 0.0, 'kW', 1), 'kW', 1)
    ctx.power('Sauna', pk)
    # ---------------------------------------------------------------- the model
    M.col()
    mod = M.prog('Model', 'SaunaModel', {'heater': ('B', heater), 'door': ('B', door), 'holdT': ('N', hold),
                                          'forceT': ('N', force), 'fault': ('B', fault)},
                 [('t', 'N', 20.0), ('tRoom', 'N', 20.0), ('pKw', 'N'), ('tripOffS', 'N', -1.0)],
                 [('kw', 'D', cfg.get('heater_kw', 9.0)), ('c', 'D', md.get('c_kj_k', 290.0)), ('ua', 'D', md.get('ua_w_k', 75.0)),
                  ('uaDoor', 'D', md.get('ua_door_w_k', 150.0)), ('amb', 'D', md.get('ambient_c', 20.0)),
                  ('tripC', 'D', cfg.get('trip_c', 100.0))])
    ctx.pt(M, 'T_Room', (mod, 'tRoom'), 'C', 1)
    ctx.pt(M, 'Trip_Off_S', (mod, 'tripOffS'), 's', 1)
    in10(room, (mod, 't'))
    ctx.sauna = {'heater': heater, 'room': room, 'ctl': C}
