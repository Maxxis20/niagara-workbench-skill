#!/usr/bin/env python3
"""scen_s45.py - OFFLINE dry runs of tests 12-16 (sauna, laundry, site budget, price) in the emulator (emu.py). Not the
station tests (tests_s45.py) and not a pass: they show whether the logic does what the tests expect before station
time. Each scenario starts a fresh emulator (every Program from init, model clock at its generated start, TF 1),
sets the same stage as the station verb, and prints [ok] / [FAIL] per check with what it saw.

  python3 make_program.py --only=sauna,laundry,site && python3 offline/emu.py build && python3 offline/scen_s45.py [t12 ..]
  python3 offline/scen_s45.py verbs [t12 ..]     the STATION verbs of tests_s45.py themselves, against the emulator
                                                 through a stand-in for the station's web calls and a virtual wall
                                                 clock (each call 4 s, sleep advances the model by s x TF): finds
                                                 faults in the test script (a missing point, a stage that never
                                                 settles), not in the station. Result files go to a temporary folder.

Built alone (--only=sauna,laundry,site) the site part makes stand-ins for the outlets and the two snow zones
(SiteSim/<name>_Dem_kW -> <name>_Stub); with the real parts built the stand-ins are not there and t15 / t16 skip what
needs them (said in the output).
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import emu  # noqa: E402

TUE = 349                          # 15 Dec 2026, a Tuesday in the model year (1 Jan = Thursday)
RESULTS = []


def check(name, ok, seen):
    RESULTS.append((name, bool(ok)))
    print('  [%s] %s: %s' % ('ok' if ok else 'FAIL', name, seen))
    return ok


class E(emu.Emu):
    def g(self, *paths):
        out = {}
        for p in paths:                             # "Folder/Point" (its out) or "Folder/Program.slot"
            path, _, slot = p.partition('.')
            v = self.cmd('get %s %s' % (path, slot) if slot else 'get %s' % path)[0].partition('=')[2]
            out[p] = v
        return out

    def num(self, p):
        return float(self.g(p)[p].split()[0])

    def b(self, p):
        return self.g(p)[p].split()[0] == 'true'

    def s(self, p):
        return self.g(p)[p]

    def hm(self):
        return self.num('Clock/Hour') * 60.0

    def jump(self, doy, hhmm):
        hh, mm = (int(x) for x in hhmm.split(':'))
        self.set('Clock/Jump_To', -1.0)
        self.run(0.5)
        self.set('Clock/Jump_To', (doy - 1) * 24 + hh + mm / 60.0)
        self.run(0.5)

    def until(self, cond, limit_s, step=1.0):
        """Run in steps until cond(); returns the model clock minute of day when it held, or None."""
        t = 0.0
        while t < limit_s:
            self.run(step)
            t += step
            if cond():
                return self.hm()
        return None

    def present(self, path):
        """Is there a component at this path (from net.txt: a failed `get` would leave the emulator's reply stream
        one line out of step)."""
        if not hasattr(self, '_paths'):
            self._paths = set(line.split(' ')[1].split('/', 2)[2] for line in open(os.path.join(emu.BUILD, 'net.txt'))
                              if line.startswith('C '))
        return path in self._paths


def clk(m):
    return '%02d:%02d:%02d' % (int(m // 60), int(m % 60), int(round((m * 60) % 60)) % 60) if m is not None else 'never'


# ==================================================================================================== t12
def t12():
    print('t12 sauna slot Tue 18:00 (B1): on 17:10, >= 75 degC at 18:00, off 19:00 (+-1 min); TF 10')
    e = E()
    e.sets('Book/Sauna_Book', 'tue18=B1 xx18=A1 mon25=A1 tue18=C2 sun18=A1 wed19= ;;')
    e.run(1)
    check('malformed entries: not booked, counted, a note, no exception', e.num('Book/Sauna_Bad') == 5
          and e.b('Book/Sauna_Book_Bad') and e.s('Book/Sauna_Slots.a_tue18') == 'B1' and e.s('Book/Sauna_Slots.nBook') == '1.0',
          'Bad %s note "%s"' % (e.s('Book/Sauna_Bad'), e.s('Book/Sauna_Note')))
    e.sets('Book/Sauna_Book', 'tue18=B1')
    e.jump(TUE, '16:50')
    e.set('SaunaSim/Hold_T', -99.0)
    e.set('Clock/TF', 10.0)
    on = e.until(lambda: e.b('Sauna/Heater'), 3600, 2.0)
    check('heater on at 17:10 +-1 min', on is not None and abs(on - (17 * 60 + 10)) <= 1.0, 'on at %s' % clk(on))
    e.until(lambda: e.hm() >= 18 * 60, 7200, 2.0)
    t18 = e.num('Sauna/Room_T')
    check('room >= 75 degC at 18:00', t18 >= 75.0, '%.1f degC at %s (model room %s)' % (t18, clk(e.hm()), e.s('SaunaSim/T_Room')))
    mx = 0.0
    while e.hm() < 18 * 60 + 58:
        e.run(10)
        mx = max(mx, e.num('Sauna/Room_T'))
    check('held near the set value in the slot (78..81 degC)', 77.5 <= mx <= 81.0, 'max %.1f degC 18:00-18:58' % mx)
    off = e.until(lambda: not e.b('Sauna/Heater') and not e.b('Sauna/Window'), 600, 2.0)
    check('off at 19:00 +-1 min (window closed)', off is not None and abs(off - 19 * 60) <= 1.0,
          'window closed, heater off at %s; state %s' % (clk(off), e.s('Sauna/State_Text')))
    print('  heat-up measured: %s min (from below 30 to 75 degC)' % e.s('Sauna/Last_Heat_Min'))
    e.close()


# ==================================================================================================== t13
def t13():
    print('t13a over-temperature: model forces 105 degC -> off within 5 s, latched; reset; TF 1')
    e = E()
    e.sets('Book/Sauna_Book', 'tue18=B1')
    e.jump(TUE, '17:30')
    e.set('SaunaSim/Hold_T', 60.0)
    e.run(60)                                        # past the Program's 60 s start grace for the sensor alarm
    check('stage: heater on in the heat-up window at 60 degC', e.b('Sauna/Heater'), e.s('Sauna/State_Text'))
    e.set('SaunaSim/Force_T', 105.0)
    t = 0.0
    while e.b('Sauna/Heater') and t < 10:
        e.run(0.5)
        t += 0.5
    check('heater off within 5 s', not e.b('Sauna/Heater') and t <= 5.0, 'off after %.1f s, Trip %s' % (t, e.s('Sauna/Trip')))
    e.set('SaunaSim/Force_T', -99.0)
    e.run(20)
    check('latched: 20 s after the room is back at 60 degC still off and Trip', e.b('Sauna/Trip') and not e.b('Sauna/Heater'),
          'Trip %s Heater %s T %s state "%s"' % (e.s('Sauna/Trip'), e.s('Sauna/Heater'), e.s('Sauna/Room_T'), e.s('Sauna/State_Text')))
    e.set('Sauna/Reset', True)
    e.run(2)
    e.set('Sauna/Reset', False)
    e.run(2)
    check('reset clears it, heater back on', not e.b('Sauna/Trip') and e.b('Sauna/Heater'),
          'Trip %s Heater %s' % (e.s('Sauna/Trip'), e.s('Sauna/Heater')))
    e.set('SaunaSim/Sensor_Fault', True)
    e.run(3)
    check('sensor fault (status) -> off and Trip latched', not e.b('Sauna/Heater') and e.b('Sauna/Trip'),
          'Room_T %s Heater %s Trip %s Sensor_Fault alarm %s' % (e.s('Sauna/Room_T'), e.s('Sauna/Heater'), e.s('Sauna/Trip'), e.s('Sauna/Sensor_Fault')))
    e.close()
    print('t13b door open at the timed start (17:10) -> no start, note; TF 10')
    e = E()
    e.sets('Book/Sauna_Book', 'tue18=B1')
    e.jump(TUE, '17:00')
    e.set('SaunaSim/Door_Open', True)
    e.set('Clock/TF', 10.0)
    ever = False
    while e.hm() < 17 * 60 + 20:
        e.run(2)
        ever |= e.b('Sauna/Heater')
    check('no start with the door open; No_Start note', not ever and e.b('Sauna/No_Start'),
          'heater ever on %s, No_Start %s, state "%s"' % (ever, e.s('Sauna/No_Start'), e.s('Sauna/State_Text')))
    e.set('SaunaSim/Door_Open', False)
    e.run(300)
    print('  door shut at 17:20: heater %s (design: the session stays without a start until the slot ends)' % e.s('Sauna/Heater'))
    e.close()


# ==================================================================================================== t14
def t14():
    print('t14 laundry Tue 10-13 (B2): wrong tag, right tag, a washer finishing past the end, 60 min cut, drying, '
          'energy per booking')
    e = E()
    e.sets('Book/Laundry_Book', 'tue10=B2')
    e.jump(TUE, '10:05')
    e.run(2)
    ids = ('W1', 'W2', 'D1', 'C1')
    e.sets('LaundrySim/Tag', 'A1')
    any_en = False
    for _ in range(20):
        e.run(0.5)
        any_en |= any(e.b('Laundry/%s_Enable' % i) for i in ids)
    check('wrong tag (A1): nothing enabled for 10 s, Wrong_Tag note', not any_en and e.b('Laundry/Wrong_Tag'),
          'enabled %s Wrong_Tag %s' % (any_en, e.s('Laundry/Wrong_Tag')))
    e.sets('LaundrySim/Tag', 'B2')
    e.run(2)
    en = [e.b('Laundry/%s_Enable' % i) for i in ids]
    check('right tag (B2): all four enabled within 2 s', all(en), 'enables %s Auth %s' % (en, e.s('Laundry/Auth')))
    e.sets('LaundrySim/Tag', '')
    k0 = e.num('LaundrySim/Model_kWh')
    e.set('LaundrySim/Hang_Kg', 5.0)
    e.set('Clock/TF', 30.0)
    rh_on = e.until(lambda: e.b('Laundry/Dry_Fan') and e.b('Laundry/Dry_Heater'), 1800, 3)
    check('drying: fan and heater on above 50 %RH', rh_on is not None and e.num('Laundry/Dry_RH') > 50,
          'on at %s, RH %s' % (clk(rh_on), e.s('Laundry/Dry_RH')))
    rh_off = e.until(lambda: not e.b('Laundry/Dry_Fan') and not e.b('Laundry/Dry_Heater'), 3 * 3600, 3)
    check('humidity stop: off below 45 %RH', rh_off is not None and e.num('Laundry/Dry_RH') < 45.0,
          'off at %s, RH %s' % (clk(rh_off), e.s('Laundry/Dry_RH')))
    e.until(lambda: e.hm() >= 12 * 60 + 30, 4 * 3600, 3)
    e.set('LaundrySim/W1_Start', True)
    e.until(lambda: e.hm() >= 12 * 60 + 50, 3600, 3)
    e.set('LaundrySim/W2_Prog_Min', 90.0)
    e.set('LaundrySim/W2_Start', True)
    e.until(lambda: e.hm() >= 13 * 60 + 1.5, 3600, 3)
    check('13:01: running W1, W2 still enabled, idle D1, C1 not; fan run-on',
          e.b('Laundry/W1_Enable') and e.b('Laundry/W2_Enable') and not e.b('Laundry/D1_Enable')
          and not e.b('Laundry/C1_Enable') and e.b('Laundry/Dry_Fan'),
          'W1 %s W2 %s D1 %s C1 %s fan %s' % tuple(e.s(p) for p in ('Laundry/W1_Enable', 'Laundry/W2_Enable',
                                                                   'Laundry/D1_Enable', 'Laundry/C1_Enable', 'Laundry/Dry_Fan')))
    first = {}                                      # first time each went off (one loop: the events overlap)
    while e.hm() < 14 * 60 + 5:
        e.run(3)
        for p in ('Laundry/W1_Enable', 'Laundry/Dry_Fan', 'Laundry/W2_Enable'):
            if p not in first and not e.b(p):
                first[p] = e.hm()
    w1, fan, w2 = first.get('Laundry/W1_Enable'), first.get('Laundry/Dry_Fan'), first.get('Laundry/W2_Enable')
    check('W1 (60 min from 12:30) finishes past the end, disabled 13:30..13:33', w1 is not None and 13 * 60 + 30 <= w1 <= 13 * 60 + 33,
          'W1 disabled at %s' % clk(w1))
    check('fan run-on ends 13:30 +-1 min', fan is not None and abs(fan - (13 * 60 + 30)) <= 1.0, 'fan off at %s' % clk(fan))
    check('W2 (90 min from 12:50) cut at end + 60 min = 14:00 +-1 min', w2 is not None and abs(w2 - 14 * 60) <= 1.0,
          'W2 disabled at %s' % clk(w2))
    e.run(30)
    k1 = e.num('LaundrySim/Model_kWh')
    got = e.num('Laundry/Last_kWh')
    ref = k1 - k0
    check('energy per booking within 2 % of the model integral', e.s('Laundry/Last_Apt') == 'B2' and ref > 0 and abs(got - ref) <= 0.02 * ref,
          'booked %s: %.3f kWh, model %.3f kWh (%+.2f %%); log "%s"' % (e.s('Laundry/Last_Apt'), got, ref,
                                                                        100 * (got - ref) / ref if ref else 0, e.s('Laundry/Book_Log')))
    e.close()


# ==================================================================================================== t15
LADDER = ['EV6', 'EVP', 'DRY', 'SAUNA', 'OUT', 'SNOW']


def log_events(text):
    return [(s, k, float(t)) for s, k, t in re.findall(r'([A-Z0-9]+)([+\-x])@(\d+)', text)]


PLACES = ['P%02d' % k for k in range(1, 13)]


def all_demand(e):
    """The stage of t15 / t16 (as tests_s45.all_demand): 4 EVs, sauna in its slot, drying heater, outlets P01..P12
    with a one-off departure 19:00 at -5 degC, both snow zones melting (snowing 2 mm/h at -5 degC); the stand-ins
    instead where make_site.py made them."""
    e.sets('Book/Sauna_Book', 'tue18=B1')
    e.sets('Book/Laundry_Book', 'tue16=C3')
    e.jump(TUE, '18:05')
    e.set('SaunaSim/Hold_T', 60.0)
    e.set('LaundrySim/Hang_Kg', 5.0)
    for i in range(1, 5):
        e.set('SiteSim/EV%d_Plug' % i, True)
    stubs = e.present('SiteSim/Outlets_Dem_kW')
    if stubs:
        e.set('SiteSim/Outlets_Dem_kW', 18.0)
    else:
        e.set('Wx/Tout_Set', -5.0)
        for p in PLACES:
            e.set('Outlets/%s/One_Off' % p, 19.0)
            e.set('OutletSim/Plug_' + p, True)
    if e.present('SiteSim/Snow_Ramp_Dem_kW'):
        e.set('SiteSim/Snow_Ramp_Dem_kW', 18.0)
        e.set('SiteSim/Snow_Entr_Dem_kW', 6.0)
    else:
        e.set('Wx/Tout_Set', -5.0)
        e.set('Wx/Precip', 1.0)
        e.set('Wx/Snow_Mmh', 2.0)
    e.run(240)                                       # the RH above 50 %RH -> the drying heater on; outlets started
    return stubs


def budget_line(e):
    keys = ['Site/Main_kW', 'Site/Flex_kW', 'Site/Avail_kW', 'Site/EV_A', 'Site/Snow_Cap_Pct', 'Site/Outlet_kW_Max', 'Site/Level']
    return ', '.join('%s %s' % (k.split('/')[-1], e.s(k)) for k in keys)


def t15():
    print('t15 budget: P_max 120 -> 40 with every demand on: shed EV 6 A, EV paused, drying, sauna, outlets, snow 50 %; '
          'restore in reverse; snow back at 30 min; TF 5 then 60')
    e = E()
    stubs = all_demand(e)
    e.set('Clock/TF', 5.0)
    e.run(20)
    print('  stage: %s' % budget_line(e))
    check('stage: every holder draws, nothing shed', e.num('Site/N_Shed') == 0 and e.b('Sauna/Session')
          and e.num('Site/Holders/P_Dry_Heat_kW') > 1 and e.num('Site/Holders/P_EV_kW') > 40
          and e.num('Site/Holders/P_Outlets_kW') > 2 and e.num('Site/Holders/P_Snow_Ramp_kW') > 1,
          'EV %s Sauna %s Dry %s Outlets %s Snow %s+%s kW' % tuple(e.s('Site/Holders/P_%s_kW' % n) for n in
                                                                   ('EV', 'Sauna', 'Dry_Heat', 'Outlets', 'Snow_Ramp', 'Snow_Entr')))
    t0 = e.num('Clock/Model_S')
    snow = e.num('Site/Holders/P_Snow_Ramp_kW') + e.num('Site/Holders/P_Snow_Entr_kW')
    low = round(e.num('Site/Main_kW') - e.num('Site/Flex_kW') + 0.5 * snow + 3.0, 1)
    print('  P_max -> %.1f kW (site without flexible loads + half the melting + 3 kW)' % low)
    e.set('Site/P_Max_kW', low)
    min_cap = 100.0
    for _ in range(200):
        e.run(1)
        min_cap = min(min_cap, e.num('Site/Snow_Cap_Pct'))
        if e.num('Site/N_Shed') >= 6 and not e.b('Site/Over'):
            break
    e.run(30)
    ev = log_events(e.s('Site/Log'))
    sheds = [(s, t) for s, k, t in ev if k == '+']
    want = LADDER
    check('shed order EV6, EVP, DRY, SAUNA, OUT, SNOW', [s for s, _ in sheds] == want,
          'log %s' % ' '.join('%s+%.0f' % (s, t - t0) for s, t in sheds))
    gaps = [b[1] - a[1] for a, b in zip(sheds, sheds[1:])]
    # the log stamps whole model seconds of the clock's previous tick: the first delay reads 9..11 s for 10 s
    check('one step per Shed_S (10 s): first after 10 s (+-1 s stamp), then 10 s apart',
          all(9.5 <= g <= 11 for g in gaps) and bool(sheds) and 9 <= sheds[0][1] - t0 <= 12,
          'first after %.0f s, gaps %s s' % (sheds[0][1] - t0 if sheds else -1, gaps))
    check('melting kept >= 50 %', min_cap >= 50.0, 'lowest Snow_Cap_Pct %.0f' % min_cap)
    check('under P_max after the ladder, no alarm', e.num('Site/Main_kW') <= low and not e.b('Site/Alm_Budget'),
          budget_line(e))
    check('EV points paused, sauna and drying heater off', e.num('EV/EV1_A_Set') == 0 and not e.b('Sauna/Heater')
          and not e.b('Laundry/Dry_Heater'), 'EV1 %s A, sauna %s, drying heater %s (fan %s)' % (
              e.s('EV/EV1_A_Set'), e.s('Sauna/Heater'), e.s('Laundry/Dry_Heater'), e.s('Laundry/Dry_Fan')))
    t1 = e.num('Clock/Model_S')
    e.set('Site/P_Max_kW', 120.0)
    for _ in range(900):
        e.run(1)
        if e.num('Site/N_Shed') == 0:
            break
    e.run(5)
    ev = log_events(e.s('Site/Log'))
    rest = [(s, t) for s, k, t in ev if k == '-' and t >= t1]
    check('restore in reverse order', [s for s, _ in rest] == list(reversed(want)),
          'log %s' % ' '.join('%s-%.0f' % (s, t - t1) for s, t in rest))
    rg = [b[1] - a[1] for a, b in zip(rest, rest[1:])]
    shed_t = dict(sheds)
    check('one step per 30 s, each shed >= 5 min', all(g >= 29.5 for g in rg) and all(t - shed_t[s] >= 299.5 for s, t in rest),
          'gaps %s s, off times %s s' % (rg, [round(t - shed_t[s]) for s, t in rest]))
    check('all back: EV 16 A, sauna session, drying heater on', e.num('EV/EV1_A_Set') == 16 and e.b('Sauna/Session')
          and e.b('Laundry/Dry_Heater'), budget_line(e))
    if True:
        e.set('Site/P_Max_kW', low)
        e.run(120)
        e.set('Clock/TF', 60.0)
        ts = e.num('Clock/Model_S')
        for _ in range(400):
            e.run(6)
            if 'SNOWx' in e.s('Site/Log'):
                break
        e.run(60)
        x = [t for s, k, t in log_events(e.s('Site/Log')) if s == 'SNOW' and k == 'x']
        sh = [t for s, k, t in log_events(e.s('Site/Log')) if s == 'SNOW' and k == '+' and t >= ts - 200]
        check('snow at 50 % for at most 30 min, then 100 % and the alarm (nothing left)',
              x and sh and 1790 <= x[-1] - sh[-1] <= 1815 and e.num('Site/Snow_Cap_Pct') == 100 and e.b('Site/Alm_Budget'),
              'shed %.0f s, then cap %s, Alm_Budget %s' % ((x[-1] - sh[-1]) if x and sh else -1, e.s('Site/Snow_Cap_Pct'),
                                                            e.s('Site/Alm_Budget')))
    e.close()


# ==================================================================================================== t16
def t16():
    print('t16 price: expensive -> EV 6 A, drying heater delayed, outlets unchanged; cheap -> 16 A; no write 2 h -> '
          'normal; TF 1 then 120')
    e = E()
    stubs = all_demand(e)
    e.set('Site/Price_In', 1.0)
    e.set('Site/Price_Beat', 1.0)
    e.run(3)
    out0, cap0 = e.num('Site/Holders/P_Outlets_kW'), e.num('Site/Outlet_kW_Max')
    check('stage: normal, EV 16 A, drying heater on', e.num('Site/Price') == 1 and e.num('EV/EV1_A_Set') == 16
          and e.b('Laundry/Dry_Heater'), 'Price %s EV1 %s A heater %s' % (e.s('Site/Price'), e.s('EV/EV1_A_Set'),
                                                                         e.s('Laundry/Dry_Heater')))
    e.set('Site/Price_In', 2.0)
    e.set('Site/Price_Beat', 2.0)
    e.run(3)
    check('expensive: EV 6 A within 3 s', e.num('Site/Price') == 2 and e.num('EV/EV1_A_Set') == 6 and abs(e.num('EV/EV1_kW') - 4.14) < 0.05,
          'Price %s EV1 %s A %s kW' % (e.s('Site/Price'), e.s('EV/EV1_A_Set'), e.s('EV/EV1_kW')))
    check('expensive: drying heater held, fan on', e.b('Laundry/Price_Hold') and not e.b('Laundry/Dry_Heater') and e.b('Laundry/Dry_Fan'),
          'Price_Hold %s heater %s fan %s' % (e.s('Laundry/Price_Hold'), e.s('Laundry/Dry_Heater'), e.s('Laundry/Dry_Fan')))
    check('expensive: outlets unchanged', e.num('Site/Outlet_kW_Max') == cap0 and out0 > 1
          and abs(e.num('Site/Holders/P_Outlets_kW') - out0) <= 1.5,
          'Outlet_kW_Max %s (was %s), outlets %s kW (was %s)%s' % (e.s('Site/Outlet_kW_Max'), cap0, e.s('Site/Holders/P_Outlets_kW'),
                                                                 out0, '' if stubs else ' (no stand-in)'))
    check('expensive: sauna unchanged (ignores the price)', e.b('Sauna/Session'), 'Sauna/Session %s' % e.s('Sauna/Session'))
    print('  idle hold of the snow zones: the snow part (S3) reads Site/Price; not in this build')
    e.set('Site/Price_In', 0.0)
    e.set('Site/Price_Beat', 3.0)
    e.run(3)
    check('cheap: EV 16 A, drying heater on', e.num('EV/EV1_A_Set') == 16 and e.b('Laundry/Dry_Heater'),
          'EV1 %s A heater %s' % (e.s('EV/EV1_A_Set'), e.s('Laundry/Dry_Heater')))
    e.set('Site/Price_In', 2.0)
    e.set('Site/Price_Beat', 4.0)
    e.run(2)
    t0 = e.num('Clock/Model_S')
    e.set('Clock/TF', 120.0)
    e.until(lambda: e.num('Clock/Model_S') - t0 >= 6600, 7000, 12)
    check('1 h 50 min after the last write still expensive', e.num('Site/Price') == 2 and not e.b('Site/Price_Stale'),
          'Price %s Stale %s age %s min' % (e.s('Site/Price'), e.s('Site/Price_Stale'), e.s('Site/Price_Age_Min')))
    e.until(lambda: e.b('Site/Price_Stale'), 1200, 12)
    age = e.num('Clock/Model_S') - t0
    check('stale after 2 h -> normal, EV 16 A', 7180 <= age <= 7240 and e.num('Site/Price') == 1 and e.num('EV/EV1_A_Set') == 16,
          'stale %.0f s after the write; Price %s EV1 %s A' % (age, e.s('Site/Price'), e.s('EV/EV1_A_Set')))
    e.close()


# ==================================================================================================== verbs
GAP = 4.0                  # real s per web call over the link (measured 2-8 s)


class FakeStation:
    """ytest's `web` and `time` on top of the emulator: bql snapshot / fallbacks / forced, invoke set."""

    def __init__(self):
        import tempfile
        self.e = E()
        self.v = 1.0e6                                  # virtual wall clock, s
        self.debt = 0.0
        self.writ = {}
        for line in open(os.path.join(emu.BUILD, 'net.txt')):
            f = line.split(' ')
            if f[0] == 'C' and f[2].strip().endswith('Writable'):
                self.writ[f[1].split('/', 2)[2]] = f[2].strip()
        self.out = tempfile.mkdtemp(prefix='yard_s45_')
        self.e.run(90)                                  # a station that has run a while (past the start graces)

    # -- time
    def time(self):
        return self.v

    def sleep(self, s):
        self.advance(s)

    def strftime(self, fmt, t=None):
        import time as _t
        return _t.strftime(fmt, t if t is not None else _t.localtime())

    def localtime(self, t=None):
        import time as _t
        return _t.localtime()

    def advance(self, s):
        self.v += s
        tf = max(1.0, self.e.num('Clock/TF'))
        self.debt += s * tf
        h = max(0.5, 0.1 * tf)
        if self.debt >= h:
            t0 = float(self.e.cmd('time')[0][2:])
            self.e.run(self.debt)
            self.debt -= float(self.e.cmd('time')[0][2:]) - t0

    # -- web
    def web(self, *args, retry=0):
        self.advance(GAP)
        a = [str(x) for x in args]
        if a[0] == 'bql':
            q = a[2]
            rows = ['slotPath,value']
            if 'out.value' in q:
                for k, v in self.e.snap().items():
                    if '.' in k.split('/')[-1] or k == 't':
                        continue
                    rows.append('"slot:/Yard/%s","%s"' % (k, v.replace('"', "'")))
            elif 'fallback.value' in q:
                for k in self.writ:
                    rows.append('"slot:/Yard/%s","%s"' % (k, self.e.g('%s.fallback' % k)['%s.fallback' % k]))
            elif 'in1.status' in q:
                for k in self.writ:
                    rows.append('"slot:/Yard/%s","{null}","{null}"' % k)
            return 0, '\n'.join(rows) + '\n'
        if a[0] == 'invoke' and a[2] == 'set':
            path = a[1].replace('/Yard/', '', 1)
            if self.writ.get(path) == 'control:StringWritable':
                self.e.sets(path, a[3] if len(a) > 3 else '')
            elif a[3] in ('true', 'false'):
                self.e.set(path, a[3] == 'true')
            else:
                self.e.set(path, float(a[3]))
            return 0, ''
        return 1, 'fake station: %s not emulated' % a[:2]


def verbs(names):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import ytest
    import tests_s45
    for n in names:
        fs = FakeStation()
        ytest.web = fs.web
        ytest.time = fs
        tests_s45.time = fs
        ytest.OUT = fs.out
        print('verb %s against the emulator (virtual wall clock; results in %s)' % (n, fs.out))
        ok = tests_s45.VERBS[n]()
        check('station verb %s ran to its end and passed in the emulator' % n, ok,
              'see %s/results-%s.txt' % (fs.out, n.upper()))
        fs.e.close()


def main():
    if sys.argv[1:2] == ['verbs']:
        verbs(sys.argv[2:] or ['t12', 't13', 't14', 't15', 't16'])
        bad = [n for n, ok in RESULTS if not ok]
        print('\nscen_s45 verbs: %d run, %d failed (offline, not a station pass)' % (len(RESULTS), len(bad)))
        return 1 if bad else 0
    names = sys.argv[1:] or ['t12', 't13', 't14', 't15', 't16']
    for n in names:
        globals()[n]()
    bad = [n for n, ok in RESULTS if not ok]
    print('\nscen_s45: %d checks, %d failed%s (offline in the emulator, not a station pass)' % (
        len(RESULTS), len(bad), (': ' + '; '.join(bad)) if bad else ''))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
