#!/usr/bin/env python3
"""make_program.py - a floor of conference rooms as a Niagara 4 station folder, every room from ONE template.

  room(parent, name, bindings, params)   one room folder: points, set values, control, alarms, plant model
  floor(root, cfg)                       the floor folder: building schedule, shared model inputs, every room of
                                         rooms.json, floor aggregates, the Px view slots
  make_program.py [--only CR103] [rooms.json]  -> Floor1.bog, AlarmClasses.bog, lags.txt, bindings_ext.txt

A room folder (e.g. /Floor1/CR103):
  Name      kitControl:StringConst: the room's name for the shared pop-up page
  IO        the room's points: inputs T, RH, CO2, PIR, Flow, T_Sup (supply air), Sched, HV_Fault, CV_Fault (writable points: their
            in10 is the binding: the room's own model, the floor schedule, or a driver point) and outputs VAV_SP,
            HV, CV (writable points, logic in in10: an operator override wins; a driver point can take them over)
  Set       the operator's set values: comfort temperatures per mode, offset, air quality, mode override, airflow
            limits, heating valve position on a sensor fault
  Ctrl      occupancy mode, temperature sequence, airflow demand
  Alarms    alarm conditions with their delays, alarm points with an alarm extension each (console, ack), lamps
  SIM       the room's plant model (make_sim.py) and its test inputs (People, Gain_W, T_Broken, VAV_Fail, RH_Add)
  Room      Px view: the shared pop-up page file:^px/confroom/Room.px (ords relative to the room folder)

Bindings (rooms.json, per room over the floor's defaults): 'sim' = the room's own SIM point, 'none' = no source
(the point keeps its fallback), 'floor' = the floor schedule, '/slot/path' = a point anywhere in the station
(e.g. a driver point). Links inside the generated file go into the BOG; a link from or to a point outside it
cannot (nweb.py apply makes only links between components of the file), so it is written to
bindings_ext.txt and made after the apply (apply.sh: nweb.py link).

Load: ./apply.sh   (apply the floor, the external bindings, the Px files; see README)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import roomlib as L  # noqa: E402
from roomlib import nb, in10  # noqa: E402
import nsched as ns  # noqa: E402  (skill/scripts is on the path through roomlib)
import make_sim  # noqa: E402

INPUTS = ('T', 'RH', 'CO2', 'PIR', 'Flow', 'Damper', 'T_Sup', 'P_Duct', 'AHU_Run', 'Sched', 'HV_Fault', 'CV_Fault')
OUTPUTS = ('VAV_SP', 'HV', 'CV')

# control tuning (README "Control")
T_GAIN, T_TI = 20.0, 300.0          # %/K (proportional band 5 K), s: heating and cooling PI
PIR_OFF_DELAY = 900.0               # s: occupied held 15 min after the last PIR movement
ALM = {'CO2': 600.0, 'Temp': 900.0, 'Sensor': 30.0, 'VAV': 300.0}   # alarm delays, s
CO2_HYST = 50.0                     # ppm below the alarm limit before CO2 high returns to normal
MODE_HOLD = 3600.0                  # s: no temperature deviation alarm within 60 min of a mode change
FAN_SETTLE = 300.0                  # s after the AHU starts before the airflow alarm may count
T_FAULT_DEBOUNCE = 5.0              # s a temperature fault must last before the loops go to the safe positions
OVR_HOURS = 4.0                     # h after which a mode override expires (0 = never)
CHW_FLOW_T = 15.0                   # degC chilled water flow (a parameter; no point on the bench)
OPEN = 0.5                          # %: a valve counts as open above this (loops, interlock, latch)
WANT_BAND = 0.3                     # K: "the loop wants" from this far inside its set value (the held-valve word)
DP_DELAY = 60.0                     # s: condensation guard on / off delay
FLAT_HOURS = 8.0                    # h of OCCUPIED time without change: a maintenance warning (0 = off), never a fault
FLAT_BAND = {'T': 0.1, 'CO2': 1.0, 'RH': 0.1}   # one sensor resolution: K, ppm, %RH
SENSOR_DEBOUNCE = 5.0               # s an RH fault must last before the condensation guard reacts
CLASS_MAINT = 'ConfRoomMaint'
TRACK_TT = 3.0                      # s: a blocked loop's tracking time constant
I_LO = -700.0                       # %: lowest integrator value (a shut valve tracked against Kp x 35 K of demand)
NO_DEMAND = 0.3                     # K on the far side of the set value: the loop has no demand (release rule)
CHANGE_WAIT = 120.0                 # s: a shut valve opens only when the other has been shut this long (the integral repair)
T_RATE_STEP, T_RATE_STEP_S = 0.05, 0.1   # K per s: rate limit of the temperature the loops see (0.5 K/s)
ROGUE_TIME = 1800.0                 # s at > 95 % damper with the airflow alarm: a rogue zone
CO2_ALARM = 1200.0                  # ppm
COOL_ASSIST = (80.0, 100.0)         # % cooling valve: airflow from the mode minimum up to the room maximum
RH_BAND = 10.0                      # %RH above RH_Lim: airflow from the mode minimum up to the room maximum
TEMP_DEV = 2.0                      # K outside the active heating / cooling set value
RESET_PERIOD = 120.0               # s: the reset moves Step_Up / Step_Dn per this period
RUN_ON = 900.0                     # s the AHU runs on after the last after-hours room is empty
CLASS_COMFORT, CLASS_FAULT = 'ConfRoomComfort', 'ConfRoomFault'


def room(parent, name, bindings, params):
    """One conference room under `parent`. bindings: {input or output: 'sim' | 'none' | '/slot/path' | Node};
    params: the room's entry of rooms.json merged with the floor defaults (label, area, people, q_*, setpoints,
    air, env nodes in params['env'], the floor name). Returns {name: Node} of the points the floor needs, plus
    'ext' (external links) and 'lags'."""
    R = {'ext': [], 'lags': []}
    rf = parent.add(nb.Folder(name))
    R['_folder'] = rf
    src = '%s %s %s' % (params['floor'], name, params['label'])          # alarm source name
    info = rf.add(nb.comp('Name', 'kitControl:StringConst')).at(2, 2, 14)
    v = nb.status_value('string', '%s  %s' % (name, params['label']))
    v.name = 'out'
    info.add(v)
    IO, S, Z, C, Q, O, A = (L.Sheet(rf, 'IO'), L.Sheet(rf, 'Set'), L.Sheet(rf, 'Sensors'), L.Sheet(rf, 'Ctrl'),
                            L.Sheet(rf, 'Air'), L.Sheet(rf, 'Out'), L.Sheet(rf, 'Alarms'))
    for i, sh in enumerate((IO, S, Z, C, Q, O, A)):
        sh.f.at(2 + 12 * i, 7, 10)

    # ---------------------------------------------------------------- IO: the room's points
    # The three sensor inputs have NO fallback value (null). Measured on the station: a writable point SKIPS an
    # input whose status is fault, down or stale and takes its next level; with a fallback of 21.0 a dead sensor
    # read "21.0 {ok}" and the status never reached the check. With a null fallback the point reads {null} then,
    # and sensor_check() takes null as a fault (F1, F3).
    for q, u, prec in (('T', 'C', 1), ('RH', 'RH', 0), ('CO2', 'ppm', 0)):
        R[q] = null_fallback(IO.nw(q, 0.0, u, prec))
    R['PIR'] = IO.bw('PIR', False, 'movement', 'no movement')
    # the other analogue inputs: no fallback value either (E2: a fallback of 80 Pa read as a pressurised
    # duct with the link to the AHU dead). link_check() below gives the logic a safe value and a fault flag.
    R['Flow'] = null_fallback(IO.nw('Flow', 0.0, 'l/s', 0))
    R['Damper'] = null_fallback(IO.nw('Damper', 0.0, '%', 0))             # VAV damper position (feedback)
    R['T_Sup'] = null_fallback(IO.nw('T_Sup', 18.0, 'C', 1))              # supply air of the AHU serving the floor
    R['P_Duct'] = null_fallback(IO.nw('P_Duct', 80.0, 'Pa', 0))           # supply duct pressure (the AHU's PE1)
    R['AHU_Run'] = IO.bw('AHU_Run', False, 'running', 'stopped')           # the AHU's run state
    R['Sched'] = IO.bw('Sched', True, 'in use', 'closed')
    R['HV_Fault'] = IO.bw('HV_Fault', False, 'FAULT', 'ok')
    R['CV_Fault'] = IO.bw('CV_Fault', False, 'FAULT', 'ok')
    IO.col()
    R['VAV_SP'] = IO.nw('VAV_SP', 0.0, 'l/s', 0, 0, params['q_max'])
    # valve COMMANDS: logic at in10, an operator override wins here; what reaches the valve is Out/HV_Out, CV_Out
    R['HV'] = IO.nw('HV', 0.0, '%', 0, 0, 100)
    R['CV'] = IO.nw('CV', 0.0, '%', 0, 0, 100)

    # ---------------------------------------------------------------- Set: operator set values
    sp = params['setpoints']
    for n in ('H_Occ', 'C_Occ', 'H_Stby', 'C_Stby', 'H_Unocc', 'C_Unocc'):
        R[n] = S.nw(n, sp[n], 'C', 1, 10, 32)
    R['Offset'] = S.nw('Offset', 0.0, 'K', 1, -3, 3)
    S.col()
    air = params['air']
    R['CO2_SP'] = S.nw('CO2_SP', air['CO2_SP'], 'ppm', 0, 400, 1500)
    R['CO2_Lim'] = S.nw('CO2_Lim', air['CO2_Lim'], 'ppm', 0, 500, 2000)
    R['RH_Lim'] = S.nw('RH_Lim', air['RH_Lim'], 'RH', 0, 30, 90)
    R['Mode_Ovr'] = S.nw('Mode_Ovr', 0.0, None, 0, 0, 3)      # 0 auto, 1 occupied, 2 standby, 3 unoccupied
    R['Ovr_Time_h'] = S.nw('Ovr_Time_h', OVR_HOURS, None, 2, 0, 24)        # an override expires (0 = never)
    R['Flat_Hours'] = S.nw('Flat_Hours', FLAT_HOURS, None, 2, 0, 100)      # flat-line warning time (0 = off)
    R['HV_FaultPos'] = S.nw('HV_FaultPos', 30.0, '%', 0, 0, 100)
    S.col()
    for n in ('q_max', 'q_occ', 'q_stby', 'q_unocc'):
        R['Q_' + n[2:].capitalize()] = S.nw('Q_' + n[2:].capitalize(), float(params[n]), 'l/s', 0, 0, 1000)
    R['CHW_T'] = S.nw('CHW_T', CHW_FLOW_T, 'C', 1, 5, 25)                   # chilled water flow temperature
    R['VAV_P_Min'] = S.nw('VAV_P_Min', 40.0, 'Pa', 0, 0, 200)              # airflow alarm off below this duct pressure

    # ---------------------------------------------------------------- sensor checks (sheet Sensors, used everywhere)
    t_bad = sensor_check(Z, 'T', R['T'], 0.0, 50.0)
    co2_bad = sensor_check(Z, 'CO2', R['CO2'], 250.0, 5000.0)
    rh_bad = sensor_check(Z, 'RH', R['RH'], 0.0, 100.0)
    # inputs that are not room sensors: a source without a valid status (fault, down, stale, or no source: null) is
    # an input fault (Alm_Link). The logic reads <q>_V: the value, or the reading that is safe for its use while
    # the input is bad: no airflow (the deviation alarm is held back by Flow_Bad), damper shut (out of the pressure
    # reset: rogue), no duct pressure (airflow alarm inhibited, "no air" on the plan). T_Sup is only shown.
    link_bad = []
    for q, safe, u, prec in (('Flow', 0.0, 'l/s', 0), ('Damper', 0.0, '%', 0), ('P_Duct', 0.0, 'Pa', 0)):
        R[q + '_Bad'], R[q + '_V'] = link_check(Z, q, R[q], safe, u, prec)
        link_bad.append(R[q + '_Bad'])
    link_bad.append(link_check(Z, 'T_Sup', R['T_Sup'], None, 'C', 1)[0])
    R['Link_Bad'] = Z.or_('Link_Bad', *link_bad)
    # The loops see the last good temperature (D2). A sample-and-hold switched by T_Bad is NOT enough: the
    # new value can reach the switch before its own "bad" flag does, and the hold then keeps the bad value (measured:
    # -40 degC held, heating 100 %). So the value goes through a rate limiter (T_Dly, 0.05 K per 100 ms) whose input
    # is its own output while the value is bad: whichever of the value and the flag arrives first, a bad reading
    # moves the loops' value by one step (0.05 K = 1 % of valve) at most, and it stands still while the fault lasts.
    pre = Z.f.add(nb.Block('NumericSwitch', 'T_Pre'))
    dly = Z.blk('NumericDelay', 'T_Dly', [('in', pre)], 'C', 2,
                props={'updateTime': nb.reltime(T_RATE_STEP_S), 'maxStepSize': nb.jdouble(T_RATE_STEP)}, h=5)
    L.wire(pre, 'inSwitch', t_bad); L.wire(pre, 'inTrue', dly); L.wire(pre, 'inFalse', R['T'])
    pre.set('facets', nb.facets(units='celsius', precision=2), 'baja:Facets'); Z.place(pre, 6)
    # the limiter starts at 0 after a load or a station start: until it has caught up with the room once (T_Sync, a
    # latch), the loops get the good value directly. Caught only once the limiter has left its start value: measured
    # on a station restart, the first reading was 0.00 (in range, so "good") and equal to the limiter's 0, the latch
    # was set by that one sample and the loops saw a ramp from 0 degC for 40 s instead of the room
    t_good_now = Z.not_('T_Good_Now', t_bad)
    sync = Z.latch('T_Sync', Z.and_('T_Caught', Z.lt('T_Near', Z.abs('T_Lag_Abs', Z.sub('T_Lag', R['T'], dly, 'K', 2), 'K', 2),
                                                     T_RATE_STEP * 1.2), t_good_now,
                                    Z.gt('T_Dly_Up', dly, 1.0)), False)
    R['T_Good'] = Z.nsw('T_Good', Z.and_('T_Direct', Z.not_('T_Not_Sync', sync), t_good_now), R['T'], dly, 'C', 2)
    R['T_Bad'], R['CO2_Bad'], R['RH_Bad'] = t_bad, co2_bad, rh_bad
    R['T_Bad_D'] = Z.ton('T_Bad_D', t_bad, T_FAULT_DEBOUNCE)               # A9: 5 s before the loops react
    R['RH_Bad_D'] = Z.ton('RH_Bad_D', rh_bad, SENSOR_DEBOUNCE)             # F: the guard waits 5 s too
    for q, bad, u, prec in (('T', t_bad, 'C', 1), ('CO2', co2_bad, 'ppm', 0), ('RH', rh_bad, 'RH', 0)):
        R['Agg_' + q] = Z.nulsw('Agg_' + q, bad, R[q], u, prec)            # A1: {null} into the floor aggregates
        R[q + '_OK_N'] = Z.nsw(q + '_OK_N', bad, 0.0, 1.0, prec=0)

    # ---------------------------------------------------------------- Ctrl: occupancy mode
    R['PIR_Hold'] = C.tof('PIR_Hold', R['PIR'], PIR_OFF_DELAY)                # occupied: movement, held 15 min
    sched_mode = C.nsw('Auto_Sched', R['Sched'], 2.0, 3.0, prec=0)          # in use: standby, else unoccupied
    auto = C.nsw('Auto_Mode', R['PIR_Hold'], 1.0, sched_mode, prec=0)
    for k in (1, 2, 3):
        R['Ovr_%d' % k] = C.eq('Ovr_%d' % k, R['Mode_Ovr'], float(k))
    # A7: only 1, 2, 3 force a mode (any other value: auto); the force expires after Ovr_Time_h hours (0: never)
    valid = C.or_('Ovr_Valid', R['Ovr_1'], R['Ovr_2'], R['Ovr_3'])
    # a NEW force (Mode_Ovr changes to 1, 2 or 3, also from another mode) starts the time again: a 3 s pulse per
    # rising mode bit (3 s: the integrator executes every second). An expiry is LATCHED until then: an elapsed
    # time stays elapsed when the operator raises Ovr_Time_h afterwards (it would otherwise force the room again)
    new = C.or_('Ovr_New', *[C.and_('Ovr_%d_New' % k, R['Ovr_%d' % k],
                                    C.not_('Ovr_%d_Old' % k, C.ton('Ovr_%d_D' % k, R['Ovr_%d' % k], 3.0)))
                             for k in (1, 2, 3)])
    R['Ovr_Age'] = C.integ('Ovr_Age', 1.0, 1.0 / 3600.0, 0.0, 1000.0,
                           C.and_('Ovr_Run', valid, C.not_('Ovr_Not_New', new)), disable='zero', prec=3, kp=1e-5)
    expired = C.latch('Ovr_Expired', C.and_('Ovr_Exp_Now', C.ge('Ovr_Age_Ge', R['Ovr_Age'], R['Ovr_Time_h']),
                                            C.gt('Ovr_Time_On', R['Ovr_Time_h'], 0.0)),
                      C.or_('Ovr_Exp_Rst', new, C.not_('Ovr_Invalid', valid)))
    R['Ovr_Act'] = C.and_('Ovr_Act', valid, C.not_('Not_Expired', expired))
    R['Ovr_Auto'] = C.not_('Ovr_Auto', R['Ovr_Act'])
    R['Mode'] = C.nsw('Mode', R['Ovr_Act'], R['Mode_Ovr'], auto, prec=0)   # 1 occupied, 2 standby, 3 unoccupied
    R['Occ'] = C.eq('Occ', R['Mode'], 1.0)
    R['Stby'] = C.eq('Stby', R['Mode'], 2.0)
    R['Unocc'] = C.eq('Unocc', R['Mode'], 3.0)
    R['Mode_Text'] = C.ssw('Mode_Text', R['Occ'], 'occupied', C.ssw('Mode_Text2', R['Stby'], 'standby', 'unoccupied'))
    R['Occ_N'] = C.nsw('Occ_N', R['Occ'], 1.0, 0.0, prec=0)                # for the floor count
    C.col()
    # F2: a flat line is a maintenance warning, nothing more (no safe position, no fallback, still in the
    # aggregates, not a rogue zone): judged on occupied time only
    Z.col()
    R['Flat_W'] = Z.or_('Flat_W', *[flat_warning(Z, q, R[q], FLAT_BAND[q], R['Occ'], R['Flat_Hours'])
                                    for q in ('T', 'CO2', 'RH')])

    # ---------------------------------------------------------------- Ctrl: temperature
    h_base = C.nsw('H_Base', R['Occ'], R['H_Occ'], C.nsw('H_Base2', R['Stby'], R['H_Stby'], R['H_Unocc'], 'C'), 'C')
    c_base = C.nsw('C_Base', R['Occ'], R['C_Occ'], C.nsw('C_Base2', R['Stby'], R['C_Stby'], R['C_Unocc'], 'C'), 'C')
    ofs = C.nsw('Ofs_Act', R['Unocc'], 0.0, C.limit('Ofs_Lim', R['Offset'], -3.0, 3.0, 'K'), 'K')
    R['H_SP'] = C.add('H_SP', h_base, ofs, u='C')
    R['C_SP'] = C.max('C_SP', C.add('C_SP_Ofs', c_base, ofs, u='C'), C.add('C_SP_Min', R['H_SP'], 1.0, u='C'), u='C')
    C.col()
    t_ok_d = C.not_('T_OK_D', R['T_Bad_D'])
    # heating -> dead band -> cooling: two PI loops (sheet Loops) that track what really reaches their valve while
    # anything else decides it (interlock, guard, fault position, an operator override): no jump when it ends
    LP = L.Sheet(rf, 'Loops')
    LP.f.at(2 + 12 * 7, 7, 10)
    R['_loops'] = LP
    # comfort state for the page (temperature band); a faulted sensor says so
    R['Too_Cold'] = C.and_('Too_Cold', C.lt('Too_Cold_C', R['T'], C.sub('Cold_Lim', R['H_SP'], 0.5, 'C')), t_ok_d)
    R['Too_Warm'] = C.and_('Too_Warm', C.gt('Too_Warm_C', R['T'], C.add('Warm_Lim', R['C_SP'], 0.5, u='C')), t_ok_d)
    R['Comfort_Text'] = C.ssw('Comfort_Text', t_bad, 'SENSOR FAULT', C.ssw('Comfort_Text1', R['Too_Cold'], 'too cold',
                              C.ssw('Comfort_Text2', R['Too_Warm'], 'too warm', 'comfortable')))
    C.col()
    # A8: dew point, the Magnus formula itself (LogNatural): g = ln(RH / 100) + 17.62 T / (243.12 + T),
    # T_Dew = 243.12 g / (17.62 - g). From the temperature the loops see (never a bad reading); RH faulted: RH_Lim
    # (the guard is on then anyway); RH held at 1 % or more (ln 0)
    rh_dp = O.max('RH_DP_Pos', O.nsw('RH_DP', rh_bad, R['RH_Lim'], R['RH'], 'RH', 0), 1.0, u='RH', prec=0)
    dp_ln = O.blk('LogNatural', 'Dp_Ln', [('inA', O.div('Dp_Frac', rh_dp, 100.0, prec=4))], prec=4)
    dp_tt = O.div('Dp_TT', O.mul('Dp_17T', R['T_Good'], 17.62, prec=2), O.add('Dp_T243', R['T_Good'], 243.12, u='C', prec=2),
                  prec=4)
    dp_g = O.add('Dp_G', dp_ln, dp_tt, prec=4)
    R['T_Dew'] = O.div('T_Dew', O.mul('Dp_Num', dp_g, 243.12, prec=2), O.sub('Dp_Den', 17.62, dp_g, prec=4), 'C', 2)
    dp_lim = O.sub('Dp_Lim', R['CHW_T'], 2.0, 'C')
    dp_raw = O.latch('DP_Raw', O.ge('DP_Set', R['T_Dew'], dp_lim), O.lt('DP_Rst', R['T_Dew'], O.sub('Dp_Lim_Lo', dp_lim, 0.5, 'C')))
    # 60 s on and off; temperature or RH faulted (each debounced 5 s: a spike does not shut the cooling): guard on,
    # the dew point is not known
    dp_on = O.delay('DP_Delay', dp_raw, DP_DELAY, DP_DELAY)
    R['DP_Limit'] = O.or_('DP_Limit', dp_on, R['T_Bad_D'], R['RH_Bad_D'])
    O.col()

    # ---------------------------------------------------------------- Air: airflow
    R['Q_Min'] = Q.nsw('Q_Min', R['Occ'], R['Q_Occ'], Q.nsw('Q_Min2', R['Stby'], R['Q_Stby'], R['Q_Unocc'], 'l/s', 0),
                       'l/s', 0)
    co2_lim = Q.max('CO2_Lim_Eff', R['CO2_Lim'], Q.add('CO2_SP_50', R['CO2_SP'], 50.0, u='ppm', prec=0), u='ppm', prec=0)
    d_co2 = Q.ramp('D_CO2', R['CO2'], R['CO2_SP'], co2_lim, R['Q_Min'], R['Q_Max'], 'l/s', 0)
    d_cool = Q.ramp('D_Cool', R['CV'], COOL_ASSIST[0], COOL_ASSIST[1], R['Q_Min'], R['Q_Max'], 'l/s', 0)
    d_rh = Q.ramp('D_RH', R['RH'], R['RH_Lim'], Q.add('RH_Lim_Hi', R['RH_Lim'], RH_BAND, u='RH', prec=0),
                  R['Q_Min'], R['Q_Max'], 'l/s', 0)
    Q.col()
    # A6: a faulted CO2 / RH sensor: its demand falls back to a fixed airflow (occupied: minimum + half the span)
    q_mid = Q.add('Q_Mid', R['Q_Min'], Q.mul('Q_Half', Q.sub('Q_Span', R['Q_Max'], R['Q_Min'], 'l/s', 0), 0.5,
                                             u='l/s', prec=0), u='l/s', prec=0)
    q_fb = Q.nsw('Q_Fallback', R['Occ'], q_mid, R['Q_Min'], 'l/s', 0)
    R['D_CO2_F'] = Q.nsw('D_CO2_F', co2_bad, q_fb, d_co2, 'l/s', 0)
    R['D_RH_F'] = Q.nsw('D_RH_F', rh_bad, q_fb, d_rh, 'l/s', 0)
    q = Q.max('Q_Demand', R['D_CO2_F'], d_cool, R['D_RH_F'], R['Q_Min'], u='l/s', prec=0)
    R['Q_SP'] = Q.min('Q_SP', q, R['Q_Max'], u='l/s', prec=0)
    in10(R['VAV_SP'], R['Q_SP'])
    R['D_CO2'], R['D_Cool'], R['D_RH'] = d_co2, d_cool, d_rh
    R['Flow_Pct'] = Q.mul('Flow_Pct', Q.div('Flow_Rel', R['Flow_V'], R['Q_Max'], prec=3), 100.0, u='%', prec=0)
    Q.col()
    # booleans for the floor plan's animation (a Px symbol swaps by a boolean only)
    R['Air_Up'] = Q.gt('Air_Up', R['Flow_V'], Q.add('Q_Min_2', R['Q_Min'], 2.0, u='l/s', prec=0))
    R['Air_On'] = Q.and_('Air_On', Q.gt('Flow_On', R['Flow_V'], 1.0), Q.gt('Duct_On', R['P_Duct_V'], 10.0))
    R['Damper_Open'] = Q.gt('Damper_Open', R['Damper_V'], 2.0)

    # the two loops (now that the final values exist as blocks to track)
    hv_out = O.f.add(nb.Block('NumericSwitch', 'HV_Out'))
    cv_out = O.f.add(nb.Block('NumericSwitch', 'CV_Out'))
    R['Heat_PID'], heat_blk, heat_ilk = pi_loop(R['_loops'], 'Heat', R['H_SP'], R['T_Good'], hv_out, True)
    R['Cool_PID'], cool_blk, cool_ilk = pi_loop(R['_loops'], 'Cool', R['C_SP'], R['T_Good'], cv_out, False)
    in10(R['HV'], R['Heat_PID'])
    in10(R['CV'], R['Cool_PID'])

    # ---------------------------------------------------------------- Out: what really reaches the valves (A2, A8, A9)
    hv_d = O.f.add(nb.Block('StatusDemux', 'HV_Dmx')); nb.link(R['HV'], 'out', hv_d, 'inNumeric'); O.place(hv_d, 10)
    cv_d = O.f.add(nb.Block('StatusDemux', 'CV_Dmx')); nb.link(R['CV'], 'out', cv_d, 'inNumeric'); O.place(cv_d, 10)
    cool_wins = O.and_('Cool_Wins', (cv_d, 'overridden'), O.not_('HV_Not_Forced', (hv_d, 'overridden')))
    O.col()
    # A9: the safe position at once on a (debounced) fault. Back to the command over a 20 s blend, but only
    # TOWARDS OPEN: a command below the fault position is taken at once (the release rule: a valve without demand
    # shuts at once; the blend used to hold the heating open for a minute in a room above its set value: E1).
    # The lag follows the FAULT (1 while faulted), so it starts at 0 after a load = no fault, no blend: a lag of
    # "1 = normal" started at 0 and put every room at the fault position for the first minute after each apply.
    flt_lag = O.lag('Ret_Lag', O.nsw('Ret_Tgt', R['T_Bad_D'], 1.0, 0.0, prec=0), 20.0, None, 2, 0.0, 1.0, R['lags'])
    ret_w = O.nsw('Ret_W', R['T_Bad_D'], 0.0, O.sub('Ret_Up', 1.0, flt_lag, None, 2), prec=2)
    hv_bl = O.add('HV_Blend_V', R['HV_FaultPos'], O.mul('HV_Blend', ret_w, O.sub('HV_Dev', R['HV'], R['HV_FaultPos'], '%', 0),
                                                        u='%', prec=1), u='%', prec=1)
    hv_f = O.nsw('HV_F', R['T_Bad_D'], R['HV_FaultPos'], O.min('HV_F_Ret', R['HV'], hv_bl, u='%', prec=1), '%', 1)
    cv_f = O.mul('CV_F', ret_w, R['CV'], u='%', prec=1)
    cv_dp = O.min('CV_DP', cv_f, O.nsw('CV_DP_Max', R['DP_Limit'], 0.0, 100.0, '%', 0), u='%', prec=1)
    O.col()
    hv_req, cv_req = O.gt('HV_Req', hv_f, OPEN), O.gt('CV_Req', cv_dp, OPEN)
    heat_yield = O.and_('Heat_Yield', hv_req, cv_req, cool_wins)
    cool_yield = O.and_('Cool_Yield', hv_req, cv_req, O.not_('Heat_Wins', cool_wins))
    # a valve opens only 1 s after the other's FINAL value is shut: no order of link events can give an overlap.
    # And (the integral repair) a SHUT valve opens only when the other has been shut for CHANGE_WAIT: a wrong temperature for a
    # few seconds swung the room into the other side's demand, the other valve opened, and the loop that had to yield
    # (blocked, no demand) lost its integral. The wait only stops a shut valve from opening: an open valve keeps its
    # permission (the other one is shut) and goes on with its loop at once. A sensor fault (the fault position) and a
    # valve in manual end the wait. Price: a real change-over from heating to cooling comes up to 2 min later.
    cv_shut, hv_shut = O.le('CV_Shut', cv_out, OPEN), O.le('HV_Shut', hv_out, OPEN)
    # after a station start or a load every timer starts at 0, so the wait would hold BOTH valves shut for 120 s
    # (measured on a restart: the heating valve at 0 % for exactly 120 s, room 2.8 K down). The first CHANGE_WAIT
    # after a start counts as waited: the 1 s interlock still keeps the two valves from overlapping.
    start_win = O.lt('Start_Window', O.integ('Up_Wait', 1.0, 1.0, 0.0, 600.0, True, 'hold', 's', 0, kp=1e-5),
                     CHANGE_WAIT)   # seconds since the start (a LoopPoint clock: see pi_loop)
    heat_perm = O.and_('Heat_Perm', O.ton('Heat_Perm_1', cv_shut, 1.0),
                       O.or_('Heat_Wait_Ok', O.ton('Heat_Wait', cv_shut, CHANGE_WAIT), hv_d_open := O.gt('HV_Open_Now', hv_out, OPEN),
                             R['T_Bad_D'], (hv_d, 'overridden'), start_win))
    cool_perm = O.and_('Cool_Perm', O.ton('Cool_Perm_1', hv_shut, 1.0),
                       O.or_('Cool_Wait_Ok', O.ton('Cool_Wait', hv_shut, CHANGE_WAIT), O.gt('CV_Open_Now', cv_out, OPEN),
                             R['T_Bad_D'], (cv_d, 'overridden'), start_win))
    O.col()
    for out, perm, yld, val in ((hv_out, heat_perm, heat_yield, hv_f), (cv_out, cool_perm, cool_yield, cv_dp)):
        L.wire(out, 'inSwitch', O.and_(out.name + '_Ok', perm, O.not_(out.name + '_NoYield', yld)))
        L.wire(out, 'inTrue', val)
        L.wire(out, 'inFalse', 0.0)
        out.set('facets', nb.facets(units='percent', precision=0), 'baja:Facets')
        O.place(out, 7)
    R['HV_Out'], R['CV_Out'] = hv_out, cv_out
    # "a valve is held back": shown for as long as it is. The command cannot tell: a blocked loop tracks its command
    # down to 0 within seconds (pi_loop), so a word derived from the command faded after a minute while the room
    # went on overheating beside a forced heating valve (seen while staging the screenshots). Held = the loop
    # WANTS (the room is past its set value) and has no permission (the other valve is open, or the guard is on).
    # WANT_BAND inside the set value counts as wanting: a loop in steady control sits AT its set value, and the word
    # must not flicker with the sensor noise the moment the valve is taken away
    cool_want = O.gt('Cool_Want', R['T_Good'], O.add('Cool_Want_T', R['C_SP'], -WANT_BAND, u='C', prec=1))
    heat_want = O.lt('Heat_Want', R['T_Good'], O.add('Heat_Want_T', R['H_SP'], WANT_BAND, u='C', prec=1))
    t_ok = O.not_('T_Not_Bad', R['T_Bad_D'])
    held = O.or_('Held', O.and_('Cool_Held', cool_want, O.not_('Cool_NoPerm', cool_perm), t_ok),
                 O.and_('Heat_Held', heat_want, O.not_('Heat_NoPerm', heat_perm), t_ok))
    # three different things, three words (E3: a sensor fault read "INTERLOCK"): the valve interlock; the
    # condensation guard holding a wanted cooling back; the fault position (the plan says SENSOR FAULT, not this)
    R['Ilk_Act'] = O.or_('Ilk_Act', heat_yield, cool_yield, held)
    R['Guard_Act'] = O.and_('Guard_Act', R['DP_Limit'], cool_want, t_ok)
    R['Cond_Hold'] = O.and_('Cond_Hold', dp_on, cool_want, t_ok, O.not_('RH_Not_Bad', R['RH_Bad_D']))
    # a valve in manual (an operator override of the command point, any level): said on the plan and the pop-up
    R['HV_Man'] = O.or_('HV_Man', (hv_d, 'overridden'))
    R['CV_Man'] = O.or_('CV_Man', (cv_d, 'overridden'))
    R['Man'] = O.or_('Man', R['HV_Man'], R['CV_Man'])
    # the named holds of each loop (the integral repair): each is a signal of its own, taken at once
    blend = O.lt('Ret_Blend', ret_w, 1.0)                     # fault position, or the 20 s blend back from it
    L.wire(heat_blk, 'inA', O.or_('Heat_Hold', R['T_Bad_D'], blend, R['HV_Man'], heat_yield,
                                  O.not_('Heat_Perm_No', heat_perm)))
    L.wire(cool_blk, 'inA', O.or_('Cool_Hold', R['T_Bad_D'], blend, R['CV_Man'], cool_yield,
                                  R['DP_Limit'], O.not_('Cool_Perm_No', cool_perm)))
    # 3e: the interlock holds (the other valve open or not yet shut long enough, the yield) freeze the integral with demand
    L.wire(heat_ilk, 'inA', O.or_('Heat_Ilk_H', heat_yield, O.not_('Heat_Perm_No2', heat_perm)))
    L.wire(cool_ilk, 'inA', O.or_('Cool_Ilk_H', cool_yield, O.not_('Cool_Perm_No2', cool_perm)))
    R['Hold_Text'] = O.ssw('Hold_Text', R['Ilk_Act'],
                           O.ssw('Hold_Text1', R['Guard_Act'], 'INTERLOCK and GUARD hold the valves', 'INTERLOCK: the other valve is open'),
                           O.ssw('Hold_Text2', R['Guard_Act'], 'GUARD: cooling held shut, condensation risk',
                                 O.ssw('Hold_Text3', O.and_('Guard_Idle', dp_on, t_ok), 'condensation guard on, no cooling asked', '')))
    O.col()
    # B1: a latch that records any moment with both final values above 1 %; reset by its pulse (action fire)
    R['Ilk_Reset'] = O.pulse('Ilk_Reset', None, 1.0)
    R['Both_Open'] = O.latch('Both_Open', O.and_('Both_Now', O.gt('HV_Open', hv_out, OPEN), O.gt('CV_Open', cv_out, OPEN)),
                             R['Ilk_Reset'])
    R['Heat_On'] = O.gt('Heat_On', hv_out, OPEN)
    R['Cool_On'] = O.gt('Cool_On', cv_out, OPEN)
    R['Heat_Act'] = O.gt('Heat_Act', hv_out, 5.0)
    R['Cool_Act'] = O.gt('Cool_Act', cv_out, 5.0)

    # ---------------------------------------------------------------- Alarms (A4: inhibits)
    sens_now = A.or_('Sensor_Now', t_bad, co2_bad, rh_bad)
    co2_l = A.latch('CO2_Hi_L', A.and_('CO2_Set', A.gt('CO2_High', R['CO2'], CO2_ALARM), A.not_('CO2_Good', co2_bad)),
                    A.or_('CO2_Rst', A.lt('CO2_Back', R['CO2'], CO2_ALARM - CO2_HYST), co2_bad))
    co2_hi = A.ton('CO2_High_D', co2_l, ALM['CO2'])
    A.col()
    # temperature: against the mode's set values, not within 60 min of a mode change (each mode held 60 min)
    R['Mode_Stable'] = A.or_('Mode_Stable', A.ton('Occ_Held', R['Occ'], MODE_HOLD), A.ton('Stby_Held', R['Stby'], MODE_HOLD),
                             A.ton('Unocc_Held', R['Unocc'], MODE_HOLD))
    dev = A.or_('T_Dev', A.lt('T_Dev_Lo', R['T'], A.sub('T_Dev_LoLim', R['H_SP'], TEMP_DEV, 'C')),
                A.gt('T_Dev_Hi', R['T'], A.add('T_Dev_HiLim', R['C_SP'], TEMP_DEV, u='C')))
    temp_d = A.ton('Temp_Dev_D', A.and_('Temp_Dev', dev, A.not_('Not_Unocc', R['Unocc']), t_ok_d, R['Mode_Stable']),
                   ALM['Temp'])
    sens_d = A.ton('Sensor_D', sens_now, ALM['Sensor'])
    link_d = A.ton('Link_D', R['Link_Bad'], ALM['Sensor'])
    A.col()
    # airflow: only with the AHU running for 5 min and the duct above its minimum pressure
    fan_ok = A.ton('Fan_Ok_D', R['AHU_Run'], FAN_SETTLE)
    err = A.abs('VAV_Err', A.sub('VAV_Diff', R['Flow_V'], R['VAV_SP'], 'l/s', 0), 'l/s', 0)
    tol = A.max('VAV_Tol', A.mul('VAV_Tol20', R['VAV_SP'], 0.2, u='l/s', prec=0), 10.0, u='l/s', prec=0)
    R['VAV_Dev'] = A.and_('VAV_Dev', A.gt('VAV_Dev_C', err, tol), fan_ok, A.ge('P_Ok', R['P_Duct_V'], R['VAV_P_Min']),
                           A.not_('Flow_Good', R['Flow_Bad']))
    vav_d = A.ton('VAV_Dev_D', R['VAV_Dev'], ALM['VAV'])
    A.col()
    alarms = [('Alm_CO2', co2_hi, CLASS_COMFORT, 'CO2 high (above %d ppm for %d min)' % (CO2_ALARM, ALM['CO2'] / 60)),
              ('Alm_Temp', temp_d, CLASS_COMFORT, 'temperature deviation'),
              ('Alm_Sensor', sens_d, CLASS_FAULT, 'room sensor fault'),
              ('Alm_VAV', vav_d, CLASS_FAULT, 'VAV airflow deviation'),
              ('Alm_HV', R['HV_Fault'], CLASS_FAULT, 'heating valve fault'),
              ('Alm_CV', R['CV_Fault'], CLASS_FAULT, 'cooling valve fault'),
              # only while the guard holds back a cooling that is wanted, and not for a faulted sensor (its own
              # alarm says that): a humid room that asks for no cooling is not in alarm (E4)
              ('Alm_Cond', R['Cond_Hold'], CLASS_COMFORT, 'condensation risk (cooling held shut)'),
              ('Alm_Link', link_d, CLASS_FAULT, 'an input has no valid source (airflow, damper, duct pressure or supply air)')]
    for n, cond, cls, text in alarms:
        p = A.bw(n, False, 'ALARM', 'normal')
        in10(p, cond)
        p.add(nb.alarm_ext('AlarmExt', nb.boolean_cos(True), alarm_class=cls, source_name='%s %s' % (src, n[4:]),
                           offnormal_text='%s: %s' % (name, text), normal_text='%s: %s normal' % (name, text)))
        R[n] = p
    A.col()
    R['Any_Alarm'] = A.or_('Any_Alarm', *[R[n] for n, _, _, _ in alarms])
    R['Alm_N'] = A.nsw('Alm_N', R['Any_Alarm'], 1.0, 0.0, prec=0)
    # A5: a rogue zone does not drive the duct pressure reset (damper > 95 % for 30 min with its airflow alarm, or a
    # sensor fault)
    R['Rogue'] = A.or_('Rogue', A.ton('Rogue_Dmp', A.and_('Rogue_C', A.gt('Dmp_95', R['Damper_V'], 95.0), R['Alm_VAV']),
                                      ROGUE_TIME), sens_d, A.ton('Dmp_Bad_D', R['Damper_Bad'], ALM['Sensor']))
    R['Dmp_Elig'] = A.nsw('Dmp_Elig', R['Rogue'], 0.0, R['Damper_V'], '%', 0)
    R['Rogue_Name'] = A.ssw('Rogue_Name', R['Rogue'], name, '')
    # the maintenance warning: its own point and class, not part of Any_Alarm (the room is not "in alarm")
    R['Wrn_Sensor'] = A.bw('Wrn_Sensor', False, 'CHECK', 'normal')
    in10(R['Wrn_Sensor'], R['Flat_W'])
    R['Wrn_Sensor'].add(nb.alarm_ext('AlarmExt', nb.boolean_cos(True), alarm_class=CLASS_MAINT,
                                     source_name='%s Sensor check' % src,
                                     offnormal_text='%s: a room sensor has not moved for %g h of occupied time: check it' % (name, FLAT_HOURS),
                                     normal_text='%s: room sensors moving' % name))
    # the plan's valve word(s): ROGUE and FORCED have their own places on the tile (nothing masks them)
    R['Status_Text'] = A.ssw('Status_Text', R['Man'],
                             A.ssw('Status_TextM', R['Ilk_Act'], 'INTERLOCK MANUAL', A.ssw('Status_TextMG', R['Guard_Act'], 'GUARD MANUAL', 'MANUAL')),
                             A.ssw('Status_Text2', R['Ilk_Act'], 'INTERLOCK', A.ssw('Status_Text3', R['Guard_Act'], 'GUARD',
                                   A.ssw('Status_Text4', R['Flat_W'], 'SENSOR CHK', ''))))

    # ---------------------------------------------------------------- the room's model and the bindings
    sim = make_sim.room_sim(rf, R, params)
    sim.f.at(2 + 12 * 8, 7, 10)
    R['lags'] += sim.lags
    for n in INPUTS:
        b = bindings.get(n, 'none')
        if isinstance(b, nb.Node):
            in10(R[n], b)
        elif b == 'sim':
            in10(R[n], sim.out[n])
        elif isinstance(b, str) and slot_path(b):
            R['ext'].append((slot_path(b) + '/out', None, n))              # source outside -> IO/<n>/in10
        elif b != 'none':
            raise ValueError('%s: binding %s=%r unknown' % (name, n, b))
    for n, fin in (('VAV_SP', 'IO/VAV_SP'), ('HV', 'Out/HV_Out'), ('CV', 'Out/CV_Out')):   # the model reads these
        b = bindings.get(n, 'sim')
        if isinstance(b, str) and slot_path(b):
            R['ext'].append(('%s/%s/%s/out' % ('/' + params['floor'], name, fin), slot_path(b) + '/in10', n))
    for n in ('T', 'CO2'):
        h = nb.NumericIntervalHistoryExt('Trend', interval_s=10)
        h.set('historyName', '%s_%s' % (name, n), 'baja:Format')            # unique: every room has an IO/T
        R[n].add(h)
    rf.add(nb.PxView('Room', 'file:^px/confroom/Room.px'))
    return R


def slot_path(b):
    """'/A/B' or 'station:|slot:/A/B' -> '/A/B'; anything else (sim, none, floor) -> None."""
    b = b[len('station:|slot:'):] if b.startswith('station:|slot:') else b
    return b.rstrip('/') if b.startswith('/') else None


def null_fallback(pt):
    """A writable point without a fallback value: when no input level is valid it reads {null}, not a number."""
    fb = [c for c in pt.children if getattr(c, 'name', None) == 'fallback'][0]
    fb.add(nb.Node('status', value=nb.status('null')))
    return pt


def sensor_check(A, n, pt, lo, hi):
    """true while the sensor is FAULTED (F1): the status its source brings is fault, down, stale or null
    (IO/<n> skips such an input and, having no fallback value, reads {null}: see room(); an operator override
    with a bad status would show its own flag), or
    the value is out of lo..hi (not-a-number too: the in-range test is false). Nothing else: a value that stands
    still is not a fault (flat_warning)."""
    dm = A.f.add(nb.Block('StatusDemux', n + '_Status'))
    nb.link(pt, 'out', dm, 'inNumeric')
    A.place(dm, 10)
    st = A.or_(n + '_St_Bad', (dm, 'fault'), (dm, 'down'), (dm, 'stale'), (dm, 'nullStatus'))
    rng = A.not_(n + '_Out_Rng', A.and_(n + '_In_Rng', A.ge(n + '_Lo', pt, lo), A.le(n + '_Hi', pt, hi)))
    return A.or_(n + '_Bad', rng, st)


def link_check(S, n, pt, safe, u, prec):
    """(bad, value for the logic) of an input that is not a room sensor: bad = the status its source brings is
    fault, down, stale or null (the point has no fallback value). The value: the input, or `safe` while bad
    (safe None: no value made, the input is only shown)."""
    dm = S.f.add(nb.Block('StatusDemux', n + '_Status'))
    nb.link(pt, 'out', dm, 'inNumeric')
    S.place(dm, 10)
    bad = S.or_(n + '_Bad', (dm, 'fault'), (dm, 'down'), (dm, 'stale'), (dm, 'nullStatus'))
    return bad, (None if safe is None else S.nsw(n + '_V', bad, safe, pt, u, prec))


def flat_warning(A, n, pt, band, occ, hours):
    """A maintenance warning: the value has not moved by `band` (one sensor resolution) for `hours` of OCCUPIED time
    (people make CO2 and heat move; an empty room may read flat for days). `<n>_Flat_Age` counts hours while the
    room is occupied and the value stands still, holds while the room is not occupied, and goes to 0 when the value
    moves: the warning clears by itself. The reference is taken only when the value has moved away from it."""
    ref = A.f.add(nb.Block('NumericSwitch', n + '_Ref'))         # sample and hold: follows only when moved
    moved = A.gt(n + '_Moved', A.abs(n + '_Dev', A.sub(n + '_Diff', pt, ref, prec=2), prec=2), band)
    # the hold starts {null} after a load: a null reference counts as moved, so it takes the value at once
    rdm = A.f.add(nb.Block('StatusDemux', n + '_Ref_St'))
    nb.link(ref, 'out', rdm, 'inNumeric')
    A.place(rdm, 10)
    take = A.or_(n + '_Take', moved, (rdm, 'nullStatus'))
    L.wire(ref, 'inSwitch', take); L.wire(ref, 'inTrue', pt); L.wire(ref, 'inFalse', ref)
    A.place(ref, 6)
    # `moved` lasts only until the reference has followed: stretched to 3 s so the 1 s integrator sees it
    still = A.not_(n + '_Still', A.tof(n + '_Moved_S', take, 3.0))
    age = A.integ(n + '_Flat_Age', A.nsw(n + '_Flat_Cnt', occ, 1.0, 0.0, prec=0), 1.0 / 3600.0, 0.0, 1000.0, still,
                  disable='zero', prec=3, kp=1e-5)
    return A.and_(n + '_Flat_W', A.ge(n + '_Flat_Ge', age, hours), A.gt(n + '_Flat_On', hours, 0.0))


def pi_loop(S, n, sp, pv, applied, reverse, kp=None, ti=None, tt=TRACK_TT):   # -> cmd, blocked (Or), freeze (Or)
    """A PI built from proven blocks: u = Kp e + I, the valve command is u cut to 0..100, I a LoopPoint as pure
    integrator (0..100 in normal operation; down to I_LO while a shut valve is tracked against demand).

    Not blocked: I integrates Kp / Ti e, except when u is at a limit and e pushes it further (conditional
    integration: no wind-up).

    Blocked = what really reaches the valve (`applied`, the final value) differs from the command by more than OPEN
    (interlock, condensation guard, fault position, an operator override). The release rule (D2):
      - a block never ADDS demand: I only tracks DOWN, so that u <= applied (time constant tt). When the block ends
        the valve goes on from the applied value or from the loop's own lower value: it never steps open, opening
        goes at the loop's pace.
      - no demand (the measurement more than NO_DEMAND on the far side of the set value): I wears off as the plain
        integral would (Kp / Ti e) and only while u > 0, so it stops where the valve would be shut. The integral repair: the
        earlier rule (I to 0 in 3 s) emptied the kept load after a few seconds of a wrong value or a hand operation,
        and the valve started from 0 when demand came back (measured: hand 100 % for 180 s, valve 29.7 % too closed,
        room 1.1 K too cold). Price: a valve released after a hold with no demand can open to u = I + P at once
        (the kept load less the P part), not from the applied value.
    u below 0 with demand (after a load the integrator starts at I_LO): pulled up to u = 0, never further.

    Interlock with demand (the integral repair, 3e / 3f): while the loop is held by the valve interlock (the other valve open,
    its yield, or the change-over wait: `freeze`, wired by the caller), has demand, AND was in use when the
    interlock came (`_In_Use`: its own valve open before; see below), I is FROZEN, and on release the valve comes
    back with P + the kept I, as a plain PI would. A loop whose valve was shut when the interlock came tracks as
    before (bumpless from the applied value): 3e froze it too, and its idle integral (where it had stopped at u = 0
    in the dead band, up to Kp x 3 K) came back with P: after a hand of 1200 / 3600 s at 100 % heating the cooling
    opened for 100 / 110 s and the room ended 1.17 / 1.55 K colder than its twin (3c: 0.25 / 0.23 K); and in a
    change-over the cooling waited with I frozen at -9 % and started later (seq: room 25.18 degC, 3d 24.55). Measured on 3d (the bumpless rule above for this hold
    too): after 1 min of forced cooling with the room 12 K below its set value the heating restarted from 0 and was
    at 19.6 % after 600 s (the published build: 35 % within 20 s): a bumpless start out of a standing error cancels
    the P part. The other holds (fault position, a valve in manual, the condensation guard) keep the bumpless rule:
    the operator or the fault set the valve, and hand to auto must not step. An interlock and another hold at the
    same time: frozen. A frozen I is the load the loop had before the interlock, bounded I_LO..100 like any I; after
    hours the room has moved, but the error is in P at once and I goes on from the old load at the plain rate, so an
    old value costs at most what a wrong load estimate costs a plain PI."""
    kp, ti = kp or T_GAIN, ti or T_TI
    e = S.sub(n + '_E', sp, pv, 'K', 2) if reverse else S.sub(n + '_E', pv, sp, 'K', 2)
    rate = S.f.add(nb.Block('NumericSwitch', n + '_Rate'))
    i = S.integ(n + '_I', rate, 1.0, I_LO, 100.0, True, 'hold', '%', 2)
    p = S.mul(n + '_P', e, kp, u='%', prec=2)
    u = S.add(n + '_U', p, i, u='%', prec=2)
    cmd = S.limit(n + '_PID', u, 0.0, 100.0, '%', 1)
    S.col()
    e_pos = S.gt(n + '_E_Pos', e, 0.0)
    demand = S.gt(n + '_Demand', e, -NO_DEMAND)
    # blocked: the NAMED holds only, at once (wired into inA by the caller: interlock and change-over wait,
    # condensation guard, fault position and its blend, operator override). The integral repair, measured: a gap between command
    # and final value read as "blocked" took the loop's own fast moves for a hold (the final value one block cycle
    # behind) and with no demand that emptied the integral: a wrong sensor value for 2 s cost up to 63 % of it. A gap
    # read only after 2 s was the same fault: while the command follows the rate-limited temperature (0.5 K/s) the
    # gap stays above 0.5 % for as long as the ramp lasts. Every hold in this template reports itself; the gap is
    # still shown (`_Gap_B`) for the operator, not used. Price: a hold that does not report itself (a valve stuck)
    # is not tracked; conditional integration still stops the integrator at 0 and 100 % of u.
    S.gt(n + '_Gap_B', S.abs(n + '_Gap', S.sub(n + '_Gap_D', applied, cmd, '%', 2), '%', 2), OPEN)
    blocked = S.blk('Or', n + '_Blocked', [])
    below = S.and_(n + '_Below', S.lt(n + '_U_Neg', u, -OPEN), e_pos)
    track = S.or_(n + '_Tracking', blocked, below)
    # with demand: u -> min(applied, max(u, 0)): down to the applied value, up only as far as 0
    u_tgt = S.min(n + '_U_Tgt', applied, S.max(n + '_U_Pos', u, 0.0, u='%', prec=2), u='%', prec=2)
    trk_d = S.mul(n + '_Track', S.sub(n + '_Trk_D', u_tgt, u, '%', 2), 1.0 / tt, u='%', prec=3)
    ki_e = S.mul(n + '_Ki_E', e, kp / ti, u='%', prec=4)
    trk_n = S.nsw(n + '_Drop', S.gt(n + '_U_Pos_B', u, 0.0), ki_e, 0.0, '%', 4)   # no demand: plain, stops at u = 0
    trk = S.nsw(n + '_Trk', demand, trk_d, trk_n, '%', 3)
    S.col()
    windup = S.or_(n + '_Windup', S.and_(n + '_At_Hi', S.ge(n + '_U_Hi', u, 100.0), e_pos),
                   S.and_(n + '_At_Lo', S.le(n + '_U_Lo', u, 0.0), S.lt(n + '_E_Neg', e, 0.0)))
    integ = S.nsw(n + '_Rate_I', windup, 0.0, ki_e, '%', 4)
    # restart (the integral repair): the station keeps no block state over a stop / start, so the integrator starts at its
    # floor and the valve from 0 (measured: README). Tried and dropped: the integrator kept in the fallback of a
    # NumericWritable (saved with the station: config.bog held 24.78 %); at the start the link from the integrator
    # wrote its start value 0 into that fallback before any block could hold it, so the saved value was lost.
    run = S.nsw(n + '_Rate_R', track, trk, integ, '%', 4)
    freeze = S.blk('Or', n + '_Ilk', [])                      # interlock hold, wired by the caller (3e)
    # 3f: freeze only a loop that was IN USE when the interlock came. In_Use sets while the loop's own final value is
    # open (applied > OPEN) and no interlock holds it; it resets while the final value is shut (<= OPEN) with no
    # interlock (its own loop shut it); while an interlock holds, it keeps its state. After a station start it is
    # false (no block state survives) until the valve opens again.
    ilk_no = S.not_(n + '_Ilk_No', freeze)
    in_use = S.latch(n + '_In_Use', S.and_(n + '_Use_Set', S.gt(n + '_App_Open', applied, OPEN), ilk_no),
                     S.and_(n + '_Use_Rst', S.le(n + '_App_Shut', applied, OPEN), ilk_no))
    frozen = S.and_(n + '_Frozen', freeze, demand, in_use)
    L.wire(rate, 'inSwitch', frozen); L.wire(rate, 'inTrue', 0.0); L.wire(rate, 'inFalse', run)
    rate.set('facets', nb.facets(units='percent', precision=4), 'baja:Facets')
    S.place(rate, 6)
    S.col()
    return cmd, blocked, freeze


def floor(root, cfg):
    F = {'rooms': [], 'ext': [], 'lags': [], 'ext_abs': []}
    fl = root.add(nb.Folder(cfg['floor']))
    F['_folder'] = fl
    SC, SIM = L.Sheet(fl, 'Schedules'), L.Sheet(fl, 'SIM')
    # the building's weekly schedule, closed on the days of the holiday calendar; the rooms' standby / unoccupied
    # decision and AHU01's time program follow it. Manual override: its `in` (set .../Building/in true|false|null)
    sch = cfg['schedule']
    sched = SC.place(SC.f.add(ns.boolean_schedule('Building', week=sch['week'], default=False,
                                                  trueText='in use', falseText='closed')), 6)
    SC.place(SC.f.add(ns.calendar('Holidays', {k: (ns.date(*v) if len(v) == 3 else ns.date_range(*v))
                                               for k, v in ((k, [tuple(x) if isinstance(x, list) else x for x in v])
                                                            for k, v in sch['holidays'].items())})), 6)
    ns.special_event(sched, 'Holidays', ns.reference('slot:/%s/Schedules/Holidays' % cfg['floor']),
                     [('00:00', '00:00', False)])
    F['sched'] = sched
    env = {}
    for n, u, lo, hi in (('OT', 'C', -30, 40), ('RH_Base', 'RH', 5, 90),
                         ('CO2_Out', 'ppm', 350, 600)):
        env[n] = SIM.nw(n, cfg['env'][n], u, 1 if u == 'C' else 0, lo, hi)
    F['env'] = env
    d = cfg['defaults']
    x = 2
    for r in cfg['rooms']:
        params = dict(r, floor=cfg['floor'], setpoints=dict(d['setpoints'], **r.get('setpoints', {})),
                      air=dict(d['air'], **r.get('air', {})), env=env)
        bnd = dict(d['bindings'], **r.get('bindings', {}))
        bnd = {k: (sched if v == 'floor' else v) for k, v in bnd.items()}
        params['damper_ref'] = cfg.get('damper_ref_pa', 80.0)
        R = room(fl, r['name'], bnd, params)
        R['_folder'].at(x, 16, 10)
        x += 12
        F['rooms'].append((r, R))
        F['ext'] += [(r['name'],) + e for e in R['ext']]
        F['lags'] += [(r['name'], b, tau) for b, tau in R['lags']]
    SC.f.at(2, 2, 10)
    SIM.f.at(14, 2, 10)

    # ---------------------------------------------------------------- floor aggregates (A1)
    AG = L.Sheet(fl, 'Agg')
    AG.f.at(26, 2, 10)
    rooms = [R for _, R in F['rooms']]
    for q, u, prec in (('T', 'C', 1), ('CO2', 'ppm', 0), ('RH', 'RH', 0)):
        # each room's value, or {null} while its sensor is bad: MinMaxAvg leaves a null input out (measured)
        st = AG.mma(q + '_Stats', [R['Agg_' + q] for R in rooms], u, prec)
        cnt = AG.sum_(q + '_OK_Sum', [R[q + '_OK_N'] for R in rooms])
        F[q + '_Sensors_OK'] = in10(AG.nw(q + '_Sensors_OK', 0.0, None, 0), cnt)
        none = AG.lt(q + '_None', cnt, 0.5)                             # no good room: no value (not 0.0)
        for k in ('avg', 'max', 'min'):
            # no fallback value: with one, the point showed "0.0 {ok}" when its input went null (`guards`)
            F[q + '_' + k] = in10(null_fallback(AG.nw('%s_%s' % (q, k.capitalize()), 0.0, u, prec)),
                                  AG.nulsw('%s_%s_V' % (q, k.capitalize()), none, (st, k), u, prec))
        AG.col()
    U = L.Sheet(fl, 'Use')                                             # the computations behind the card's counts
    U.f.at(26, 9, 10)
    # sums as Add trees (a {null} input would shift an "avg x n")
    for q, n, u in (('Occ_N', 'Occupied', None), ('Alm_N', 'Rooms_In_Alarm', None), ('Flow_V', 'Flow_Total', 'l/s'),
                    ('VAV_SP', 'Flow_SP_Total', 'l/s')):
        F[n] = in10(AG.nw(n, 0.0, u, 0), U.sum_(n + '_Sum', [R[q] for R in rooms], u))
    U.col()
    dst = U.mma('Damper_Stats', [R['Dmp_Elig'] for R in rooms], '%', 0)     # rogue zones read 0 here (A5)
    F['Damper_Max'] = in10(AG.nw('Damper_Max', 0.0, '%', 0), (dst, 'max'))
    F['Rogue_N'] = in10(AG.nw('Rogue_N', 0.0, None, 0),
                        U.sum_('Rogue_Sum', [U.nsw('Rogue_%s' % r['name'], R['Rogue'], 1.0, 0.0, prec=0)
                                              for r, R in F['rooms']]))
    name = ''
    for r, R in reversed(F['rooms']):                                  # the first rogue room's name, for the card
        name = U.ssw('Rogue_Name_%s' % r['name'], R['Rogue'], r['name'], name)
    F['Rogue_Name'] = name
    U.col()
    # A3: a room occupied outside the schedule makes the AHU run, 15 min run-on after the last one leaves
    any_occ = U.or_('Any_Occ', *[R['Occ'] for R in rooms])
    F['After_Hours'] = U.and_('After_Hours', any_occ, U.not_('Sched_Closed', F['sched']))
    F['Occ_Run_On'] = U.tof('Occ_Run_On', F['After_Hours'], RUN_ON)
    F['AHU_Bldg'] = U.or_('AHU_Bldg', F['sched'], F['Occ_Run_On'])
    F['After_Hours_Run'] = U.and_('After_Hours_Run', F['Occ_Run_On'], U.not_('Sched_Closed2', F['sched']))
    ahu_reset(fl, cfg, F)
    fl.add(nb.PxView('Plan', 'file:^px/confroom/%s.px' % cfg['floor']))
    return F


def ahu_reset(fl, cfg, F):
    """Duct pressure set value of the AHU that supplies the floor (A5), trim and respond: while the most open VAV
    damper (rogue zones left out) is above Band_Hi the set value rises Step_Up per 2 min, below Band_Lo it falls
    Step_Dn per 2 min, else it holds: a LoopPoint as pure integrator (measured: 4 Pa / 120 s at +4), never a step.
    Frozen while the AHU is stopped and for 5 min after it starts (dampers read wide open against a dead duct).
    Its output goes to the AHU's Supply_Pressure_Ext (in10), its enable to Pressure_Reset_En; the AHU holds the
    value inside its own Reset_Min..Reset_Max."""
    a = cfg['ahu']
    S = L.Sheet(fl, 'AhuReset')
    S.f.at(38, 2, 10)
    run = S.bw('AHU_Run', False, 'running', 'stopped')
    F['ext_abs'].append((a['run'] + '/out', run.path() + '/in10'))
    lo, hi = S.nw('Band_Lo', 70.0, '%', 0, 0, 100), S.nw('Band_Hi', 90.0, '%', 0, 0, 100)
    up, dn = S.nw('Step_Up', 4.0, 'Pa', 1, 0, 10), S.nw('Step_Dn', 2.0, 'Pa', 1, 0, 10)
    pdef = S.nw('P_Default', 80.0, 'Pa', 0, 20, 400)
    en = S.bw('Reset_Enable', True, 'reset', 'fixed')
    S.col()
    md = F['Damper_Max']
    req = S.nsw('Req', S.gt('Req_Up', md, hi), up, S.nsw('Req_Dn2', S.lt('Req_Dn', md, lo), S.mul('Dn_Neg', dn, -1.0, u='Pa'),
                                                         0.0, 'Pa'), 'Pa')
    F['Run_D'] = S.ton('Run_D', run, FAN_SETTLE)                       # frozen 5 min after start
    act = S.and_('Active', run, en)
    all_rogue = S.ge('All_Rogue', F['Rogue_N'], float(len(F['rooms'])) - 0.5)   # every damper left out: hold
    F['P_Int'] = S.integ('P_Int', req, 1.0 / RESET_PERIOD, 50.0, 150.0,
                         S.and_('Int_En', F['Run_D'], en, S.not_('Not_All_Rogue', all_rogue)), 'hold', 'Pa', 1)
    S.col()
    out = in10(S.nw('P_Reset_SP', 80.0, 'Pa', 1, 20, 400), S.nsw('P_SP', act, F['P_Int'], pdef, 'Pa', 1))
    F['P_Reset_SP'] = out
    F['ext_abs'].append((out.path() + '/out', a['pressure_ext'] + '/in10'))
    F['ext_abs'].append((en.path() + '/out', a['reset_enable'] + '/in10'))
    F['ext_abs'].append((F['AHU_Bldg'].path() + '/out', a['schedule'] + '/in10'))


def alarm_classes():
    d = nb.new_doc()
    comfort = d.root.add(nb.AlarmClass(CLASS_COMFORT, priority=nb.priorities(150, normal=250), ack=('toOffnormal',)))
    fault = d.root.add(nb.AlarmClass(CLASS_FAULT, priority=nb.priorities(80, normal=250), ack=('toOffnormal', 'toFault')))
    maint = d.root.add(nb.AlarmClass(CLASS_MAINT, priority=nb.priorities(220, normal=250), ack=()))
    con = d.root.add(nb.ConsoleRecipient('ConfRoomConsole'))
    nb.route(comfort, con)
    nb.route(fault, con)
    nb.route(maint, con)
    return d


def load_cfg(path=None):
    with open(path or os.path.join(HERE, 'rooms.json')) as f:
        return json.load(f)


def main():
    args = sys.argv[1:]
    only = None
    if '--only' in args:                        # one room alone (test it before copying): --only CR103
        i = args.index('--only')
        only = args[i + 1].split(',')
        del args[i:i + 2]
    cfg = load_cfg(args[0] if args else None)
    if only:
        cfg['rooms'] = [r for r in cfg['rooms'] if r['name'] in only]
    doc = nb.new_doc()
    F = floor(doc.root, cfg)
    for p in nb.check(doc):
        print('check:', p)
    out = os.path.join(HERE, '%s.bog' % cfg['floor'])
    nb.write(doc, out)
    nb.write(alarm_classes(), os.path.join(HERE, 'AlarmClasses.bog'))
    base = '/' + cfg['floor']
    with open(os.path.join(HERE, 'lags.txt'), 'w') as f:
        f.write('# slot path of each first-order lag of the room models (a LoopPoint) and its time constant in s; '
                'integralConstant = 1200 / tau\n')
        for rn, b, tau in F['lags']:
            f.write('%s %g\n' % (b.path(), tau))
    with open(os.path.join(HERE, 'bindings_ext.txt'), 'w') as f:
        f.write('# links to or from points outside the generated floor, made after the apply: SOURCE_SLOT TARGET_SLOT\n')
        for rn, s, t, n in F['ext']:
            io = '%s/%s/IO/%s' % (base, rn, n)
            f.write('%s %s\n' % (s or io + '/out', t or io + '/in10'))
        for s, t in F['ext_abs']:
            f.write('%s %s\n' % (s, t))
    comps, links = L.count(doc)
    print('wrote %s: %d components, %d links, %d rooms' % (os.path.basename(out), comps, links, len(F['rooms'])))
    for fo in [F['_folder']] + [R['_folder'] for _, R in F['rooms'][:1]]:
        for n in fo.children:
            if n.type == 'baja:Folder' and not n.name.startswith('CR'):
                print('  %-22s %4d components' % (n.path(), sum(1 for c in n.children if c.handle is not None)))
    print('external bindings:', len(F['ext']), ' lags:', len(F['lags']))


if __name__ == '__main__':
    main()
