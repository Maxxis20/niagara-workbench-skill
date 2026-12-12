#!/usr/bin/env python3
"""scenarios.py - dry runs of the stage A tests 1-8 and the stage B tests 9-16 in the OFFLINE emulator (emu.py). Not the station tests
(tests.py), not a pass: they show whether the logic does roughly what the tests expect, before station time.
Each scenario starts a fresh emulator (every Program from init, model time 0, TF 1) and prints what it saw.

  python3 offline/emu.py build && python3 offline/scenarios.py [s1 .. s16]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import emu  # noqa: E402

CH = ('CH01', 'CH02', 'CH03')


def E():
    """A fresh emulator at stage A's bench: CH01..CH03 at class 2 (chargers.json bench.class; tests.py base does the
    same), everything of stage B at its generated default (Bldg_Mode 0, prices from the bridge: none -> EV at once)."""
    e = emu.Emu()
    for c in CH:
        e.set('%s/Class' % c, 2.0)
    return e


def f(d, k):
    return float(d[k].split()[0])


def line(d, extra=()):
    keys = ['Clock/Model_S'] + ['%s/Offer_Out' % c for c in CH] + ['%s/State' % c for c in CH] + \
        ['Status/A_L1', 'Model/Main_True_L1', 'Model/Main_True_L2', 'Model/Main_True_L3'] + list(extra)
    return '  '.join('%s=%s' % (k.split('/')[-1] if k.startswith('Clock') else k.replace('/Offer_Out', '.of')
                                .replace('/State', '.st').replace('Model/Main_True_', 'M').replace('Status/', ''),
                                d[k]) for k in keys)


def start(e, cars=CH, settle=40, step=0):
    e.run(settle)
    for c in cars:
        e.set('Test/%s_Plug' % c, True)
        e.run(0.5)
    if step:
        e.run(step)
    return e.snap()


def s1():
    e = E()
    e.run(40)
    e.set('Test/CH01_Plug', True)
    t0 = f(e.snap(), 'Clock/Model_S')
    t16 = None
    for _ in range(240):
        e.run(0.5)
        d = e.snap()
        if t16 is None and f(d, 'CH01/I1') >= 15.5:
            t16 = f(d, 'Clock/Model_S') - t0
    print('s1 trail %s; 16 A (I1 >= 15.5) after %s s (limit 90)' % (d['CH01/State_Trail'], t16))
    e.run(300)
    d = e.snap()
    e.set('Test/CH01_Plug', False)
    e.run(3)
    d = e.snap()
    print('s1 unplug: sessions %s log "%s"; model session Wh %s, Last_Wh %s, Last_Est_Wh %s' % (
        d['CH01/Sessions'], d['CH01/Log'], d['Model/CH01_Sess_Wh'], d['CH01/Last_Wh'], d['CH01/Last_Est_Wh']))
    e.close()


def s2():
    e = E()
    e.set('Test/Arm', True)
    d = start(e)
    t0 = f(d, 'Clock/Model_S')
    for _ in range(14):
        e.run(5)
        d = e.snap()
        print('s2 +%3.0f %s' % (f(d, 'Clock/Model_S') - t0, line(d, ['Model/EV_True_L1'])))
    print('s2 monitor Max_Over %s Max_Main %s' % (d['Test/Max_Over'], d['Test/Max_Main']))
    e.close()


def three_at_13(e):
    d = start(e, step=90)
    return d


def s3():
    e = E()
    three_at_13(e)
    e.set('Test/Arm', True)
    e.set('Test/Bldg_Step_A', 30.0)
    for i in range(30):
        e.run(1)
        d = e.snap()
        if i < 15 or i % 5 == 0:
            print('s3 +%2d %s' % (i + 1, line(d)))
    e.run(90)
    d = e.snap()
    print('s3 Last_Over_S %s (tol %s A) Max_Main %s Rev %s' % (d['Test/Last_Over_S'], d['Test/Tol_A'], d['Test/Max_Main'],
                                                            [d['Test/%s_Rev' % c] for c in CH]))
    print('s3 log: %s' % d['Status/LM_Log'][:300])
    e.close()


def s4(minutes=95, tf=10):
    e = E()
    three_at_13(e)
    e.set('Test/Bldg_A', 135.0)
    e.run(15)
    d = e.snap()
    print('s4 after the step: %s' % line(d))
    e.set('Test/Arm', True)
    e.set('Clock/TF', tf)
    for k in range(minutes // 5):
        e.run(300)
        d = e.snap()
        print('s4 %3d min %s cm %s' % ((k + 1) * 5, line(d), [d['%s/Charged_Min' % c] for c in CH]))
    print('s4 charged s %s, dWh %s, pauses %s, min pause %s s' % (
        [d['Test/%s_Chg_S' % c] for c in CH], [d['Test/%s_dWh' % c] for c in CH], [d['Test/%s_nP' % c] for c in CH],
        [d['Test/%s_MinP' % c] for c in CH]))
    e.close()


def s5():
    e = E()
    # strategy EDF: departures CH01 +6 h, CH02 +2 h, CH03 +4 h; plug order 01, 02, 03
    e.set('Set/Strategy', 1.0)
    for c, h in (('CH01', 6), ('CH02', 2), ('CH03', 4)):
        e.set('%s/Departure_h' % c, h)
    three_at_13(e)
    e.set('Test/Bldg_A', 140.0)
    e.run(10)
    d = e.snap()
    print('s5 EDF, A 10: %s' % line(d))
    e.close()
    e = E()
    e.run(40)
    for c in ('CH03', 'CH01', 'CH02'):
        e.set('Test/%s_Plug' % c, True)
        e.run(2)
    e.run(90)
    e.set('Test/Bldg_A', 140.0)
    e.run(10)
    d = e.snap()
    print('s5 first-come (plug order 03, 01, 02), A 10: %s' % line(d))
    e.close()
    e = E()
    e.set('CH01/Class', 1.0)
    three_at_13(e)
    e.set('Test/Arm', True)
    e.set('Test/Bldg_A', 135.0)
    e.set('Clock/TF', 10)
    for k in range(4):
        e.run(300)
        d = e.snap()
        print('s5 class 1 on CH01, A 15, %d min: %s' % ((k + 1) * 5, line(d)))
    e.set('Test/Bldg_A', 140.0)
    e.run(60)
    d = e.snap()
    print('s5 A 10: %s  Viol_Class %s' % (line(d), d['Test/Viol_Class']))
    e.close()


def s6():
    e = E()
    for c in CH:
        e.set('Test/%s_Phases' % c, 1.0)
    e.set('Test/Arm', True)
    d = start(e, step=120)
    print('s6 three 1-phase cars, A 40: %s phases %s imb %s' % (line(d), [d['%s/Session_Phases' % c] for c in CH], d['Status/Imb_A']))
    e.set('Test/Bldg_A', 130.0)
    e.set('Test/Skew_Pct', 10.0)
    e.run(60)
    d = e.snap()
    print('s6 skew 10 %%, 130 A: %s A_L1..3 %s %s %s imb %s Max_Over %s' % (
        line(d), d['Status/A_L1'], d['Status/A_L2'], d['Status/A_L3'], d['Status/Imb_A'], d['Test/Max_Over']))
    e.set('Test/Bldg_A', 110.0)
    e.set('Test/Skew_Pct', 0.0)
    e.set('Test/CH03_Plug', False)
    e.run(90)
    d = e.snap()
    print('s6 CH03 out, 110 A: %s imb %s Max_Imb %s alarm %s' % (line(d), d['Status/Imb_A'], d['Test/Max_Imb'], d['Alarms/Alm_Imbalance']))
    for c in CH:
        e.set('Test/%s_Plug' % c, False)
    e.run(5)
    for c in ('CH01', 'CH02'):
        e.set('Test/%s_CarMax' % c, 6.0)
    e.set('Test/CH02_Car_Ph', 3.0)                  # CH02 (L2L3L1): its phase 3 is grid L1
    e.set('Test/CH01_Plug', True)
    e.set('Test/CH02_Plug', True)
    e.run(60)
    d = e.snap()
    print('s6 two 6 A cars on L1: %s phases %s imb %s act %s' % (line(d), [d['%s/Session_Phases' % c] for c in CH],
                                                               d['Status/Imb_A'], d['Status/Imb_Act']))
    e.set('Set/Imb_Limit', 10.0)
    for k in range(5):
        e.run(3)
        d = e.snap()
        print('s6 limit 10 +%d: %s imb %s act %s alarm %s' % ((k + 1) * 3, line(d), d['Status/Imb_A'], d['Status/Imb_Act'],
                                                             d['Alarms/Alm_Imbalance']))
    e.set('Set/Imb_Limit', 20.0)
    for k in range(4):
        e.run(60)
        d = e.snap()
        print('s6 limit 20 again +%d s: %s alarm %s' % ((k + 1) * 60, line(d), d['Alarms/Alm_Imbalance']))
    e.close()


def s7():
    e = E()
    three_at_13(e)
    e.set('Test/Meter_Freeze', True)
    for k in range(8):
        e.run(1)
        d = e.snap()
        print('s7 frozen +%d: static %s alarm %s %s' % (k + 1, d['Status/Static'], d['Alarms/Alm_Meter'], line(d)))
    e.run(20)
    e.set('Test/Meter_Freeze', False)
    for k in range(10):
        e.run(5)
        d = e.snap()
        print('s7 good +%d: static %s %s' % ((k + 1) * 5, d['Status/Static'], line(d)))
    e.close()


def s8():
    e = E()
    three_at_13(e)
    e.set('Test/CH03_Cut', True)
    for k in range(14):
        e.run(1)
        d = e.snap()
        print('s8 cut +%d: lost %s res %s %s' % (k + 1, d['CH03/Comms_Lost'], d['Status/Reserve_L1'], line(d)))
    e.run(60)
    d = e.snap()
    print('s8 +74: res %s %s alarm %s' % (d['Status/Reserve_L1'], line(d), d['CH03/Alm_Comms']))
    e.close()


# ================================================================================================ stage B (s9..s16)
# Dry runs of tests 9-16 (tests_b.py) in the emulator: the same stage and stimulus, printed, NOT judged as a pass.
import json  # noqa: E402

SITE = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'site.json')))
ALL = ['CH%02d' % i for i in range(1, 13)]


def EB(i_set=225.0, mode=None, src=None):
    """A fresh emulator for a stage B scenario: the site's I_set (225 A) unless given, Bldg_Mode, Price_Src."""
    e = emu.Emu()
    e.set('Set/I_Set', i_set)
    if mode is not None:
        e.set('Test/Bldg_Mode', float(mode))
    if src is not None:
        e.set('Price/Price_Src', float(src))
    return e


def lineb(d, keys):
    return '  '.join('%s=%s' % (k.split('/')[-1], d.get(k)) for k in keys)


def pslots(d, prog, slots):
    return {s: d.get('%s.%s' % (prog, s)) for s in slots}


def s9():
    """T9: a weekday with 12 cars at warp 60 (site.json cars), the site's I_set 225 A, profile prices."""
    e = EB(mode=1, src=1)
    for c in SITE['cars']:
        i = c['id']
        if c['kwh'] > 0:
            e.set(i + '/Departure_h', c['dep_h'])
            e.set(i + '/Req_kWh', c['kwh'])
        e.set(i + '/Budget/PV_Mode', float(c['pv_mode']))
    e.set('Test/Arrivals', True)
    e.set('Test/Arm', True)
    e.run(5)
    e.set('Clock/TF', 60.0)
    for h in range(24):
        e.run(3600)
        d = e.snap()
        if h % 2 == 1:
            print('s9 %s charging %d %s' % (d['Clock/Time_Text'], sum(1 for c in ALL if d[c + '/State'] == '2.0'),
                                          lineb(d, ['Model/Main_True_L1', 'Status/A_L1', 'IO/Main_kW', 'ModelB/PV_kW',
                                                    'ModelB/EV_kW', 'Peak/N_Shed', 'Price/Signal_Text', 'Sched/N_At_Risk'])))
    d = e.snap()
    print('s9 monitor: Max_Main %s A (I_set 225), Max_Over %s, Over_S %s, Run_Max_S %s; peak log "%s"' % (
        d['Test/Max_Main'], d['Test/Max_Over'], d['Test/Over_S'], d['Test/Run_Max_S'], d['Peak/Peak_Log']))
    print('s9 scheduler log: %s' % d['Sched/Sched_Log'])
    lines = []
    for pg in (0, 1):
        e.set('Sched/Log_Page', float(pg))
        e.run(1)
        lines += [x for x in e.snap()['Sched/Log_Page_Text'].split(' | ') if x]
    for x in lines:
        print('s9 log: %s' % x)
    e.close()


def s10():
    """T10: CH05 alone, plug Mon 18:00, departure Tue 07:00; 22 kWh -> 02-04; 30 kWh -> 02, 03 full + 8 in 04: 71.4 c.
    Warp 60 to 01:55, warp 20 for the charging hours, warp 60 to the departure."""
    e = EB(i_set=150.0, src=1)
    e.set('Clock/Jump_To', 17.99)
    e.run(2)
    e.set('CH05/Departure_h', 31.0)
    e.set('CH05/Req_kWh', 22.0)
    e.run(40)
    e.set('Test/CH05_Plug', True)
    e.run(3)
    d = e.snap()
    print('s10 22 kWh at %s: plan "%s", Cap_Sched %s, Cap_Text %s, state %s' % (
        d['Clock/Time_Text'], d['CH05/Budget/Plan_Text'], d['CH05/Budget/Cap_Sched'], d['CH05/Budget/Cap_Text'], d['CH05/State']))
    e.set('Test/CH05_Plug', False)
    e.run(3)
    e.set('CH05/Req_kWh', 30.0)
    e.run(2)
    e.set('Test/CH05_Plug', True)
    e.run(3)
    d = e.snap()
    print('s10 30 kWh at %s: plan "%s"' % (d['Clock/Time_Text'], d['CH05/Budget/Plan_Text']))
    e.set('Clock/TF', 60.0)
    e.run(7 * 3600 + 55 * 60 - 20)
    e.set('Clock/TF', 20.0)
    for k in range(3):
        e.run(3600)
        d = e.snap()
        print('s10 %s offer %s Session_Wh %s Sess_Spot_c %s Cap_Text %s' % (
            d['Clock/Time_Text'], d['CH05/Offer_Out'], d['CH05/Session_Wh'], d['CH05/Budget/Sess_Spot_c'],
            d['CH05/Budget/Cap_Text']))
    e.set('Clock/TF', 60.0)
    e.run(2 * 3600 + 10 * 60)
    e.set('Clock/TF', 1.0)
    e.set('Test/CH05_Plug', False)
    e.run(3)
    d = e.snap()
    print('s10 log at %s: "%s"' % (d['Clock/Time_Text'], d['Sched/Log_Newest']))
    e.close()


def s11():
    """T11: 40 kWh in 3 h on CH06 (Mon 10:00 -> 13:00): at risk at once, charges at once."""
    e = EB(i_set=150.0, src=1)
    e.set('Clock/Jump_To', 10.0)
    e.run(2)
    e.set('CH06/Departure_h', 13.0)
    e.set('CH06/Req_kWh', 40.0)
    e.set('Test/CH06_Plug', True)
    for k in (1, 2, 5, 60, 120):
        e.run(k if k < 60 else 60)
        d = e.snap()
        print('s11 +%s: At_Risk %s Cap_Sched %s Plan "%s" state %s offer %s' % (
            k, d['CH06/Budget/At_Risk'], d['CH06/Budget/Cap_Sched'], d['CH06/Budget/Plan_Text'], d['CH06/State'],
            d['CH06/Offer_Out']))
    e.close()


def s12():
    """T12: limit 100 kW at warp 10; EV (CH11, class 3), hot water (forced on), heating, no PV; 85 kW, +30 kW at
    minute 10, back at minute 40; one clock hour from Mon 10:00."""
    e = EB(mode=2)
    e.set('Peak/Limit_kW', 100.0)
    e.set('Test/PV_kWp', 0.0)                         # no PV: the load is what the test says
    e.set('Test/Bldg_kW', 11.0)
    e.set('Test/Heat_Dem', True)
    e.emerg('Loads/HW1_Cmd', True)
    e.emerg('Loads/HW2_Cmd', True)
    e.set('Clock/Jump_To', 10.0)
    e.set('Test/CH11_Plug', True)
    e.run(2)
    e.set('Clock/TF', 10.0)
    keys = ['IO/Main_kW', 'Peak/E_kWh', 'Peak/Fc_kW', 'Peak/N_Shed', 'Peak/Ladder/S1_Text', 'Peak/Ladder/S3_Text',
            'Peak/Ladder/S4_Text', 'CH11/Offer_Out']
    for m in range(0, 66, 2):
        if m == 10:
            e.set('Test/Bldg_Step_kW', 30.0)
        if m == 40:
            e.set('Test/Bldg_Step_kW', 0.0)
        e.run(120)
        d = e.snap()
        print('s12 %s %s' % (d['Clock/Time_Text'], lineb(d, keys)))
    print('s12 E_Prev_kWh %s; peak log "%s"; Alm_Peak %s' % (d['Peak/E_Prev_kWh'], d['Peak/Peak_Log'], d['Alarms/Alm_Peak']))
    e.close()


def s13():
    """T13: interlock. Bench I_set 150 A, building 110 A, CH05 at 16 A; limit 70 kW: S2 shed, ladder exhausted ->
    alarm, safety loads on; then the fuse tight (building 143.5 A: 6.5 A left) and the limit 150 kW: the restores
    add no EV current."""
    e = EB(i_set=150.0)
    e.set('Test/CH05_Plug', True)
    e.run(120)
    d = e.snap()
    print('s13 start: %s' % lineb(d, ['CH05/Offer_Out', 'IO/Main_kW', 'Peak/Fc_kW', 'Peak/N_Shed']))
    e.set('Clock/TF', 5.0)
    e.set('Peak/Limit_kW', 70.0)
    for k in range(8):
        e.run(60)
        d = e.snap()
        print('s13 limit 70 +%d min: %s' % (k + 1, lineb(d, ['CH05/Offer_Out', 'CH05/Budget/Cap_Peak', 'IO/Main_kW',
                                                              'Peak/Fc_kW', 'Peak/N_Shed', 'Alarms/Alm_Peak'])))
    print('s13 safety loads: %s; peak log "%s"' % (
        [d['Loads/%s_Out' % x['id']] for x in SITE['never_shed']], d['Peak/Peak_Log']))
    e.set('Test/Bldg_A', 143.5)
    e.run(60)
    d = e.snap()
    print('s13 fuse tight: %s' % lineb(d, ['CH05/Offer_Out', 'Status/A_L1', 'CH05/Budget/Cap_Text']))
    e.set('Peak/Limit_kW', 150.0)
    mx = 0
    for k in range(16):
        e.run(30)
        d = e.snap()
        mx = max(mx, f(d, 'CH05/Offer_Out'))
        if k % 2 == 1:
            print('s13 limit 150 +%ds: %s' % ((k + 1) * 30, lineb(d, ['CH05/Offer_Out', 'CH05/Budget/Cap_Peak', 'Status/A_L1',
                                                                    'CH05/Budget/Cap_Text', 'Peak/N_Shed', 'Alarms/Alm_Peak'])))
    print('s13 highest offer after the restores %s A; Max main %s; peak log "%s"' % (mx, d['Model/Main_True_L1'], d['Peak/Peak_Log']))
    e.close()


def s14():
    """T14: PV surplus at clear-sky noon, building 30 kW (mode 2), hot water forced off, warp 5. CH07 surplus only:
    starts after 5 min; cloud 0.9: stops after 10 min; EV grid import against EV energy. Then CH08 blend."""
    e = EB(mode=2)
    e.set('Test/Bldg_kW', 30.0)
    e.emerg('Loads/HW1_Cmd', False)
    e.emerg('Loads/HW2_Cmd', False)
    e.set('Clock/Jump_To', 11.5)
    e.set('CH07/Budget/PV_Mode', 1.0)
    e.run(60)
    e.set('Clock/TF', 5.0)
    e.set('Test/Arm', True)
    e.set('Test/CH07_Plug', True)
    t0 = f(e.snap(), 'Clock/Model_S')
    on = None
    for k in range(60):
        e.run(30)
        d = e.snap()
        if on is None and f(d, 'CH07/Offer_Out') >= 6:
            on = f(d, 'Clock/Model_S') - t0
    print('s14 surplus only: charging from %s s after the plug (start 300 s); %s' % (on, lineb(d, [
        'CH07/Offer_Out', 'CH07/Budget/PV_State', 'PV/Surplus_kW', 'ModelB/PV_kW', 'IO/Main_kW', 'ModelB/EV_Imp_Wh', 'ModelB/EV_Wh'])))
    e.set('Test/Cloud', 0.9)
    t1 = f(e.snap(), 'Clock/Model_S')
    low = stop = None
    for k in range(50):
        e.run(15)
        d = e.snap()
        if low is None and f(d, 'CH07/Budget/PV_State') == 3:
            low = f(d, 'Clock/Model_S') - t1
        if stop is None and low is not None and f(d, 'CH07/Budget/PV_State') == 1:
            stop = f(d, 'Clock/Model_S') - t1
    print('s14 cloud 0.9: surplus low after %s s, stopped (back to waiting) after %s s (stop 600 s); %s' % (
        low, stop, lineb(d, ['CH07/Offer_Out', 'PV/Surplus_kW', 'ModelB/EV_Imp_Wh', 'ModelB/EV_Wh'])))
    print('s14 EV grid import %.1f %% of EV energy (limit 2 %%)' % (100 * f(d, 'ModelB/EV_Imp_Wh') / max(1, f(d, 'ModelB/EV_Wh'))))
    e.set('Test/CH07_Plug', False)
    e.set('Test/Cloud', 0.0)
    e.set('CH08/Budget/PV_Mode', 2.0)
    e.set('Test/CH08_Plug', True)
    e.run(600)
    d = e.snap()
    print('s14 blend, clear: %s' % lineb(d, ['CH08/Offer_Out', 'CH08/Budget/PV_State', 'CH08/Budget/Cap_PV', 'PV/Surplus_kW']))
    e.set('Test/Cloud', 0.9)
    e.run(900)
    d = e.snap()
    print('s14 blend, cloud 0.9 15 min: %s' % lineb(d, ['CH08/Offer_Out', 'CH08/Budget/PV_State', 'CH08/Budget/Cap_PV',
                                                         'PV/Surplus_kW', 'IO/Main_kW']))
    e.close()


def s15():
    """T15: prices not valid -> alarm, normal, EV at once; valid again -> the plan back. Tomorrow missing at 18:00.
    Then the bridge path with JSON strings written into Price/Json_* (no broker: the writables' fallbacks)."""
    e = EB(i_set=150.0, src=1)
    e.set('Clock/Jump_To', 18.0)
    e.run(70)
    e.set('CH05/Departure_h', 31.0)
    e.set('CH05/Req_kWh', 22.0)
    e.set('Test/CH05_Plug', True)
    e.run(5)
    keys = ['Price/Valid', 'Alarms/Alm_Price', 'Price/Signal_Text', 'CH05/Budget/Cap_Sched', 'CH05/Budget/Plan_Text',
            'CH05/Offer_Out', 'CH05/State']
    print('s15 planned: %s' % lineb(e.snap(), keys))
    e.set('Test/Price_Invalid', True)
    for k in (1, 3, 90):
        e.run(k)
        print('s15 invalid +%ds: %s' % (k, lineb(e.snap(), keys)))
    e.set('Test/Price_Invalid', False)
    for k in (1, 3, 30):
        e.run(k)
        print('s15 valid again +%ds: %s' % (k, lineb(e.snap(), keys)))
    e.set('Test/CH05_Plug', False)
    e.set('Clock/Jump_To', 17.95)
    e.set('Test/Tomorrow_Ok', False)
    e.run(2)
    e.set('Test/CH05_Plug', True)
    e.run(5)
    print('s15 17:57, tomorrow missing: %s' % lineb(e.snap(), keys + ['Alarms/Alm_Tomorrow', 'Price/Plan_Ok']))
    e.run(200)
    print('s15 18:00+, tomorrow missing: %s' % lineb(e.snap(), keys + ['Alarms/Alm_Tomorrow', 'Price/Plan_Ok']))
    e.close()
    # the bridge path
    e = EB(i_set=150.0, src=0)
    td = ','.join('%g' % x for x in SITE['price']['test_today'])
    tm = ','.join('%g' % x for x in SITE['price']['test_tomorrow'])
    area = SITE['mqtt']['area']
    e.sets('Price/Json_Today', '{"area":"%s","date":"2026-12-07","ok":1,"h":[%s],"rank":[]}' % (area, td))
    e.sets('Price/Json_Tomorrow', '{"area":"%s","date":"2026-12-08","ok":1,"h":[%s]}' % (area, tm))
    k = [1]

    def now(valid=1):
        k[0] += 1
        e.sets('Price/Json_Now', '{"area":"%s","valid":%d,"beat":%d,"hour":0,"now":4.1}' % (area, valid, k[0]))
    now()
    e.run(2)
    print('s15 bridge: %s' % lineb(e.snap(), ['Price/Valid', 'Price/Today_Ok', 'Price/Tomorrow_Ok', 'Price/Spot_Now_c',
                                              'Price/Price_Text']))
    for _ in range(7):
        e.run(10)                                     # the beat stands still
    print('s15 bridge, beat still for 70 s: %s' % lineb(e.snap(), ['Price/Valid', 'Price/Beat_Age_s', 'Price/Price_Text']))
    now()
    e.run(2)
    e.sets('Price/Json_Today', '{"area":"%s","date":"2026-12-07","ok":1,"h":[1,2,x]}' % area)
    e.run(2)
    print('s15 bridge, malformed today: %s' % lineb(e.snap(), ['Price/Valid', 'Price/Today_Ok', 'Price/Price_Text']))
    e.sets('Price/Json_Today', '{"area":"%s","date":"2026-12-07","ok":1,"h":[%s]}' % (area, td.replace('19.5', '4500')))
    now()
    e.run(2)
    print('s15 bridge, 4500 c/kWh in today: %s' % lineb(e.snap(), ['Price/Valid', 'Price/Today_Ok']))
    e.sets('Price/Json_Today', '{"area":"%s","date":"2026-12-07","ok":1,"h":[%s]}' % (area, td))
    now()
    e.run(2)
    e.set('Clock/Jump_To', 23.99)
    for _ in range(5):
        now()
        e.run(10)
    print('s15 bridge after the model midnight: %s' % lineb(e.snap(), ['Clock/Time_Text', 'Price/Valid', 'Price/Today_Ok',
                                                                      'Price/Tomorrow_Ok', 'Price/Spot_Now_c', 'Price/Price_Text']))
    e.close()


def s16():
    """T16: a day at warp 120 (profile, PV, no cars): an injected wrap on HVAC (replacement entered first), a swap of
    LIGHT (not booked, alarm; then the replacement), the day's balance."""
    e = EB(mode=1, src=1)
    mtr = [m['id'] for m in SITE['meters']]
    mx = {m['id']: m['max_wh'] for m in SITE['meters']}
    e.set('Clock/TF', 120.0)
    e.run(6 * 3600 - 300)
    d = e.snap()
    reg = f(d, 'Meters/HVAC_Reg')
    e.set('Meters/HVAC_Repl_Old', reg)
    e.set('Meters/HVAC_Repl_New', mx['HVAC'] - 3000)
    e.fire('Meters/HVAC_Repl_Apply')
    e.run(12)
    e.set('Test/Reg_Set_Meter', float(mtr.index('HVAC') + 1))
    e.set('Test/Reg_Set_Wh', mx['HVAC'] - 3000)
    e.set('Test/Reg_Set', True)
    e.run(24)
    e.set('Test/Reg_Set', False)
    d = e.snap()
    print('s16 %s HVAC: reg %s (was %s), alarm %s, log "%s"' % (d['Clock/Time_Text'], d['Meters/HVAC_Reg'], reg,
                                                                 d['Meters/HVAC_Alm'], d['Meters/Meter_Log']))
    e.run(3600 * 2)
    d = e.snap()
    print('s16 %s HVAC reg %s; previous hour booked %s Wh, model %s Wh; flag prev %s' % (
        d['Clock/Time_Text'], d['Meters/HVAC_Reg'], d['Meters/Metering.ph_HVAC'], d['ModelB/SiteModel.tp_HVAC'],
        d['Meters/Metering.fp_HVAC']))
    e.run(5 * 3600)
    d = e.snap()
    tot0 = f(d, 'Meters/Metering.tot_LIGHT')
    e.set('Test/Reg_Set_Meter', float(mtr.index('LIGHT') + 1))
    e.set('Test/Reg_Set_Wh', 1000.0)
    e.set('Test/Reg_Set', True)
    e.run(600)
    e.set('Test/Reg_Set', False)
    d = e.snap()
    print('s16 %s LIGHT swapped: alarm %s, flag %s, hour Wh %s, total %s -> %s, log "%s"' % (
        d['Clock/Time_Text'], d['Meters/LIGHT_Alm'], d['Meters/Metering.fl_LIGHT'], d['Meters/Metering.hr_LIGHT'], tot0,
        d['Meters/Metering.tot_LIGHT'], d['Meters/Meter_Log'][-160:]))
    e.set('Meters/LIGHT_Repl_Old', f(d, 'ModelB/Reg_Old_Final'))
    e.set('Meters/LIGHT_Repl_New', 1000.0)
    e.fire('Meters/LIGHT_Repl_Apply')
    e.run(24)
    d = e.snap()
    print('s16 replacement applied: alarm %s, total %s, log "%s"' % (d['Meters/LIGHT_Alm'], d['Meters/Metering.tot_LIGHT'],
                                                                   d['Meters/Meter_Log'][-120:]))
    e.run(24 * 3600 - f(d, 'Clock/Week_Hour') * 3600 + 120)
    d = e.snap()
    sub = sum(f(d, 'Meters/Metering.pd_' + m) for m in mtr if m not in ('MAIN_IMP', 'MAIN_EXP', 'PV'))
    unm = f(d, 'ModelB/SiteModel.tupd')
    cons = f(d, 'Meters/Metering.cpd')
    print('s16 %s previous day: sub-meters %.0f + unmetered (model) %.0f = %.0f Wh against consumption %.0f Wh: %.3f %%' % (
        d['Clock/Time_Text'], sub, unm, sub + unm, cons, 100 * (sub + unm - cons) / cons))
    for m in mtr:
        print('s16   %-8s booked %s Wh, model %s Wh' % (m, d['Meters/Metering.pd_' + m], d['ModelB/SiteModel.tpd_' + m]))
    print('s16 KPI: %s' % lineb(d, ['KPI/Self_Cons_Pct', 'KPI/Self_Suff_Pct', 'KPI/Month_Peak_kWh', 'KPI/Month_Peak_Time',
                                    'KPI/Top3', 'KPI/Cost_Today_EUR', 'KPI/CO2_Today_kg']))
    e.close()


if __name__ == '__main__':
    names = sys.argv[1:] or ['s1', 's2', 's3', 's4', 's5', 's6', 's7', 's8', 's9', 's10', 's11', 's12', 's13', 's14', 's15', 's16']
    for n in names:
        globals()[n]()
