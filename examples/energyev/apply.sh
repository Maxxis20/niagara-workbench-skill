#!/usr/bin/env bash
# apply.sh - generate the energy / EV site and load it into the RUNNING station (no restart), keeping the
# operator's set values and the session counters (keep.py: read before, written back after, read again and
# asserted). Copied from examples/chillerplant/apply.sh.
#   W="<command that runs nweb.py with the password>" ./apply.sh [--classes] [--no-keep] [--mqtt | --no-mqtt]
#   --classes   also (re)apply the alarm classes EnergyEV_A/_B/_C and their console recipient
#   --no-keep   do not carry the operator values over (a first load, or to go back to the generated defaults)
#   --mqtt      stage B: first apply Mqtt.bog under /Drivers (the price bridge's broker: EEV_MQTT_HOST when the BOG
#               is generated, else the placeholder), then connect it and subscribe
#   --no-mqtt   generate the Price folder without its links to /Drivers/EnergyEV_Mqtt (no Mqtt.bog on the station)
# Every Program starts from its initial state after this: the budget is static (Meter_Lost) until the meter has
# been good for Meter_Good_S (30 s) after the links arrive (about 20 s after the components); cars unplugged.
set -uo pipefail
D=$(cd "$(dirname "$0")" && pwd)
SK=$D/../../scripts; [ -d "$SK" ] || SK=$D/../../skill/scripts   # the skill's scripts: public repo layout, or beside skill/
W=${W:-"$SK/nia.sh web --password-env ${NIA_STATION_PW_ENV:-NIA_STATION_PW}"}   # the station user's password in that variable
export W
classes=0; keep=1; mqtt=0; genopt=""
while [ $# -gt 0 ]; do
  case "$1" in
    --classes) classes=1 ;;
    --no-keep) keep=0 ;;
    --mqtt) mqtt=1 ;;
    --no-mqtt) genopt=--no-mqtt ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac; shift
done
cd "$D" || exit 1
python3 make_program.py $genopt || exit 1
python3 check_programs.py || exit 1
PLANT=$(python3 -c "import json; print(json.load(open('chargers.json'))['site'])")
if [ $classes = 1 ]; then $W apply AlarmClasses.bog /Services/AlarmService --replace || exit 1; fi
if [ $mqtt = 1 ]; then
  $W apply Mqtt.bog /Drivers --replace || exit 1
  NET=$(python3 -c "import json; print(json.load(open('site.json'))['mqtt']['network'])")
  DEV=$(python3 -c "import json; print(json.load(open('site.json'))['mqtt']['device'])")
  $W invoke "/Drivers/$NET/$DEV" connect || exit 1
  sleep 3
  $W invoke "/Drivers/$NET/$DEV" subscribeAll || exit 1
fi
if [ $keep = 1 ]; then python3 keep.py save keep.txt || exit 1; fi
$W apply "$PLANT.bog" / --replace || exit 1
if [ $keep = 1 ]; then python3 keep.py restore keep.txt || exit 1; fi
# outputs to driver points (chargers.json bindings other than 'model'): one link each, made after the apply
{ grep -v '^#' links.txt || true; } | while read -r src dst; do      # no driver links: grep finds nothing, not an error
  [ -n "$src" ] && { $W link "$src/out" "$dst/in10" || exit 1; }
done || exit 1
echo "applied $PLANT"
