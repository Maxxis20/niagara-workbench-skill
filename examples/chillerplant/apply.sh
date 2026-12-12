#!/usr/bin/env bash
# apply.sh - generate the plant and load it into the RUNNING station (no restart), keeping the operator's set
# values and counters (keep.py: read before, written back after, read again and asserted).
#   W="<command that runs nweb.py with the password>" ./apply.sh [--classes] [--no-keep]
#   --classes   also (re)apply the alarm classes ChillerPlant_A/_B/_C and their console recipient
#   --no-keep   do not carry the operator values over (a first load, or to go back to the generated defaults)
# Every Program starts from its initial state after this (model: tank 12 degC, glycol at the outdoor temperature);
# give it a few minutes (or a test's own preset) before judging values.
set -uo pipefail
D=$(cd "$(dirname "$0")" && pwd)
SK=$D/../../scripts; [ -d "$SK" ] || SK=$D/../../skill/scripts   # the skill's scripts: public repo layout, or beside skill/
W=${W:-"$SK/nia.sh web --password-env ${NIA_STATION_PW_ENV:-NIA_STATION_PW}"}   # the station user's password in that variable
export W
classes=0; keep=1
while [ $# -gt 0 ]; do
  case "$1" in
    --classes) classes=1 ;;
    --no-keep) keep=0 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac; shift
done
cd "$D" || exit 1
python3 make_program.py || exit 1
python3 check_programs.py || exit 1
PLANT=$(python3 -c "import json; print(json.load(open('plant.json'))['plant'])")
if [ $classes = 1 ]; then $W apply AlarmClasses.bog /Services/AlarmService --replace || exit 1; fi
if [ $keep = 1 ]; then python3 keep.py save keep.txt || exit 1; fi
$W apply "$PLANT.bog" / --replace || exit 1
if [ $keep = 1 ]; then python3 keep.py restore keep.txt || exit 1; fi
echo "applied $PLANT"
