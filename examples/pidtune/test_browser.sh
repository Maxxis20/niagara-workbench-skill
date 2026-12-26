#!/bin/bash
# test_browser.sh - B1: the pop-up's buttons act on a click in a browser (headless Chrome, browser_click.mjs).
# On the tuner copy TAG (default A, idle): click "Fast PI" (rule 2) and "Calm PI" (rule 1), the one that changes the
# present rule first; each click must change the tuner's rule. VIEW (default Tuning) is the Px view of Tune_<TAG> to click in.
#   W="<nweb command>" NIA_PW_ENV=<variable with the station password> ./test_browser.sh [TAG] [VIEW] > results/station/B1.txt
# Needs: Node 22 and Chrome on this machine, the station reachable over HTTPS (NIA_STATION_HOST).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
TAG=${1:-A}; VIEW=${2:-Tuning}; P=/PidTune/Tune_$TAG
W=${W:-"$HERE/../../scripts/nia.sh web --password-env ${NIA_PW_ENV:-NIA_STATION_PW}"}
OUT=$(mktemp -d); fail=0
rule() { $W read "$P/Tuner" 2>/dev/null | awk '$1 == "rule" { print $2 }'; }
click() {
  node "$HERE/browser_click.mjs" --host "$NIA_STATION_HOST" --user "${NIA_STATION_USER:-admin}" --ord "station:|slot:$P|view:$VIEW" \
    --button "$1" --expect '' --out "$OUT/$2" 2>&1 | grep -E 'button "|answer to the event|not found' | sed 's/csrfToken=[^&]*&//' | cut -c1-160
}
check() { local want=$1 what=$2 got; sleep 2; got=$(rule)       # each click must change the rule: never judged on a value it had
  if [ "$got" = "$want" ] && [ "$prev" != "$want" ]; then echo "  ok   $what: rule $prev -> $got"
  else echo "  FAIL $what: rule $prev -> $got, wanted $want"; fail=1; fi; prev=$got; }
echo "B1 $(date '+%Y-%m-%d %H:%M:%S') $P view $VIEW"
prev=$(rule); echo "  rule before: $prev"
if [ "$prev" = 2.00 ]; then first='Calm PI'; f=1.00; second='Fast PI'; s=2.00; else first='Fast PI'; f=2.00; second='Calm PI'; s=1.00; fi
click "$first" one; check $f "click on $first"
click "$second" two; check $s "click on $second"
$W read "$P/Tuner" 2>/dev/null | awk '$1 == "log"' | cut -c1-140
[ $fail = 0 ] && echo "B1 PASS" || echo "B1 FAIL"
exit $fail
