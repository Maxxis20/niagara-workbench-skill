#!/usr/bin/env bash
# shots.sh - the pictures: show a view in Workbench, screenshot, cut to the page (pictures/<name>.png).
#   ./shots.sh <slot path> <view> <name> [crop x0,y0,x1,y1]
D=$(cd "$(dirname "$0")" && pwd)
SK=$D/../../scripts; [ -d "$SK" ] || SK=$D/../../skill/scripts   # the skill's scripts: public repo layout, or beside skill/
N=$SK/nia.sh
"$N" show "$1" "$2" >/dev/null 2>&1; sleep "${WAIT:-12}"
f=$("$N" shot 2>&1 | tail -1)
python3 - "$f" "$D/pictures/$3.png" "${4:-385,153,1372,968}" <<'P'
import sys
from PIL import Image
x0, y0, x1, y1 = map(int, sys.argv[3].split(','))
Image.open(sys.argv[1]).crop((x0, y0, x1, y1)).save(sys.argv[2])
print(sys.argv[2])
P
