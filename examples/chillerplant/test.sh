#!/usr/bin/env bash
# test.sh - the chiller plant's tests on the running station: a thin wrapper around tests.py (read its head).
#   ./test.sh base | restore | t1 | t2 | t3 | t4 | t5 | t6 | t7 | t8 | t9 | t11 | t12 | t14 | state      (tests.py)
#   ./test.sh t10 | t10b | t13 | t15 | t16                                  (tests_c.py: free cooling, frost, sensors, KPIs)
#                                                         exit 0 = every check passed
#   W="<command that runs nweb.py with the password>" ./test.sh t1     (default: the skill's nia.sh web, password in $NIA_STATION_PW)
# One test run at a time on the station. Each test writes results-T<n>.txt next to this file.
D=$(cd "$(dirname "$0")" && pwd)
case "${1:-}" in t10|t10b|t13|t15|t16) exec python3 "$D/tests_c.py" "$@" ;; esac
exec python3 "$D/tests.py" "$@"
