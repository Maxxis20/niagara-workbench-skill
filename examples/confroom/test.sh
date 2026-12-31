#!/usr/bin/env bash
# test.sh - the conference room floor on the running station. One verb per test; each sets its own starting state
# (base), restores every property it shortened and READS THE RESTORE BACK (a mismatch fails the test). Pass / fail
# of every check is the exit code of `nweb.py wait` or of a python check; the verb ends with PASSED or
# SOME CHECKS FAILED and exits 0 / 1.
#   W="<command that runs nweb.py with the password>" R=/Floor1/CR103 ./test.sh <verb> [<verb> ...]
#   default W: the skill's nia.sh web, the station password in $NIA_STATION_PW; STATION (history ids) default Bench
# Setup:  settle   every model lag fast for 60 s, then back (after a load); trends: delete the rooms' trend records
#         back     every room to its base state, shortened properties restored and read back
#         all      every test below, in order (REVERSE=1: in reverse order)
# Room tests (on R, default CR103):
#   unocc   1. night, nobody in: unoccupied, 16 / 28, heating holds 16, no air
#   occ     2. 4 people: PIR, occupied, 21 / 24, VAV at the occupied minimum, 21 degC
#   co2     3. 8 people: CO2 rises, the VAV follows the CO2 ramp, CO2 held between 800 and 1000 ppm
#   seq     4. B1: heating -> dead band -> cooling -> dead band -> heating by the room's own gains, each valve above
#              20 %, and the controller's both-open latch still false at the end
#   standby 5. everybody leaves: occupied for the PIR off-delay (900 -> 30 s), then standby
#   alarms  6. CO2 high and sensor fault, each with the lower bound of its delay (B2)
#   override  A2: an operator forces the heating valve open while cooling: the cooling valve is shut, the interlock
#              shows; and the mirror (cooling forced while heating)
#   inhibit   A4: airflow alarm held off with the AHU stopped / for its start-up time; temperature alarm held off
#              after a mode change; CO2 alarm hysteresis and no alarm from a faulted CO2 value
#   co2stuck  A6: CO2 sensor stuck high (out of range): fixed airflow, not the maximum
#   ovrbad    A7: mode override 7 / 1.5 ignored, 3 accepted, expiry (shortened to 36 s), 0 h = never
#   dew       A8: dew point = Magnus (+-0.3 K), cooling held shut near the chilled water temperature, alarm
#   debounce  A9: a 3 s glitch does nothing, a fault acts after 5 s, the valve comes back without a jump
#   modes     the mode override 1 / 2 / 3 and the offset (+2 K, not in unoccupied)
#   assist    cooling valve above 80 %: the airflow rises (cooling assist)
#   rhdemand  RH above its limit: the airflow rises (RH demand)
#   stuckbox  a stuck VAV damper keeps its position, the airflow deviation shows
# Floor tests:
#   supply    AHU01 supply air 4 K lower (its ST/SP_Y1, SP_Y2, restored): three rooms' heating valves open further
#   floor     B3: aggregates against the rooms' values (all good), only occupied rooms respond, CR105 = Modbus
#   aggfault  B3: CR106 temperature and CR107 CO2 faulted: aggregates over the good rooms, counts 7 of 8
#   schedule  building schedule forced closed / released: rooms and AHU01 follow
#   holiday   a holiday for today (calendar, week entry stretched to 23:59 for the test): closed, then back
#   night     A3: a room occupied after hours starts AHU01, which runs on (60 s for the test) after it empties
#   rate      A5: the reset rises at most 4 Pa per 2 min (crowded rooms, undersized branches)
#   freeze    A5: the reset is frozen while AHU01 is stopped and for its start-up time (300 -> 60 s)
#   rogue     A5: a rogue zone is left out of the reset and named on the card
#   clock     D6: daylight saving, weekday across a month's first day and the year end, a holiday range
#             over a month end, an empty holiday list: the schedules' own next change on chosen dates
#   persist   D9: two set values, a mode override and a valve override survive a regenerate with a ninth
#             room, the trend history goes on (two applies: run it last, then settle)
# More room tests (list D of the README):
#   crowd     item 1: three times the seats: maximum airflow, CO2-high alarm, NO sensor fault, still in the aggregates
#   flatline  F2: steady values in standby: no fault, no warning; a frozen CO2 value in an occupied room:
#             a maintenance warning after its time (8 h -> 36 s), NOT a fault: no fallback, no safe position, still in
#             the aggregates; not counted in standby; clears by itself
#   status    F1, F3 (run alone: it reads floor counts): T, CO2 and RH each arriving with a bad STATUS and a
#             plausible value: fault, safe reaction, out of the aggregates, gone when the status is good again
#   guard     item 2: condensation guard on for 10 min, then off: the cooling valve opens from 0, no step above 10 %
#   manual    item 2: heating valve in manual BELOW the loop's demand, then automatic: no step, opens at the loop's
#             pace; in manual ABOVE it with the room past its set value, then automatic: shut at once (release rule)
#   spike     item 2: a 3 s spike of -40 degC: no valve moves by more than 2 %
#   l29       the integral repair: a wrong temperature INSIDE the sensor range (+10 K, +3 K heating at low and half load;
#             -10 K cooling), one write and held 2 / 5 / 10 s: the loop's integral against the plain PI law
#             (L29_LOADS=none: cooling only; L29_COOL=0: heating only). Not in VERBS: run by `run-all.sh long`
#   handauto  the integral repair: heating valve by hand at 100 % for HA_S s (180), then auto, CR103 beside its twin CR104:
#             the integral at auto and the room from its return (run-all.sh long: 180 / 1200 / 3600 s)
#   ilkside   the integral repair: one valve forced the other way for ILK_S s (ILK=heat|cool) on CR103 beside CR104: the
#             valve at 20 / 60 / 600 s and the room against the twin (run-all.sh long)
#   cooldiag  the integral repair diagnosis of the cooling section (a trace of the guard and the loop), not a pass / fail test
#   prep      the integral repair: stage the two rooms of handauto / ilkside without running a test
#   emerg     item 3: an emergency override of a valve command still meets the interlock
#   guards    item 7 (floor test): CO2 limit held 50 ppm above the set value, not-a-number = out of range, an
#             aggregate with no good room shows no value, all rooms rogue: the reset holds
#   moist     item 12 (the MODEL): the room keeps its moisture content: 5 K warmer -> RH lower by the Magnus ratio
#             (+-1 %RH), the dew point from T and RH unchanged (+-0.5 K)
set -uo pipefail
D=$(cd "$(dirname "$0")" && pwd)
SK=$D/../../scripts; [ -d "$SK" ] || SK=$D/../../skill/scripts   # the skill's scripts: public repo layout, or beside skill/
W=${W:-"$SK/nia.sh web --password-env ${NIA_STATION_PW_ENV:-NIA_STATION_PW}"}   # the station user's password in that variable
F=${F:-/Floor1}
R=${R:-$F/CR103}
A=/AHU01
w() { $W "$@"; }
fail=0
TMPD=${TMPDIR:-/tmp}; TMPD=${TMPD%/}
COLS=Ctrl/Mode,IO/PIR,IO/T,Ctrl/H_SP,Ctrl/C_SP,Out/HV_Out,Out/CV_Out,IO/CO2,IO/RH,Air/Q_Min,IO/VAV_SP,IO/Flow,Alarms/Any_Alarm
ok() { echo "ok: $*"; }
bad() { echo "FAILED: $*"; fail=1; }
expect() { # expect <path below R, or absolute> <lo> <hi> <hold s> <timeout s> <what>: the exit code of nweb wait
  local out p=$1
  [ "${p#/}" = "$p" ] && p="$R/$p"
  if out=$(w wait "$p" "$2" "$3" --hold "$4" --timeout "$5" 2>&1); then ok "$6  ($(echo "$out" | tail -n 1))"
  else bad "$6  ($(echo "$out" | tail -n 1))"; fi
}
expect_delay() { # B2: expect_delay <alarm path> <delay s> <what>, called right after its condition became true:
  # not there for delay-8 s (an early alarm or a delay of 0 fails), there within 20 s after that. The 8 s: the
  # check that saw the condition and the start of this one take 3 to 5 s over the web interface (with 5 s a 60 s
  # delay measured as 58..60 s failed by a second)
  expect "$1" false false $(( $2 - 8 )) $(( $2 - 7 )) "$3: not before its delay ($2 s; seen absent for $(( $2 - 8 )) s after the condition was seen)"
  expect "$1" true true 1 20 "$3: there after its delay"
}
edge_delay() { # edge_delay <src> <dst> <true|false> <delay s> <timeout s> <what> [<stimulus command>]  (src, dst below R)
  # the time from src turning to that state to dst following it, both read in ONE 1 s watch (so the time between
  # two calls does not count): passes within delay - 1 .. delay + 4 s (1 s sampling; -3 s could not show "never
  # early"). src must not be in that state at the start:
  # a stimulus that acts at once is given as the last argument and runs 3 s after the watch has started.
  # Used for every delay of 60 s or less; the long ones keep expect_delay (outside check with its stated margin).
  local f=$TMPD/edge.$$
  w watch $R "$1,$2" --seconds "$5" --every 1 > $f 2>&1 &
  [ -n "${7:-}" ] && { sleep 3; eval "$7"; }
  w wait "$R/$2" "$3" "$3" --hold 3 --timeout "$5" >/dev/null 2>&1
  sleep 2; pkill -f "watch $R $1,$2" 2>/dev/null; wait 2>/dev/null
  if python3 - $f "$3" "$4" <<'EOF'
import sys
rows = [l.split() for l in open(sys.argv[1]) if l[:2].isdigit() and len(l.split()) >= 3]
st, delay = sys.argv[2], float(sys.argv[3])
sec = lambda r: sum(int(x) * m for x, m in zip(r[0].split(':'), (3600, 60, 1)))
if not rows or rows[0][1] == st or rows[0][2] == st:
    print('no clean start: the first sample already has the state (%d samples)' % len(rows)); sys.exit(1)
i = next((k for k, r in enumerate(rows) if r[1] == st), None)
j = next((k for k, r in enumerate(rows) if r[2] == st), None)
if i is None or j is None:
    print('edge not seen in %d samples (source %s, target %s)' % (len(rows), i is not None, j is not None)); sys.exit(1)
d = sec(rows[j]) - sec(rows[i])
print('source %s at %s, target at %s: %d s (set %g s)' % (st, rows[i][0], rows[j][0], d, delay))
sys.exit(0 if delay - 1 <= d <= delay + 4 else 1)
EOF
  then ok "$6"; else bad "$6"; fi
  rm -f $f
}
edge_watch() { # edge_watch <file> <seconds> <point> ...  (points below R): ONE 1 s watch of several points in the
  # background; the caller gives its stimulus after `sleep 3`, then `wait`s for the watch to end and asks edge_in
  # for every delay in it. For chains (a start-up time, then an alarm delay) and for floor points: R=$F edge_watch ..
  local f=$1 s=$2; shift 2
  w watch $R "$(IFS=,; echo "$*")" --seconds "$s" --every 1 > "$f" 2>&1 &
}
edge_in() { # edge_in <file> <source column> <target column> <true|false> <delay s> <what> [<early s> <late s>]
  # in a finished edge_watch file: the time from the source column turning to that state (a change seen in the
  # watch, not a state it started in) to the target column turning to it. Passes within delay - early .. delay +
  # late (1 and 4 s unless given). A delay of 0 s in the station fails every check with delay >= 3.
  if python3 - "$1" "$2" "$3" "$4" "$5" "${7:-1}" "${8:-4}" <<'EOF'
import sys
f, src, dst, st, delay, early, late = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], float(sys.argv[5]), float(sys.argv[6]), float(sys.argv[7])
lines = [l.split() for l in open(f)]
head = next((l for l in lines if l and l[0] == 'time'), None)
rows = [l for l in lines if l and l[0][:2].isdigit() and head and len(l) == len(head)]
if head is None or src not in head or dst not in head:
    print('columns %s / %s not in the watch (%s)' % (src, dst, head)); sys.exit(1)
a, b = head.index(src), head.index(dst)
sec = lambda r: sum(int(x) * m for x, m in zip(r[0].split(':'), (3600, 60, 1)))
i = next((k for k in range(1, len(rows)) if rows[k][a] == st and rows[k - 1][a] != st), None)
if i is None:
    print('%s did not turn %s in %d samples' % (src, st, len(rows))); sys.exit(1)
if rows[i - 1][b] == st:
    print('%s was %s before %s turned (no clean start)' % (dst, st, src)); sys.exit(1)
j = next((k for k in range(i, len(rows)) if rows[k][b] == st), None)
if j is None:
    print('%s turned %s at %s, %s did not follow in the %d s left' % (src, st, rows[i][0], dst, sec(rows[-1]) - sec(rows[i]))); sys.exit(1)
d = sec(rows[j]) - sec(rows[i])
print('%s %s at %s, %s at %s: %d s (set %g s, allowed %g..%g)' % (src, st, rows[i][0], dst, rows[j][0], d, delay, delay - early, delay + late))
sys.exit(0 if delay - early <= d <= delay + late else 1)
EOF
  then ok "$6"; else bad "$6"; fi
}
set_() { w invoke "$1" set "$2" >/dev/null; }          # set_ <absolute path> <value>
force() { w invoke "$1" override "value=$2" >/dev/null; }
release() { w invoke "$1" auto >/dev/null; }
refused() { # refused <absolute path> <value> <what>: the set action must refuse the value (facet range)
  local out; if out=$(w invoke "$1" set "$2" 2>&1); then bad "$3: set $2 was accepted"; else ok "$3: set $2 refused ($(echo "$out" | tail -n 1))"; fi
}
past() { # past <point> <value> <what>: try to write a value outside the facets as a PROPERTY (not the set action).
  # Returns 0 if the station took it. Measured: it refuses that as well ("The value is too high"), so a value
  # outside the range cannot reach the logic over the web interface at all (the first run's check wrote nothing).
  local out
  if out=$(w set "$1/fallback/value" "$2" 2>&1); then echo "note: $3 $2 written as a property was TAKEN by the station"; return 0
  else ok "$3 $2 written as a property (past the set action): refused by the station too ($(echo "$out" | tail -n 1))"; return 1; fi
}
dry() { force $R/IO/RH 10; }   # D10: a valve test keeps the condensation guard out of it. 10 %: dew point -1 degC at 36 degC.
# Was 25 % (dew point 8 degC at 30 degC): a FORCED RH stays put while the bench room heats, so the dew point follows
# the temperature (a real room's would not); with the 120 s change-over wait the fast room reached 36 degC, dew
# point 13 degC, the guard latched and the cooling never came (the integral repair, 3c; results-l29-repair-cooldiag-*)
table() { w watch "$R" "$COLS" --seconds "${1:-1}" --every "${2:-5}"; }
steady() { # steady <point below R> <band> <seconds> <timeout s> <what>: two readings <seconds> apart within <band>
  local a b t=0
  a=$(val "$1")
  while :; do
    sleep "$3"; b=$(val "$1"); t=$((t + $3))
    if python3 -c "import sys; sys.exit(0 if abs($b - $a) <= $2 else 1)"; then ok "$5  ($1 $a -> $b in $3 s)"; return 0; fi
    [ $t -ge "$4" ] && { bad "$5  ($1 still moving after $t s: $a -> $b in $3 s)"; return 1; }
    a=$b
  done
}
val() { local p=$1; [ "${p#/}" = "$p" ] && p="$R/$p"; w watch "${p%/*}" "${p##*/}" --seconds 1 | tail -n 1 | awk '{print $2}'; }
sched() { w set "$F/Schedules/Building/in" "$1" >/dev/null; }   # true | false: forced; null: the week schedule
rooms() { python3 -c "import json; print(' '.join(r['name'] for r in json.load(open('$D/rooms.json'))['rooms']))"; }
calc() { python3 -c "print($*)"; }
lagset() { # lagset fast|back [path prefix]
  grep -v '^#' "$D/lags.txt" | grep "^${2:-}" | while read -r path tau; do
    if [ "$1" = fast ]; then v=120; else v=$(calc "repr(1200.0/$tau)"); fi
    w set "$path/integralConstant" "$v" >/dev/null
  done
}
# every property a test may shorten, with its generated value: restore() sets them and reads each one back (B5)
PROPS_ROOM="Ctrl/PIR_Hold offDelay 900000
Alarms/CO2_High_D onDelay 600000
Alarms/Temp_Dev_D onDelay 900000
Alarms/Occ_Held onDelay 3600000
Alarms/Stby_Held onDelay 3600000
Alarms/Unocc_Held onDelay 3600000
Alarms/VAV_Dev_D onDelay 300000
Alarms/Fan_Ok_D onDelay 300000
Alarms/Rogue_Dmp onDelay 1800000
Out/DP_Delay onDelay 60000
Out/DP_Delay offDelay 60000
Alarms/Sensor_D onDelay 30000
Sensors/T_Bad_D onDelay 5000
Sensors/RH_Bad_D onDelay 5000
SIM/T_M integralConstant 4.0
SIM/RH_M integralConstant 4.0"
PROPS_FLOOR="$F/Use/Occ_Run_On offDelay 900000
$F/AhuReset/P_Int integralConstant 500.0
$F/AhuReset/Run_D onDelay 300000"
restore() { # restore [room ...]: set every shortenable property back and read it back
  local r p s v got
  for r in "$@"; do
    echo "$PROPS_ROOM" | while read -r p s v; do w set "$F/$r/$p/$s" "$v" >/dev/null; done
  done
  echo "$PROPS_FLOOR" | while read -r p s v; do w set "$p/$s" "$v" >/dev/null; done
  for r in "$@"; do
    while read -r p s v; do
      got=$(w read "$F/$r/$p" | awk -v s="$s" '$1 == s {print $2}')
      python3 -c "import sys; sys.exit(0 if abs(float('$got') - float('$v')) < 1e-6 else 1)" 2>/dev/null \
        || bad "restore $r/$p/$s: $got, generated $v"
    done <<< "$PROPS_ROOM"
  done
  while read -r p s v; do
    got=$(w read "$p" | awk -v s="$s" '$1 == s {print $2}')
    python3 -c "import sys; sys.exit(0 if abs(float('$got') - float('$v')) < 1e-6 else 1)" 2>/dev/null \
      || bad "restore $p/$s: $got, generated $v"
  done <<< "$PROPS_FLOOR"
  [ $fail = 0 ] && echo "restored and read back: $(echo "$PROPS_ROOM" | wc -l | tr -d ' ') properties x $# room(s), $(echo "$PROPS_FLOOR" | wc -l | tr -d ' ') floor"
}
base_room() { # base_room <room>: the room's own starting state (B5)
  local r=$F/$1 p
  for p in People Gain_W RH_Add; do set_ $r/SIM/$p 0; done
  set_ $r/SIM/Restrict 1; set_ $r/SIM/T_Broken false; set_ $r/SIM/VAV_Fail false
  set_ $r/Set/Mode_Ovr 0; set_ $r/Set/Offset 0; set_ $r/Set/Ovr_Time_h 4; set_ $r/Set/Flat_Hours 8; set_ $r/SIM/St_Fault 0
  for p in HV CV CO2 RH T T_Sup; do release $r/IO/$p; done
  w invoke $r/Out/Ilk_Reset fire >/dev/null
}
empty() { # empty <room> ...: the 15 min PIR hold left by an earlier test is a hidden state (B5): end it with a new
  # falling edge on a 1 s hold, then the hold time back to 15 min (first full run: flatline after crowd, floor
  # after supply started with rooms still "occupied")
  local r
  for r in "$@"; do w set $F/$r/Ctrl/PIR_Hold/offDelay 1000 >/dev/null; set_ $F/$r/SIM/People 1; done
  sleep 3
  for r in "$@"; do set_ $F/$r/SIM/People 0; done
  sleep 4
  for r in "$@"; do w set $F/$r/Ctrl/PIR_Hold/offDelay 900000 >/dev/null; done
}
base() { # base [room ...] (default R): floor and AHU01 to normal, those rooms to their base state, nobody in
  sched true; set_ $F/SIM/OT 0; set_ $A/Operation/Time_Schedule true
  local r rs="${@:-$(basename $R)}"
  for r in $rs; do base_room $r; done
  empty $rs
}
ahu_running() { expect $A/Operation/Run true true 2 30 "AHU01 runs"; expect $F/AhuReset/Run_D true true 1 400 "AHU01 past its start-up time"; }

one() {
case "$1" in
settle)
  echo "== settle: every model lag fast (10 s) for 60 s, then back to its time constant"
  lagset fast; sleep 60; lagset back
  "$0" trends >/dev/null
  table ;;
trends)
  ids=$(python3 -c "import json; print(json.dumps(['history:/${STATION:-Bench}/%s_%s' % (r['name'], q) for r in json.load(open('$D/rooms.json'))['rooms'] for q in ('T', 'CO2')]))")
  w box history deleteHistories "$ids" ;;
back)
  echo "== back: every room to base, the schedule released, every shortened property restored and read back"
  base $(rooms); sched null
  for r in $(rooms); do for a in Alm_CO2 Alm_Temp Alm_Sensor Alm_VAV Alm_HV Alm_CV Alm_Cond Alm_Link Wrn_Sensor; do
    w alarms ack "$F/$r/Alarms/$a/AlarmExt" >/dev/null 2>&1; done; done
  restore $(rooms) ;;
unocc)
  echo "== 1. unoccupied: schedule forced closed, nobody in, outdoor 0 degC"; base; sched false
  expect Ctrl/Mode 3 3 2 20 "mode 3 unoccupied"
  expect Ctrl/H_SP 16 16 2 10 "heating set value 16"
  expect Ctrl/C_SP 28 28 2 10 "cooling set value 28"
  expect IO/T 15.7 16.3 60 1500 "room held at 16 degC (+-0.3 K for 60 s)"
  expect Out/CV_Out 0 0 5 30 "cooling valve shut"
  expect IO/VAV_SP 0 0 5 30 "VAV at the unoccupied minimum 0 l/s"
  table; restore $(basename $R) ;;
occ)
  base; qo=$(val Set/Q_Occ); cs=$(val Set/CO2_SP)
  echo "== 2. occupancy: 4 people in, occupied minimum $qo l/s"
  # the occupied minimum is the set value only while the air is good: above CO2_SP the demand control adds flow
  # (seen in the reverse run: occ after co2 started at 840 ppm and read 55.6 l/s). Air the room first (B5).
  expect IO/CO2 0 "$(calc "float('$cs') - 200")" 5 900 "stage: the room aired before the people come in (CO2 200 ppm below its set value $cs)"
  set_ $R/SIM/People 4
  expect IO/PIR true true 1 10 "PIR sees movement"
  expect Ctrl/Mode 1 1 2 10 "mode 1 occupied"
  expect Ctrl/H_SP 21 21 2 10 "heating set value 21"
  expect Ctrl/C_SP 24 24 2 10 "cooling set value 24"
  expect IO/VAV_SP "$qo" "$qo" 10 60 "VAV set value at the occupied minimum"
  expect IO/T 20.7 21.3 60 1500 "room at 21 degC (+-0.3 K for 60 s)"
  table; restore $(basename $R) ;;
co2)
  base; qo=$(val Set/Q_Occ); qm=$(val Set/Q_Max)
  echo "== 3. 8 people: CO2 rises; VAV set value from $qo (CO2 800 ppm) to $qm l/s (1000 ppm)"
  set_ $R/SIM/People 8
  expect Air/D_CO2 $(calc "$qo+5, $qm") 30 900 "CO2 demand above the occupied minimum"
  expect IO/CO2 800 1000 180 1800 "CO2 held between set value 800 and limit 1000 ppm (180 s)"
  expect IO/VAV_SP $(calc "$qo+5, $qm") 30 60 "VAV set value raised by the CO2 demand"
  table; restore $(basename $R) ;;
seq)
  echo "== 4. B1: heating -> dead band -> cooling -> dead band -> heating (SIM/Gain_W), room lag 300 -> 60 s"
  base; set_ $R/SIM/People 4; w set $R/SIM/T_M/integralConstant 20 >/dev/null
  # stage: this room's supply air held at 18 degC (the design value) for the test. The 650 W stage is a dead band
  # only with cool supply air: coming from the heating stage the room peaks at 23.7 with 19 degC supply air
  # (measured: the heating valve's stored heat on top of the gains), and every K of supply air is 0.55 K of
  # room. The AHU's supply air moved between 18 and 23.5 on the test station: one run read 24.14 there, its one
  # failed check. SEQ_SUP=22 ./test.sh seq: the same test with warm supply air (a measurement of that)
  force $R/IO/T_Sup ${SEQ_SUP:-18}; echo "stage: supply air of this room held at ${SEQ_SUP:-18} degC (IO/T_Sup overridden for the test)"
  w invoke $R/Out/Ilk_Reset fire >/dev/null
  expect Out/Both_Open false false 2 10 "both-open latch reset"
  # SEQ_T0=20.16 (the integral repair, the frozen-integral / wait split): the first step to 650 W waits until the room reads
  # within 0.15 K of SEQ_T0 (3e stepped at 20.16 degC, 3f at 16.52). SEQ_WATCH: seconds of the band record (130).
  local_t0done=""
  for phase in "0 heat" "650 band" "1400 cool" "650 band" "0 heat"; do
    set -- $phase
    if [ $2 = band ] && [ -n "${SEQ_T0:-}" ] && [ -z "$local_t0done" ]; then
      local_t0done=1; n=0
      until python3 -c "import sys; sys.exit(0 if abs($(val IO/T) - $SEQ_T0) <= 0.15 else 1)" || [ $n -ge 750 ]; do sleep 2; n=$((n + 1)); done
      echo "  step to $1 W at room $(val IO/T) degC (wanted $SEQ_T0 +- 0.15), Cool_I $(val Loops/Cool_I), HV_Out $(val Out/HV_Out) %"
    fi
    set_ $R/SIM/Gain_W $1
    case $2 in
      heat) expect Out/HV_Out 20 100 30 1500 "gain $1 W: heating valve above 20 %"
            expect Out/CV_Out 0 0 5 10 "  cooling valve shut" ;;
      cool) expect Out/CV_Out 20 100 30 1500 "gain $1 W: cooling valve above 20 %"
            expect Out/HV_Out 0 0 5 10 "  heating valve shut" ;;
      band) w watch $R IO/T_Sup,IO/T,Ctrl/C_SP,Out/HV_Out,Out/CV_Out,SIM/HV_Pos,Loops/Cool_I,Loops/Cool_U,Out/Cool_Wait_Ok,Loops/Cool_Frozen --seconds ${SEQ_WATCH:-130} --every 5 > $TMPD/seq.$$ 2>&1 &
            expect Out/HV_Out 0 0 60 1500 "gain $1 W: dead band, heating valve shut (60 s)"
            expect Out/CV_Out 0 0 5 10 "  cooling valve shut"
            expect IO/T $(val Ctrl/H_SP) $(val Ctrl/C_SP) 5 10 "  room between its set values"
            wait; echo "  record of this stage, ${SEQ_WATCH:-130} s from the step to $1 W (supply air beside the room temperature):"
            sed 's/^/    /' $TMPD/seq.$$; rm -f $TMPD/seq.$$ ;;
    esac
  done
  expect Out/Both_Open false false 2 10 "both-open latch still false after the whole sequence"
  release $R/IO/T_Sup
  table; restore $(basename $R) ;;
standby)
  echo "== 5. everybody leaves: PIR off-delay 900 -> 30 s"
  base; set_ $R/SIM/People 4; w set $R/Ctrl/PIR_Hold/offDelay 30000 >/dev/null
  expect Ctrl/Mode 1 1 2 10 "occupied before"
  edge_watch $TMPD/pir.$$ 55 IO/PIR Ctrl/PIR_Hold Ctrl/Mode; sleep 3
  set_ $R/SIM/People 0; wait
  edge_in $TMPD/pir.$$ PIR PIR_Hold false 30 "the hold ends 30 s after the last movement (one watch of PIR and the hold)"
  rm -f $TMPD/pir.$$
  expect IO/PIR false false 1 10 "PIR: no movement"
  expect Ctrl/Mode 2 2 3 40 "standby after the off-delay"
  expect Ctrl/H_SP 19 19 2 10 "heating set value 19"
  expect Ctrl/C_SP 26 26 2 10 "cooling set value 26"
  w set $R/Ctrl/PIR_Hold/offDelay 900000 >/dev/null
  expect Ctrl/Mode 2 2 15 20 "the elapsed hold stays elapsed when its time is raised again (30 s -> 15 min: standby held 15 s)"
  table; restore $(basename $R) ;;
alarms)
  echo "== 6. alarms with their delays' lower bound (B2): CO2 high 600 -> 30 s, sensor fault 30 s"
  base; w set $R/Alarms/CO2_High_D/onDelay 30000 >/dev/null
  edge_delay Alarms/CO2_Hi_L Alarms/Alm_CO2 true 30 90 "CO2-high alarm 30 s after the CO2 went above 1200 ppm (latched), edge to edge" "force $R/IO/CO2 1250"
  release $R/IO/CO2
  expect Alarms/Alm_CO2 false false 2 30 "CO2 back below 1150 ppm: normal"
  edge_delay Sensors/T_Bad Alarms/Alm_Sensor true 30 90 "sensor-fault alarm 30 s after the temperature went out of range, edge to edge" "set_ $R/SIM/T_Broken true"
  expect Out/HV_Out 30 30 2 10 "heating valve at its fault position 30 %"
  expect Out/CV_Out 0 0 2 10 "cooling valve shut"
  set_ $R/SIM/T_Broken false
  expect Alarms/Alm_Sensor false false 2 20 "sensor-fault alarm back to normal"
  w --open alarms list --source "*$(basename $R)*" 2>&1 | cut -d, -f1,3,4,6,7 | tail -n 4
  for a in Alm_CO2 Alm_Sensor; do w alarms ack "$R/Alarms/$a/AlarmExt" >/dev/null 2>&1; done
  table; restore $(basename $R) ;;
override)
  echo "== A2: operator overrides against the interlock (the final values are Out/HV_Out, CV_Out)"
  base; dry; set_ $R/SIM/People 4; set_ $R/SIM/Gain_W 1400; w set $R/SIM/T_M/integralConstant 20 >/dev/null
  w invoke $R/Out/Ilk_Reset fire >/dev/null
  expect Out/DP_Limit false false 2 120 "stage: dry air (RH forced 10 %), condensation guard off"
  expect Out/CV_Out 20 100 20 1500 "cooling running on its own"
  force $R/IO/HV 100
  expect Out/HV_Out 99 100 5 20 "heating forced open by the operator reaches the valve"
  expect Out/CV_Out 0 0 5 20 "cooling valve shut by the interlock (cooling still asked: $(val IO/CV) %)"
  expect Out/Ilk_Act true true 2 10 "interlock shown"
  expect Alarms/Status_Text "INTERLOCK MANUAL" "INTERLOCK MANUAL" 1 5 "the plan says INTERLOCK MANUAL (a valve set by the operator, the other held)"
  expect Out/HV_Man true true 1 3 "  the pop-up marks the heating valve MANUAL"
  # the blocked loop tracks its command to 0 within seconds: the word must not go with it (seen on the plan)
  expect Out/Ilk_Act true true 120 150 "interlock still shown for 2 min of the forced valve (cooling command by now $(val IO/CV) %)"
  expect Out/CV_Out 0 0 2 5 "  cooling valve still shut"
  release $R/IO/HV
  expect Out/HV_Out 0 0 20 25 "release rule: heating valve shut at once and for 20 s (room $(val IO/T) degC, above its set values)"
  expect Out/CV_Out 20 100 20 600 "force released: cooling back"
  expect Out/HV_Out 0 0 2 5 "  heating valve still shut"
  expect Out/Ilk_Act false false 5 60 "interlock gone"
  set_ $R/SIM/Gain_W 0
  expect Out/HV_Out 20 100 20 1500 "heating running on its own"
  force $R/IO/CV 100
  expect Out/CV_Out 99 100 5 20 "cooling forced open by the operator reaches the valve"
  expect Out/HV_Out 0 0 5 20 "heating valve shut by the interlock"
  expect Out/Ilk_Act true true 2 10 "interlock shown"
  expect Out/Ilk_Act true true 60 90 "interlock still shown for 1 min of the forced valve (heating command by now $(val IO/HV) %)"
  release $R/IO/CV
  expect Out/CV_Out 0 0 20 25 "release rule: cooling valve shut at once and for 20 s (room $(val IO/T) degC, below its set values)"
  expect Out/HV_Out 20 100 20 600 "force released: heating back"
  expect Out/Both_Open false false 2 10 "both-open latch false through all of it"
  table; base; restore $(basename $R) ;;
inhibit)
  echo "== A4: alarm inhibits"; base
  w set $R/Alarms/VAV_Dev_D/onDelay 20000 >/dev/null; w set $R/Alarms/Fan_Ok_D/onDelay 60000 >/dev/null
  set_ $R/Set/Mode_Ovr 1
  echo "-- airflow: AHU01 stopped, the damper stuck shut"
  set_ $A/Operation/Time_Schedule false
  expect $A/Operation/Run false false 2 30 "AHU01 stopped"
  sp=$(val IO/VAV_SP)
  expect IO/Flow 0 $(calc "0.5 * $sp") 30 240 "airflow collapsed: below half its set value $sp l/s for 30 s (AHU01's model leaves 1.5 Pa in the duct, the wide open damper passes some air)"
  expect Alarms/VAV_Dev false false 60 65 "no airflow deviation while AHU01 is stopped (set value $(val IO/VAV_SP) l/s)"
  set_ $R/SIM/VAV_Fail true
  # 330 s: the deviation counts only when AHU01's duct pressure is up and the flow through the stuck damper has
  # passed the set value (seen: 103 s after the start in one run, 166 s in another: a 150 s watch ended before)
  edge_watch $TMPD/inh.$$ 330 IO/AHU_Run Alarms/Fan_Ok_D Alarms/VAV_Dev Alarms/Alm_VAV IO/P_Duct IO/Flow; sleep 3
  set_ $A/Operation/Time_Schedule true; wait
  edge_in $TMPD/inh.$$ AHU_Run Fan_Ok_D true 60 "start-up time: the airflow alarm is enabled 60 s (test value) after AHU01 runs, not before"
  edge_in $TMPD/inh.$$ VAV_Dev Alm_VAV true 20 "airflow alarm 20 s (test value) after the deviation counts (stuck damper), not before"
  rm -f $TMPD/inh.$$
  expect Alarms/Alm_VAV true true 1 60 "airflow alarm on"
  set_ $R/SIM/VAV_Fail false
  expect Alarms/Alm_VAV false false 2 300 "airflow back: normal"
  echo "-- temperature: held off 60 min (90 s for the test) after a mode change"
  for x in Occ_Held Stby_Held Unocc_Held; do w set $R/Alarms/$x/onDelay 90000 >/dev/null; done
  w set $R/Alarms/Temp_Dev_D/onDelay 20000 >/dev/null; w set $R/SIM/T_M/integralConstant 20 >/dev/null
  set_ $R/Set/Mode_Ovr 2; set_ $R/SIM/Gain_W -1500
  expect IO/T 0 18.5 2 900 "standby, room cooled below 18.5 degC"
  edge_watch $TMPD/inh.$$ 150 Ctrl/Occ Alarms/Occ_Held Alarms/Temp_Dev Alarms/Alm_Temp Alarms/T_Dev; sleep 3
  set_ $R/Set/Mode_Ovr 1; wait
  edge_in $TMPD/inh.$$ Occ Occ_Held true 90 "mode hold-off: the temperature alarm is enabled 90 s (test value) after the mode change, not before"
  edge_in $TMPD/inh.$$ Temp_Dev Alm_Temp true 20 "temperature alarm 20 s (test value) after the deviation counts, not before"
  rm -f $TMPD/inh.$$
  expect Alarms/T_Dev true true 1 15 "more than 2 K below the new set value 21"
  expect Alarms/Alm_Temp true true 1 40 "temperature alarm on"
  set_ $R/SIM/Gain_W 0
  echo "-- CO2: 50 ppm hysteresis, never from a faulted value (delay 600 -> 10 s)"
  w set $R/Alarms/CO2_High_D/onDelay 10000 >/dev/null
  force $R/IO/CO2 1210; expect Alarms/Alm_CO2 true true 1 30 "1210 ppm: alarm"
  force $R/IO/CO2 1170; expect Alarms/Alm_CO2 true true 20 25 "1170 ppm: still in alarm (hysteresis)"
  force $R/IO/CO2 1140; expect Alarms/Alm_CO2 false false 2 15 "1140 ppm: normal"
  force $R/IO/CO2 1210; expect Alarms/Alm_CO2 true true 1 30 "1210 ppm again: alarm"
  force $R/IO/CO2 6000; expect Alarms/Alm_CO2 false false 2 15 "6000 ppm (faulted): no CO2-high alarm"
  expect Alarms/CO2_Hi_L false false 20 25 "and it does not come back from the faulted value"
  release $R/IO/CO2
  for a in Alm_CO2 Alm_Temp Alm_VAV Alm_Sensor; do w alarms ack "$R/Alarms/$a/AlarmExt" >/dev/null 2>&1; done
  table; base; restore $(basename $R) ;;
co2stuck)
  echo "== A6: CO2 sensor stuck high (6000 ppm, out of range) while occupied"
  base; set_ $R/SIM/People 8; qo=$(val Set/Q_Occ); qm=$(val Set/Q_Max); mid=$(calc "$qo + ($qm - $qo) / 2")
  expect Air/D_CO2 $(calc "$qo+5, $qm") 10 900 "CO2 demand working"
  force $R/IO/CO2 6000
  expect Sensors/CO2_Bad true true 1 10 "CO2 sensor faulted"
  expect Air/D_CO2_F $(calc "$mid-1, $mid+1") 5 15 "CO2 demand replaced by the fixed $mid l/s (minimum + half the span)"
  expect IO/VAV_SP 0 $(calc "$mid+1") 10 30 "VAV not pinned at the maximum $qm"
  release $R/IO/CO2
  set_ $R/SIM/People 0; set_ $R/Set/Mode_Ovr 2
  force $R/IO/RH 120
  expect Air/D_RH_F $(val Set/Q_Stby) $(val Set/Q_Stby) 5 30 "RH faulted in standby: its demand = the standby minimum"
  release $R/IO/RH
  table; base; restore $(basename $R) ;;
ovrbad)
  echo "== A7: mode override as an enumeration, with expiry (schedule in use, nobody in: auto = standby 2)"
  base
  expect Ctrl/Mode 2 2 2 20 "auto: standby"
  refused $R/Set/Mode_Ovr 7 "mode override outside 0..3"; refused $R/Set/Mode_Ovr -1 "mode override outside 0..3"
  set_ $R/Set/Mode_Ovr 1.5
  expect Ctrl/Ovr_Act false false 3 5 "Mode_Ovr 1.5 (accepted by the action): not a mode"; expect Ctrl/Mode 2 2 2 5 "  mode stays auto"
  for v in 7 -1; do past $R/Set/Mode_Ovr $v "mode override"
    expect Ctrl/Ovr_Act false false 3 5 "  Mode_Ovr after the attempt with $v: no force"; expect Ctrl/Mode 2 2 2 5 "  mode stays auto"; done
  set_ $R/Set/Mode_Ovr 3
  expect Ctrl/Mode 3 3 2 10 "Mode_Ovr 3: unoccupied forced"
  expect Ctrl/Ovr_Act true true 1 5 "  forced shown"
  set_ $R/Set/Mode_Ovr 0; set_ $R/Set/Ovr_Time_h 0.01
  expect Ctrl/Ovr_Act false false 2 10 "stage: no force before the expiry test"
  edge_watch $TMPD/ovr.$$ 60 Ctrl/Ovr_Act Ctrl/Ovr_Expired Ctrl/Mode; sleep 3
  set_ $R/Set/Mode_Ovr 3; wait
  edge_in $TMPD/ovr.$$ Ovr_Act Ovr_Expired true 39 "expiry 0.01 h: the force ends 39 s after it began (36 s + the 3 s start pulse of the counter), not before"
  rm -f $TMPD/ovr.$$
  expect Ctrl/Mode 2 2 2 20 "  back to auto after the expiry"
  set_ $R/Set/Ovr_Time_h 4
  expect Ctrl/Mode 2 2 15 20 "an expired force stays expired when its time is raised again (0.01 -> 4 h with Mode_Ovr still 3; auto held 15 s)"
  set_ $R/Set/Mode_Ovr 1
  expect Ctrl/Mode 1 1 5 10 "a new force after the expiry (3 -> 1, not through auto) is taken"
  expect Ctrl/Ovr_Act true true 1 5 "  forced shown"
  set_ $R/Set/Mode_Ovr 0; set_ $R/Set/Ovr_Time_h 0; set_ $R/Set/Mode_Ovr 3
  expect Ctrl/Mode 3 3 60 65 "expiry 0 = never: still forced after 60 s"
  table; base; restore $(basename $R) ;;
dew)
  echo "== A8: condensation guard (chilled water $(val Set/CHW_T) degC): cooling, then moist air"
  base; set_ $R/SIM/People 4; set_ $R/SIM/Gain_W 1400; w set $R/SIM/T_M/integralConstant 20 >/dev/null
  expect Out/CV_Out 20 100 20 1500 "cooling running"
  magnus() { # the dew point computed here from the room's own T and RH (one read), against the station's Out/T_Dew
    local t rh td; set -- $(w watch $R IO/T,IO/RH,Out/T_Dew --seconds 1 | tail -n 1); t=$2; rh=$3
    td=$(calc "round((lambda g: 243.12*g/(17.62-g))(__import__('math').log($rh/100)+17.62*$t/(243.12+$t)), 2)")
    python3 -c "import sys; sys.exit(0 if abs($4 - $td) <= 0.3 else 1)" && ok "dew point $4 degC = Magnus $td degC from $t degC / $rh %RH (+-0.3 K)" \
      || bad "dew point $4 degC, Magnus $td degC from $t degC / $rh %RH"; }
  magnus
  expect Out/DP_Limit false false 2 30 "guard off before the moist air"
  set_ $R/SIM/RH_Add 28
  edge_delay Out/DP_Raw Out/DP_Limit true 60 900 "moist air: guard on 60 s after the dew point came within 2 K of the chilled water (one watch of both)"
  magnus
  expect Out/CV_Out 0 0 5 20 "cooling valve held shut (asked: $(val IO/CV) %)"
  expect Out/Guard_Act true true 1 5 "the plan's word for it is GUARD (cooling wanted and held back)"
  expect Out/Ilk_Act false false 1 3 "  and not INTERLOCK (no valve holds the other)"
  expect Alarms/Alm_Cond true true 1 10 "condensation-risk alarm (cooling wanted and held)"
  set_ $R/SIM/RH_Add 0
  edge_delay Out/DP_Raw Out/DP_Limit false 60 900 "drier air: guard off 60 s after the dew point fell 0.5 K below the limit (hysteresis)"
  expect Out/CV_Out 20 100 20 900 "cooling back"
  echo "-- D5: the guard fails safe on a sensor FAULT (5 s), not on a 3 s spike"
  w watch $R Out/CV_Out,Out/DP_Limit,Sensors/RH_Bad,IO/RH --seconds 25 --every 1 > $TMPD/rhs.$$ &
  sleep 6; force $R/IO/RH 120; sleep 2; release $R/IO/RH; wait
  if python3 - $TMPD/rhs.$$ <<'EOF'
import sys
rows = [l.split() for l in open(sys.argv[1]) if l[:2].isdigit()]
cv = [float(r[1]) for r in rows]; seen = sum(1 for r in rows if r[3] == 'true')
print('RH spike seen in %d samples (highest %.0f %%RH), guard on in %d samples, cooling valve %.1f..%.1f %%' % (
    seen, max(float(r[4]) for r in rows), sum(1 for r in rows if r[2] == 'true'), min(cv), max(cv)))
sys.exit(0 if seen >= 1 and not any(r[2] == 'true' for r in rows) and max(cv) - min(cv) <= 3.0 else 1)
EOF
  then ok "a 3 s spike of 120 %RH: the guard stays off, the cooling valve does not move by more than 3 %"
  else bad "RH spike against the guard (above)"; fi
  rm -f $TMPD/rhs.$$
  force $R/IO/RH 120
  expect Sensors/RH_Bad true true 1 10 "RH 120 %: faulted"
  expect Out/DP_Limit true true 2 12 "guard on after the 5 s debounce (the dew point is not known)"
  expect Out/CV_Out 0 0 5 20 "cooling valve shut"
  expect Out/Guard_Act true true 1 5 "  GUARD shown (cooling wanted and held)"
  expect Alarms/Alm_Cond false false 10 12 "no condensation-risk alarm for a faulted RH sensor: the sensor alarm says it (E4; it used to raise both)"
  release $R/IO/RH
  expect Out/DP_Limit false false 2 30 "RH good again: guard off"
  set_ $R/SIM/T_Broken true
  expect Out/DP_Limit true true 2 15 "temperature faulted (5 s debounce): guard on"
  expect Out/CV_Out 0 0 2 10 "cooling valve shut"
  set_ $R/SIM/T_Broken false
  expect Out/DP_Limit false false 2 30 "temperature good again: guard off"
  echo "-- E4: a humid room that asks for no cooling is not in alarm (the guard is on, nothing is held back)"
  set_ $R/SIM/Gain_W 0; set_ $R/SIM/People 0
  expect Out/Cool_Want false false 10 900 "the room no longer asks for cooling (more than 0.3 K below its cooling set value)"
  w set $R/Out/DP_Delay/onDelay 5000 >/dev/null; set_ $R/SIM/RH_Add 28
  expect Out/DP_Limit true true 5 900 "moist air: guard on"
  expect Alarms/Alm_Cond false false 20 25 "no condensation-risk alarm: no cooling is wanted"
  expect Out/Guard_Act false false 2 5 "  the plan does not say GUARD"
  set_ $R/SIM/RH_Add 0
  for a in Alm_Cond Alm_Sensor; do w alarms ack "$R/Alarms/$a/AlarmExt" >/dev/null 2>&1; done
  table; base; restore $(basename $R) ;;
debounce)
  echo "== A9: temperature fault debounce 5 s, bumpless return"
  base; set_ $R/SIM/People 4; w set $R/SIM/T_M/integralConstant 20 >/dev/null
  # stage: supply air held at 18 degC (with AHU01's 21.5 the room needs little or no heating) and the valve
  # SETTLED before the glitch: seen once, the valve stood at 86 % and fell 1 % per second in a cold room
  # that was warming up, and "unchanged" could not hold whatever the debounce did
  force $R/IO/T_Sup 18; echo "stage: supply air of this room held at 18 degC (IO/T_Sup overridden for the test)"
  expect Out/HV_Out 10 100 30 1500 "heating running"
  steady Out/HV_Out 1.0 20 900 "stage: heating valve settled (within 1 % over 20 s)"
  pre=$(val Out/HV_Out); lo=$(calc "$pre-3"); hi=$(calc "$pre+3")
  set_ $R/SIM/T_Broken true; sleep 2; set_ $R/SIM/T_Broken false
  expect Sensors/T_Bad_D false false 10 11 "a 2-3 s glitch: no fault reaction"
  expect Out/HV_Out $lo $hi 5 10 "  heating valve unchanged ($pre %)"
  edge_watch $TMPD/deb.$$ 20 Sensors/T_Bad Sensors/T_Bad_D Out/HV_Out; sleep 3
  set_ $R/SIM/T_Broken true; wait
  edge_in $TMPD/deb.$$ T_Bad T_Bad_D true 5 "the fault counts 5 s after the sensor went bad (one watch of both), not before"
  if python3 - $TMPD/deb.$$ $lo $hi <<'EOF'
import sys
lines = [l.split() for l in open(sys.argv[1])]
head = next(l for l in lines if l and l[0] == 'time'); rows = [l for l in lines if l and l[0][:2].isdigit() and len(l) == len(head)]
d, v = head.index('T_Bad_D'), head.index('HV_Out')
before = [float(r[v]) for r in rows if r[d] != 'true']
print('%d samples before the fault counted: valve %.1f..%.1f %%' % (len(before), min(before), max(before)))
sys.exit(0 if float(sys.argv[2]) <= min(before) and max(before) <= float(sys.argv[3]) else 1)
EOF
  then ok "  valve unchanged until the fault counted"; else bad "the valve moved before the debounce ended"; fi
  rm -f $TMPD/deb.$$
  expect Out/HV_Out 30 30 2 10 "fault for 5 s: valve at its fault position 30 %"
  set_ $R/SIM/T_Broken false
  w watch $R Out/HV_Out --seconds 60 --every 1 | tee /tmp/confroom_db.$$ >/dev/null
  if python3 - /tmp/confroom_db.$$ <<'EOF'
import sys
v = [float(l.split()[1]) for l in open(sys.argv[1]) if l[:2].isdigit()]
steps = [abs(b - a) for a, b in zip(v, v[1:])]
print('%d samples from %.1f to %.1f %%, largest step %.1f %%' % (len(v), v[0], v[-1], max(steps)))
sys.exit(0 if max(steps) <= 6.0 else 1)
EOF
  then ok "return without a jump (no step above 6 % between 1 s samples)"; else bad "the valve jumped on return"; fi
  rm -f /tmp/confroom_db.$$
  release $R/IO/T_Sup
  table; restore $(basename $R) ;;
modes)
  echo "== mode override and offset"; base; set_ $R/SIM/People 0
  for m in "1 21 24" "2 19 26" "3 16 28"; do set -- $m; set_ $R/Set/Mode_Ovr $1
    expect Ctrl/Mode $1 $1 2 10 "Mode_Ovr $1: mode $1"; expect Ctrl/H_SP $2 $2 2 10 "  heating $2"; expect Ctrl/C_SP $3 $3 2 10 "  cooling $3"; done
  set_ $R/Set/Mode_Ovr 1; set_ $R/Set/Offset 2
  expect Ctrl/H_SP 23 23 2 10 "occupied, offset +2: heating 23"; expect Ctrl/C_SP 26 26 2 10 "  cooling 26"
  refused $R/Set/Offset 5 "offset outside -3..+3 K"; expect Ctrl/H_SP 23 23 2 5 "  heating stays 23"
  if past $R/Set/Offset 5 "offset"; then expect Ctrl/H_SP 24 24 2 10 "  offset 5 in the point: limited to +3 in the logic, heating 24"
  else expect Ctrl/H_SP 23 23 2 5 "  heating stays 23 (the logic's own limit Ofs_Lim was NOT provoked: no route for a value outside the facets)"; fi
  set_ $R/Set/Offset 2
  set_ $R/Set/Mode_Ovr 3; expect Ctrl/H_SP 16 16 2 10 "unoccupied: no offset (16)"
  table; base; restore $(basename $R) ;;
assist)
  echo "== cooling assist: a large heat gain, cooling valve above 80 %"
  base; set_ $R/SIM/People 4; set_ $R/SIM/Gain_W 2500; w set $R/SIM/T_M/integralConstant 20 >/dev/null
  expect IO/CV 85 100 10 1500 "cooling valve above 85 %"
  expect Air/D_Cool $(calc "$(val Air/Q_Min)+5, $(val Set/Q_Max)") 5 30 "cooling assist raises the airflow demand"
  expect IO/VAV_SP $(calc "$(val Air/Q_Min)+5, $(val Set/Q_Max)") 5 30 "VAV set value above the minimum"
  table; base; restore $(basename $R) ;;
rhdemand)
  echo "== RH demand: moist air above the RH limit"
  base; set_ $R/SIM/People 4; set_ $R/SIM/RH_Add 30
  expect IO/RH 61 100 5 900 "RH above its limit 60 %"
  expect Air/D_RH $(calc "$(val Air/Q_Min)+3, $(val Set/Q_Max)") 5 30 "RH demand above the minimum"
  table; base; restore $(basename $R) ;;
stuckbox)
  echo "== the VAV damper stuck (VAV_Fail) while the room fills"
  base; w set $R/Alarms/VAV_Dev_D/onDelay 20000 >/dev/null; ahu_running
  d0=$(val IO/Damper); set_ $R/SIM/VAV_Fail true; set_ $R/SIM/People 8
  expect IO/Damper $(calc "$d0-1, $d0+1") 120 130 "damper stays at $d0 % for 120 s"
  expect Alarms/VAV_Dev true true 1 600 "airflow deviation shows (set value $(val IO/VAV_SP), flow $(val IO/Flow) l/s)"
  w alarms ack "$R/Alarms/Alm_VAV/AlarmExt" >/dev/null 2>&1
  table; base; restore $(basename $R) ;;
supply)
  rs="CR101 CR103 CR107"
  base $rs; for r in $rs; do set_ $F/$r/SIM/People 4; done
  y1=$(val $A/ST/SP_Y1); y2=$(val $A/ST/SP_Y2)
  echo "== supply air: AHU01 supply curve $y1 / $y2 -> 4 K lower, three rooms ($rs)"
  for r in $rs; do R=$F/$r expect IO/T 20.6 21.4 30 1500 "$r settled at 21 degC"; done
  for r in $rs; do eval "hv0_$r=\$(val $F/$r/Out/HV_Out)"; done; ts0=$(val $F/CR103/IO/T_Sup)   # no declare -A: bash 3.2
  set_ $A/ST/SP_Y1 $(calc "$y1-4"); set_ $A/ST/SP_Y2 $(calc "$y2-4")
  expect $F/CR103/IO/T_Sup -50 $(calc "$ts0-2.5") 30 900 "supply air down by 2.5 K or more (from $ts0)"
  for r in $rs; do eval "h=\$hv0_$r"; expect $F/$r/Out/HV_Out $(calc "$h+3") 100 30 600 "$r heating valve opens further (from $h %)"; done
  set_ $A/ST/SP_Y1 $y1; set_ $A/ST/SP_Y2 $y2
  [ "$(val $A/ST/SP_Y1)" = "$y1" ] && [ "$(val $A/ST/SP_Y2)" = "$y2" ] && ok "AHU01 curve restored ($y1 / $y2), read back" || bad "AHU01 curve not restored"
  base $rs; restore $rs ;;
floor|aggfault)
  base $(rooms)
  if [ "$1" = floor ]; then
    echo "== B3 floor: CR101 12 people, CR106 3; aggregates against the rooms' own values (all sensors good)"
    set_ $F/CR101/SIM/People 12; set_ $F/CR106/SIM/People 3
    expect $F/Agg/Occupied 2 2 5 30 "2 rooms occupied"
    for r in $(rooms); do case $r in CR101|CR106) m=1;; *) m=2;; esac; expect $F/$r/Ctrl/Mode $m $m 2 20 "$r mode $m"; done
    # the live sensor's value is never printed, only the judgement
    mb=$(w points /Drivers/RoomModbus/RoomSensor | awk '{print $2, $3}')
    case "$mb" in
      *"{ok}"*) if w wait $F/CR105/IO/T "$(calc "${mb%% *}-0.15")" "$(calc "${mb%% *}+0.15")" --hold 5 --timeout 30 >/dev/null 2>&1
                then ok "CR105 temperature agrees with the live sensor within 0.15 K"
                else bad "CR105 temperature does not agree with the live sensor within 0.15 K"; fi ;;
      "") echo "note, bench: no live sensor (no /Drivers/RoomModbus/RoomSensor point)" ;;
      *) echo "note, bench: live sensor down (${mb#* }): CR105's temperature not compared" ;;
    esac
    nt=8; nc=8
  else
    echo "== B3 aggfault: CR106 temperature sensor broken, CR107 CO2 stuck at 6000 ppm"
    set_ $F/CR106/SIM/T_Broken true; force $F/CR107/IO/CO2 6000
    expect $F/CR106/Sensors/T_Bad true true 2 20 "CR106 temperature faulted"
    expect $F/CR107/Sensors/CO2_Bad true true 2 20 "CR107 CO2 faulted"
    nt=7; nc=7
  fi
  sleep 3
  for k in 1 2; do       # two snapshots, one query each (values drift between sequential reads)
    w bql $F "select slotPath, out.value from baja:Component where out != null" > /tmp/confroom_agg.$$
    if python3 - /tmp/confroom_agg.$$ $nt $nc <<'EOF'
import csv, sys
v = {r[0].replace('slot:', ''): r[1] for r in list(csv.reader(open(sys.argv[1], encoding='utf-8-sig')))[1:] if len(r) > 1}
rooms = sorted({k.split('/')[2] for k in v if k.startswith('/Floor1/CR')})
bad = 0
for q, n_exp in (('T', int(sys.argv[2])), ('CO2', int(sys.argv[3])), ('RH', 8)):
    good = [float(v['/Floor1/%s/IO/%s' % (r, q)]) for r in rooms if v['/Floor1/%s/Sensors/%s_Bad' % (r, q)] == 'false']
    exp = {'Min': min(good), 'Avg': sum(good) / len(good), 'Max': max(good), 'Sensors_OK': len(good)}
    for k, e in exp.items():
        got = float(v['/Floor1/Agg/%s_%s' % (q, k)])
        okk = abs(got - e) <= 0.1 and (k != 'Sensors_OK' or len(good) == n_exp)
        bad += not okk
        if q == 'T' and k != 'Sensors_OK':   # Min, Max and Avg take the live sensor in: judgement only, no value
            print('%s %-3s %-10s floor %-8s  from the rooms (values not printed: they take the live sensor in)  %s' % ('ok:    ' if okk else 'FAILED:', q, k, 'agrees' if okk else 'differs', '' if okk else '<--'))
        else:
            print('%s %-3s %-10s floor %8.2f  from the rooms %8.2f  %s' % ('ok:    ' if okk else 'FAILED:', q, k, got, e, '' if okk else '<--'))
for n, q in (('Occupied', 'Ctrl/Occ_N'), ('Flow_Total', 'IO/Flow'), ('Flow_SP_Total', 'IO/VAV_SP'), ('Rooms_In_Alarm', 'Alarms/Alm_N')):
    e = sum(float(v['/Floor1/%s/%s' % (r, q)]) for r in rooms); got = float(v['/Floor1/Agg/' + n])
    okk = abs(got - e) <= max(0.1, 0.01 * e); bad += not okk
    print('%s %-14s floor %8.2f  sum of the rooms %8.2f' % ('ok:    ' if okk else 'FAILED:', n, got, e))
sys.exit(1 if bad else 0)
EOF
    then ok "snapshot $k: every aggregate within 0.1 of the value computed from the rooms"; break
    elif [ $k = 2 ]; then bad "aggregates differ from the rooms' values"; fi
    sleep 5
  done
  rm -f /tmp/confroom_agg.$$
  release $F/CR107/IO/CO2; base $(rooms); restore ;;
schedule)
  echo "== building schedule forced closed, then released"
  base $(rooms)
  for r in $(rooms); do w set $F/$r/Ctrl/PIR_Hold/offDelay 1000 >/dev/null; set_ $F/$r/SIM/People 1; done
  sleep 2; for r in $(rooms); do set_ $F/$r/SIM/People 0; done; sleep 3
  sched false
  for r in $(rooms); do expect $F/$r/Ctrl/Mode 3 3 2 20 "$r unoccupied"; done
  expect $A/Operation/Bldg_Schedule false false 2 20 "AHU01 sees the building closed"
  expect $A/Operation/Run false false 2 20 "AHU01 stopped"
  sched true
  expect $A/Operation/Run true true 2 20 "AHU01 runs again"
  for r in $(rooms); do expect $F/$r/Ctrl/Mode 2 2 2 20 "$r standby"; done
  restore $(rooms) ;;
holiday)
  day=$(date +%A | tr 'A-Z' 'a-z'); wk=$F/Schedules/Building/schedule/week/$day/day/time
  fin=$(w read $wk | awk '$1 == "finish" {print $2}'); st=$(w read $wk | awk '$1 == "start" {print $2}')
  echo "== holiday: today's week entry ($day $st..$fin) stretched to 00:00..23:59 for the test, then today a holiday"
  base $(rooms); sched null
  w set $wk/start 00:00:00.000 >/dev/null; w set $wk/finish 23:59:00.000 >/dev/null
  expect $F/Schedules/Building true true 2 20 "week schedule: in use"
  # one more entry INTO the calendar, removed again afterwards. Not a replace of the calendar: the station clears
  # the building schedule's reference when the component it points to is removed (measured: ref null, the
  # building stayed open on the holiday; first full run)
  python3 - "$D" "$TMPD/hol.$$.bog" <<'EOF'
import sys, datetime
for _d in ('/../../scripts', '/../../skill/scripts'):   # the skill's scripts: public repo layout, or beside skill/
    sys.path.insert(0, sys.argv[1] + _d)
import nbog as nb, nsched as ns
t = datetime.date.today()
d = nb.new_doc(); d.root.add(ns.date(t.year, t.month, t.day, name='TestToday')); nb.write(d, sys.argv[2])
EOF
  w apply $TMPD/hol.$$.bog $F/Schedules/Holidays >/dev/null
  hr=$(w read $F/Schedules/Building/schedule/specialEvents/Holidays/days | awk '$1 == "ref" {print $2}')
  [ "$hr" = "slot:$F/Schedules/Holidays" ] && ok "the building schedule's special event points to the calendar ($hr)" || bad "the building schedule's holiday reference reads '$hr'"
  expect $F/Schedules/Building false false 2 30 "a holiday today: closed"
  w read $F/Schedules/Building | grep -E "^  outSource "
  for r in CR101 CR105; do expect $F/$r/Ctrl/Mode 3 3 2 20 "$r unoccupied"; done
  w remove $F/Schedules/Holidays/TestToday >/dev/null
  expect $F/Schedules/Building true true 2 30 "holiday removed: in use again"
  w set $wk/start $st >/dev/null; w set $wk/finish $fin >/dev/null
  [ "$(w read $wk | awk '$1 == "finish" {print $2}')" = "$fin" ] && ok "week entry restored to $st..$fin, read back" || bad "week entry not restored"
  rm -f $TMPD/hol.$$.bog; sched true; restore ;;
night)
  echo "== A3: after hours: a room occupied starts AHU01, run-on 900 -> 60 s"
  base $(rooms)
  for r in $(rooms); do w set $F/$r/Ctrl/PIR_Hold/offDelay 5000 >/dev/null; done
  w set $F/Use/Occ_Run_On/offDelay 60000 >/dev/null
  sched false
  expect $A/Operation/Run false false 5 90 "closed, nobody in: AHU01 stopped"
  set_ $R/SIM/People 2
  expect $F/Use/After_Hours true true 2 15 "a room occupied after hours"
  expect $A/Operation/Run true true 2 30 "AHU01 starts"
  expect IO/Flow 5 1000 10 400 "the room gets air"
  R=$F edge_watch $TMPD/ngt.$$ 90 Use/After_Hours Use/Occ_Run_On; sleep 3
  set_ $R/SIM/People 0; wait
  edge_in $TMPD/ngt.$$ After_Hours Occ_Run_On false 60 "run-on: AHU01's request ends 60 s (test value) after the last room emptied, not before"
  rm -f $TMPD/ngt.$$
  expect Ctrl/Mode 3 3 2 30 "room empty: unoccupied"
  expect $A/Operation/Run false false 2 60 "  AHU01 stopped after the run-on"
  echo "-- D4: a room FORCED to occupied by the operator at night (nobody in) also starts AHU01"
  set_ $R/Set/Mode_Ovr 1
  expect Ctrl/Mode 1 1 2 10 "room forced to occupied, PIR $(val IO/PIR)"
  expect $F/Use/After_Hours true true 2 15 "counts as after-hours use"
  expect $A/Operation/Run true true 2 30 "AHU01 starts"
  set_ $R/Set/Mode_Ovr 0
  expect $A/Operation/Run true true 50 55 "force released: AHU01 runs on, still running at 50 s"
  expect $A/Operation/Run false false 2 30 "  stopped after the run-on"
  w set $F/Use/Occ_Run_On/offDelay 900000 >/dev/null
  expect $A/Operation/Run false false 15 20 "the elapsed run-on stays elapsed when its time is raised again (60 s -> 15 min: AHU01 stays stopped 15 s)"
  sched true; restore $(rooms) ;;
rate)
  echo "== A5 rate: five rooms crowded with undersized branches (dampers wide open): the reset rises, <= 4 Pa / 2 min"
  base $(rooms); ahu_running
  for r in CR101 CR102 CR103 CR104 CR107; do set_ $F/$r/SIM/People 20; set_ $F/$r/SIM/Restrict 0.5; done
  expect $F/Agg/Damper_Max 90.5 100 5 600 "most open damper above 90 %"
  w watch $F AhuReset/P_Reset_SP,Agg/Damper_Max,AhuReset/Req --seconds 600 --every 10 | tee /tmp/confroom_rate.$$
  if python3 - /tmp/confroom_rate.$$ <<'EOF'
import sys, time
rows = [l.split() for l in open(sys.argv[1]) if l[:2].isdigit()]
t = [sum(int(x) * m for x, m in zip(r[0].split(':'), (3600, 60, 1))) for r in rows]; p = [float(r[1]) for r in rows]
worst = 0.0
for i in range(len(rows)):
    for j in range(i + 1, len(rows)):
        if t[j] - t[i] <= 120:
            worst = max(worst, p[j] - p[i])
print('reset %.1f -> %.1f Pa in %d s, largest rise within any 2 min: %.2f Pa' % (p[0], p[-1], t[-1] - t[0], worst))
sys.exit(0 if worst <= 4.2 and p[-1] - p[0] >= 3.0 else 1)
EOF
  then ok "the reset rises, never more than 4 Pa in 2 min"; else bad "reset rate (above)"; fi
  rm -f /tmp/confroom_rate.$$
  base $(rooms); restore ;;
freeze)
  echo "== A5 freeze: AHU01 stopped, then started (start-up time 300 -> 60 s); dampers read wide open meanwhile"
  base $(rooms); ahu_running; w set $F/AhuReset/Run_D/onDelay 60000 >/dev/null
  for r in CR101 CR102; do set_ $F/$r/SIM/People 20; set_ $F/$r/SIM/Restrict 0.5; done
  set_ $A/Operation/Time_Schedule false
  expect $A/Operation/Run false false 1 30 "AHU01 stopped"
  v=$(val $F/AhuReset/P_Int)
  expect $F/AhuReset/P_Int $(calc "$v-0.3, $v+0.3") 120 130 "reset frozen at $v Pa while AHU01 is stopped (2 min)"
  R=$F edge_watch $TMPD/frz.$$ 85 AhuReset/AHU_Run AhuReset/Run_D AhuReset/P_Int; sleep 3
  set_ $A/Operation/Time_Schedule true; wait
  edge_in $TMPD/frz.$$ AHU_Run Run_D true 60 "start-up time: the reset is released 60 s (test value) after AHU01 runs, not before"
  if python3 - $TMPD/frz.$$ $v <<'EOF'
import sys
lines = [l.split() for l in open(sys.argv[1])]
head = next(l for l in lines if l and l[0] == 'time'); rows = [l for l in lines if l and l[0][:2].isdigit() and len(l) == len(head)]
d, c = head.index('Run_D'), head.index('P_Int')
before = [float(r[c]) for r in rows if r[d] != 'true']; v = float(sys.argv[2])
print('%d samples before the release: reset %.2f..%.2f Pa (frozen at %.2f)' % (len(before), min(before), max(before), v))
sys.exit(0 if v - 0.3 <= min(before) and max(before) <= v + 0.3 else 1)
EOF
  then ok "  frozen within 0.3 Pa until the release"; else bad "the reset moved during the start-up time"; fi
  rm -f $TMPD/frz.$$
  expect $F/AhuReset/P_Int $(calc "$v+0.5, 150") 1 120 "moves after the start-up time"
  base $(rooms); restore ;;
rogue)
  echo "== A5 rogue zone: CR101 branch undersized (Restrict 0.3) and crowded: damper > 95 % with its airflow alarm"
  # test changed after two failed runs (12-31 13:00 and 13:42): the delay was written after its input had risen
  # (the staging below raises VAV_Dev); both failed records kept. The test delays are written first.
  w set $F/CR101/Alarms/VAV_Dev_D/onDelay 20000 >/dev/null; w set $F/CR101/Alarms/Rogue_Dmp/onDelay 30000 >/dev/null
  base $(rooms); ahu_running
  set_ $F/CR101/SIM/Restrict 0.3; set_ $F/CR101/SIM/People 25
  expect $F/CR101/Alarms/VAV_Dev true true 1 600 "CR101 airflow deviation (its alarm follows after 20 s)"
  R=$F/CR101 edge_watch $TMPD/rog.$$ 75 Alarms/Rogue_C Alarms/Rogue_Dmp Alarms/Alm_VAV; wait
  edge_in $TMPD/rog.$$ Rogue_C Rogue_Dmp true 30 "a rogue zone 30 s (test value for 30 min) after damper > 95 % with its airflow alarm, not before"
  rm -f $TMPD/rog.$$
  expect $F/CR101/Alarms/Alm_VAV true true 1 30 "CR101 airflow alarm"
  expect $F/CR101/Alarms/Rogue true true 1 30 "CR101 a rogue zone"
  expect $F/Agg/Rogue_N 1 1 2 10 "card: 1 rogue zone"
  expect $F/Use/Rogue_Name_CR101 CR101 CR101 1 10 "card names CR101"
  m=$(w bql $F "select slotPath, out.value from baja:Component where out != null" | python3 -c "
import csv, sys
v = {r[0].replace('slot:', ''): r[1] for r in list(csv.reader(sys.stdin))[1:] if len(r) > 1}
print(max(float(v['/Floor1/%s/IO/Damper' % r]) for r in ('CR102','CR103','CR104','CR105','CR106','CR107','CR108')))")
  expect $F/Agg/Damper_Max $(calc "$m-1.5, $m+1.5") 2 10 "reset sees the other rooms' most open damper ($m %), not CR101's $(val $F/CR101/IO/Damper) %"
  w alarms ack "$F/CR101/Alarms/Alm_VAV/AlarmExt" >/dev/null 2>&1
  base $(rooms); restore CR101 ;;
guards)
  echo "== D7: guards an operator (or a driver) can trip"
  base $(rooms); ahu_running
  echo "-- the CO2 limit in force is at least the set value + 50 ppm"
  sp=$(val Set/CO2_SP); lim=$(val Set/CO2_Lim)
  set_ $R/Set/CO2_Lim $(calc "$sp-200")
  expect Air/CO2_Lim_Eff $(calc "$sp+50, $sp+50") 2 10 "CO2_Lim written $(calc "$sp-200") (below the set value $sp): limit in force $(calc "$sp+50")"
  set_ $R/Set/Mode_Ovr 1; qo=$(val Set/Q_Occ); qm=$(val Set/Q_Max)
  force $R/IO/CO2 $(calc "$sp+25")
  expect Air/D_CO2 $(calc "($qo+$qm)/2-2, ($qo+$qm)/2+2") 2 10 "CO2 halfway up the 50 ppm ramp: demand halfway between $qo and $qm l/s"
  set_ $R/Set/CO2_Lim $lim; release $R/IO/CO2; set_ $R/Set/Mode_Ovr 0
  [ "$(val Set/CO2_Lim)" = "$lim" ] && ok "CO2_Lim restored ($lim), read back" || bad "CO2_Lim not restored"
  echo "-- not-a-number from a driver counts as out of range"
  force $R/IO/CO2 NaN
  expect Sensors/CO2_Bad true true 2 10 "CO2 = NaN (reads $(val IO/CO2)): sensor faulted"
  expect $F/Agg/CO2_Sensors_OK 7 7 1 10 "left out of the floor aggregates (7 of 8)"
  release $R/IO/CO2
  expect Sensors/CO2_Bad false false 2 20 "released: good again"
  echo "-- no good room: the aggregate shows no value; all rooms rogue: the reset holds (integrator 10 times faster for the test)"
  w set $F/AhuReset/P_Int/integralConstant 5000 >/dev/null
  for r in CR101 CR102; do set_ $F/$r/SIM/People 20; set_ $F/$r/SIM/Restrict 0.5; done
  expect $F/AhuReset/P_Int 65 150 1 900 "stage: the reset raised above 65 Pa by two crowded rooms"
  for r in $(rooms); do w set $F/$r/Alarms/Sensor_D/onDelay 5000 >/dev/null; force $F/$r/IO/T 99; done
  expect $F/Agg/T_Sensors_OK 0 0 2 20 "all eight temperature sensors faulted: 0 of 8 count"
  for k in Avg Min Max; do
    out=$(w read $F/Agg/T_$k | awk '$1 == "out" {print}')
    case "$out" in *"{null"*) ok "Agg/T_$k has no value ($(echo $out | cut -d' ' -f2-5))";; *) bad "Agg/T_$k shows a value with no good room: $out";; esac
  done
  expect $F/Agg/Rogue_N 8 8 2 60 "all eight rooms rogue (sensor-fault alarm)"
  expect $F/AhuReset/All_Rogue true true 1 10 "all-rogue hold"
  expect $F/Agg/Damper_Max 0 0 1 10 "no damper drives the reset (it reads 0: without the hold it would trim down)"
  v=$(val $F/AhuReset/P_Int)
  expect $F/AhuReset/P_Int $(calc "$v-0.3, $v+0.3") 60 65 "the reset holds at $v Pa for 60 s (a trim would be 10 Pa in that time)"
  for r in $(rooms); do case $r in CR108) ;; *) release $F/$r/IO/T;; esac; done
  for r in CR101 CR102; do set_ $F/$r/SIM/People 0; set_ $F/$r/SIM/Restrict 1; done
  expect $F/AhuReset/All_Rogue false false 1 60 "seven rooms good again: no hold"
  expect $F/AhuReset/P_Int 50 $(calc "$v-3") 1 600 "and the reset trims down again (below $(calc "$v-3") Pa)"
  release $F/CR108/IO/T
  for r in $(rooms); do w alarms ack "$F/$r/Alarms/Alm_Sensor/AlarmExt" >/dev/null 2>&1; done
  base $(rooms); restore $(rooms) ;;
crowd)
  seats=$(python3 -c "import json; print([r['people'] for r in json.load(open('$D/rooms.json'))['rooms'] if r['name'] == '$(basename $R)'][0])")
  n=$((3 * seats)); base; qm=$(val Set/Q_Max); lim=$(val Set/CO2_Lim)
  echo "== D1: $n people (three times the $seats seats): a crowded room is NOT a sensor fault"
  echo "   time scale: CO2-high delay 600 -> 60 s; flat-line warning time 8 h -> 6 min; held 10 min"
  set_ $R/Set/Flat_Hours 0.1
  w set $R/Alarms/CO2_High_D/onDelay 60000 >/dev/null
  set_ $R/SIM/People $n
  expect IO/CO2 1200 5000 5 900 "CO2 above 1200 ppm"
  expect IO/VAV_SP "$qm" "$qm" 5 60 "VAV set value at the room's maximum $qm l/s"
  w watch $R IO/VAV_SP,IO/CO2,Sensors/CO2_Bad,Sensors/T_Bad,Sensors/RH_Bad,Alarms/Alm_Sensor,Alarms/Wrn_Sensor,Alarms/Alm_CO2 --seconds 600 --every 10 | tee $TMPD/crowd.$$
  if python3 - $TMPD/crowd.$$ "$qm" "$lim" <<'EOF'
import sys
rows = [l.split() for l in open(sys.argv[1]) if l[:2].isdigit()]
qm, lim = float(sys.argv[2]), float(sys.argv[3])
bad = [r for r in rows if abs(float(r[1]) - qm) > 0.5 or float(r[2]) < lim or 'true' in r[3:8]]
print('%d samples in 10 min: VAV set value %s..%s l/s, CO2 %s..%s ppm, rows off: %d, CO2-high alarm in the last row: %s' % (
    len(rows), min(float(r[1]) for r in rows), max(float(r[1]) for r in rows), min(float(r[2]) for r in rows),
    max(float(r[2]) for r in rows), len(bad), rows[-1][8]))
sys.exit(0 if len(rows) >= 50 and not bad and rows[-1][8] == 'true' else 1)
EOF
  then ok "10 min: maximum airflow throughout, no sensor fault and no sensor warning of any kind, CO2-high alarm on"; else bad "crowded room (above)"; fi
  rm -f $TMPD/crowd.$$
  expect $F/Agg/CO2_Sensors_OK 8 8 1 5 "the room still counts in the floor aggregates (8 of 8)"
  c=$(val IO/CO2); expect $F/Agg/CO2_Max $(calc "$c-40, $c+40") 1 10 "floor CO2 max is this room's value ($c ppm)"
  w alarms ack "$R/Alarms/Alm_CO2/AlarmExt" >/dev/null 2>&1
  table; base; restore $(basename $R) ;;
flatline)
  echo "== F2: a flat line is a maintenance warning only, counted on occupied time (8 h -> 0.01 h = 36 s for the test)"
  base; set_ $R/Set/Flat_Hours 0.01
  expect IO/CO2 0 1000 5 900 "stage: the room aired before its values are frozen (CO2 below 1000 ppm)"
  expect Alarms/Any_Alarm false false 2 300 "stage: no alarm in the room before the test"
  echo "-- part 1: standby (schedule in use, nobody in); T, CO2 and RH held dead steady for 2 min (the full prompt: 2 h against 8 h)"
  for q in T CO2 RH; do force $R/IO/$q "$(val IO/$q)"; done
  expect Ctrl/Mode 2 2 2 20 "standby"
  # stage: the count starts from 0. It counts every second the room is occupied with the value standing still, and
  # `base` has somebody in the room for some seconds (seen: the warning came 34 s after the room became
  # occupied, set 36 s). One step of the frozen value (5 ppm, 5 x the band) while in standby sets the count to 0
  force $R/IO/CO2 "$(calc "$(val IO/CO2) + 5")"; sleep 5
  expect Sensors/CO2_Flat_Age 0 0 2 10 "stage: the CO2 count is 0 after one step of the frozen value (standby: it does not count)"
  w watch $R Sensors/T_Bad,Sensors/CO2_Bad,Sensors/RH_Bad,Sensors/Flat_W,Alarms/Alm_Sensor,Alarms/Wrn_Sensor,Sensors/CO2_Flat_Age --seconds 120 --every 5 > $TMPD/flat.$$
  if python3 - $TMPD/flat.$$ <<'EOF'
import sys
rows = [l.split() for l in open(sys.argv[1]) if l[:2].isdigit()]
off = [r for r in rows if 'true' in r[1:7]]
print('%d samples in 2 min: rows with a fault or a warning: %d; hours counted: %s' % (len(rows), len(off), max(float(r[7]) for r in rows)))
sys.exit(0 if len(rows) >= 20 and not off and max(float(r[7]) for r in rows) == 0 else 1)
EOF
  then ok "steady values in standby for 3 warning times: no sensor fault, no warning, no hours counted"
  else bad "steady values in standby (above)"; fi
  rm -f $TMPD/flat.$$
  echo "-- part 2: the room occupied (forced), CO2 still frozen at $(val IO/CO2) ppm, T and RH live again"
  release $R/IO/T; release $R/IO/RH
  edge_delay Ctrl/Occ Alarms/Wrn_Sensor true 36 120 "maintenance warning 36 s after the room became occupied with its CO2 value frozen, edge to edge" "set_ $R/Set/Mode_Ovr 1"
  expect Ctrl/Mode 1 1 1 10 "occupied"
  expect Sensors/CO2_Flat_W true true 1 5 "  it is the CO2 sensor's"
  expect Sensors/CO2_Bad false false 5 6 "NOT a sensor fault"
  expect Alarms/Alm_Sensor false false 2 3 "  no sensor-fault alarm"
  set -- $(w watch $R Air/D_CO2,Air/D_CO2_F --seconds 1 | tail -n 1)
  [ "$2" = "$3" ] && ok "no fallback airflow: the CO2 demand in force is the ramp's own ($2 l/s)" || bad "CO2 demand $3 l/s, the ramp's own $2 l/s"
  expect Sensors/T_Bad_D false false 1 3 "  no safe valve position"
  expect Out/Ilk_Act false false 1 3 "  nothing held at the valves"
  expect Out/Guard_Act false false 1 3 "  no guard word either"
  expect $F/Agg/CO2_Sensors_OK 8 8 1 5 "still in the floor aggregates (8 of 8)"
  expect Alarms/Rogue false false 1 3 "not a rogue zone"
  expect Alarms/Any_Alarm false false 1 3 "the room is not in alarm (the warning is not one of the alarms)"
  echo "-- part 3: standby again: the hours are not counted; then the value moves"
  set_ $R/Set/Mode_Ovr 2
  expect Ctrl/Mode 2 2 1 10 "standby"
  a0=$(val Sensors/CO2_Flat_Age); sleep 20; a1=$(val Sensors/CO2_Flat_Age)
  [ "$a0" = "$a1" ] && ok "20 s in standby: the count stands at $a1 h" || bad "the count moved in standby: $a0 -> $a1 h"
  release $R/IO/CO2
  expect Alarms/Wrn_Sensor false false 2 30 "released: the value moves, the warning clears by itself"
  expect Sensors/CO2_Flat_Age 0 0.005 1 10 "  hours back to 0"
  w alarms ack "$R/Alarms/Wrn_Sensor/AlarmExt" >/dev/null 2>&1
  table; base; restore $(basename $R) ;;
status)
  echo "== F1, F3: a sensor fault from the source's STATUS alone (the value stays plausible): T, CO2, RH in turn"
  base; set_ $R/Set/Mode_Ovr 1; qo=$(val Set/Q_Occ); qm=$(val Set/Q_Max); mid=$(calc "$qo + ($qm - $qo) / 2")
  expect $F/Agg/T_Sensors_OK 8 8 1 20 "stage: all eight rooms count"
  for x in "1 T" "2 CO2" "3 RH"; do set -- $x; k=$1; q=$2
    set_ $R/SIM/St_Fault $k
    expect Sensors/${q}_St_Bad true true 1 10 "$q arrives with a bad status: IO/$q reads $(w read $R/IO/$q | awk '$1 == "out" {print $2, $3, $4, $5}')"
    expect Sensors/${q}_Out_Rng false false 1 5 "  its value is in range: only the status tells"
    expect Sensors/${q}_Bad true true 10 15 "  sensor faulted for the 10 s"
    case $q in
      T) expect Out/HV_Out 30 30 2 15 "  heating valve at its fault position 30 % (after the 5 s debounce)"
         expect Out/CV_Out 0 0 2 5 "  cooling valve shut" ;;
      CO2) expect Air/D_CO2_F $(calc "$mid-1, $mid+1") 2 10 "  CO2 demand = the fallback $mid l/s" ;;
      RH) expect Air/D_RH_F $(calc "$mid-1, $mid+1") 2 10 "  RH demand = the fallback $mid l/s"
          expect Out/DP_Limit true true 2 10 "  condensation guard on" ;;
    esac
    expect $F/Agg/${q}_Sensors_OK 7 7 1 10 "  left out of the floor aggregates (7 of 8)"
    set_ $R/SIM/St_Fault 0
    expect Sensors/${q}_Bad false false 2 20 "  status good again: the fault is gone"
    expect $F/Agg/${q}_Sensors_OK 8 8 1 10 "  back in the aggregates"
  done
  for a in Alm_Sensor Alm_Cond; do w alarms ack "$R/Alarms/$a/AlarmExt" >/dev/null 2>&1; done
  table; base; restore $(basename $R) ;;
guard)
  echo "== D2: condensation guard on for 10 min with the room above its cooling set value, then off"
  base; set_ $R/SIM/People 4; set_ $R/SIM/Gain_W 1400
  w set $R/SIM/T_M/integralConstant 20 >/dev/null; w set $R/SIM/RH_M/integralConstant 20 >/dev/null
  expect Out/CV_Out 20 100 20 1500 "cooling running"
  set_ $R/SIM/RH_Add 28
  expect Out/DP_Limit true true 1 600 "guard on"
  expect Out/CV_Out 0 0 600 620 "cooling valve shut for 10 min"
  expect IO/T $(calc "$(val Ctrl/C_SP)+0.2") 45 5 10 "room above its cooling set value ($(val IO/T) degC, set $(val Ctrl/C_SP))"
  expect IO/CV 0 5 5 30 "the loop did not wind up behind the guard (command $(val IO/CV) %)"
  set_ $R/SIM/RH_Add 0
  w watch $R Out/CV_Out,Out/DP_Limit,IO/T --seconds 600 --every 1 > $TMPD/guard.$$
  if python3 - $TMPD/guard.$$ <<'EOF'
import sys
rows = [l.split() for l in open(sys.argv[1]) if l[:2].isdigit()]
cv = [float(r[1]) for r in rows]; lim = [r[2] for r in rows]
if 'false' not in lim:
    print('the guard did not go off within %d s' % len(rows)); sys.exit(1)
k = lim.index('false')
steps = [b - a for a, b in zip(cv, cv[1:])]
print('guard off at sample %d (%s), valve there %.1f %%; valve after 30 s %.1f %%, at the end %.1f %%; largest step %.1f %%' % (
    k, rows[k][0], cv[max(k - 1, 0)], cv[min(k + 30, len(cv) - 1)], cv[-1], max(steps)))
sys.exit(0 if cv[max(k - 1, 0)] <= 0.5 and max(steps) <= 10.0 and cv[-1] > 5.0 else 1)
EOF
  then ok "guard off: the cooling valve opens from 0 at the loop's pace, no step above 10 % between 1 s samples"
  else bad "cooling valve after the guard (above)"; fi
  rm -f $TMPD/guard.$$
  w alarms ack "$R/Alarms/Alm_Cond/AlarmExt" >/dev/null 2>&1
  table; base; restore $(basename $R) ;;
manual)
  echo "== D2, part 1: heating valve in manual BELOW the loop's demand (10 %) for 3 min, then automatic: no step"
  base; dry; set_ $R/SIM/People 4
  expect Out/HV_Out 15 100 30 1500 "heating running on its own (above 15 %)"
  force $R/IO/HV 10
  expect Out/HV_Out 10 10 180 200 "manual 10 % reaches the valve, 3 min"
  # the integral repair law: a hold never adds demand, u is not above the applied value (was: u = applied +- 0.6 %)
  expect Loops/Heat_U -100 10.6 2 10 "the loop is not above the applied value (u = $(val Loops/Heat_U) %, I = $(val Loops/Heat_I))"
  w watch $R Out/HV_Out,IO/HV,Loops/Heat_U,Loops/Heat_E --seconds 60 --every 1 > $TMPD/manual.$$ &
  sleep 8; release $R/IO/HV; wait
  if python3 - $TMPD/manual.$$ <<'EOF'
import sys
rows = [l.split() for l in open(sys.argv[1]) if l[:2].isdigit()]
v = [float(r[1]) for r in rows]
up = [b - a for a, b in zip(v, v[1:])]
print('%d samples: %.1f %% in manual, %.1f %% at the end (control error %s K), largest step open %.1f %%, largest step closed %.1f %%' % (
    len(v), v[0], v[-1], rows[-1][4], max(up), -min(up)))
sys.exit(0 if len(v) >= 50 and max(up) <= 5.0 and -min(up) <= 5.0 and v[-1] > 10.05 else 1)
EOF
  then ok "manual -> automatic with demand: the valve goes on from 10 % and opens at the loop's pace, no step above 5 % between 1 s samples"
  else bad "manual -> automatic (above)"; fi
  rm -f $TMPD/manual.$$
  echo "-- part 2: in manual at 100 % until the room is 1 K above its heating set value, then automatic: shut at once"
  w set $R/SIM/T_M/integralConstant 20 >/dev/null
  force $R/IO/HV 100
  h=$(val Ctrl/H_SP); c=$(val Ctrl/C_SP)
  expect IO/T $(calc "$h+1, $c-0.3") 2 900 "room 1 K above its heating set value $h (and below the cooling set value $c)"
  # the integral repair law: with no demand the integral wears off at the plain rate while u > 0 (was: I drained to 0 +- 0.5)
  # the integral repair law: with no demand the integral wears off at the plain rate (Kp / Ti x e) and only while u > 0, so it
  # is kept, not drained (was: I to 0 +- 0.5, and the valve shut at once on release)
  i0=$(val Loops/Heat_I); u0=$(val Loops/Heat_U)
  echo "   at release: u = $u0 %, I = $i0 (room $(val IO/T) degC)"
  release $R/IO/HV
  expect Out/HV_Out 0 $(calc "max($u0, 0) + 1") 15 20 "manual -> automatic without demand: the valve goes to at most u at release ($u0 %), no step open"
  expect Out/HV_Out 0 0.5 10 900 "  and shuts as the kept integral wears off at the plain rate (room $(val IO/T) degC, I = $(val Loops/Heat_I))"
  table; base; restore $(basename $R) ;;
spike)
  echo "== D2: a 3 s spike of -40 degC on the temperature: no valve moves by more than 2 %"
  base; set_ $R/SIM/People 4
  expect Out/HV_Out 10 100 30 1500 "heating running"
  expect Loops/Heat_E -0.3 0.3 30 1500 "settled (control error within 0.3 K for 30 s)"
  w watch $R Out/HV_Out,Out/CV_Out,IO/T,Sensors/T_Bad,Sensors/T_Good,Sensors/T_Bad_D --seconds 30 --every 1 > $TMPD/spike.$$ &
  sleep 8; set_ $R/SIM/T_Broken true; sleep 2; set_ $R/SIM/T_Broken false; wait
  cat $TMPD/spike.$$
  if python3 - $TMPD/spike.$$ <<'EOF'
import sys
rows = [l.split() for l in open(sys.argv[1]) if l[:2].isdigit()]
hv = [float(r[1]) for r in rows]; cv = [float(r[2]) for r in rows]
seen = sum(1 for r in rows if r[4] == 'true'); low = min(float(r[3]) for r in rows)
print('spike seen in %d samples (lowest reading %.1f degC), debounced fault: %s; heating valve %.1f..%.1f %%, cooling %.1f..%.1f %%' % (
    seen, low, any(r[6] == 'true' for r in rows), min(hv), max(hv), min(cv), max(cv)))
sys.exit(0 if seen >= 1 and low < 0 and max(hv) - min(hv) <= 2.0 and max(cv) - min(cv) <= 2.0 and not any(r[6] == 'true' for r in rows) else 1)
EOF
  then ok "the spike reached the sensor value and no valve moved by more than 2 % in the 30 s around it"
  else bad "spike (above)"; fi
  rm -f $TMPD/spike.$$
  restore $(basename $R) ;;
cooldiag)
  # the l29 cooling setup, then the cooling holds every 20 s for 10 min
  base; dry; set_ $R/SIM/People 4; set_ $R/SIM/Gain_W 1400; w set $R/SIM/T_M/integralConstant 20 >/dev/null
  for k in $(seq 1 30); do
    echo "$(w watch $R/Out CV_Out,HV_Out,Cool_Hold,Cool_Perm,Cool_Wait_Ok,Cool_Wait,HV_Shut,Cool_Yield,DP_Limit,Start_Window --seconds 1 2>&1 | tail -1) | $(w watch $R/Loops Cool_E,Cool_I,Cool_U,Cool_Tracking,Cool_Below --seconds 1 2>&1 | tail -1 | cut -c10-)"
    sleep 18
  done
  base; restore ;;
ilkside)
  # the integral repair, 3e: interlock release side by side (published / 3d / 3e are run one after the other with this verb).
  # ILK=heat: heating running, cooling forced 100 % for ILK_S s (60; 1800 = the long hold), then auto: heating back?
  # ILK=cool: cooling running, heating forced 100 % for ILK_S s, then auto: cooling back? CR104 beside, undisturbed.
  # Signed: room difference < 0 = CR103 colder than its twin (against the difference before)
  ilk=${ILK:-heat}; is=${ILK_S:-60}
  if [ $ilk = heat ]; then bv=HV; fv=CV; g=0; else bv=CV; fv=HV; g=1400; fi
  echo "== 3e side by side: $ilk running, ${fv} forced 100 % for $is s on CR103, then auto; CR104 beside"
  base CR103 CR104
  for r in CR103 CR104; do force $F/$r/IO/RH 10; set_ $F/$r/SIM/People 4; set_ $F/$r/SIM/Gain_W $g; w set $F/$r/SIM/T_M/integralConstant 20 >/dev/null; done
  for r in CR103 CR104; do R=$F/$r expect Out/${bv}_Out 5 100 30 1500 "$r $ilk running"; done
  sleep 120
  tr=$TMPD/ilk.$$
  w watch $F CR103/Out/${bv}_Out,CR104/Out/${bv}_Out,CR103/IO/T,CR104/IO/T,CR103/Out/${fv}_Out --seconds $((60 + is + 900)) --every 2 > $tr &
  sleep 60; force $F/CR103/IO/$fv 100; sleep $is; release $F/CR103/IO/$fv; wait
  cp $tr results-ilkside-${ILK_TAG:-x}-$ilk-$is-trace.txt
  python3 - $tr $is ${ILK_TAG:-x} $ilk <<'EOF2'
import sys
rows = [l.split() for l in open(sys.argv[1]) if l[:2].isdigit()]; s = int(sys.argv[2])
f = lambda i: [float(r[i]) for r in rows]
v3, v4, t3, t4 = f(1), f(2), f(3), f(4)
dt0 = sum(a - b for a, b in zip(t3[:10], t4[:10])) / 10
k = (60 + s) // 2 + 1
at = lambda sec: min(k + sec // 2, len(rows) - 1)
dT = [a - b - dt0 for a, b in zip(t3[k:], t4[k:])]
print('%s %s %d s: at release room CR103 %.2f degC, twin %.2f; valve back %s' % (sys.argv[3], sys.argv[4], s, t3[k - 1], t4[k - 1],
      ', '.join('%d s %.1f %% (twin %.1f)' % (x, v3[at(x)], v4[at(x)]) for x in (20, 60, 600))))
print('  room CR103 - CR104 after release %+.2f..%+.2f K; at 20/60/600 s %s' % (min(dT), max(dT),
      ' / '.join('%+.2f' % dT[min(x // 2, len(dT) - 1)] for x in (20, 60, 600))))
EOF2
  base CR103 CR104; restore CR103 CR104 ;;
prep)
  # for scripts of your own around a station restart or a silent hold: CR103 and CR104 occupied, heating, settled
  base CR103 CR104; for r in CR103 CR104; do force $F/$r/IO/RH 25; set_ $F/$r/SIM/People 4; done
  for r in CR103 CR104; do R=$F/$r expect Out/HV_Out 5 100 30 1500 "$r heating running"; R=$F/$r expect Loops/Heat_E -0.3 0.3 60 1500 "$r settled"; done ;;
handauto)
  # HA_S=<s>: how long by hand (default 180). Signed numbers: valve difference < 0 = CR103 more closed than before
  # against its twin; room difference < 0 = CR103 colder. Limits both sides: valve within -5..+5 % of its difference
  # before after 20 min, room within -0.5..+0.5 K of it over the whole run after auto
  hs=${HA_S:-180}
  echo "== the integral repair: heating valve by hand at 100 % for $hs s, then auto; CR103 beside CR104 (same template and size, undisturbed), 45 min after"
  base CR103 CR104; for r in CR103 CR104; do force $F/$r/IO/RH 25; set_ $F/$r/SIM/People 4; done
  for r in CR103 CR104; do R=$F/$r expect Out/HV_Out 5 100 30 1500 "$r heating running"; R=$F/$r expect Loops/Heat_E -0.3 0.3 60 1500 "$r settled"; done
  echo "   CR103 cooling set value $(R=$F/CR103 val Ctrl/C_SP) degC"
  ha=$TMPD/ha.$$
  w watch $F CR103/Out/HV_Out,CR104/Out/HV_Out,CR103/IO/T,CR104/IO/T,CR103/Loops/Heat_I,CR104/Loops/Heat_I,CR103/Loops/Heat_Tracking,CR103/Out/CV_Out,CR103/Out/DP_Limit --seconds $((60 + hs + 2700)) --every 10 > $ha &
  sleep 60; force $F/CR103/IO/HV 100; sleep $hs; release $F/CR103/IO/HV; wait
  python3 - $ha $hs <<'EOF2'
import sys
rows = [l.split() for l in open(sys.argv[1]) if l[:2].isdigit()]; hs = int(sys.argv[2])
f = lambda i: [float(r[i]) for r in rows]
h3, h4, t3, t4, i3, c3 = f(1), f(2), f(3), f(4), f(5), f(8)
d0 = sum(a - b for a, b in zip(h3[:5], h4[:5])) / 5; dt0 = sum(a - b for a, b in zip(t3[:5], t4[:5])) / 5
k = (60 + hs) // 10 + 1
dv = [a - b - d0 for a, b in zip(h3[k:], h4[k:])]; dT = [a - b - dt0 for a, b in zip(t3[k:], t4[k:])]
late = dv[120:]                                   # from 20 min after auto
print('at auto: CR103 room %.2f degC (%+.2f K against its value before), cooling valve %.1f %%, heating integral %.1f' % (
    t3[k - 1], t3[k - 1] - t3[0], c3[k - 1], i3[k - 1]))
print('after auto: valve CR103 - CR104 against its difference before %+.1f..%+.1f %% (negative: CR103 more closed); more than 1 %% off for %d s, more than 5 %% for %d s; room CR103 - CR104 against before %+.2f..%+.2f K (negative: CR103 colder); CR103 cooling valve open (> 0.5 %%) for %d s; heating valve at 0 %% for %d s; integral %.1f at auto, %.1f at the end' % (
    min(dv), max(dv), 10 * sum(1 for x in dv if abs(x) > 1), 10 * sum(1 for x in dv if abs(x) > 5), min(dT), max(dT),
    10 * sum(1 for x in c3[k:] if x > 0.5), 10 * sum(1 for x in h3[k:] if x < 0.5), i3[k - 1], i3[-1]))
# the room is judged from its first return within 0.5 K of its twin: the warm excursion before is the hand's own
r0 = next((i for i, x in enumerate(dT) if abs(x) <= 0.5), len(dT)); back = dT[r0:]
print('room back within 0.5 K of the twin %d s after auto; from then on %+.2f..%+.2f K' % (10 * r0, min(back or [0]), max(back or [0])))
# the condensation guard (RH is forced): a shut cooling valve is the law only where the guard was not holding it
g = [r[9] for r in rows if len(r) > 9]
print('condensation guard (CR103 Out/DP_Limit) on in %d of %d samples' % (sum(1 for x in g if x == 'true'), len(g)) if g else 'condensation guard not recorded')
ok = all(-5 <= x <= 5 for x in late) and bool(back) and all(-0.5 <= x <= 0.5 for x in back)
print('limits: valve within -5..+5 %% from 20 min after auto: %s; room within -0.5..+0.5 K from its return: %s' % (
    all(-5 <= x <= 5 for x in late), bool(back) and all(-0.5 <= x <= 0.5 for x in back)))
sys.exit(0 if ok else 1)
EOF2
  if [ $? = 0 ]; then ok "hand $hs s: within the limits"; else bad "hand $hs s: outside the limits (above)"; fi
  cp $ha results-handauto-${HA_TAG:+$HA_TAG-}$hs-trace.txt; base CR103 CR104; restore CR103 CR104 ;;
l29)
  # the integral repair: a value far off but inside the sensor range passes the filter in part; a loop that tracks to 0 on
  # "no demand" or "the other valve is open" loses its integral. The plain PI law (Kp 20 %/K, Ti 300 s, conditional
  # integration) loses Kp / Ti x dK x seconds of the wrong value. Judged: the loop's integral 60 s after the wrong
  # value is released, against before, not more than the plain law's loss + 1 % below it.
  echo "== L29: a wrong temperature inside the sensor range against the loop's integral (plain PI law beside)"
  l29_case() { # l29_case <loop Heat|Cool> <dK> <hold s> <label>
    local t0 out=$TMPD/l29.$$
    local sp=H_SP; [ $1 = Cool ] && sp=C_SP
    w watch $R Loops/$1_I,Loops/$1_PID,Out/HV_Out,Out/CV_Out,IO/T,Sensors/T_Good,Loops/$1_Tracking,Ctrl/$sp --seconds 75 --every 1 > $out &
    sleep 8; t0=$(val IO/T); local tf=$(date +%H:%M:%S); force $R/IO/T $(calc "round($t0 + $2, 2)")
    [ "$3" != 0 ] && sleep $3; release $R/IO/T; wait
    if python3 - $out "$1" "$2" "$3" "$4" "$tf" <<'EOF2'
import sys
f, loop, dk, hold, lab, tf = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), sys.argv[5], sys.argv[6]
rows = [l.split() for l in open(f) if l[:2].isdigit()]
I = [float(r[1]) for r in rows]; T = [float(r[5]) for r in rows]; G = [float(r[6]) for r in rows]
# the rows before the write: by the clock (a write of one call is shorter than a read, so it may never show in T)
k0 = next(i for i, r in enumerate(rows) if r[0] >= tf)
seen = sum(1 for t in T if abs(t - T[0]) > 0.5 * abs(dk))
seenG = sum(1 for g in G[k0:k0 + 15] if abs(g - G[k0 - 1]) > 0.05)
i0 = I[k0 - 1]; i1 = I[-1]
# the plain PI law on what the loop really saw (T_Good, rows 1 s apart): dI = Kp / Ti x e dt, e = SP - T in heating,
# T - SP in cooling, the REAL error (the set value is in the watch); signed (negative: the integral went down).
# The integral repair test change: it was Ki x sum(T_Good - T_Good before), which assumed the loop sat at zero error; a room
# not settled drifts by Ki x its standing error, about +1 %/min here: the 5 FAILs of 3e and the drift of 3d were that
sp = [float(r[8]) for r in rows]; sgn = -1.0 if loop == 'Heat' else 1.0
plain_free = 20.0 / 300.0 * sum(sgn * (g - c) for g, c in zip(G[k0:], sp[k0:]))
# the integral repair test change (2026-12-30, fixed before its run): the plain PI with the loop's output limit 0..100 %
# (conditional integration: no integration while the plain output would pass 0 or 100 % in the direction of the
# error). The unbounded sum above integrated while a cold wrong value had pinned the cooling at 0 %; a plain PI
# does not. The bound below is unchanged; the unbounded law is printed beside it.
ip = i0
for g, c in zip(G[k0:], sp[k0:]):
    e = sgn * (g - c); di = 20.0 / 300.0 * e; u = 20.0 * e + ip
    if not ((u + di > 100.0 and di > 0) or (u + di < 0.0 and di < 0)): ip += di
plain = ip - i0
d = i1 - i0
lo, hi = min(plain, 0.0) - 1.0, max(plain, 0.0) + 1.0
trk = any(r[7] == 'true' for r in rows)
print('%s: integral %.2f before, %.2f 60 s after: change %+.2f %%; plain law on T_Good %+.2f %% (with the 0..100 %% limit; without it %+.2f %%); limits %+.2f..%+.2f %%; wrong value seen in %d reads of T, %d of T_Good; tracking %s; valve %s %.1f..%.1f %%' % (
    lab, i0, i1, d, plain, plain_free, lo, hi, seen, seenG, trk, 'HV' if loop == 'Heat' else 'CV',
    min(float(r[3 if loop == 'Heat' else 4]) for r in rows), max(float(r[3 if loop == 'Heat' else 4]) for r in rows)))
# the integral repair test change: a single write that no read saw (shorter than one 1 s read) is judged as "no effect":
# the integral within the plain law +- 1 % (it was a FAIL for not being seen)
if not (seen >= 1 or seenG >= 1): print('  the wrong value was not seen in any read: judged as no effect')
sys.exit(0 if lo <= d <= hi else 1)
EOF2
    then ok "$4: the integral change within the plain law on T_Good -1 % .. +1 %"
    else bad "$4: integral change outside the plain law on T_Good +- 1 % (above)"; cat $out; fi
    rm -f $out
  }
  for load in ${L29_LOADS:-low half}; do   # L29_LOADS=none: the cooling section only
    [ $load = none ] && continue
    base; dry; set_ $R/SIM/People 4
    [ $load = half ] && set_ $F/SIM/OT -15
    expect Out/HV_Out 5 100 30 1500 "heating running ($load load)"
    expect Loops/Heat_E -0.3 0.3 30 1500 "settled"
    echo "   heating valve at $(val Out/HV_Out) % ($load load)"
    for dk in 10 3; do for h in ${L29_HOLDS:-0 2 5 10}; do
      expect Loops/Heat_E -0.3 0.3 20 900 "settled again"
      l29_case Heat $dk $h "heating $load load, +$dk K, $( [ $h = 0 ] && echo 'one write' || echo "held $h s")"
    done; done
  done
  if [ "${L29_COOL:-1}" = 1 ]; then          # L29_COOL=0: the heating section only
  base; dry; set_ $R/SIM/People 4; set_ $R/SIM/Gain_W 1400; w set $R/SIM/T_M/integralConstant 20 >/dev/null
  expect Out/CV_Out 10 100 30 1500 "cooling running"
  expect Loops/Cool_E -0.3 0.3 30 1500 "settled"
  for h in ${L29_HOLDS:-0 2 5 10}; do
    expect Loops/Cool_E -0.3 0.3 20 900 "settled again"
    l29_case Cool -10 $h "cooling, -10 K, $( [ $h = 0 ] && echo 'one write' || echo "held $h s")"
  done
  fi
  base; restore $(basename $R) ;;
emerg)
  echo "== D3: emergency override (level 1) of a valve command against the final-value stage"
  base; dry; set_ $R/SIM/People 4; set_ $R/SIM/Gain_W 1400; w set $R/SIM/T_M/integralConstant 20 >/dev/null
  w invoke $R/Out/Ilk_Reset fire >/dev/null
  expect Out/DP_Limit false false 2 120 "stage: dry air (RH forced 10 %), condensation guard off"
  expect Out/CV_Out 20 100 20 1500 "cooling running on its own"
  w invoke $R/IO/HV emergencyOverride 100 >/dev/null
  expect IO/HV 100 100 2 10 "heating command 100 % by emergency override"
  expect Out/CV_Out 0 0 5 20 "cooling valve shut by the interlock"
  expect Out/HV_Out 99 100 5 20 "the forced heating reaches the valve only after the cooling valve is shut"
  expect Out/Ilk_Act true true 2 10 "interlock shown"
  w invoke $R/IO/HV emergencyAuto >/dev/null
  expect Out/HV_Out 0 0 10 15 "released: heating valve shut at once (release rule)"
  expect Out/CV_Out 20 100 20 600 "emergency override released: cooling back"
  expect Out/Both_Open false false 2 10 "both-open latch false through all of it"
  table; base; restore $(basename $R) ;;
clock)
  echo "== D6: the clock. The station clock is shared and is not changed: the platform's own schedule objects"
  echo "   are asked for their next change (nextTime) on chosen dates instead (scratch folder $F/ClockTest, removed after)"
  python3 - "$D" "$TMPD/clock.$$.bog" <<'EOF'
import sys, datetime
for _d in ('/../../scripts', '/../../skill/scripts'):   # the skill's scripts: public repo layout, or beside skill/
    sys.path.insert(0, sys.argv[1] + _d)
import nbog as nb, nsched as ns
t = datetime.date.today(); today = (t.year, t.month, t.day)
d = nb.new_doc(); f = d.root.add(nb.Folder('ClockTest'))
for n, day in (('Mar27', (2027, 3, 27)), ('Mar28', (2027, 3, 28)), ('Oct30', (2027, 10, 30)), ('Oct31', (2027, 10, 31))):
    s = f.add(ns.boolean_schedule(n, week=None, default=False))
    s.set('scanLimit', '34560000000', 'baja:RelTime')   # 400 days: nextTime looks 90 days ahead by default and gave
    ns.special_event(s, 'Day', ns.date(*day), [('07:00', '18:00', True)])   # a date at the limit, not the change
week = {'mon-fri': [('07:00', '18:00', True)]}
f.add(ns.calendar('HolYearEnd', {'Range': ns.date_range(today, (2026, 12, 31))}))
f.add(ns.calendar('HolJan', {'Range': ns.date_range(today, (2027, 1, 31))}))
f.add(ns.calendar('HolNone', {}))
for n, cal in (('NewYear', 'HolYearEnd'), ('Monday1st', 'HolJan'), ('NoHolidays', 'HolNone')):
    s = f.add(ns.boolean_schedule(n, week=week, default=False))
    ns.special_event(s, 'Holidays', ns.reference('slot:/Floor1/ClockTest/' + cal), [('00:00', '00:00', False)])
nb.write(d, sys.argv[2])
EOF
  w apply $TMPD/clock.$$.bog $F --replace >/dev/null; sleep 5
  nt() { w read $F/ClockTest/$1 | awk '$1 == "nextTime" {print $2}'; }
  chk() { local got; got=$(nt $1); case "$got" in $2*) ok "$3: next change $got";; *) bad "$3: next change $got, expected $2";; esac; }
  chk Mar27 "2027-03-27T07:00:00.000+02:00" "Saturday before the last Sunday of March: 07:00 local = UTC+2 (winter time)"
  chk Mar28 "2027-03-28T07:00:00.000+03:00" "last Sunday of March: 07:00 local = UTC+3 (summer time from 03:00 that night)"
  chk Oct30 "2027-10-30T07:00:00.000+03:00" "Saturday before the last Sunday of October: UTC+3"
  chk Oct31 "2027-10-31T07:00:00.000+02:00" "last Sunday of October: back to UTC+2"
  chk NewYear "2027-01-01T07:00:00.000" "holiday range from today to 31 December (crosses a month end): first opening Friday 1 January 07:00"
  chk Monday1st "2027-02-01T07:00:00.000" "holiday range to 31 January (crosses the year end): first opening Monday 1 February 07:00"
  exp=$(python3 -c "
import datetime as dt
n = dt.datetime.now(); d = n.date()
if d.weekday() < 5 and n.hour < 7: print(d.isoformat() + 'T07:00')
elif d.weekday() < 5 and n.hour < 18: print(d.isoformat() + 'T18:00')
else:
    d += dt.timedelta(days=1)
    while d.weekday() >= 5: d += dt.timedelta(days=1)
    print(d.isoformat() + 'T07:00')")
  chk NoHolidays "$exp" "an empty holiday list is legal: the week schedule runs"
  w read $F/ClockTest/NoHolidays | grep -E "^  (out|outSource) "
  w remove $F/ClockTest >/dev/null
  w read $F/ClockTest >/dev/null 2>&1 && bad "scratch folder still there" || ok "scratch folder removed"
  rm -f $TMPD/clock.$$.bog ;;
persist)
  echo "== D9: operator values and trend history survive a regenerate that adds a ninth room"
  base CR103 CR104
  # the history as CSV, one line per record ("10-Dec-26 1:58:00 PM EET,11.9"). Without the CSV view the answer is
  # a web page and the count is a constant 4 (seen: "4 records before, 4 after")
  hq() { w ord "station:|history:/${STATION:-Bench}/$1|bql:select timestamp, value|view:file:ITableToCsv" 2>/dev/null | grep -c "^[0-9][0-9]*-[A-Z][a-z][a-z]-"; }
  hl() { w ord "station:|history:/${STATION:-Bench}/$1|bql:select timestamp, value|view:file:ITableToCsv" 2>/dev/null | grep "^[0-9][0-9]*-[A-Z][a-z][a-z]-" | tail -1 | cut -d, -f1; }
  n0=$(hq CR103_T); l0=$(hl CR103_T); echo "CR103_T history before: $n0 records, last $l0"
  set_ $F/CR103/Set/CO2_SP 850; set_ $F/CR104/Set/H_Occ 21.5; set_ $F/CR104/Set/Mode_Ovr 2; force $F/CR103/IO/HV 35
  python3 - "$D/rooms.json" "$TMPD/rooms9.$$.json" <<'EOF'
import json, sys
c = json.load(open(sys.argv[1])); r = dict(c['rooms'][-1]); r['name'] = 'CR109'; r['label'] = 'Test'
x, y, w, h = r['plan']; r['plan'] = [x, y, w, h]; r['bindings'] = {}
c['rooms'].append(r); json.dump(c, open(sys.argv[2], 'w'))
EOF
  # the regenerate's exit code is checked: behind a pipe a failed apply went unseen (seen once: the station hung in it)
  regen() { "$D/apply.sh" --no-px > "$TMPD/persist-apply.$$" 2>&1; local rc=$?
    grep -E "^(operator|kept|wrote|operator values)|not kept|checked" "$TMPD/persist-apply.$$"
    [ $rc = 0 ] && ok "regenerate $1: apply.sh ended without an error" || bad "regenerate $1: apply.sh exit $rc: $(tail -n 1 "$TMPD/persist-apply.$$")"; }
  ROOMS="$TMPD/rooms9.$$.json" regen "with CR109"
  expect $F/CR109/Ctrl/Mode 1 3 1 30 "the ninth room CR109 is there and runs"
  chkv() { local got; got=$(val $1); python3 -c "import sys; sys.exit(0 if abs(float('$got') - float('$2')) < 1e-6 else 1)" 2>/dev/null \
    && ok "$3: $1 = $got" || bad "$3: $1 = $got, expected $2"; }
  chkv $F/CR103/Set/CO2_SP 850 "kept over the regenerate"; chkv $F/CR104/Set/H_Occ 21.5 "kept"; chkv $F/CR104/Set/Mode_Ovr 2 "kept"
  chkv $F/CR103/IO/HV 35 "operator override kept"
  expect $F/CR104/Ctrl/Mode 2 2 2 20 "CR104 still forced to standby"
  sleep 30; n1=$(hq CR103_T); l1=$(hl CR103_T)
  # a full history (500 records, rolling) keeps its count: "going on" is a newer last record, "kept" no fewer records
  [ "$n1" -ge "$n0" ] && [ -n "$l1" ] && [ "$l1" != "$l0" ] && ok "CR103_T history kept and going on: $n0 -> $n1 records, last record $l0 -> $l1" \
    || bad "CR103_T history: $n0 records before, $n1 after, last record $l0 -> $l1"
  regen "without CR109"
  w read $F/CR109 >/dev/null 2>&1 && bad "CR109 still there after the regenerate without it" || ok "CR109 gone again (8 rooms)"
  chkv $F/CR103/Set/CO2_SP 850 "kept over the second regenerate"
  release $F/CR103/IO/HV; set_ $F/CR103/Set/CO2_SP 800; set_ $F/CR104/Set/H_Occ 21; set_ $F/CR104/Set/Mode_Ovr 0
  chkv $F/CR103/Set/CO2_SP 800 "restored"; chkv $F/CR104/Set/H_Occ 21 "restored"; chkv $F/CR104/Set/Mode_Ovr 0 "restored"
  rm -f $TMPD/rooms9.$$.json
  echo "(the models start from their floors after an apply: run ./test.sh settle next)" ;;
faultret)
  echo "== E1: back from the fault position a valve without demand shuts at once (the release rule)"
  base; dry; set_ $R/SIM/People 4; set_ $R/SIM/Gain_W 1400; w set $R/SIM/T_M/integralConstant 20 >/dev/null
  expect Out/Ret_W 1 1 2 10 "stage: no fault-return blend running (weight 1)"
  expect Out/CV_Out 20 100 20 1500 "cooling running: the room is far above its heating set value, no heating asked"
  expect IO/HV 0 0 2 10 "  heating command 0 % before the fault"
  set_ $R/SIM/T_Broken true
  expect Out/HV_Out 30 30 2 15 "temperature faulted: heating valve at its fault position 30 %"
  expect Out/CV_Out 0 0 2 10 "  cooling valve shut"
  expect Alarms/Status_Text "" "" 2 5 "  the plan's valve word is empty: a fault position is not called INTERLOCK (the tile says SENSOR FAULT)"
  sleep 25
  edge_watch $TMPD/fr.$$ 45 Sensors/T_Bad_D Out/Heat_On Out/HV_Out Out/CV_Out IO/HV; sleep 3
  set_ $R/SIM/T_Broken false; wait
  edge_in $TMPD/fr.$$ T_Bad_D Heat_On false 0 "the heating valve is shut within 5 s of the fault clearing (no demand: it used to fall from 30 % over a minute)" 0 5
  if python3 - $TMPD/fr.$$ <<'EOF'
import sys
lines = [l.split() for l in open(sys.argv[1])]
head = next(l for l in lines if l and l[0] == 'time'); rows = [l for l in lines if l and l[0][:2].isdigit() and len(l) == len(head)]
d, h, c = head.index('T_Bad_D'), head.index('HV_Out'), head.index('CV_Out')
k = next(i for i, r in enumerate(rows) if i and r[d] != 'true' and rows[i - 1][d] == 'true')
after = rows[k + 6:]
cv = [float(r[c]) for r in rows[k:]]; steps = [b - a for a, b in zip(cv, cv[1:])]
print('%d samples from 6 s after the fault cleared: heating %.1f..%.1f %%; cooling back from %.1f to %.1f %%, largest step up %.1f %%' % (
    len(after), min(float(r[h]) for r in after), max(float(r[h]) for r in after), cv[0], cv[-1], max(steps)))
sys.exit(0 if max(float(r[h]) for r in after) <= 0.5 and max(steps) <= 6.0 else 1)
EOF
  then ok "  heating stays shut, the cooling comes back without a step above 6 % (20 s blend towards open only)"
  else bad "the return from the fault position (above)"; fi
  rm -f $TMPD/fr.$$
  for a in Alm_Sensor Alm_Cond; do w alarms ack "$R/Alarms/$a/AlarmExt" >/dev/null 2>&1; done
  table; base; restore $(basename $R) ;;
links)
  echo "== E2: an input without a valid source is an input fault, never a good-looking number (alarm delay 30 s)"
  base; ahu_running; set_ $R/SIM/People 4
  relink() { w link "$1" "$2" >/dev/null 2>&1 || bad "link $1 -> $2 could not be made again"; }
  expect Sensors/Link_Bad false false 2 30 "stage: every input has a valid source"
  expect Alarms/Alm_Link false false 2 60 "stage: no input alarm"
  expect Alarms/P_Ok true true 2 60 "stage: duct pressure above the minimum (airflow alarm enabled)"
  echo "-- duct pressure: its link from AHU01 cut"
  edge_watch $TMPD/lnk.$$ 50 Sensors/Link_Bad Alarms/Alm_Link Sensors/P_Duct_Bad; sleep 3
  w unlink $R/IO/P_Duct/in10 >/dev/null; wait
  edge_in $TMPD/lnk.$$ Link_Bad Alm_Link true 30 "input alarm 30 s after the source was lost, not before"
  rm -f $TMPD/lnk.$$
  echo "   the point reads: $(w read $R/IO/P_Duct | head -n 1 | sed 's/.*\] *h:[0-9a-f]* *//')"
  expect Sensors/P_Duct_Bad true true 2 5 "duct pressure: no valid source seen"
  expect Sensors/P_Duct_V 0 0 2 5 "  the logic reads 0 Pa (it used to read a fallback of 80 Pa as good)"
  expect Alarms/P_Ok false false 2 5 "  airflow alarm inhibited: the pressure is not known"
  relink $A/Inputs/PE1/out $R/IO/P_Duct/in10
  expect Sensors/P_Duct_Bad false false 2 15 "linked again: good"
  expect Alarms/Alm_Link false false 2 15 "  input alarm gone"
  echo "-- damper feedback: its link cut"
  w unlink $R/IO/Damper/in10 >/dev/null
  expect Sensors/Damper_Bad true true 2 10 "damper feedback: no valid source seen"
  expect Alarms/Rogue true true 2 45 "  the room is out of the pressure reset (rogue) after 30 s"
  expect Alarms/Dmp_Elig 0 0 2 5 "  it offers 0 % to the reset"
  relink $R/SIM/Dmp_Pos/out $R/IO/Damper/in10
  expect Sensors/Damper_Bad false false 2 15 "linked again: good"
  expect Alarms/Rogue false false 2 15 "  back in the reset"
  echo "-- airflow: its link cut"
  w unlink $R/IO/Flow/in10 >/dev/null
  expect Sensors/Flow_Bad true true 2 10 "airflow: no valid source seen"
  expect Alarms/VAV_Dev false false 40 45 "  no airflow deviation alarm from a reading that is not there (set value $(val IO/VAV_SP) l/s; the input alarm says it)"
  expect Alarms/Alm_Link true true 1 5 "  input alarm on"
  relink $R/SIM/Flow_M/out $R/IO/Flow/in10
  expect Sensors/Flow_Bad false false 2 15 "linked again: good"
  echo "-- supply air temperature (shown only): its link cut"
  w unlink $R/IO/T_Sup/in10 >/dev/null
  expect Sensors/T_Sup_Bad true true 2 10 "supply air: no valid source seen"
  relink $A/Inputs/TE2/out $R/IO/T_Sup/in10
  expect Sensors/Link_Bad false false 5 30 "all linked again: every input has a valid source"
  expect Alarms/Alm_Link false false 2 15 "  input alarm gone"
  expect IO/Flow 5 1000 10 120 "  the room gets air again"
  for a in Alm_Link Alm_VAV; do w alarms ack "$R/Alarms/$a/AlarmExt" >/dev/null 2>&1; done
  table; base; restore $(basename $R) ;;
moist)
  echo "== D12 (the MODEL): a room keeps its moisture CONTENT: warmer -> lower RH, the same dew point"
  base; set_ $R/SIM/RH_Add 15
  w set $R/SIM/RH_M/integralConstant 120 >/dev/null; sleep 45; w set $R/SIM/RH_M/integralConstant 4.0 >/dev/null
  expect IO/T 15 30 5 900 "room between 15 and 30 degC before the first sample (nobody in, moisture input + 15 %RH)"
  mrow() { w watch $R IO/T,IO/RH,SIM/RH_M --seconds 1 | tail -n 1; }
  set -- $(mrow); t1=$2; rh1=$3; m1=$4
  w set $R/SIM/T_M/integralConstant 20 >/dev/null; force $R/IO/HV 100
  expect IO/T $(calc "round($t1 + 5, 2)") 60 5 900 "room warmed by 5 K or more (heating valve forced to 100 %, from $t1 degC)"
  set -- $(mrow); t2=$2; rh2=$3; m2=$4
  release $R/IO/HV
  # RH_M is the model's moisture as %RH at 21 degC; the sensor value must be RH_M x psat(21) / psat(T) (Magnus)
  mchk() { python3 - "$@" <<'EOF'
import math, sys
what = sys.argv[1]; t1, rh1, m1, t2, rh2, m2 = map(float, sys.argv[2:8])
g = lambda t: 17.62 * t / (243.12 + t)
want = lambda m, t: min(m * math.exp(g(21.0) - g(t)), 100.0)
dew = lambda t, rh: (lambda x: 243.12 * x / (17.62 - x))(math.log(rh / 100.0) + g(t))
if what == 'same':
    print('moisture at 21 degC: %.2f -> %.2f %%RH' % (m1, m2)); sys.exit(0 if abs(m2 - m1) <= 0.5 else 1)
if what == 'ratio':
    e1, e2 = rh1 - want(m1, t1), rh2 - want(m2, t2)
    print('%.2f degC: RH %.2f, Magnus %.2f; %.2f degC: RH %.2f, Magnus %.2f' % (t1, rh1, want(m1, t1), t2, rh2, want(m2, t2)))
    sys.exit(0 if abs(e1) <= 1.0 and abs(e2) <= 1.0 and rh2 < rh1 - 3.0 else 1)
d1, d2 = dew(t1, rh1), dew(t2, rh2)
print('dew point %.2f degC at %.2f degC / %.2f %%RH, %.2f degC at %.2f degC / %.2f %%RH' % (d1, t1, rh1, d2, t2, rh2))
sys.exit(0 if abs(d2 - d1) <= 0.5 else 1)
EOF
  }
  mck() { local out; if out=$(mchk "$1" $t1 $rh1 $m1 $t2 $rh2 $m2 2>&1); then ok "$2  ($out)"; else bad "$2  ($out)"; fi; }
  mck same "the moisture content did not change while the room warmed (+-0.5 %RH at 21 degC)"
  mck ratio "RH fell with the temperature by the Magnus ratio (+-1 %RH at both samples, and by more than 3 %RH)"
  mck dew "the dew point from the sensor's T and RH stayed where it was (+-0.5 K)"
  table; base; restore $(basename $R) ;;
*) sed -n 2,60p "$0"; exit 2 ;;
esac
}

# Preconditions of the bench, not of the program, checked before a verb starts (found 12-31: AHU01 stood stopped by
# its Freeze / Fire / Stop latches with no cause since a station start, and 17 verbs read FAILED for it). A verb that
# needs supply air does not run when AHU01 is latched off: it ends with the line BENCH (fill_results: "not judged").
# The verbs that read the floor's sensor counts note a Modbus room sensor that is down and run on.
NEED_AIR=" co2 seq alarms crowd inhibit stuckbox supply schedule night rate freeze rogue guards links "
NEED_MODBUS=" floor aggfault status rogue persist "   # CR105 down: a bad sensor counts as a rogue zone and holds its room at the fault position
bench_ok() { # bench_ok <verb>: 0 to run it, 1 when the bench lacks what it needs (BENCH: line printed)
  local mb
  if [ -z "${NEED_AIR##* $1 *}" ] && [ "$(val $A/Alarms/Critical_Alarm)" = true ]; then
    echo "BENCH: AHU01 latched off: $1 needs supply air; Freeze_Latch $(val $A/Alarms/Freeze_Latch), Fire_Latch $(val $A/Alarms/Fire_Latch), Stop_Latch $(val $A/Alarms/Stop_Latch), Run $(val $A/Operation/Run); reset AHU01 (Inputs/Reset_Pulse) once the causes are gone"
    return 1
  fi
  if [ -z "${NEED_MODBUS##* $1 *}" ]; then
    mb=$(w points /Drivers/RoomModbus/RoomSensor | awk '{print $3}')
    case "$mb" in *ok*) ;; *) echo "note, bench: the Modbus room sensor of CR105 is $mb: CR105's T counts as a bad sensor in this run";; esac
  fi
  return 0
}

VERBS="unocc occ co2 seq standby alarms override emerg inhibit co2stuck crowd flatline ovrbad dew guard manual spike debounce modes assist rhdemand stuckbox supply floor aggfault schedule holiday clock night rate freeze rogue guards status moist faultret links"
if [ "${1:-}" = all ]; then
  list=$VERBS; [ -n "${REVERSE:-}" ] && list=$(echo $VERBS | tr ' ' '\n' | tail -r | tr '\n' ' ')
  summary=""
  for v in $list; do fail=0; { if bench_ok $v; then one $v; else echo BENCH; fail=bench; fi; } > "$D/results-$v.txt" 2>&1; summary="$summary $v:$([ $fail = 0 ] && echo PASSED || echo FAILED)"; echo "$v $([ $fail = 0 ] && echo PASSED || echo FAILED)"; done
  echo "$summary" | grep -q FAILED && { echo "SOME TESTS FAILED"; exit 1; } || { echo "ALL PASSED"; exit 0; }
fi
for v in "$@"; do bench_ok "$v" || { echo "BENCH"; exit 3; }; one "$v"; done
[ $fail = 0 ] && echo "PASSED" || echo "SOME CHECKS FAILED"
exit $fail
