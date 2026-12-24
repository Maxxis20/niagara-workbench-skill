#!/usr/bin/env bash
# run_station.sh T1 T2 ... : the tests on the station, each in its own process (own loop copy, real time), logs in
# results/station/<T>.log. The station password: the environment variable named by NIA_STATION_PW_ENV.
cd "$(dirname "$0")" && mkdir -p results/station
for t in "$@"; do PIDTUNE_BENCH=station python3 tests.py "$t" > "results/station/$t.log" 2>&1 & done
wait
grep -h -E '^T[0-9]+ (PASS|FAIL)$' $(for t in "$@"; do echo "results/station/$t.log"; done)
