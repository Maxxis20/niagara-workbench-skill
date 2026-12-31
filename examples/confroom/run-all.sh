#!/usr/bin/env bash
# run-all.sh [reverse] - the whole test set in about 3 hours instead of 6: two streams of pure room tests on two
# rooms at once (CR103, CR104), then the tests that touch the floor (schedule, AHU01, aggregates, counts) alone.
# One result file per verb (results-<verb>.txt), one summary line per verb on stdout:
#   ./run-all.sh > results-RUN.log 2>&1 &
# RUN_TAG=3f: the files are results-3f-<verb>.txt, each with the build named in its first line (RUN_BUILD, else
# the tag), so the records of another build stay; fill_results.py reads them with the same RUN_TAG.
# ./run-all.sh long: the lanes that use two rooms at once (CR103 beside its twin CR104) and run for hours, after
# the verbs and alone: handauto (hand 180 / 1200 / 3600 s), ilkside (heat 60, cool 60, heat 1800), l29. About 8 h.
# Why the split: every test's `base` sets the floor's schedule, and a floor count ("7 of 8") sees the other
# stream's faulted sensor: a test that reads the schedule or a count runs alone (unocc and status are such tests).
# Each stream runs its own copy of test.sh (.run-a.sh ...): editing test.sh while a run reads it breaks the run.
D=$(cd "$(dirname "$0")" && pwd)
cd "$D" || exit 1
A="occ co2 seq standby alarms override emerg co2stuck crowd flatline"
B="ovrbad dew guard manual spike debounce modes assist rhdemand moist faultret"
FL="unocc inhibit stuckbox supply floor aggfault schedule holiday clock night rate freeze rogue guards status links"
out() { echo "results-${RUN_TAG:+$RUN_TAG-}$1.txt"; }
stream() { # stream <copy of test.sh> <room> <verb> ...
  local t=$1 room=$2 v f; shift 2
  for v in "$@"; do
    f=$(out "$v")
    { [ -n "${RUN_TAG:-}" ] && echo "build ${RUN_BUILD:-$RUN_TAG}, run-all.sh $(date '+%Y-%m-%d %H:%M')"
      R=/Floor1/$room "./$t" "$v"; } > "$f" 2>&1
    echo "$room $v: $(tail -n 1 "$f")  ($(grep -c '^FAILED' "$f") FAILED lines)  $(date +%H:%M)"
  done
}
long() { # the two-room lanes, alone
  local f h c
  for h in 180 1200 3600; do f=$(out handauto-$h)
    { [ -n "${RUN_TAG:-}" ] && echo "build ${RUN_BUILD:-$RUN_TAG}"; HA_S=$h ./.run-f.sh handauto; } > "$f" 2>&1
    echo "handauto $h: $(tail -n 1 "$f")  $(date +%H:%M)"; done
  for c in "heat 60" "cool 60" "heat 1800"; do set -- $c; f=$(out ilkside-$1-$2)
    { [ -n "${RUN_TAG:-}" ] && echo "build ${RUN_BUILD:-$RUN_TAG}"; ILK_TAG=${RUN_TAG:-run} ILK=$1 ILK_S=$2 ./.run-f.sh ilkside; } > "$f" 2>&1
    echo "ilkside $1 $2: $(tail -n 1 "$f")  $(date +%H:%M)"; done
  f=$(out l29); { [ -n "${RUN_TAG:-}" ] && echo "build ${RUN_BUILD:-$RUN_TAG}"; ./.run-f.sh l29; } > "$f" 2>&1
  echo "l29: $(tail -n 1 "$f")  $(date +%H:%M)"
}
cp test.sh .run-a.sh; cp test.sh .run-b.sh; cp test.sh .run-f.sh
echo "RUN START $(date '+%Y-%m-%d %H:%M') ${1:-in order}${RUN_TAG:+, tag $RUN_TAG}"
if [ "${1:-}" = long ]; then
  long
elif [ "${1:-}" = reverse ]; then
  rev() { echo "$1" | tr ' ' '\n' | tail -r | tr '\n' ' '; }
  stream .run-f.sh CR103 $(rev "$FL")
  stream .run-a.sh CR103 $(rev "$A") & stream .run-b.sh CR104 $(rev "$B") & wait
else
  stream .run-a.sh CR103 $A & stream .run-b.sh CR104 $B & wait
  stream .run-f.sh CR103 $FL
fi
echo "RUN DONE $(date +%H:%M)"
