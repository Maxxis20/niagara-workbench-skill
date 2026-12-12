#!/usr/bin/env python3
"""scen_outlet.py - OFFLINE dry runs of tests 1-6 (the OUTLET type, group limit, billing) in the emulator. Not the
station: results are "seen offline". python3 offline/scen_outlet.py [t1 t2 ...]"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from emu import Emu

MON_DOY = 355          # Mon 21 Dec 2026
RES = []


def chk(name, ok, seen):
    RES.append((name, ok))
    print('  [%s] %s: %s' % ('PASS' if ok else 'FAIL', name, seen))


def jump(e, doy, h):
    e.set('Clock/Jump_To', -1); e.run(1)
    e.set('Clock/Jump_To', (doy - 1) * 24 + h); e.run(1)


def edges(e, path, until_h, step=30):
    """Run until the clock reaches until_h (same day); return [(hour, value)] at every change of `path`."""
    out, last = [], None
    while True:
        s = e.snap(); h = float(s['Clock/Hour'])
        v = s[path]
        if v != last:
            out.append((round(h, 3), v)); last = v
        if h >= until_h:
            return out
        e.run(step)


def hm(h):
    return '%02d:%02d' % (int(h), round(h % 1 * 60))


def t1():
    print('t1: departure 07:00 at +2, -7, -25 -> on 06:30, 06:00, 05:00, off 07:15; +6 none')
    for t, on in ((2, 6.5), (-7, 6.0), (-25, 5.0), (6, None)):
        e = Emu(); e.set('Wx/Tout_Set', t); jump(e, MON_DOY, 3.0)
        ed = edges(e, 'Outlets/P01/Heat_Out', 7.5, 30)
        ons = [h for h, v in ed if v == 'true']; offs = [h for h, v in ed[1:] if v == 'false']
        if on is None:
            chk('T=%+d no heating' % t, not ons, ed)
        else:
            chk('T=%+d on at %s' % (t, hm(on)), ons and abs(ons[0] - on) * 60 <= 1, [hm(h) for h in ons])
            chk('T=%+d off at 07:15' % t, offs and abs(offs[0] - 7.25) * 60 <= 1, [hm(h) for h in offs])
        e.close()


def t2():
    print('t2: one-off 05:40 at -7 -> on 04:40, weekday 07:00 ignored once; next day back to 07:00')
    e = Emu(); e.set('Wx/Tout_Set', -7); jump(e, MON_DOY, 2.0); e.set('Outlets/P01/One_Off', 5 + 40 / 60.0); e.run(2)
    ed = edges(e, 'Outlets/P01/Heat_Out', 8.0, 30)
    ons = [h for h, v in ed if v == 'true']; offs = [h for h, v in ed[1:] if v == 'false']
    chk('on at 04:40', ons and abs(ons[0] - (4 + 40 / 60)) * 60 <= 1, [hm(h) for h in ons])
    chk('off at 05:55, no 06:00 start', offs and abs(offs[0] - (5 + 55 / 60)) * 60 <= 1 and len(ons) == 1, [hm(h) for h in offs])
    s = e.snap(); chk('one-off consumed', s['Outlets/P01/One_Off_Pending'] == 'false', s['Outlets/P01/One_Off_Pending'])
    e.run(20 * 3600)     # next day 04:00
    ed = edges(e, 'Outlets/P01/Heat_Out', 7.5, 30)
    ons = [h for h, v in ed if v == 'true']
    chk('next day on at 06:00 again', ons and abs(ons[0] - 6.0) * 60 <= 1, [hm(h) for h in ons])
    e.close()


def t3():
    print('t3: forced on (Manual_On) -> off after 3 h +-1 min, note')
    e = Emu(); e.set('Wx/Tout_Set', -7); jump(e, MON_DOY, 9.0); e.set('Outlets/P01/Manual_On', True); e.run(2)
    s = e.snap(); chk('on at once', s['Outlets/P01/Heat_Out'] == 'true', s['Outlets/P01/State_Text'])
    ed = edges(e, 'Outlets/P01/Heat_Out', 12.5, 10)
    offs = [h for h, v in ed if v == 'false']
    chk('off after 3 h', offs and abs(offs[0] - 12.0) * 60 <= 1, [hm(h) for h in offs])
    s = e.snap(); chk('note', 'max on-time' in s['Outlets/P01/Note'] and s['Outlets/P01/Max_Note'] == 'true', s['Outlets/P01/Note'])
    e.close()


def t4():
    print('t4: no load -> note within 70 s, share freed; overload -> off within 6 s, latched until reset')
    e = Emu(); e.set('Wx/Tout_Set', -7); jump(e, MON_DOY, 9.0)
    e.set('OutletSim/Plug_P01', True); e.set('Outlets/P01/Manual_On', True); e.run(5)
    s = e.snap(); chk('heating, current', s['Outlets/P01/Heat_Out'] == 'true' and float(s['Outlets/P01/I_A']) > 2, s['Outlets/P01/I_A'])
    e.set('OutletSim/Flt_P01', 1); t = 0
    while t < 120:
        e.run(1); t += 1; s = e.snap()
        if s['Outlets/P01/NoLoad_Note'] == 'true':
            break
    chk('no-load note within 70 s', t <= 70, '%d s, kW plan %s, state %s' % (t, s['Outlets/P01/Kw_Plan'], s['Outlets/P01/State_Text']))
    chk('share freed (planned 0 kW)', float(s['Outlets/P01/Kw_Plan']) == 0, s['Outlets/P01/Kw_Plan'])
    e.set('OutletSim/Flt_P01', 0); e.run(3); s = e.snap()
    chk('note clears with load', s['Outlets/P01/NoLoad_Note'] == 'false', s['Outlets/P01/NoLoad_Note'])
    e.set('OutletSim/Flt_P01', 2); t = 0
    while t < 20:
        e.run(0.5); t += 0.5; s = e.snap()
        if s['Outlets/P01/Heat_Out'] == 'false':
            break
    chk('overload off within 6 s', t <= 6, '%.1f s, alarm %s' % (t, s['Outlets/P01/Ovl_Alm']))
    e.set('OutletSim/Flt_P01', 0); e.run(30); s = e.snap()
    chk('stays off without reset', s['Outlets/P01/Heat_Out'] == 'false' and s['Outlets/P01/Ovl_Alm'] == 'true', s['Outlets/P01/State_Text'])
    e.set('Outlets/P01/Reset', True); e.run(2); e.set('Outlets/P01/Reset', False); e.run(2); s = e.snap()
    chk('reset -> on again', s['Outlets/P01/Heat_Out'] == 'true' and s['Outlets/P01/Ovl_Alm'] == 'false', s['Outlets/P01/State_Text'])
    e.close()


def t5():
    print('t5: 24 plugged, dep 07:00, -25 degC, limit 18 kW')
    e = Emu(); e.set('Wx/Tout_Set', -25); jump(e, MON_DOY, 4.5)
    for i in range(1, 25):
        p = 'P%02d' % i
        e.set('Outlets/%s/Dep_Mon' % p, 7.0); e.set('OutletSim/Plug_' + p, True)
    e.set('OutletSim/Arm', True); e.run(2)
    maxst = 0
    while True:
        e.run(5); s = e.snap(); maxst = max(maxst, float(s['Outlets/Group/Starts_10s']))
        if float(s['Clock/Hour']) >= 7.0:
            break
    heated = [float(s['Outlets/P%02d/Heated_S' % i]) for i in range(1, 25)]
    chk('over limit never > 10 s', float(s['OutletSim/Max_Over_S']) <= 10, 'max over %s s, max kW %s' % (s['OutletSim/Max_Over_S'], s['OutletSim/Max_kW']))
    chk('<= 2 starts per 10 s', maxst <= 2, maxst)
    chk('every place heated >= 60 min by 07:00', min(heated) >= 3600, 'min %.0f s, max %.0f s' % (min(heated), max(heated)))
    chk('rotations logged', float(s['Outlets/Group/Rotations']) > 0, s['Outlets/Group/Rotations'] + ' ' + s['Outlets/Group/Log'])
    e.close()


def t6():
    print('t6: billing: P01 (current), P13 (energy), P19 (none) heated daily for a month; kWh vs model within 2 %; rollover')
    e = Emu(); e.set('Wx/Tout_Set', -15); jump(e, 335 - 2, 0.0)     # 29 Nov 00:00 (doy 333)
    for p in ('P01', 'P13', 'P19'):
        e.set('OutletSim/Plug_' + p, True)
    e.run(2 * 86400 + 60)       # into December: rollover
    s = e.snap()
    nov = {p: s['Outlets/%s/E_Last' % p] for p in ('P01', 'P13', 'P19')}
    chk('rollover: November in E_Last, December restarts', all(float(v) > 0 for v in nov.values()) and all(float(s['Outlets/%s/E_Month' % p]) < 0.1 for p in ('P01', 'P13', 'P19')), (nov, s['Clock/Text']))
    t0 = {p: float(s['OutletSim/True_kWh_' + p]) for p in ('P01', 'P13', 'P19')}
    b0 = {p: float(s['Outlets/%s/E_Month' % p]) for p in ('P01', 'P13', 'P19')}
    e.run(28 * 86400); s = e.snap()
    for p in ('P01', 'P13', 'P19'):
        tru = float(s['OutletSim/True_kWh_' + p]) - t0[p]; bil = float(s['Outlets/%s/E_Month' % p]) - b0[p]
        lim = 0.02 if p != 'P19' else 0.10
        chk('%s billed %.3f vs model %.3f kWh (within %d %%)' % (p, bil, tru, lim * 100), tru > 0 and abs(bil - tru) <= lim * tru, s['Outlets/%s/Estimated' % p])
    e.close()


if __name__ == '__main__':
    todo = sys.argv[1:] or ['t1', 't2', 't3', 't4', 't5', 't6']
    for t in todo:
        globals()[t]()
    print('%d of %d checks passed (offline, not the station)' % (sum(1 for _, ok in RES if ok), len(RES)))
