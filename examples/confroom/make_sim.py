#!/usr/bin/env python3
"""make_sim.py - plant model of one conference room for a bench without I/O, in kitControl blocks.

room_sim(room_folder, R, params) adds the folder SIM to a room (make_program.room): the model reads the room's
output points (IO/VAV_SP, IO/HV, IO/CV), the room's supply air temperature IO/T_Sup (bound to AHU01's supply air
TE2) and the floor's shared model inputs (Floor/SIM: OT outdoor, RH_Base, CO2_Out) and offers a value for each room input (`out`: T, RH, CO2, PIR, Flow), which the room's
bindings link into IO/<name>/in10 (or not: a room bound to a driver point ignores the model's value).

Test inputs (SIM): People (count; PIR = People > 0), Gain_W (extra heat, W), T_Broken (the temperature sensor
reads -40 degC, a broken wire), VAV_Fail (damper stuck closed), RH_Add (moisture, %RH), St_Fault (1 / 2 / 3: the
temperature / CO2 / RH value arrives with status {fault} and a plausible number, like a driver point without
its device).

Model (per room; area A from rooms.json, numbers per m2 so every room size behaves alike):
  VAV box      fully open damper passes q_full = 1.25 q_max sqrt(P_duct / 80 Pa) x Restrict (P_duct = AHU01 PE1);
               the box drives its damper to VAV_SP / q_full (0..100 %, a 15 s actuator, position fed back to
               IO/Damper; VAV_Fail: stuck where it is); Flow = lag 20 s of q_full x damper
  valves       position = lag 60 s of Out/HV_Out / CV_Out (the final values); heat = HV x 60 W/m2 x A, cooling = CV x 80 W/m2 x A
  gains        100 W per person, light 10 W/m2 while somebody is in, Gain_W
  temperature  T -> (UA OT + 1.2 Flow T_Sup + gains + heat - cooling) / (UA + 1.2 Flow), UA = 2 W/K per m2,
               first-order lag 300 s (a real room: hours; shortened for the bench), clamped 10..40 degC
  CO2          -> CO2_Out + 5200 ppm l/s per person / (Flow + 2 l/s infiltration), lag 300 s, 400..5000 ppm
               (18 l/h of CO2 per sitting person)
  RH           moisture as %RH at 21 degC -> RH_Base + 74 %RH l/s per person / (Flow + 5) + RH_Add, lag 300 s,
               5..100 (50 g/h of water per person, 6.4 %RH per g/kg at 21 degC); the sensor reads it at the room's
               temperature: x psat(21) / psat(T), Magnus psat ~ exp(17.62 T / (243.12 + T))
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import roomlib as L  # noqa: E402
from roomlib import nb  # noqa: E402

TAU = {'Flow': 20.0, 'Valve': 60.0, 'T': 300.0, 'CO2': 300.0, 'RH': 300.0}


def room_sim(rf, R, params):
    M = L.Sheet(rf, 'SIM')
    M.lags, M.out = [], {}
    env, A = params['env'], float(params['area'])
    ua = 2.0 * A
    people = M.nw('People', 0.0, None, 0, 0, 60)
    gain = M.nw('Gain_W', 0.0, 'W', 0, -2000, 5000)
    rh_add = M.nw('RH_Add', 0.0, 'RH', 0, -30, 60)
    broken = M.bw('T_Broken', False, 'BROKEN', 'ok')
    vav_fail = M.bw('VAV_Fail', False, 'STUCK', 'ok')
    # the source's STATUS goes bad (a driver that lost its device): 1 temperature, 2 CO2, 3 RH, 0 none. The value
    # stays plausible, so only the status can tell
    st_fault = M.nw('St_Fault', 0.0, None, 0, 0, 3)
    M.col()
    M.out['PIR'] = M.gt('PIR_M', people, 0.5)
    # VAV box: a fully open damper passes q_full = 1.25 q_max sqrt(P_duct / 80 Pa); the box opens its damper to
    # VAV_SP / q_full and cannot deliver more than q_full
    q_full = M.max('Q_Full', M.mul('Q_Full_P', M.blk('SquareRoot', 'P_Root', [('inA', M.max('P_Pos', R['P_Duct'], 0.0, u='Pa'))],
                                                     prec=2),
                                   1.25 * float(params['q_max']) / params.get('damper_ref', 80.0) ** 0.5, u='l/s', prec=0),
                   1.0, u='l/s', prec=0)
    restrict = M.nw('Restrict', 1.0, None, 2, 0.05, 1.0)                # test: an undersized branch (rogue zone)
    q_full_r = M.mul('Q_Full_R', q_full, restrict, u='l/s', prec=0)
    # the box's own controller opens the damper to VAV_SP / q_full; the damper position is fed back (15 s actuator);
    # VAV_Fail: the actuator stuck where it is (loop disabled, hold), the flow follows the stuck damper
    dmp_cmd = M.min('Dmp_Cmd', M.mul('Dmp_Cmd_Q', M.div('Dmp_Cmd_R', R['VAV_SP'], q_full_r, prec=3), 100.0, u='%', prec=0),
                    100.0, u='%', prec=0)
    dmp = M.lag('Dmp_Pos', dmp_cmd, 15.0, '%', 0, 0.0, 100.0, M.lags)
    L.wire(dmp, 'loopEnable', M.not_('Dmp_Free', vav_fail))
    dmp.set('disableAction', 'hold')
    M.out['Damper'] = dmp
    flow = M.lag('Flow_M', M.mul('Flow_Tgt', q_full_r, dmp, 0.01, u='l/s', prec=0), TAU['Flow'], 'l/s', 0, 0.0, 2000.0,
                 M.lags)
    M.out['Flow'] = flow
    hv = M.lag('HV_Pos', R['HV_Out'], TAU['Valve'], '%', 0, 0.0, 100.0, M.lags)
    cv = M.lag('CV_Pos', R['CV_Out'], TAU['Valve'], '%', 0, 0.0, 100.0, M.lags)
    M.col()
    # heat balance
    light = M.nsw('Light_W', M.out['PIR'], 10.0 * A, 0.0, 'W', 0)
    gains = M.add('Gains_W', M.mul('People_W', people, 100.0, u='W', prec=0), light, gain, u='W', prec=0)
    heat = M.mul('Heat_W', hv, 0.6 * A, u='W', prec=0)                   # 60 W/m2 at 100 %
    cool = M.mul('Cool_W', cv, 0.8 * A, u='W', prec=0)                   # 80 W/m2 at 100 %
    air_k = M.mul('Air_K', flow, 1.2, u='W', prec=1)                       # W/K of the supply air
    M.col()
    num = M.add('Q_Num', M.mul('UA_OT', env['OT'], ua, u='W', prec=0), M.mul('Air_Sup', air_k, R['T_Sup'], u='W', prec=0),
                gains, heat, u='W', prec=0)
    num2 = M.sub('Q_Net', num, cool, 'W', 0)
    den = M.add('Q_Den', air_k, ua, u='W', prec=1)
    t_tgt = M.div('T_Tgt', num2, den, 'C', 1)
    t = M.lag('T_M', t_tgt, TAU['T'], 'C', 1, 10.0, 40.0, M.lags)
    # sensor noise (a real sensor is never perfectly still; the flat-line check counts on it): small sine waves
    def noise(n, amp, period_s):
        sw = M.f.add(nb.Block('SineWave', n))
        sw.set('amplitude', nb.jdouble(amp)); sw.set('offset', nb.jdouble(0.0))
        sw.set('period', nb.reltime(period_s)); sw.set('updateInterval', nb.reltime(5.0))
        return M.place(sw, 4)
    def with_status(n, k, value, plausible, u, prec):
        sw = M.f.add(nb.Block('NumericSwitch', n))
        L.wire(sw, 'inSwitch', M.blk('Equal', n + '_St', [('inA', st_fault), ('inB', float(k))]))
        v = nb.status_value('numeric', plausible, st=nb.status('fault'))
        v.name = 'inTrue'
        sw.add(v)
        L.wire(sw, 'inFalse', value)
        sw.set('facets', nb.facets(units=L.UNITS.get(u, u), precision=prec), 'baja:Facets')
        # a kitControl block passes only the null flag of its inputs by default (propagateFlags 40 hex): without
        # this the switch gave "21.0 {ok}" and the model had no status fault at all (first full run, `status`)
        sw.set('propagateFlags', nb.status('fault', 'down', 'stale', 'null'), 'baja:Status')
        return M.place(sw, 6)
    M.out['T'] = with_status('T_Out', 1, M.nsw('T_Sensor', broken, -40.0, M.add('T_Noisy', t, noise('T_Noise', 0.12, 600.0),
                                                                             u='C', prec=2), 'C', 2), 21.0, 'C', 2)
    M.col()
    # CO2 and moisture
    co2_tgt = M.add('CO2_Tgt', env['CO2_Out'],
                    M.div('CO2_Rise', M.mul('CO2_Gen', people, 5200.0, prec=0), M.add('Flow_Inf', flow, 2.0, u='l/s'), 'ppm', 0),
                    u='ppm', prec=0)
    co2 = M.lag('CO2_M', co2_tgt, TAU['CO2'], 'ppm', 0, 400.0, 5000.0, M.lags)
    M.out['CO2'] = with_status('CO2_Out', 2, M.add('CO2_Noisy', co2, noise('CO2_Noise', 4.0, 420.0), u='ppm', prec=0),
                               600.0, 'ppm', 0)
    rh_tgt = M.add('RH_Tgt', env['RH_Base'],
                   M.div('RH_Rise', M.mul('RH_Gen', people, 74.0, prec=0), M.add('Flow_Inf5', flow, 5.0, u='l/s'), 'RH', 0),
                   rh_add, u='RH', prec=0)
    rh = M.lag('RH_M', rh_tgt, TAU['RH'], 'RH', 0, 5.0, 100.0, M.lags)
    # RH_M is the moisture as %RH at 21 degC. The same moisture reads lower in a warmer room (and its dew point
    # stays where it is): RH = RH_M x psat(21) / psat(T), with Magnus psat ~ exp(17.62 T / (243.12 + T)).
    # Without it a room that warms up would "raise" its own dew point and lock the condensation guard on.
    g_t = M.div('RH_gT', M.mul('RH_17T', t, 17.62, prec=2), M.add('RH_T243', t, 243.12, u='C', prec=2), prec=4)
    ratio = M.blk('Exponential', 'RH_Psat', [('inA', M.sub('RH_dG', 17.62 * 21.0 / (243.12 + 21.0), g_t, prec=4))], prec=4)
    rh_t = M.min('RH_At_T', M.mul('RH_Rel', rh, ratio, u='RH', prec=1), 100.0, u='RH', prec=1)
    M.out['RH'] = with_status('RH_Out', 3, M.add('RH_Noisy', rh_t, noise('RH_Noise', 0.4, 540.0), u='RH', prec=1),
                              40.0, 'RH', 1)
    return M


if __name__ == '__main__':
    import make_program
    from roomlib import nb
    doc = nb.new_doc()
    F = make_program.floor(doc.root, make_program.load_cfg())
    for rn, b, tau in F['lags']:
        print('%-28s %6.0f s' % (b.path(), tau))
