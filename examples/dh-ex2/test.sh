#!/usr/bin/env bash
# test.sh - the response tests of DH-ex2 on the running station (folder /DH), pass / fail per check.
#   ./test.sh all | settle | base | t1 .. t9 [t...]
#   W="<command that runs nweb.py with the password>" ./test.sh ...
# Default W: the skill's nia.sh web, with the station user's password in the environment variable NIA_STATION_PW
# (or the variable named in NIA_STATION_PW_ENV).
#
#   settle  every lag of lags.txt (outdoor filter, the model's two exchangers) to a 10 s time constant for 2 min,
#           then back to its own: after a station start or an apply the lags start at 0
#   t1  settled at -5 degC outdoor: TE1 at 58, heating set value about 45, TE2A at it, TV2 open, no alarm
#   t2  P2 trip: common alarm, TC2 disabled, TV2 to 0 %, TE2A falls; reset clears the alarm, TV2 opens again
#   t3  P1 trip: common alarm, TV1 keeps controlling (TE1 stays at 58); reset clears the alarm
#   t4  tapping 0 -> 6: TE1 drops, TV1 opens, TE1 back at 58
#   t5  outdoor -5 -> -15 (outdoor filter 20 s for the test): heating set value 53.75, TE2A follows; back at -5: 45.25
#   t6  sensor faults: each of TE1, TE2A, TE2B with its link cut (status null), and with a not-a-number value;
#       outdoor out of range: fault flag, common alarm, the loop's valve to 0 % (outdoor: the fallback 0 degC)
#   t7  operator limits: tapping -3 and a hot water set value of 95 are refused; 60 is taken
#   t8  bad numbers: NaN, +inf, -inf and 1e300 written to every numeric setting, one at a time (the set values, the
#       test inputs, the filter time and the PI constants): nothing stops, nothing not-a-number spreads to a valve,
#       a temperature or the heating set value, and after the setting is put back the plant is settled again
#   t9  the three on-delays (hot water and heating temperature alarms, summer stop) shortened to 20 s, their
#       condition held, with TICK executing every block every 5 s: each output comes after 20 s (an execute must not
#       restart the timer); a true written into a timer's out with its condition false goes; a bad set value and a
#       bad valve position read on the station as SET_BAD / OUT_BAD and the common alarm
# Each test sets its own stage from `base` and puts back what it changed, also on Ctrl-C, a kill (TERM) or an
# error. Its output goes to results/T<n>.txt with the date and the example's commit. Exit 0 = every check passed.
set -uo pipefail
D=$(cd "$(dirname "$0")" && pwd)
SK=$D/../../scripts; [ -d "$SK" ] || SK=$D/../../skill/scripts   # the skill's scripts: public repo layout, or beside skill/
W=${W:-"$SK/nia.sh web --password-env ${NIA_STATION_PW_ENV:-NIA_STATION_PW}"}   # the station user's password in that variable
F=/DH
N=TE1_IN,TV1_OUT,HEAT_SP,TE2A_IN,TV2_OUT,TE2B_F,ALARM_SUM
w() { $W "$@"; }
fail=0
expect() { # expect <path> <lo> <hi> <hold> <timeout> <what>
  if w wait "$1" "$2" "$3" --hold "$4" --timeout "$5" | tail -n 1; then echo "ok: $6"; else echo "FAILED: $6"; fail=1; fi
}
refused() { # refused <what> <invoke args...>: the station must refuse the write
  local what=$1; shift
  if w invoke "$@" >/dev/null 2>&1; then echo "FAILED: $what (taken)"; fail=1; else echo "ok: $what"; fi
}
must() { # must <what> <command...>: a write of the stage or of a restore; a failure counts
  local what=$1; shift
  if ! "$@" >/dev/null; then echo "FAILED: $what"; fail=1; fi
}

# ---- what a test may change, and how it is put back -----------------------------------------------------------------
[ -f "$D/lags.txt" ] || { echo "test.sh: no lags.txt: run python3 make_program.py first (it writes it)"; exit 2; }
LAGS=$(cat "$D/lags.txt")                 # "<path> <tau s>" per line, written by make_program.py
lag_k() { python3 -c "print(repr(1200.0 / float('$1')))"; }       # integralConstant of a lag of tau seconds
UNLINKED=""                                # "<target slot> <source slot>" of a link cut by t6, until it is back
TIMERS="TC1_DHW/DHW_TEMP_ALM_DLY 300000
TC2_HEAT/HEAT_TEMP_ALM_DLY 600000
TC2_HEAT/SUM_SET_DLY 3600000"                    # "<path> <onDelay ms>": the on-delays as generated (t9 shortens them)
restore() {
  if [ -n "$UNLINKED" ]; then
    must "relink ${UNLINKED%% *}" w link "${UNLINKED#* }" "${UNLINKED%% *}"
    UNLINKED=""
  fi
  for p in TC1_DHW/TE1_IN TC2_HEAT/TE2A_IN OUTDOOR/TE2B_IN; do w invoke $F/$p auto >/dev/null 2>&1; done
  must "SIM_TOUT -5" w invoke $F/Sim/SIM_TOUT set -5
  must "SIM_TAP 0" w invoke $F/Sim/SIM_TAP set 0
  must "P1_TRIP false" w invoke $F/Sim/P1_TRIP set false
  must "P2_TRIP false" w invoke $F/Sim/P2_TRIP set false
  must "DHW_SP 58" w invoke $F/Set/DHW_SP set 58
  for sv in "DHW_HI_LIM 65" "HEAT_HI_LIM 80" "SUM_STOP 18" "SUM_START 16" "CRV_0 41"; do
    must "${sv% *} ${sv#* }" w invoke $F/Set/${sv% *} set ${sv#* }
  done
  echo "$TIMERS" | while read -r p ms; do must "$p onDelay" w set "$F/$p/onDelay" "$ms"; done
  w set $F/TC2_HEAT/TC2/minimumOutput 0.0 >/dev/null 2>&1
  echo "$LAGS" | while read -r p tau; do
    must "$p integralConstant" w set "$p/integralConstant" "$(lag_k "$tau")"
  done
}
check_restored() { # the lags read back at their own time constant (the bql shows 3 decimals)
  echo "$LAGS" | while read -r p tau; do
    got=$(w bql "$(dirname "$p")" "select slotPath, integralConstant from kitControl:LoopPoint" | grep "slot:$p," | cut -d, -f2)
    python3 -c "import sys; sys.exit(0 if abs(float('${got:-nan}') - 1200.0 / $tau) < 0.001 * max(1, 1200.0 / $tau) else 1)" \
      && echo "ok: $p back at $tau s" || { echo "FAILED: $p reads ${got:-nothing}, not 1200/$tau"; exit 1; }
  done || fail=1
}
trap 'echo "== interrupted: putting the stage back"; restore; check_restored; exit 2' INT TERM

base() {
  restore
  must "DHW_ENABLE" w invoke $F/Set/DHW_ENABLE set true
  must "HEAT_ENABLE" w invoke $F/Set/HEAT_ENABLE set true
}
settle() {
  echo "== settle: lags at 10 s for 120 s"
  echo "$LAGS" | while read -r p tau; do must "$p fast" w set "$p/integralConstant" 120; done
  sleep 120
  echo "$LAGS" | while read -r p tau; do must "$p back" w set "$p/integralConstant" "$(lag_k "$tau")"; done
  check_restored
}
settled() { # both loops at their set values at -5 degC
  expect $F/TC1_DHW/TE1_IN 57.5 58.5 10 300 "TE1 at 58"
  expect $F/TC2_HEAT/HEAT_SP 44.8 45.7 5 60 "HEAT_SP about 45 (45.25)"
  expect $F/TC2_HEAT/TE2A_IN 44.5 46.0 10 400 "TE2A at its set value"
  expect $F/TC2_HEAT/TV2_OUT 1 100 3 30 "TV2 open"
  expect $F/ALARM/ALARM_SUM false false 2 30 "no alarm"
}

t1() {
  echo "== T1 settled at -5 degC outdoor"
  base; settle; settled
  w watch $F $N --seconds 1
}
t2() {
  echo "== T2 P2 trip"
  base; settled
  must "P2 trip" w invoke $F/Sim/P2_TRIP set true
  expect $F/ALARM/ALARM_SUM true true 2 20 "common alarm on P2 trip"
  expect $F/TC2_HEAT/TC2_EN false false 2 20 "TC2 disabled"
  expect $F/TC2_HEAT/TV2_OUT 0 0 3 20 "TV2 closed"
  expect $F/TC2_HEAT/TE2A_IN -50 40 1 90 "TE2A falls below 40"
  w watch $F $N --seconds 1
  must "P2 reset" w invoke $F/Sim/P2_TRIP set false
  expect $F/ALARM/ALARM_SUM false false 2 20 "alarm gone after reset"
  expect $F/TC2_HEAT/TV2_OUT 1 100 3 60 "TV2 opens again"
  restore
}
t3() {
  echo "== T3 P1 trip"
  base; settled
  must "P1 trip" w invoke $F/Sim/P1_TRIP set true
  expect $F/ALARM/ALARM_SUM true true 2 20 "common alarm on P1 trip"
  expect $F/TC1_DHW/TC1_EN true true 2 10 "TC1 stays enabled"
  expect $F/TC1_DHW/TV1_OUT 0.5 100 3 20 "TV1 keeps controlling"
  expect $F/TC1_DHW/TE1_IN 57.5 58.5 20 60 "TE1 stays at 58 (the model's hot water does not depend on P1)"
  must "P1 reset" w invoke $F/Sim/P1_TRIP set false
  expect $F/ALARM/ALARM_SUM false false 2 20 "alarm gone after reset"
  restore
}
t4() {
  echo "== T4 tapping 0 -> 6"
  base; settled
  must "tapping 6" w invoke $F/Sim/SIM_TAP set 6
  expect $F/TC1_DHW/TE1_IN -50 56 1 30 "TE1 drops below 56"
  expect $F/TC1_DHW/TV1_OUT 30 100 3 120 "TV1 opens past 30 %"
  w watch $F $N --seconds 20 --every 5
  expect $F/TC1_DHW/TE1_IN 57.5 58.5 10 300 "TE1 back at 58 with tapping"
  w watch $F $N --seconds 1
  restore
}
t5() {
  echo "== T5 outdoor -5 -> -15 (outdoor filter 20 s for the test)"
  base; settled
  must "filter 20 s" w set $F/OUTDOOR/TE2B_F/integralConstant 60
  must "outdoor -15" w invoke $F/Sim/SIM_TOUT set -15
  expect $F/TC2_HEAT/HEAT_SP 53.5 54.0 5 180 "HEAT_SP 53.75 at -15"
  expect $F/TC2_HEAT/TE2A_IN 53.0 54.5 10 400 "TE2A at its set value"
  w watch $F $N --seconds 1
  must "outdoor -5" w invoke $F/Sim/SIM_TOUT set -5
  expect $F/TC2_HEAT/HEAT_SP 45.0 45.5 5 180 "HEAT_SP 45.25 at -5"
  restore; check_restored
}
sensor_case() { # sensor_case <folder/point> <fault flag> <source slot> <checks...>
  local pt=$1 flag=$2 src=$3; shift 3
  echo "-- $pt: link cut (status null)"
  UNLINKED="$F/$pt/in10 $src"
  must "unlink $pt" w unlink $F/$pt/in10
  expect $F/$flag true true 2 20 "$flag on a dead link"
  expect $F/ALARM/ALARM_SUM true true 2 20 "common alarm"
  "$@"
  must "relink $pt" w link "$src" $F/$pt/in10; UNLINKED=""
  expect $F/$flag false false 2 30 "$flag clears with the link back"
  echo "-- $pt: not-a-number"
  must "override NaN" w invoke $F/$pt override value=NaN
  expect $F/$flag true true 2 20 "$flag on NaN"
  "$@"
  must "auto" w invoke $F/$pt auto
  expect $F/$flag false false 2 30 "$flag clears"
}
tv1_shut() { expect $F/TC1_DHW/TC1_EN false false 2 10 "TC1 disabled"; expect $F/TC1_DHW/TV1_OUT 0 0 3 20 "TV1 to 0 %"; }
tv2_shut() { expect $F/TC2_HEAT/TC2_EN false false 2 10 "TC2 disabled"; expect $F/TC2_HEAT/TV2_OUT 0 0 3 20 "TV2 to 0 %"; }
tout_fb() { expect $F/OUTDOOR/TE2B -0.05 0.05 3 20 "outdoor value = fallback 0 degC"; }
t6() {
  echo "== T6 sensor faults"
  base; settled
  sensor_case TC1_DHW/TE1_IN TC1_DHW/TE1_FAULT $F/Plant/TE1/out tv1_shut
  expect $F/TC1_DHW/TE1_IN 57.5 58.5 10 300 "TE1 back at 58"
  sensor_case TC2_HEAT/TE2A_IN TC2_HEAT/TE2A_FAULT $F/Plant/TE2A/out tv2_shut
  expect $F/TC2_HEAT/TE2A_IN 44.5 46.0 10 400 "TE2A back at its set value"
  sensor_case OUTDOOR/TE2B_IN OUTDOOR/TE2B_FAULT $F/Sim/SIM_TOUT/out tout_fb
  echo "-- outdoor out of range (-50)"
  must "outdoor -50" w invoke $F/Sim/SIM_TOUT set -50
  expect $F/OUTDOOR/TE2B_FAULT true true 2 20 "TE2B_FAULT below -45"
  tout_fb
  must "outdoor -5" w invoke $F/Sim/SIM_TOUT set -5
  expect $F/OUTDOOR/TE2B_FAULT false false 2 20 "TE2B_FAULT clears"
  expect $F/ALARM/ALARM_SUM false false 2 30 "no alarm at the end"
  restore
}
t7() {
  echo "== T7 operator limits"
  base
  refused "tapping -3 refused" $F/Sim/SIM_TAP set -3
  refused "tapping 13 refused" $F/Sim/SIM_TAP set 13
  expect $F/Sim/SIM_TAP 0 0 1 10 "tapping still 0"
  refused "DHW_SP 95 refused" $F/Set/DHW_SP set 95
  must "DHW_SP 60 taken" w invoke $F/Set/DHW_SP set 60
  expect $F/Set/DHW_SP 60 60 1 10 "DHW_SP reads 60"
  restore
  expect $F/Set/DHW_SP 58 58 1 10 "DHW_SP back at 58"
}

# t8: <kind> <path> <good value>: kind p = a point, written with the set action; k = a block property
SETTINGS="p Set/TOUT_FALLBACK 0
p Set/DHW_SP 58
p Set/DHW_HI_LIM 65
p Set/DHW_LO_LIM 50
p Set/SUM_START 16
p Set/SUM_STOP 18
p Set/CRV_N20 58
p Set/CRV_0 41
p Set/CRV_P20 20
p Set/TS_MIN 18
p Set/TS_MAX 70
p Set/HEAT_HI_LIM 80
p Set/HEAT_LO_LIM 8
p Sim/SIM_TOUT -5
p Sim/SIM_TAP 0
k OUTDOOR/TE2B_F/integralConstant 1.3333333333333333
k TC1_DHW/TC1/proportionalConstant 1.6666666666666667
k TC1_DHW/TC1/integralConstant 4.0
k TC2_HEAT/TC2/proportionalConstant 2.5
k TC2_HEAT/TC2/integralConstant 1.0
k TC1_DHW/TC1/minimumOutput 0.0
k TC1_DHW/TC1/maximumOutput 100.0
k TC1_DHW/TC1/bias 0.0
k TC2_HEAT/TC2/minimumOutput 0.0
k TC2_HEAT/TC2/maximumOutput 100.0
k TC2_HEAT/TC2/bias 0.0
k OUTDOOR/TE2B_F/proportionalConstant 0.05
k OUTDOOR/TE2B_F/minimumOutput -1000.0
k OUTDOOR/TE2B_F/maximumOutput 1000.0"
# the memory of the blocks past their pins: the station lets a client write a block's out slot. Each written with
# each bad value; the block computes it again from its inputs (a LoopPoint on its own timer, the others on TICK)
MEMORY="TC1_DHW/TC1 TC2_HEAT/TC2 OUTDOOR/TE2B_F Plant/TE1 Plant/TE2A TC2_HEAT/CRV TC2_HEAT/HEAT_SP OUTDOOR/TE2B_FV Set/DHW_SP_V TC1_DHW/TC1_V"
BADS=${BADS:-"nan +inf -inf 1e300"}
sane() { # nothing stopped, nothing not-a-number in the loops (a wait fails on nan: it is in no range)
  expect $F/TC1_DHW/TV1_OUT 0 100 2 20 "TV1 a number 0..100"
  expect $F/TC2_HEAT/TV2_OUT 0 100 2 20 "TV2 a number 0..100"
  expect $F/TC2_HEAT/HEAT_SP 18 70 2 20 "HEAT_SP a number 18..70"
  expect $F/TC1_DHW/TE1_IN -20 120 2 20 "TE1 a number"
  expect $F/TC2_HEAT/TE2A_IN -20 120 2 20 "TE2A a number"
  expect $F/OUTDOOR/TE2B_FV -45 50 2 20 "outdoor value of the curve a number -45..50"
}
back() { # settled again after the setting was put back
  expect $F/TC1_DHW/TE1_IN 57.5 58.5 10 300 "TE1 back at 58"
  expect $F/TC2_HEAT/HEAT_SP 44.8 45.7 5 180 "HEAT_SP back at about 45"
  expect $F/TC2_HEAT/TE2A_IN 44.5 46.0 10 400 "TE2A back at its set value"
  expect $F/OUTDOOR/TE2B_F -45 50 2 60 "outdoor filter itself back in range"
  expect $F/ALARM/ALARM_SUM false false 2 60 "no alarm"
}
recover() { # a stuck plant: apply the generated folder again, settle (the operator values are the defaults)
  local bog=$D/DH-ex2.bog; [ -f "$bog" ] || bog=$D/station/DH-ex2.bog
  must "apply again" w apply "$bog" / --replace
  sleep 30; base; settle
  must "filter 20 s" w set $F/OUTDOOR/TE2B_F/integralConstant 60
  fail=1
}
t8() {
  echo "== T8 bad numbers into every numeric setting"
  base; settled
  must "filter 20 s" w set $F/OUTDOOR/TE2B_F/integralConstant 60     # the heating set value follows within a minute
  while read -r kind p good; do                # in this shell (a pipe would lose the failures)
    for bad in $BADS; do
      echo "-- $p = $bad"
      if [ "$kind" = p ]; then took=$(w invoke $F/$p set "$bad" >/dev/null 2>&1 && echo y)
      else took=$(w set $F/$p "$bad" >/dev/null 2>&1 && echo y); fi
      if [ -z "$took" ]; then echo "ok: $p refused $bad (nothing written)"; continue; fi
      echo "note: $p took $bad"
      sleep 10
      sane
      if [ "$kind" = p ]; then must "$p back" w invoke $F/$p set "$good"; else must "$p back" w set $F/$p "$good"; fi
      must "filter 20 s" w set $F/OUTDOOR/TE2B_F/integralConstant 60
      local f0=$fail; fail=0
      back
      if [ $fail != 0 ]; then                  # stuck: counted as failed; load the plant again for the next case
        echo "FAILED: $p = $bad sticks: the plant does not come back; loading /DH again"
        recover
      fi
      [ $f0 = 0 ] || fail=1
    done
  done <<< "$SETTINGS"
  for m in $MEMORY; do
    for bad in $BADS; do
      echo "-- $m/out = $bad (memory)"
      if ! w set $F/$m/out "$bad" >/dev/null 2>&1; then echo "ok: $m/out refused $bad"; continue; fi
      echo "note: $m/out took $bad"
      sleep 10
      sane
      local f0=$fail; fail=0
      back
      if [ $fail != 0 ]; then echo "FAILED: $m/out = $bad sticks: the plant does not come back; loading /DH again"; recover; fi
      [ $f0 = 0 ] || fail=1
    done
  done
  restore; check_restored
}

timer() { # timer <path> <what>: the condition is true now; the output (the And after the timer) must come 15..35 s
         # later (onDelay 20 s)
  local t0 t1 dt; t0=$(date +%s)
  if w wait $F/$1 true true --hold 1 --timeout 90 >/dev/null; then
    t1=$(date +%s); dt=$((t1 - t0))
    if [ $dt -ge 15 ] && [ $dt -le 35 ]; then echo "ok: $2 after $dt s (onDelay 20 s, TICK running)"
    else echo "FAILED: $2 after $dt s, not 15..35 s"; fail=1; fi
  else echo "FAILED: $2 not within 90 s (the timer restarted?)"; fail=1; fi
}
t9() {
  echo "== T9 on-delays with TICK running; SET_BAD / OUT_BAD on the station"
  base; settled
  expect $F/TICK 0 1 1 10 "TICK runs"
  echo "$TIMERS" | while read -r p ms; do must "$p onDelay 20 s" w set "$F/$p/onDelay" 20000; done
  # hot water: TE1 58 above a high limit of 55
  must "DHW_HI_LIM 55" w invoke $F/Set/DHW_HI_LIM set 55
  expect $F/TC1_DHW/DHW_LIM_EN true true 1 20 "hot water out of its limits"
  timer TC1_DHW/DHW_TEMP_ALM "hot water temperature alarm"
  expect $F/ALARM/ALARM_SUM true true 2 20 "common alarm"
  must "DHW_HI_LIM 65" w invoke $F/Set/DHW_HI_LIM set 65
  expect $F/TC1_DHW/DHW_TEMP_ALM false false 2 20 "alarm gone with its condition"
  # heating: TE2A 45 above a high limit of 40
  must "HEAT_HI_LIM 40" w invoke $F/Set/HEAT_HI_LIM set 40
  expect $F/TC2_HEAT/HEAT_LIM true true 1 20 "heating out of its limits"
  timer TC2_HEAT/HEAT_TEMP_ALM "heating temperature alarm"
  must "HEAT_HI_LIM 80" w invoke $F/Set/HEAT_HI_LIM set 80
  expect $F/TC2_HEAT/HEAT_TEMP_ALM false false 2 20 "alarm gone with its condition"
  # summer stop: outdoor 10 (filter 20 s) above SUM_STOP 5, SUM_START 0 (no reset)
  must "SUM_START 0" w invoke $F/Set/SUM_START set 0
  must "SUM_STOP 5" w invoke $F/Set/SUM_STOP set 5
  must "filter 20 s" w set $F/OUTDOOR/TE2B_F/integralConstant 60
  must "SIM_TOUT 10" w invoke $F/Sim/SIM_TOUT set 10
  expect $F/TC2_HEAT/SUM_ABOVE true true 1 120 "outdoor above SUM_STOP"
  timer TC2_HEAT/SUM_SET "summer stop"
  expect $F/TC2_HEAT/SUMMER true true 2 20 "summer"
  expect $F/TC2_HEAT/TV2_OUT 0 0 2 30 "heating valve shut in summer"
  must "SIM_TOUT -5" w invoke $F/Sim/SIM_TOUT set -5
  must "SUM_START 16" w invoke $F/Set/SUM_START set 16
  must "SUM_STOP 18" w invoke $F/Set/SUM_STOP set 18
  expect $F/TC2_HEAT/SUMMER false false 2 120 "winter again below SUM_START"
  # a bad set value: SET_BAD and the common alarm, read on the station
  if w invoke $F/Set/CRV_0 set nan >/dev/null 2>&1; then
    expect $F/Set/SET_BAD true true 2 20 "CRV_0 not a number: SET_BAD"
    expect $F/ALARM/ALARM_SUM true true 2 20 "CRV_0 not a number: common alarm"
    expect $F/TC2_HEAT/HEAT_SP 18 70 2 20 "heating set value a number"
  else echo "FAILED: CRV_0 nan refused (T8 saw it taken)"; fail=1; fi
  must "CRV_0 41" w invoke $F/Set/CRV_0 set 41
  expect $F/Set/SET_BAD false false 2 20 "SET_BAD gone"
  # a bad valve position: TC2's minimumOutput 1e300 (T8: taken), OUT_BAD and the common alarm, TV2 shut
  if w set $F/TC2_HEAT/TC2/minimumOutput 1e300 >/dev/null 2>&1; then
    expect $F/ALARM/OUT_BAD true true 2 30 "TC2 output 1e300: OUT_BAD"
    expect $F/ALARM/ALARM_SUM true true 2 20 "TC2 output 1e300: common alarm"
    expect $F/TC2_HEAT/TV2_OUT 0 0 2 20 "TV2 shut"
  else echo "FAILED: minimumOutput 1e300 refused (T8 saw it taken)"; fail=1; fi
  must "TC2 minimumOutput 0" w set $F/TC2_HEAT/TC2/minimumOutput 0.0
  expect $F/ALARM/OUT_BAD false false 2 30 "OUT_BAD gone"
  # a true written into the timer's out while its condition is false: the timer keeps it (it computes only when its
  # input changes, TICK does not recompute it); the And after it drops it within one tick
  expect $F/ALARM/ALARM_SUM false false 2 30 "no alarm before the write"
  if w set $F/TC1_DHW/DHW_TEMP_ALM_DLY/out true >/dev/null 2>&1; then
    echo "note: DHW_TEMP_ALM_DLY/out took true"
    expect $F/TC1_DHW/DHW_TEMP_ALM false false 2 10 "written true: the alarm stays off (the And, within one tick)"
    expect $F/ALARM/ALARM_SUM false false 2 10 "written true: no common alarm"
    sleep 1; w points $F/TC1_DHW | grep DHW_TEMP_ALM_DLY | sed 's/^/note: /'
    must "DHW_HI_LIM 55" w invoke $F/Set/DHW_HI_LIM set 55
    expect $F/TC1_DHW/DHW_LIM_EN true true 1 20 "hot water out of its limits again"
    # measured, not a check: the delay keeps the written true until its input changes, so the first alarm after the
    # write comes without its delay (README Deviations); the alarm itself must come
    t0=$(date +%s); expect $F/TC1_DHW/DHW_TEMP_ALM true true 1 60 "the next hot water alarm comes"
    echo "note: the first alarm after the write came after $(( $(date +%s) - t0 )) s (its delay 20 s: skipped once)"
    must "DHW_HI_LIM 65" w invoke $F/Set/DHW_HI_LIM set 65
    expect $F/TC1_DHW/DHW_TEMP_ALM false false 2 20 "alarm gone with its condition"
  else echo "ok: DHW_TEMP_ALM_DLY/out refused a write"; fi
  # a false written while the condition holds (not guarded, README Deviations): measured, not a check
  must "DHW_HI_LIM 55" w invoke $F/Set/DHW_HI_LIM set 55
  expect $F/TC1_DHW/DHW_TEMP_ALM true true 1 60 "hot water alarm on"
  if w set $F/TC1_DHW/DHW_TEMP_ALM_DLY/out false >/dev/null 2>&1; then
    sleep 30; echo "note: false written while the condition holds; 30 s later: $(w points $F/TC1_DHW | grep -E 'DHW_TEMP_ALM ' | awk '{print $2}') (held off until the input changes)"
  fi
  must "DHW_HI_LIM 65" w invoke $F/Set/DHW_HI_LIM set 65
  expect $F/TC1_DHW/DHW_TEMP_ALM false false 2 20 "alarm off with its condition"
  restore; check_restored
  back
}

one() { # run one test in this shell (the trap can put its stage back), its output also to results/T<n>.txt
  local t=$1 n=${1#t} before=$fail
  mkdir -p "$D/results"
  local rev; rev=$(git -C "$D" rev-parse --short HEAD 2>/dev/null || echo "-")
  [ -n "$(git -C "$D" status --porcelain -- . ':!results' 2>/dev/null)" ] && rev="$rev+dirty"
  exec 4>&1 5>&2 > >(tee "$D/results/T$n.txt") 2>&1
  echo "DH-ex2 test T$n, $(date '+%Y-%m-%d %H:%M'), example at $rev"
  fail=0
  "$t"
  [ $fail = 0 ] && echo "T$n PASSED" || echo "T$n FAILED"
  exec 1>&4 2>&5 4>&- 5>&-
  sleep 0.3                                # tee writes its last line
  [ $before = 0 ] || fail=1
}

case "${1:-}" in
  settle) base; settle ;;
  base) base; check_restored ;;
  all) for t in t1 t2 t3 t4 t5 t6 t7 t8 t9; do one $t; done ;;
  t[1-9]) for t in "$@"; do one "$t"; done ;;
  *) sed -n 2,23p "$0"; exit 2 ;;
esac
[ $fail = 0 ] && echo "ALL TESTS PASSED" || echo "SOME TESTS FAILED"
exit $fail
