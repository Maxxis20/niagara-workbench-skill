#!/usr/bin/env bash
# test.sh - the energy / EV site's tests on the running station: a thin wrapper around tests.py (stage A, t1..t8)
# and tests_b.py (stage B, t9..t16, base_b): read their heads.
#   ./test.sh base | restore | state | t1 | t2 | t3 | t4 | t5 | t6 | t7 | t8      (T4_TF=10 ./test.sh t4: 10x model time)
#   ./test.sh base_b | t9 | t10 | t11 | t12 | t13 | t14 | t15 | t16                 (stage B)
#                                                         exit 0 = every check passed
#   W="<command that runs nweb.py with the password>" ./test.sh t1     (default: the skill's nia.sh web, password in $NIA_STATION_PW)
# One test run at a time on the station. Each test writes results-T<n>.txt next to this file.
D=$(cd "$(dirname "$0")" && pwd)
case "${1:-}" in
  t9|t10|t11|t12|t13|t14|t15|t16|base_b|state_b) exec python3 "$D/tests_b.py" "$@" ;;
esac
exec python3 "$D/tests.py" "$@"
