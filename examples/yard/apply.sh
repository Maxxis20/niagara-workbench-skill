#!/usr/bin/env bash
# apply.sh - generate the housing yard and load it into the RUNNING station (no restart), keeping the operator
# values (keep.py: read before, written back after, read again and asserted). From examples/energyev/apply.sh.
#   W="<command that runs nweb.py with the password>" ./apply.sh [--classes] [--no-keep] [--only=core,outlet,...]
#   --classes   also (re)apply the alarm classes Yard_A/_B/_C and their console recipient
#   --no-keep   do not carry the operator values over (a first load, or back to the generated defaults)
# Every Program starts from its initial state after this. Over a slow link set NIA_HTTP_TIMEOUT (600 worked).
set -uo pipefail
D=$(cd "$(dirname "$0")" && pwd)
SK=$D/../../scripts; [ -d "$SK" ] || SK=$D/../../skill/scripts   # the skill's scripts: public repo layout, or beside skill/
W=${W:-"$SK/nia.sh web --password-env ${NIA_STATION_PW_ENV:-NIA_STATION_PW}"}   # the station user's password in that variable
export W
classes=0; keep=1; genopt=""
while [ $# -gt 0 ]; do
  case "$1" in
    --classes) classes=1 ;;
    --no-keep) keep=0 ;;
    --only=*) genopt=$1 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac; shift
done
cd "$D" || exit 1
python3 make_program.py $genopt || exit 1
python3 check_programs.py || exit 1
if [ $classes = 1 ]; then $W apply AlarmClasses.bog /Services/AlarmService --replace || exit 1; fi
if [ $keep = 1 ]; then python3 keep.py save keep-values.txt || exit 1; fi
$W apply Yard.bog / --replace || exit 1
if [ $keep = 1 ]; then python3 keep.py restore keep-values.txt || exit 1; fi
echo "applied /Yard"
