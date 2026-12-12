#!/usr/bin/env bash
# scene.sh - a lively winter morning for the pictures (not a test): Mon 21 Dec 06:20 (hours since 1 Jan: 8502.33), -12 degC, snowing, cloud,
# ten cars plugged, garage zone 1 with traffic. ./test.sh base puts everything back.
D=$(cd "$(dirname "$0")" && pwd)
SK=$D/../../scripts; [ -d "$SK" ] || SK=$D/../../skill/scripts   # the skill's scripts: public repo layout, or beside skill/
W=${W:-"$SK/nia.sh web --password-env ${NIA_STATION_PW_ENV:-NIA_STATION_PW}"}   # the station user's password in that variable
s() { $W invoke "/Yard/$1" set "$2" >/dev/null || echo "failed: $1"; }
s Wx/Tout_Set -12; s Wx/Precip 1; s Wx/Snow_Mmh 1.5; s Wx/Cloud 1
for i in 01 02 03 04 05 07 09 13 16 20; do s OutletSim/Plug_P$i true; done
s Clock/Jump_To -1; s Clock/Jump_To 8502.33
[ -n "${GARAGE_IN:-}" ] && s "$GARAGE_IN" "${GARAGE_V:-40}"
echo staged
