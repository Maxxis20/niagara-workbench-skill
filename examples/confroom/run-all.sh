#!/usr/bin/env bash
# run-all.sh [reverse] - the whole test set in about 3 hours instead of 6: two streams of pure room tests on two
# rooms at once (CR103, CR104), then the tests that touch the floor (schedule, AHU01, aggregates, counts) alone.
# One result file per verb (results-<verb>.txt), one summary line per verb on stdout:
#   ./run-all.sh > results-RUN.log 2>&1 &
# Why the split: every test's `base` sets the floor's schedule, and a floor count ("7 of 8") sees the other
# stream's faulted sensor: a test that reads the schedule or a count runs alone (unocc and status are such tests).
# Each stream runs its own copy of test.sh (.run-a.sh ...): editing test.sh while a run reads it breaks the run.
D=$(cd "$(dirname "$0")" && pwd)
cd "$D" || exit 1
A="occ co2 seq standby alarms override emerg co2stuck crowd flatline"
B="ovrbad dew guard manual spike debounce modes assist rhdemand moist faultret"
FL="unocc inhibit stuckbox supply floor aggfault schedule holiday clock night rate freeze rogue guards status links"
stream() { # stream <copy of test.sh> <room> <verb> ...
  local t=$1 room=$2 v; shift 2
  for v in "$@"; do
    R=/Floor1/$room "./$t" "$v" > "results-$v.txt" 2>&1
    echo "$room $v: $(tail -n 1 "results-$v.txt")  ($(grep -c '^FAILED' "results-$v.txt") FAILED lines)  $(date +%H:%M)"
  done
}
cp test.sh .run-a.sh; cp test.sh .run-b.sh; cp test.sh .run-f.sh
echo "RUN START $(date '+%Y-%m-%d %H:%M') ${1:-in order}"
if [ "${1:-}" = reverse ]; then
  rev() { echo "$1" | tr ' ' '\n' | tail -r | tr '\n' ' '; }
  stream .run-f.sh CR103 $(rev "$FL")
  stream .run-a.sh CR103 $(rev "$A") & stream .run-b.sh CR104 $(rev "$B") & wait
else
  stream .run-a.sh CR103 $A & stream .run-b.sh CR104 $B & wait
  stream .run-f.sh CR103 $FL
fi
echo "RUN DONE $(date +%H:%M)"
