#!/usr/bin/env python3
"""tests_s3.py - part S3 of the housing yard on the RUNNING station: snow melting, lighting, garage (the full
prompt, TESTS 7-11), built on ytest.py. Run on the station: results-T7..T11.txt (dry runs of the same steps
in the emulator: offline/scen_s3.py).

  tests_s3.py t7    snow truth table per zone (cold+dry, cold+wet with after-run, warm+wet, very cold)  TF 60  ~11 min
  tests_s3.py t8    ground sensor fault -> fallback and alarm; moisture sensor fault          TF 10 / 60      ~6 min
  tests_s3.py t9    lighting: astro check, yard dim, stair hold, lamp fault, darker wins, lux stuck dark,
                    30 days at the check position (clock jumps to the evening and morning windows)  TF 10..120 ~75 min
  tests_s3.py t10   garage CO 35 / 55 / 35 / 80 / 45 / 26 / 20 ppm, zone 2 untouched, hysteresis, minimum time TF 10 ~8 min
  tests_s3.py t11   garage NO2 sensor fault (status, then range) -> stage 2, alarm, steady lamp      TF 10  ~8 min

Timing is judged on values LATCHED IN THE STATION, not on outside read times: one web call over the slow link is
2-8 s real (x TF in model s), more than many limits of the full prompt, TESTS. Every control Program records the model second
(Clock/Model_S) of its own edges (On_Edge_S, Fault_Edge_S, Stg_Edge_S, Dark_Edge_S, Hold_End_S ...) and every model
Program the model second of the stimulus it applied (SnowSim/<z>_Fault_S, GarageSim/<z>_CO_Set_S ...), or the
cause edge is latched by the controller itself (Wet_Edge_S, Low_Edge_S, High_Start_S, Trig_Off_S). A check is
effect edge - cause edge against the limit, with a margin of two Program ticks (0.1 s real x TF each) for the
Programs ticking out of phase; the reads only have to come after the event. Light edges as hours of the day
(On_Edge_H, Off_Edge_H, Chg_H) are cleared by a clock jump. A time factor is then chosen for bench time only:
10 for what lasts minutes, 60 to 120 for hours (the clock's cap in _common.java is 120). Test 9's 30 days use clock
jumps (two windows per day) instead of a higher time factor.
Every verb makes its own stage from `base`, puts its own slow states back at the end (snow zones at IDLE after any
after-run, gas at the outdoor level and stage 0, faults cleared) and then `base` reads everything back.
Dry run of THESE verbs in the emulator with a modelled read gap: offline/scen_s3.py.
"""
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ytest import *  # noqa: E402,F401,F403
from ytest import BASE, SETTLE, N, B, snap, setv, until, M, Result, run_test, stage_base, set_tf, say  # noqa: E402,F811
import make_light  # noqa: E402
import make_garage  # noqa: E402
import make_snow  # noqa: E402

Z = make_snow.cfg()
LIGHTS = json.load(open(os.path.join(HERE, 'lights.json')))
SNOW = [z['id'] for z in Z['snow']]
GAR = [z['id'] for z in Z['garage']]
GROUPS = LIGHTS['groups']
SITE = LIGHTS['site']

# ------------------------------------------------------------------------------------------------ base values
for k, v in (('Wx/Tout_Set', -5.0), ('Wx/Snow_Mmh', 0.0), ('Wx/Precip', 0.0), ('Wx/Cloud', 0.0), ('Wx/Lux_Add', 0.0),
             ('Wx/Lux_Fault', False)):
    BASE.setdefault(k, v)
BASE['SnowSim/Reset'] = False
for key, name, u, lo, hi in make_snow.SET:
    BASE['Snow/Set/' + name] = float(Z['snow_set'][key])
for z in SNOW:
    BASE.update({'SnowSim/%s_Slab_Fault' % z: False, 'SnowSim/%s_Wet_Fault' % z: False,
                 'Snow/%s/Hold_Enable' % z: False, 'Snow/%s/Enable' % z: True})
for name, v, u, lo, hi in make_light.SET:
    BASE['Light/Set/' + name] = v
for g in GROUPS:
    BASE.update({'Light/%s/Hand_On' % g['id']: False, 'Light/%s/Hand_Off' % g['id']: False,
                 'LightSim/%s_Lamp_Fault' % g['id']: False})
    if g['kind'] in ('yard', 'stair'):
        BASE['LightSim/%s_PIR' % g['id']] = False
    if g['kind'] == 'stair':
        BASE['LightSim/%s_Button' % g['id']] = False
for name, key, u, lo, hi in make_garage.SET:
    BASE['Garage/Set/' + name] = float(Z['garage_set'][key])
for z in GAR:
    BASE.update({'GarageSim/%s_Moves_h' % z: 0.0, 'GarageSim/%s_CO_Hold' % z: -1.0, 'GarageSim/%s_NO2_Hold' % z: -1.0,
                 'GarageSim/%s_CO_Add' % z: 0.0, 'GarageSim/%s_NO2_Add' % z: 0.0,
                 'GarageSim/%s_CO_Fault' % z: False, 'GarageSim/%s_NO2_Fault' % z: False})
SETTLE.append(('S3: no snow or garage sensor alarm', lambda d: not any(
    B(d, 'Snow/%s/Alm_Sensor' % z) for z in SNOW) and not any(B(d, 'Garage/%s/Alm_Sensor' % z) for z in GAR)))


# ------------------------------------------------------------------------------------------------ helpers
ML = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def last_sunday(month):
    last = sum(ML[:month])
    return last - (((last - 1 + 3) % 7) + 1) % 7


def utc_of(doy, hour):
    """The zone offset at a local time (the ModelClock's rule: +3 from the last Sunday of March 03:00 to the last
    Sunday of October 04:00, else +2)."""
    ds, de = last_sunday(3), last_sunday(10)
    dst = SITE['dst'] and (doy > ds or (doy == ds and hour >= 3)) and (doy < de or (doy == de and hour < 4))
    return SITE['zone_h'] + (1 if dst else 0)


def ref_sun(doy, lat=SITE['lat'], lon=SITE['lon']):
    """Reference sunrise / sunset (local h) by the NOAA general solar position equations (fractional year,
    Spencer's series for declination and the equation of time, zenith 90.833 deg): an independent formula, not
    the full prompt, LIGHTGROUP. Each event at its own zone offset."""
    out = []
    for ev in (-1, 1):
        hr = 12.0
        for _ in range(3):
            g = 2 * math.pi / 365 * (doy - 1 + (hr - 12) / 24)
            eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g)
                            - 0.040849 * math.sin(2 * g))
            dec = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
                   + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
            phi = math.radians(lat)
            c = math.cos(math.radians(90.833)) / (math.cos(phi) * math.cos(dec)) - math.tan(phi) * math.tan(dec)
            ha = math.degrees(math.acos(max(-1.0, min(1.0, c))))
            utc_min = 720 - 4 * (lon - ev * ha) - eqt         # east longitude positive
            hr = utc_min / 60.0 + utc_of(doy, hr)
        out.append(hr)
    return out[0], out[1]


def hhmm(h):
    m = int(round(h * 60)) % 1440
    return '%02d:%02d' % (m // 60, m % 60)


def tmin(text):
    hh, mm = text.strip().split(':')
    return int(hh) * 60 + int(mm)


def yh(d):
    return N(d, 'Clock/Year_H')


def L(d, k):
    """A latched value (model s / h / level; -1 = not yet)."""
    return N(d, k)


def tick(tf):
    """Model s of one Program tick (0.1 s real at TF >= 5, 0.5 s / TF below) plus one for the phase between Programs."""
    return 2 * max(0.5, 0.1 * tf) + 1.0


def xtick(tf):
    """Cross-Program delay bound (an edge in one Program against an edge it caused in another): up to 3 ticks on the
    station (seen 3.0 s at TF 10, 30 s at TF 120: lux -> group -> lamp), plus one; at a high TF the station's tick
    jitters (30 s and 43 s for the same pair at TF 120): at least half a second of real time."""
    return max(3 * max(0.5, 0.1 * tf) + 1.0, 0.5 * tf)


def jump_to(doy, hour):
    """Model clock to day of year `doy`, local `hour` (decimal): Jump_To -1 first, so the same value jumps again."""
    h = (doy - 1) * 24 + hour
    setv('Clock/Jump_To', -1.0)
    time.sleep(0.6)
    setv('Clock/Jump_To', h)
    ok, _, _, d = until(lambda x: 0 <= yh(x) - h < 0.02 + N(x, 'Clock/TF') * 20 / 3600.0, 40, 0.5)
    if not ok:
        raise RuntimeError('stage: the clock did not jump to %.3f h (Year_H %s)' % (h, d.get('Clock/Year_H')))
    return d


def run_to(h_year, tf, every=1.0):
    """Reads until Clock/Year_H >= h_year. Returns the last read."""
    end = time.time() + max(0.0, (h_year - yh(snap())) * 3600.0 / tf) + 120
    while True:
        d = snap()
        if yh(d) >= h_year:
            return d
        if time.time() > end:
            raise RuntimeError('model clock did not reach %.3f h (Year_H %s)' % (h_year, d['Clock/Year_H']))
        time.sleep(every)


def hold_model(cond, secs, tf, every=1.0):
    """cond(read) true in every read for `secs` model s: (ok, reads, last or failing read)."""
    d = snap()
    m0, n = M(d), 0
    end = time.time() + secs / tf + 120
    while True:
        n += 1
        if not cond(d):
            return False, n, d
        if M(d) - m0 >= secs:
            return True, n, d
        if time.time() > end:
            return False, n, d
        time.sleep(every)
        d = snap()


def wait_for(cond, model_s, tf, every=0.5):
    """Reads until cond(read) or `model_s` model seconds: (ok, read)."""
    d = snap()
    m0 = M(d)
    end = time.time() + model_s / tf + 120
    while True:
        if cond(d):
            return True, d
        if M(d) - m0 > model_s or time.time() > end:
            return False, d
        time.sleep(every)
        d = snap()


def mark():
    """The model second of a read: a latched edge newer than this belongs to what follows."""
    return M(snap())


def pulse(path, seconds=1.5):
    setv(path, True)
    time.sleep(seconds)
    setv(path, False)


def dly(d, eff, cause):
    return L(d, eff) - L(d, cause)


# ------------------------------------------------------------------------------------------------ snow
def snow_off(d):
    return all(N(d, 'Snow/%s/Out_Pct' % z) == 0 and N(d, 'Snow/%s/Power_kW' % z) == 0 for z in SNOW)


def snow_case(tout, precip, mmh):
    """A case: dry, the outdoor temperature, the slab model reset to it, THEN the precipitation (a reset while it
    snows would dry the surface for a moment and start an after-run)."""
    setv('Wx/Precip', 0)
    setv('Wx/Tout_Set', tout)
    pulse('SnowSim/Reset', 2.0)
    setv('Wx/Snow_Mmh', mmh)
    setv('Wx/Precip', precip)


def snow_rest(tf_after=1.0):
    """Dry at -5 C, slab reset, and wait (TF 60) until both zones are IDLE: an after-run left by a melt ends."""
    set_tf(60)
    snow_case(-5.0, 0, 0.0)
    ok, d = wait_for(lambda x: all(N(x, 'Snow/%s/State' % z) == 0 for z in SNOW), 4 * 3600, 60, 1.0)
    set_tf(tf_after)
    if not ok:
        raise RuntimeError('snow zones not idle: %s' % {z: d['Snow/%s/State_Text' % z] for z in SNOW})


def t7():
    """Snow truth table, both zones, TF 60. Delays and the after-run from the latched edges."""
    keys = ['Wx/Tout_Set', 'Wx/Precip', 'Wx/Snow_Mmh'] + ['%s/%s' % (a, b) for z in SNOW for a, b in (
        ('Snow/' + z, 'State'), ('Snow/' + z, 'Out_Pct'), ('Snow/' + z, 'Power_kW'), ('Snow/' + z, 'Slab_T'),
        ('Snow/' + z, 'Wet'), ('Snow/' + z, 'On_Edge_S'), ('Snow/' + z, 'Aft_Last_Min'), ('SnowSim', z + '_Snow_mm'),
        ('SnowSim', z + '_Water_mm'))]
    r = Result('T7', 'snow melting truth table per zone', 'the full prompt, TESTS (7): cold+dry off; cold+wet (-5, 2 mm/h for '
               '1 h) on, clear within 2 h of the snow stopping, after-run 60 min, off; warm+wet (+5, rain) off; '
               'very cold (-18, snow) off; each held 30 min', keys)
    tk = tick(60)

    def body(r):
        stage_base(r)
        snow_rest(60)
        r.note('TF 60; hold option off in both zones (base); both zones IDLE; slab model reset per case')
        # A: cold + dry
        snow_case(-5.0, 0, 0.0)
        ok, n, d = hold_model(lambda x: snow_off(x) and all(N(x, 'Snow/%s/State' % z) == 0 for z in SNOW), 1800, 60)
        r.check('A cold+dry: off', '-5 C, no precipitation, 30 model min', 'every read: Out_Pct 0, Power_kW 0, '
                'State 0 (IDLE) in both zones', ok, '%d reads; last %s' % (n, {z: d['Snow/%s/State_Text' % z] for z in SNOW}))
        # B: cold + wet
        m0 = mark()
        snow_case(-5.0, 1, 2.0)
        ok, d = wait_for(lambda x: all(L(x, 'Snow/%s/On_Edge_S' % z) > m0 for z in SNOW), 900, 60)
        for z in SNOW:
            dl = dly(d, 'Snow/%s/On_Edge_S' % z, 'Snow/%s/Wet_Edge_S' % z)
            r.check('B %s cold+wet: on' % z, '-5 C, snow 2 mm/h', 'heating on (latched On_Edge_S) within 5 model min of '
                    'the surface going wet (Wet_Edge_S)', ok and L(d, 'Snow/%s/Wet_Edge_S' % z) > m0 and 0 <= dl <= 300,
                    'on %.0f model s after wet; %s' % (dl, d['Snow/%s/State_Text' % z]))
        w0 = min(L(d, 'Snow/%s/Wet_Edge_S' % z) for z in SNOW)
        until(lambda x: M(x) >= w0 + 3600, 3600 / 60 + 120, 2.0)
        m1 = mark()
        setv('Wx/Precip', 0)
        setv('Wx/Snow_Mmh', 0.0)
        ok, d = wait_for(lambda x: all(L(x, 'Snow/%s/Aft_End_S' % z) > m1 for z in SNOW), 4 * 3600, 60, 1.0)
        r.note('snow stopped after %.0f model s of snow' % (m1 - w0))
        for z in SNOW:
            stop, clear = L(d, 'SnowSim/%s_Stop_S' % z), L(d, 'SnowSim/%s_Clear_S' % z)
            r.check('B %s surface clear' % z, 'snow stopped (SnowSim Stop_S)', 'the model surface dry (Clear_S: no '
                    'snow, no water film) within 2 h of the snow stopping', ok and stop > m1 - tk - 60 and
                    stop <= clear <= stop + 7200, 'clear %.1f model min after the stop' % ((clear - stop) / 60))
            a0, a1, last = L(d, 'Snow/%s/Aft_Start_S' % z), L(d, 'Snow/%s/Aft_End_S' % z), L(d, 'Snow/%s/Aft_Last_Min' % z)
            r.check('B %s after-run 60 min, off' % z, 'the moisture sensor went dry', 'after-run starts at the dry edge '
                    '(Aft_Start_S - Clear_S <= 2 ticks), lasts 60 min (Aft_Last_Min 60 +- 2 ticks), then IDLE, Out 0',
                    ok and 0 <= a0 - clear <= tk and abs(last - 60) <= tk / 60 and abs((a1 - a0) / 60 - 60) <= tk / 60
                    and snow_off_zone(snap(), z), 'after-run %.2f min, started %.0f s after dry' % (last, a0 - clear))
        # C: warm + wet
        snow_case(5.0, 2, 1.0)
        ok, n, d = hold_model(lambda x: snow_off(x), 1800, 60)
        r.check('C warm+wet: off', '+5 C, rain 1 mm/h, 30 model min', 'every read Out 0 in both zones, the '
                'moisture sensor wet', ok and all(B(d, 'Snow/%s/Wet' % z) for z in SNOW),
                '%d reads; %s' % (n, {z: (d['Snow/%s/State_Text' % z], d['Snow/%s/Wet' % z]) for z in SNOW}))
        # D: very cold
        snow_case(-18.0, 1, 2.0)
        ok, n, d = hold_model(lambda x: snow_off(x) and all(N(x, 'Snow/%s/State' % z) == 4 for z in SNOW), 1800, 60)
        r.check('D very cold: off', '-18 C, snow 2 mm/h, 30 model min', 'every read Out 0, State 4 (BLOCKED) and '
                'Blocked true in both zones', ok and all(B(d, 'Snow/%s/Blocked' % z) for z in SNOW),
                '%d reads; %s' % (n, {z: d['Snow/%s/State_Text' % z] for z in SNOW}))
        setv('Wx/Tout_Set', -14.5)
        ok, n, d = hold_model(lambda x: snow_off(x), 600, 60)
        r.check('D cut-out hysteresis: still off at -14.5', '-14.5 C, snowing', 'Out 0 for 10 model min', ok,
                '%d reads' % n)
        m2 = mark()
        setv('Wx/Tout_Set', -13.5)
        ok, d = wait_for(lambda x: all(L(x, 'Snow/%s/On_Edge_S' % z) > m2 for z in SNOW), 900, 60)
        r.check('D back above -14: melting', '-13.5 C, snowing', 'both zones heating (On_Edge_S after the write)', ok,
                {z: d['Snow/%s/State_Text' % z] for z in SNOW})

    def tail(r):
        try:
            body(r)
        finally:
            snow_rest()
    return run_test(r, tail)


def snow_off_zone(d, z):
    return N(d, 'Snow/%s/Out_Pct' % z) == 0 and N(d, 'Snow/%s/State' % z) == 0


def t8():
    """Ground sensor fault on the ramp (status fault from the model), fallback and alarm; moisture sensor fault on the
    entrance. TF 10; the fallback after-run at TF 60. Delays from latched edges."""
    keys = ['Wx/Tout_Set', 'Wx/Precip'] + ['Snow/%s/%s' % (z, k) for z in SNOW for k in
                                           ('State', 'State_Text', 'Out_Pct', 'Slab_T', 'Alm_Sensor', 'Fault_Edge_S')]
    r = Result('T8', 'snow: sensor fault -> fallback and alarm', 'the full prompt, TESTS (8): ground sensor fault -> fallback (on '
               'below +2 C while snowing) and alarm', keys)
    z, o = SNOW[0], SNOW[1]
    tk = tick(10)

    def fault_seen(zz, m0):
        return lambda x: L(x, 'Snow/%s/Fault_Edge_S' % zz) > m0

    def body(r):
        stage_base(r)
        snow_rest(10)
        m0 = mark()
        setv('SnowSim/%s_Slab_Fault' % z, True)
        ok, d = wait_for(lambda x: fault_seen(z, m0)(x) and B(x, 'Snow/%s/Alm_Sensor' % z), 120, 10)
        dl = dly(d, 'Snow/%s/Fault_Edge_S' % z, 'SnowSim/%s_Fault_S' % z)
        r.check('alarm on a ground sensor fault', '%s slab temperature status fault, -5 C, dry' % z,
                'fault within 2 ticks of the model fault (Fault_Edge_S - SnowSim Fault_S), Alm_Sensor, State 5 '
                '(FALLBACK), Out 0 (not snowing), %s no alarm' % o,
                ok and 0 <= dl <= tk and N(d, 'Snow/%s/State' % z) == 5 and N(d, 'Snow/%s/Out_Pct' % z) == 0
                and not B(d, 'Snow/%s/Alm_Sensor' % o),
                '%.1f s; %s; Slab_T %s' % (dl, d['Snow/%s/State_Text' % z], d['Snow/%s/Slab_T' % z]))
        setv('Wx/Snow_Mmh', 1.0)
        m1 = mark()
        setv('Wx/Precip', 1)
        ok, d = wait_for(lambda x: L(x, 'Snow/%s/On_Edge_S' % z) > m1, 120, 10)
        dl = dly(d, 'Snow/%s/On_Edge_S' % z, 'Snow/%s/Fb_Edge_S' % z)
        r.check('fallback: on while snowing below +2', 'snow 1 mm/h at -5 C', 'heating on within 2 ticks of the '
                'fallback condition (snowing and below +2, Fb_Edge_S)', ok and 0 <= dl <= tk and
                N(d, 'Snow/%s/Out_Pct' % z) == 100, '%.1f s: %s' % (dl, d['Snow/%s/State_Text' % z]))
        m2 = mark()
        setv('Wx/Tout_Set', 3.0)
        ok, d = wait_for(lambda x: L(x, 'Snow/%s/Off_Edge_S' % z) > m2, 120, 10)
        dl = dly(d, 'Snow/%s/Off_Edge_S' % z, 'Snow/%s/Fb_Edge_S' % z)
        r.check('fallback: off at +3 while snowing', '+3 C, snowing', 'heating off within 2 ticks of the condition '
                'ending, no after-run above +2', ok and 0 <= dl <= tk and N(d, 'Snow/%s/Out_Pct' % z) == 0,
                '%.1f s: %s' % (dl, d['Snow/%s/State_Text' % z]))
        m3 = mark()
        setv('Wx/Tout_Set', -5.0)
        wait_for(lambda x: L(x, 'Snow/%s/On_Edge_S' % z) > m3, 120, 10)
        set_tf(60)
        m4 = mark()
        setv('Wx/Precip', 0)
        setv('Wx/Snow_Mmh', 0.0)
        ok, d = wait_for(lambda x: L(x, 'Snow/%s/Aft_End_S' % z) > m4, 7200, 60, 1.0)
        last = L(d, 'Snow/%s/Aft_Last_Min' % z)
        r.check('fallback after-run 60 min', 'snow stops at -5 C (TF 60)', 'after-run from the end of the snowfall, '
                'Aft_Last_Min 60 (+- 2 ticks), then off', ok and abs(last - 60) <= tick(60) / 60 and
                N(snap(), 'Snow/%s/Out_Pct' % z) == 0, 'after-run %.2f min' % last)
        set_tf(10)
        m5 = mark()
        setv('SnowSim/%s_Slab_Fault' % z, False)
        ok, d = wait_for(lambda x: fault_seen(z, m5)(x) and not B(x, 'Snow/%s/Alm_Sensor' % z), 120, 10)
        dl = dly(d, 'Snow/%s/Fault_Edge_S' % z, 'SnowSim/%s_Fault_S' % z)
        r.check('fault cleared: alarm normal, normal logic', 'slab status ok', 'fault gone within 2 ticks, Alm_Sensor '
                'false, State not 5', ok and 0 <= dl <= tk and N(d, 'Snow/%s/State' % z) != 5,
                '%.1f s: %s' % (dl, d['Snow/%s/State_Text' % z]))
        m6 = mark()
        setv('SnowSim/%s_Wet_Fault' % o, True)
        ok, d = wait_for(lambda x: fault_seen(o, m6)(x) and B(x, 'Snow/%s/Alm_Sensor' % o), 120, 10)
        dl = dly(d, 'Snow/%s/Fault_Edge_S' % o, 'SnowSim/%s_Fault_S' % o)
        r.check('moisture sensor fault: alarm, fallback', '%s moisture sensor fault contact' % o, 'fault within 2 '
                'ticks, Alm_Sensor, State 5', ok and 0 <= dl <= tk and N(d, 'Snow/%s/State' % o) == 5,
                '%.1f s: %s' % (dl, d['Snow/%s/State_Text' % o]))
        setv('SnowSim/%s_Wet_Fault' % o, False)

    def tail(r):
        try:
            body(r)
        finally:
            for zz in SNOW:
                setv('SnowSim/%s_Slab_Fault' % zz, False)
                setv('SnowSim/%s_Wet_Fault' % zz, False)
            snow_rest()
    return run_test(r, tail)


# ------------------------------------------------------------------------------------------------ test 9
YARD, PLAIN, STAIR = 'YardA', 'Facade', 'StairA'


def lvl(d, g):
    return N(d, 'Light/%s/Level' % g)


def judge_days(ev):
    """ev: [(doy, latched edge hour or None, reference hour)] -> (good, worst |edge - ref| min, mean min)."""
    seen = [e for e in ev if e[1] is not None]
    good = [e for e in seen if abs(e[1] - e[2]) <= 10 / 60.0]
    diffs = [(e[1] - e[2]) * 60 for e in seen]
    return good, max([abs(x) for x in diffs] or [-1]), sum(diffs) / max(1, len(diffs))


def t9(days=30, first_doy=74):
    """Lighting. Parts: (a) astro check 21 Dec; (e) yard 30 % 23-05; (f) stair hold 3 min; (g) lamp fault;
    (c) darker wins; (d) lux stuck dark; (b) 30 days from day `first_doy` (15 Mar) on, over the summer time change,
    each evening and morning window by a clock jump at TF 120, the facade's latched On_Edge_H / Off_Edge_H against an
    independent sunrise / sunset table (NOAA equations) plus the offsets, +-10 min."""
    keys = ['Clock/Hour', 'Clock/Doy', 'IO/Lux', 'Light/Lux/Lux_Dark', 'Light/Lux/Lux_Fault', 'Light/Astro/Clock_Dark',
            'Light/Lux/Dark'] + ['Light/%s/%s' % (g, k) for g in (YARD, PLAIN, STAIR) for k in ('Level', 'State_Text')]
    r = Result('T9', 'lighting: astro clock, lux, night dim, stair, lamp fault, 30 days', 'the full prompt, TESTS (9)', keys)

    def body(r):
        stage_base(r)
        # (a) astro check
        set_tf(10)
        jump_to(355, 12.0)
        d = snap()
        rise, sset = d['Light/Astro/Sunrise_Text'], d['Light/Astro/Sunset_Text']
        nr, ns = ref_sun(355)
        r.check('(a) astro clock 21 Dec', '60.17 N 24.94 E, UTC+2, 21 Dec', 'sunrise 09:24, sunset 15:13 (+-5 min)',
                abs(tmin(rise) - (9 * 60 + 24)) <= 5 and abs(tmin(sset) - (15 * 60 + 13)) <= 5,
                'controller %s / %s (NOAA reference %s / %s)' % (rise, sset, hhmm(nr), hhmm(ns)))
        # (e) yard night dim 23-05: the latched last change of the demand (hour, from, to)
        set_tf(60)
        tkh = tick(60) / 3600.0
        for doy, t0, at, frm, to in ((335, 22.5, 23.0, 100, 30), (336, 4.5, 5.0, 30, 100)):
            jump_to(doy, t0)
            d = run_to((doy - 1) * 24 + at + 0.1, 60)
            ch = L(d, 'Light/%s/Chg_H' % YARD)
            r.check('(e) yard %g -> %g %% at %s' % (frm, to, hhmm(at)), 'clock %s -> %s (TF 60)' % (hhmm(t0), hhmm(at + 0.1)),
                    'yard demand changed at %s (Chg_H within 2 ticks) from %g to %g; facade 100, stair 10' % (hhmm(at), frm, to),
                    at <= ch <= at + tkh and L(d, 'Light/%s/Chg_From' % YARD) == frm and L(d, 'Light/%s/Chg_To' % YARD) == to
                    and lvl(d, YARD) == to and lvl(d, PLAIN) == 100 and lvl(d, STAIR) == 10,
                    'Chg_H %.4f (%s), %s -> %s; levels %s / %s / %s' % (ch, hhmm(ch), d['Light/%s/Chg_From' % YARD],
                                                                        d['Light/%s/Chg_To' % YARD], lvl(d, YARD), lvl(d, PLAIN), lvl(d, STAIR)))
        # (f) stair hold 3 min, at night and by day: Hold_End_S - Trig_Off_S
        set_tf(10)
        tk = tick(10)
        for when, bl in ((5.2, 10.0), (12.0, 0.0)):
            jump_to(336, when)
            ok0, d0 = wait_for(lambda x: lvl(x, STAIR) == bl, 900, 10)    # the lux judgement after a jump: 300 s
            setv('LightSim/%s_Button' % STAIR, True)
            ok1, d = wait_for(lambda x: lvl(x, STAIR) == 100, 120, 10)
            m0 = mark()
            setv('LightSim/%s_Button' % STAIR, False)
            ok, d = wait_for(lambda x: L(x, 'Light/%s/Hold_End_S' % STAIR) > m0 and lvl(x, STAIR) == bl, 600, 10)
            hl = dly(d, 'Light/%s/Hold_End_S' % STAIR, 'Light/%s/Trig_Off_S' % STAIR)
            r.check('(f) stair hold 3 min at %s' % hhmm(when), 'push button pressed and released',
                    'level %g -> 100, back to %g; hold from the release to the end 180 s (+- 2 ticks)' % (bl, bl),
                    ok0 and ok1 and ok and abs(hl - 180) <= tk, 'hold %.1f s, level %s' % (hl, lvl(d, STAIR)))
        # (g) lamp fault on the facade (learned nominal first: 10 lit hours)
        if not B(snap(), 'Light/%s/Learned' % PLAIN):
            set_tf(120)
            jump_to(336, 16.5)
            ok, d = wait_for(lambda x: B(x, 'Light/%s/Learned' % PLAIN), 13 * 3600, 120, 2.0)
            r.note('learning: Learned %s after %s burn h (Nom_A %s)' % (d['Light/%s/Learned' % PLAIN],
                                                                        d['Light/%s/Burn_H' % PLAIN], d['Light/%s/Nom_A' % PLAIN]))
            set_tf(10)
        jump_to(337, 20.0)
        time.sleep(2)
        m0 = mark()
        setv('LightSim/%s_Lamp_Fault' % PLAIN, True)
        ok, d = wait_for(lambda x: L(x, 'Light/%s/Fault_Edge_S' % PLAIN) > m0 and B(x, 'Light/%s/Alm_Lamp' % PLAIN), 400, 10)
        dl = dly(d, 'Light/%s/Fault_Edge_S' % PLAIN, 'Light/%s/Low_Start_S' % PLAIN)
        r.check('(g) lamp fault alarm', 'half of the facade lamps dark (current 50 %%), Nom_A %s A' % d[
            'Light/%s/Nom_A' % PLAIN], 'current judged low (Low_Start_S after the write), fault 60 s later (+- 2 ticks), '
                'Alm_Lamp', ok and L(d, 'Light/%s/Low_Start_S' % PLAIN) > m0 and abs(dl - 60) <= tk,
                '%.1f s, Current_A %s' % (dl, d['Light/%s/Current_A' % PLAIN]))
        setv('LightSim/%s_Lamp_Fault' % PLAIN, False)
        ok, d = wait_for(lambda x: not B(x, 'Light/%s/Alm_Lamp' % PLAIN), 400, 10)
        r.check('(g) lamp fault clears', 'current back', 'Alm_Lamp false (after 60 s of good current)', ok,
                d['Light/%s/Alm_Lamp' % PLAIN])
        # (c) darker wins: a dark sensor at noon in December
        jump_to(355, 12.0)
        setv('Wx/Cloud', 1.0)
        ok, d = wait_for(lambda x: lvl(x, YARD) == 0, 900, 10)      # the lux says light 300 s after the jump
        r.note('cloud 1 at noon 21 Dec: IO/Lux reads %s lx (the full prompt, PLANT MODEL: (400 + 120000 sin 6.4 deg) x 0.25 = about '
               '3.4 klx, so cloud alone cannot give < 20 lx; the dark sensor is made by Wx/Lux_Fault, 2 lx; no '
               'stuck-dark fault while the sun is below +10 deg)' % d['IO/Lux'])
        m0 = mark()
        setv('Wx/Lux_Fault', True)
        ok, d = wait_for(lambda x: L(x, 'Light/%s/On_Edge_S' % YARD) > m0 and lvl(x, PLAIN) == 100, 600, 10)
        dd = dly(d, 'Light/Lux/Dark_Edge_S', 'Light/Lux/Low_Edge_S')
        on = dly(d, 'Light/%s/On_Edge_S' % YARD, 'Light/Lux/Dark_Edge_S')
        r.check('(c) darker wins: lux dark at noon -> yard on', 'lux 2 lx, 21 Dec 12:00 (Clock_Dark false)',
                'dark judged 120 s after the lux went below 20 lx (+- 2 ticks), yard on within 3 ticks of it, facade on, '
                'Clock_Dark false', ok and not B(d, 'Light/Astro/Clock_Dark') and abs(dd - 120) <= tk and 0 <= on <= xtick(10),
                'dark after %.1f s, yard on %.1f s later, lux fault %s' % (dd, on, d['Light/Lux/Lux_Fault']))
        m1 = mark()
        setv('Wx/Lux_Fault', False)
        ok, d = wait_for(lambda x: L(x, 'Light/%s/Off_Edge_S' % YARD) > m1, 900, 10)
        dd = dly(d, 'Light/Lux/Light_Edge_S', 'Light/Lux/High_Edge_S')
        off = dly(d, 'Light/%s/Off_Edge_S' % YARD, 'Light/Lux/Light_Edge_S')
        r.check('(c) light again after 300 s', 'lux back (%s lx)' % d['IO/Lux'], 'light judged 300 s after the lux '
                'went above 40 lx (+- 2 ticks), yard off within 3 ticks', ok and abs(dd - 300) <= tk and 0 <= off <= xtick(10),
                'light after %.1f s, yard off %.1f s later' % (dd, off))
        setv('Wx/Cloud', 0.0)
        # (d) lux stuck dark on 21 Mar from 10:00 (the sun above +10 deg; never so at 60 N in December)
        set_tf(120)
        tk2 = tick(120)
        jump_to(80, 10.0)
        m0 = mark()
        setv('Wx/Lux_Fault', True)
        ok, d = wait_for(lambda x: L(x, 'Light/Lux/Fault_Edge_S') > m0, 4 * 3600, 120, 1.0)
        dd = dly(d, 'Light/Lux/Dark_Edge_S', 'Light/Lux/Low_Edge_S')
        on = dly(d, 'Light/%s/On_Edge_S' % YARD, 'Light/Lux/Dark_Edge_S')
        r.check('(d) stuck dark: lights on first', 'Wx/Lux_Fault (2 lx) on 21 Mar 10:00, sun %s deg' %
                d['Light/Astro/Sun_El'], 'dark judged 120 s after the drop (+- 2 ticks at TF 120), yard on within xtick (60 model s)',
                ok and L(d, 'Light/Lux/Low_Edge_S') > m0 and abs(dd - 120) <= tk2 and 0 <= on <= xtick(120),
                'dark after %.0f s, yard on %.0f s later' % (dd, on))
        fl = dly(d, 'Light/Lux/Fault_Edge_S', 'Light/Lux/Stuck_Start_S')
        r.check('(d) stuck dark: fault after 2 h', 'lux 2 lx with the sun above +10 deg', 'fault 2 h (+- 2 ticks) after '
                'the stuck count started, Alm_Lux', ok and abs(fl - 7200) <= tk2 and B(d, 'Light/Lux/Alm_Lux'),
                'fault %.0f s after the count start' % fl)
        ok, d = wait_for(lambda x: L(x, 'Light/%s/Off_Edge_S' % YARD) > L(x, 'Light/%s/On_Edge_S' % YARD), 900, 120)
        off = dly(d, 'Light/%s/Off_Edge_S' % YARD, 'Light/Lux/Fault_Edge_S')
        r.check('(d) clock alone after the fault', 'fault on, 21 Mar about 12:00', 'yard off after the fault, within xtick (60 model s at TF 120) of the fault (the clock says day)', ok and 0 <= off <= xtick(120), '%.0f s; %s' % (off, d['Light/%s/State_Text' % YARD]))
        setv('Wx/Lux_Fault', False)
        ok, d = wait_for(lambda x: not B(x, 'Light/Lux/Alm_Lux'), 1800, 120)
        r.check('(d) fault clears with light', 'lux back (%s lx)' % d['IO/Lux'], 'Alm_Lux false (300 s above 40 lx)',
                ok, d['Light/Lux/State_Text'])
        # (b) 30 days by clock jumps; the facade's latched edge hours
        set_tf(120)
        errs = {'on': [], 'off': []}
        for k in range(days):
            de, dm = first_doy + k, first_doy + k + 1
            _, sset = ref_sun(de)
            rise, _ = ref_sun(dm)
            for kind, doy, t0, t1, slot, exp in (('on', de, sset - 1.0, sset + 0.67, 'On_Edge_H', sset + 0.25),
                                                  ('off', dm, rise - 1.25, rise + 0.17, 'Off_Edge_H', rise - 0.25)):
                jump_to(doy, t0)
                d = run_to((doy - 1) * 24 + t1, 120)
                e = L(d, 'Light/%s/%s' % (PLAIN, slot))
                ok = t0 - 0.01 <= e <= t1
                errs[kind].append((doy, e if ok else None, exp))
                r.note('%s day %3d: ref %s, edge %s%s' % (kind, doy, hhmm(exp), hhmm(e) if e >= 0 else '-',
                                                          '' if ok else ' (not in the window)'))
        for kind in ('on', 'off'):
            good, worst, mean = judge_days(errs[kind])
            r.check('(b) %d days: %s' % (days, 'on at sunset + 15 min' if kind == 'on' else 'off at sunrise - 15 min'),
                    'clock jumps, day %d on, TF 120, cloud 0' % first_doy, 'every latched %s edge (facade %s) within '
                    '10 min of the NOAA reference plus the offset' % (kind, 'On_Edge_H' if kind == 'on' else 'Off_Edge_H'),
                    len(good) == days, '%d of %d within; edge - ref: worst %.1f min, mean %+.1f min' % (
                        len(good), days, worst, mean))

    def tail(r):
        try:
            body(r)
        finally:
            for p in ('Wx/Lux_Fault', 'LightSim/%s_Lamp_Fault' % PLAIN, 'LightSim/%s_Button' % STAIR):
                setv(p, False)
            setv('Wx/Cloud', 0.0)
    return run_test(r, tail)


# ------------------------------------------------------------------------------------------------ tests 10, 11
def gstage(d, z):
    return N(d, 'Garage/%s/Stage' % z)


def garage_settle():
    set_tf(60)
    for z in GAR:
        for k in ('CO_Fault', 'NO2_Fault'):
            setv('GarageSim/%s_%s' % (z, k), False)
        setv('GarageSim/%s_CO_Hold' % z, 0.2)
        setv('GarageSim/%s_NO2_Hold' % z, 0.02)
    return wait_for(lambda x: all(gstage(x, z) == 0 and not B(x, 'Garage/%s/Alm_Gas' % z) for z in GAR), 3 * 3600, 60, 1.0)


def garage_stage(r):
    """Both zones at the outdoor gas level and stage 0, out of the air change window (1 Dec 23:00)."""
    stage_base(r)
    set_tf(60)
    jump_to(335, 23.0)
    ok, d = garage_settle()
    if not ok:
        raise RuntimeError('stage: garage not at stage 0 (%s)' % {z: d['Garage/%s/State_Text' % z] for z in GAR})
    set_tf(10)
    r.note('1 Dec 23:00 (no minimum air change before 06:00), CO 0.2 / NO2 0.02 ppm held in both zones, stage 0, TF 10')


def garage_restore():
    garage_settle()
    for z in GAR:
        setv('GarageSim/%s_CO_Hold' % z, -1.0)
        setv('GarageSim/%s_NO2_Hold' % z, -1.0)


def gkeys():
    return ['GarageSim/%s_CO_Hold' % GAR[0], 'Garage/Lamp/Lamp', 'Garage/Lamp/Lamp_Mode'] + [
        'Garage/%s/%s' % (z, k) for z in GAR for k in ('CO_ppm', 'NO2_ppm', 'Stage', 'Fan_Speed', 'State_Text',
                                                      'Alm_Gas', 'Alm_Sensor', 'Stg_Edge_S')]


def t10():
    """Garage zone 1 CO steps at TF 10. Delays from the latched stimulus (GarageSim/Z1_CO_Set_S) and effect edges
    (Stg_Edge_S, Last_Stage_S, High_Start_S, Alm_Edge_S). Order: 35, 55, 35 at once (the minimum time of stage 2),
    80 (stage 2, alarm), 45 (alarm off, stage 2 kept), 26 (stage 1 after 10 min, kept by the hysteresis), 20."""
    z, o = GAR
    tk = tick(10)
    r = Result('T10', 'garage CO staging, zone 2 untouched, hysteresis, minimum stage time',
               'the full prompt, TESTS (10): zone 1 CO 35 -> stage 1 within 60 s, zone 2 untouched; 55 -> stage 2; 80 -> alarm and '
               'lamp; back down with hysteresis and minimum stage time', gkeys())
    st = {}

    def z2_ok(d):
        return gstage(d, o) == 0 and N(d, 'Garage/%s/Fan_Speed' % o) == 0 and L(d, 'Garage/%s/Stg_Edge_S' % o) == st['o']

    def step(ppm, to, title, limit=60.0):
        m0 = mark()
        setv('GarageSim/%s_CO_Hold' % z, ppm)
        ok, d = wait_for(lambda x: L(x, 'Garage/%s/Stg_Edge_S' % z) > m0 and L(x, 'Garage/%s/Stg_To' % z) == to,
                         limit + 1200, 10)
        dl = dly(d, 'Garage/%s/Stg_Edge_S' % z, 'GarageSim/%s_CO_Set_S' % z)
        r.check(title, 'zone 1 CO %g ppm' % ppm, 'stage %d (Stg_Edge_S - CO_Set_S <= %g s), fan %d %%; zone 2 stage '
                '0, fan 0, no stage change' % (to, limit, {0: 0, 1: 50, 2: 100}[to]), ok and 0 <= dl <= limit and
                N(d, 'Garage/%s/Fan_Speed' % z) == {0: 0, 1: 50, 2: 100}[to] and z2_ok(d),
                '%.1f s: %s; zone 2 %s' % (dl, d['Garage/%s/State_Text' % z], d['Garage/%s/State_Text' % o]))
        return d

    def body(r):
        garage_stage(r)
        st['o'] = L(snap(), 'Garage/%s/Stg_Edge_S' % o)
        step(35, 1, 'CO 35 -> stage 1')
        d = step(55, 2, 'CO 55 -> stage 2')
        e2 = L(d, 'Garage/%s/Stg_Edge_S' % z)
        m0 = mark()
        setv('GarageSim/%s_CO_Hold' % z, 35)
        ok, d = wait_for(lambda x: L(x, 'Garage/%s/Stg_Edge_S' % z) > m0, 1500, 10, 1.0)
        held = L(d, 'Garage/%s/Last_Stage_S' % z)
        r.check('CO 35 at once: stage 2 -> 1 only after 10 min in stage 2', 'zone 1 CO 35 ppm written %.0f s after '
                'the stage 2 entry' % (m0 - e2), 'stage 1 at 600 s (+- 2 ticks) after the entry (Last_Stage_S, '
                'Stg_Edge_S)', ok and L(d, 'Garage/%s/Stg_To' % z) == 1 and abs(held - 600) <= tk and
                abs(L(d, 'Garage/%s/Stg_Edge_S' % z) - e2 - 600) <= tk and z2_ok(d), 'stage 2 lasted %.0f s' % held)
        d = step(80, 2, 'CO 80 -> stage 2 at once')
        ok, d = wait_for(lambda x: L(x, 'Garage/%s/Alm_Edge_S' % z) > L(x, 'Garage/%s/High_Start_S' % z) > 0, 300, 10)
        dl = dly(d, 'Garage/%s/Alm_Edge_S' % z, 'Garage/%s/High_Start_S' % z)
        seen = set()
        for _ in range(10):
            seen.add(snap()['Garage/Lamp/Lamp'].lower())
            if len(seen) == 2:
                break
        r.check('CO 80 -> alarm after 60 s, lamp flashing', 'zone 1 CO 80 ppm', 'Alm_Gas 60 s (+- 2 ticks) after CO '
                'reached 75 ppm (Alm_Edge_S - High_Start_S), Lamp_Mode 2, the lamp seen on and off',
                ok and abs(dl - 60) <= tk and B(d, 'Garage/%s/Alm_Gas' % z) and N(d, 'Garage/Lamp/Lamp_Mode') == 2
                and seen == {'true', 'false'}, '%.1f s; lamp values seen %s' % (dl, sorted(seen)))
        e2 = L(d, 'Garage/%s/Stg_Edge_S' % z)
        setv('GarageSim/%s_CO_Hold' % z, 45)
        ok, n, d = hold_model(lambda x: gstage(x, z) == 2 and not B(x, 'Garage/%s/Alm_Gas' % z), 180, 10)
        r.check('CO 45: alarm off, stage 2 kept (hysteresis 40 ppm)', 'zone 1 CO 45 ppm', 'Alm_Gas false and stage 2 '
                'in every read for 3 model min', ok, '%d reads; %s' % (n, d['Garage/%s/State_Text' % z]))
        m0 = mark()
        setv('GarageSim/%s_CO_Hold' % z, 26)
        ok, d = wait_for(lambda x: L(x, 'Garage/%s/Stg_Edge_S' % z) > m0, 1500, 10, 1.0)
        edge, cs = L(d, 'Garage/%s/Stg_Edge_S' % z), L(d, 'GarageSim/%s_CO_Set_S' % z)
        due = max(e2 + 600, cs)                   # the minimum time, or the write if that came later
        r.check('CO 26: stage 2 -> 1 after its 10 min', 'zone 1 CO 26 ppm, written %.0f s after the stage 2 entry'
                % (cs - e2), 'stage 1 at max(entry + 600 s, write) (+- 2 ticks), stage 2 ran >= 600 s (Last_Stage_S)',
                ok and L(d, 'Garage/%s/Stg_To' % z) == 1 and abs(edge - due) <= tk and
                L(d, 'Garage/%s/Last_Stage_S' % z) >= 600 - tk, 'stage 1 %.0f s after the entry, stage 2 ran %s s' % (
                    edge - e2, d['Garage/%s/Last_Stage_S' % z]))
        ok, n, d = hold_model(lambda x: gstage(x, z) == 1, 720, 10)
        r.check('CO 26: stage 1 kept (hysteresis 24 ppm)', 'zone 1 CO 26 ppm', 'stage 1 for 12 model min', ok and z2_ok(d),
                '%d reads; %s' % (n, d['Garage/%s/State_Text' % z]))
        step(20, 0, 'CO 20 -> stage 0 (minimum time long past)')

    def tail(r):
        try:
            body(r)
        finally:
            garage_restore()
    return run_test(r, tail)


def t11():
    """Garage zone 1 NO2 sensor fault at TF 10: a bad status from the model, then an out-of-range reading. Delays from
    the latched stimulus (GarageSim/Z1_Fault_S, Z1_NO2_Set_S) and the controller's Fault_Edge_S / Stg_Edge_S."""
    z, o = GAR
    tk = tick(10)
    r = Result('T11', 'garage NO2 sensor fault -> stage 2, alarm', 'the full prompt, TESTS (11): NO2 sensor fault -> stage 2, alarm; '
               'the full prompt, GARAGE: steady entrance lamp on a fault', gkeys())

    def fault_check(title, stim_text, path, on, off, cause):
        m0 = mark()
        setv(path, on)
        ok, d = wait_for(lambda x: L(x, 'Garage/%s/Fault_Edge_S' % z) > m0 and B(x, 'Garage/%s/Alm_Sensor' % z), 120, 10)
        f0 = L(d, 'GarageSim/%s_%s' % (z, cause))
        dl = L(d, 'Garage/%s/Fault_Edge_S' % z) - f0
        lamps = set(snap()['Garage/Lamp/Lamp'].lower() for _ in range(4))
        r.check(title, stim_text, 'fault within 2 ticks of the stimulus (Fault_Edge_S - %s), fan 100 %%, stage 2, '
                'Alm_Sensor; lamp steady on (4 reads, Lamp_Mode 1); no gas alarm; zone 2 stage 0' % cause,
                ok and 0 <= dl <= tk and N(d, 'Garage/%s/Fan_Speed' % z) == 100 and gstage(d, z) == 2 and
                lamps == {'true'} and N(d, 'Garage/Lamp/Lamp_Mode') == 1 and not B(d, 'Garage/%s/Alm_Gas' % z)
                and gstage(d, o) == 0, '%.1f s: %s, NO2_ppm %s, lamp %s' % (
                    dl, d['Garage/%s/State_Text' % z], d['Garage/%s/NO2_ppm' % z], sorted(lamps)))
        m1 = mark()
        setv(path, off)
        ok, d = wait_for(lambda x: L(x, 'Garage/%s/Fault_Edge_S' % z) > m1 and not B(x, 'Garage/%s/Alm_Sensor' % z),
                         120, 10)
        dl = L(d, 'Garage/%s/Fault_Edge_S' % z) - L(d, 'GarageSim/%s_%s' % (z, cause))
        r.check(title + ': cleared', 'sensor good again', 'fault gone within 2 ticks, Alm_Sensor false',
                ok and 0 <= dl <= tk, '%.1f s; %s' % (dl, d['Garage/%s/State_Text' % z]))
        ok, d = wait_for(lambda x: gstage(x, z) == 0 and L(x, 'Garage/%s/Stg_To' % z) == 0, 1800, 10, 1.0)
        back = L(d, 'Garage/%s/Stg_Edge_S' % z) - f0
        r.check(title + ': back to stage 0', 'sensor good', 'stage 2 -> 1 -> 0, each after its 10 min: stage 0 '
                '1200 s (+- 2 ticks) after the fault start', ok and abs(back - 1200) <= 2 * tk,
                'stage 0 %.0f s after the fault start' % back)

    def body(r):
        garage_stage(r)
        fault_check('NO2 status fault', 'GarageSim/%s_NO2_Fault: reading with status fault' % z,
                    'GarageSim/%s_NO2_Fault' % z, True, False, 'Fault_S')
        fault_check('NO2 out of range', 'GarageSim/%s_NO2_Hold 25 ppm (range 0..20)' % z,
                    'GarageSim/%s_NO2_Hold' % z, 25.0, 0.02, 'NO2_Set_S')

    def tail(r):
        try:
            body(r)
        finally:
            garage_restore()
    return run_test(r, tail)


VERBS = {'t7': t7, 't8': t8, 't9': t9, 't10': t10, 't11': t11}

if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in VERBS:
        print(__doc__)
        sys.exit(2)
    sys.exit(0 if VERBS[sys.argv[1]]() else 1)
