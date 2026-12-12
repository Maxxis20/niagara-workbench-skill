#!/usr/bin/env bash
# apply.sh - generate the floor and load it into the RUNNING station (no restart), then the external bindings and
# the Px files. Every lag of the room models starts from its lower clamp after this: run ./test.sh settle next.
#   W="<command that runs nweb.py with the password>" S="<command that runs station.sh>" ./apply.sh [--only CR103] [--no-px] [--classes]
#   --only ROOM[,ROOM]  generate those rooms only (a floor of one room, to test the template before copying)
#   --classes           also (re)apply the two alarm classes and the console recipient under /Services/AlarmService
#   --no-px             leave the Px files alone
#   KEEP=0              do not keep the operators' set values and overrides (by default they are read before the
#                       apply and written back after it, then checked: operator_values.py)
set -uo pipefail
D=$(cd "$(dirname "$0")" && pwd)
SK=$D/../../scripts; [ -d "$SK" ] || SK=$D/../../skill/scripts   # the skill's scripts: public repo layout, or beside skill/
W=${W:-"$SK/nia.sh web --password-env ${NIA_STATION_PW_ENV:-NIA_STATION_PW}"}   # the station user's password in that variable
S=${S:-$SK/station.sh}                                    # the platform password comes from the variable named in NIA_PLATFORM_PW_ENV (skill README)
only=(); px=1; classes=0
while [ $# -gt 0 ]; do
  case "$1" in
    --only) only=(--only "$2"); shift ;;
    --no-px) px=0 ;;
    --classes) classes=1 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac; shift
done || exit 1
cd "$D" || exit 1
ROOMS=${ROOMS:-rooms.json}                 # another room list (test.sh persist: the floor with a ninth room)
python3 make_program.py ${only[@]+"${only[@]}"} "$ROOMS" || exit 1
FLOOR=$(python3 -c "import json, sys; print(json.load(open(sys.argv[1]))['floor'])" "$ROOMS")
if [ $classes = 1 ]; then $W apply AlarmClasses.bog /Services/AlarmService --replace || exit 1; fi
Q="select slotPath, fallback.value, in8.value, in8.status from control:ControlPoint"
TMP=${TMPDIR:-/tmp}/confroom_ops.$$
if [ "${KEEP:-1}" = 1 ] && $W bql "/$FLOOR" "$Q" > "$TMP.before" 2>/dev/null && grep -q "^slot:" "$TMP.before"; then
  echo "operator values saved ($(grep -c '^slot:' "$TMP.before") points read)"
else rm -f "$TMP.before"; fi
$W apply "$FLOOR.bog" / --replace || exit 1
if [ -f "$TMP.before" ]; then           # put back what operators changed, then check it came back
  $W bql "/$FLOOR" "$Q" > "$TMP.after"
  python3 operator_values.py diff "$TMP.before" "$TMP.after" | while read -r kind path value; do
    case $kind in set) $W invoke "$path" set "$value" >/dev/null ;; override) $W invoke "$path" override "value=$value" >/dev/null ;; esac
    echo "kept: $kind $path $value"
  done
  $W bql "/$FLOOR" "$Q" > "$TMP.now"
  python3 operator_values.py check "$TMP.before" "$TMP.now" || exit 1
  rm -f "$TMP.before" "$TMP.after" "$TMP.now"
fi
grep -v '^#' bindings_ext.txt | while read -r src dst; do
  [ -n "$src" ] || continue
  echo "binding: $src -> $dst"; $W link "$src" "$dst" || exit 1
done || exit 1
# the building schedule's special event must point to the holiday calendar (the station clears this reference when
# the calendar component is removed or replaced: a null reference = the building never closes on a holiday)
HR=$($W read "/$FLOOR/Schedules/Building/schedule/specialEvents/Holidays/days" | awk '$1 == "ref" {print $2}')
[ "$HR" = "slot:/$FLOOR/Schedules/Holidays" ] && echo "holiday calendar referenced" || { echo "holiday reference reads '$HR'"; exit 1; }
# read generated values back (a timed-out apply left components without links and not started; and
# no room may sit at its sensor-fault position after a load: E1). Out/Ret_W is 1.00 in a room that runs and
# has no temperature fault; up to 3 min for it (a sensor input may read {null} for the seconds before its link is
# made, and the return from that takes the 20 s blend).
if [ ${#only[@]} = 0 ]; then
  nr=$(python3 -c "import json, sys; print(len(json.load(open(sys.argv[1]))['rooms']))" "$ROOMS"); got=0
  for i in $(seq 1 18); do
    got=$($W bql "/$FLOOR" "select slotPath, out.value from kitControl:NumericSwitch where slotPath like '*/Out/Ret_W'" | grep -c ',1\.00*$')
    [ "$got" = "$nr" ] && break; sleep 10
  done
  [ "$got" = "$nr" ] || { echo "apply: Out/Ret_W reads 1.00 in $got of $nr rooms 3 min after the load: a room at its fault position, or the load is not running"; exit 1; }
  echo "read back: no room at its fault position ($nr of $nr rooms, after $(( (i - 1) * 10 )) s)"
fi
if [ $px = 1 ]; then
  python3 make_hmi.py "$ROOMS" >/dev/null || exit 1
  put() { # retry a put whose file:^ answer is missing (vm.sh loses about 1 answer in 18)
    for i in 1 2 3; do out=$($S put "$1" "$2" 2>&1); echo "$out" | grep -q "file:^" && { echo "put $2"; return 0; }; done
    echo "put FAILED: $1 -> $2: $out"; return 1; }
  put Room.px px/confroom/Room.px
  put "$FLOOR.px" "px/confroom/$FLOOR.px"
  [ "${GIFS:-1}" = 1 ] && grep . anim/files.txt | while read -r g; do put "anim/$g" "px/confroom/$g" >/dev/null || echo "put FAILED: $g"; done
  echo "put $(grep -c . anim/files.txt) GIFs"
fi
