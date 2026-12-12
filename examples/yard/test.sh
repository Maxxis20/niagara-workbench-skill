#!/usr/bin/env bash
# test.sh - the yard tests on the running station: ./test.sh base | state | t1 .. t16 (test.py)
exec python3 "$(cd "$(dirname "$0")" && pwd)/test.py" "$@"
