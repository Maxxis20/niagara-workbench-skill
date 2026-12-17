#!/usr/bin/env bash
# nia.sh - the verbs of the Niagara skill. Skeleton: only what is listed here exists, the rest is to come.
#
#   nia.sh check        is everything reachable: the Workbench machine (transport, Windows, Niagara installs, running
#                       Workbench / station processes) and the station host (container state, ports open).
#                       Licence and certificate state: not yet.
#   nia.sh shot [png]   screenshot of the Workbench machine's screen; prints the path, Read it
#   nia.sh web ...      the running station over https (nweb.py: login | get | ord | bql | points); the station
#                       admin password on stdin, or --password-env NAME
#   nia.sh web change propose|apply|undo|log ...   changes to a running station as a list first (nchange.py)
#   nia.sh web commission FOLDER [--steps F] [--pdf auto]   commissioning report (ncommission.py)
#   nia.sh points [base]   name, value, status of every control point under base (/)
#   nia.sh show <slot path> [view]   put a component on the screen in Workbench: its wire sheet (default), or a view
#                       by name: a Px view slot (e.g. Overview), 'property' for the property sheet. Workbench must
#                       be running and logged on to the station once (credentials remembered).
#                       It types into whatever Workbench shows: look at the screenshot it prints. A log-on
#                       dialog there (session expired): click its OK, then show again.
#   nia.sh zoom out|in|reset [n]   the wire sheet on the screen smaller / larger, n steps (1): a sheet opens at
#                       100 % every time; 2 steps out show about 100 x 80 units
#   nia.sh load [name] <gen.bog> <slot path>   put generated components into the station (station.sh load: stops and
#                       starts it; the platform password on stdin or NIA_PLATFORM_PW_ENV)
#
# Settings: scripts/config.sh. One command at a time.
set -euo pipefail
S=$(cd "$(dirname "$0")" && pwd); . "$S/config.sh"

port() { # port <host> <port>: open or closed, three seconds at most
  if command -v nc >/dev/null 2>&1 && nc -z -w 3 "$1" "$2" >/dev/null 2>&1; then echo open; else echo closed; fi
}

check() {
  local rc=0
  echo "== Workbench machine (transport $NIA_TRANSPORT)"
  # shellcheck disable=SC2016  # PowerShell text
  if ! "$S/vm.sh" ps '
$os = Get-CimInstance Win32_OperatingSystem
"reachable: {0} {1}, user at the screen: {2}" -f $os.Caption, $os.Version, ((Get-CimInstance Win32_ComputerSystem).UserName)
$n = @(Get-ChildItem C:\Niagara -Directory -ErrorAction SilentlyContinue | % Name)
if($n.Count){ "Niagara installs: " + ($n -join ", ") } else { "Niagara installs: none under C:\Niagara" }
$p = @(Get-Process wb_w,wb,java,javaw,niagarad,station -ErrorAction SilentlyContinue | % { "{0} ({1})" -f $_.ProcessName, $_.Id })
if($p.Count){ "processes: " + ($p -join ", ") } else { "processes: no Workbench, daemon or station running" }
' 60; then
    echo "not reachable (see the message above)"; rc=1
  fi

  echo "== station host (transport ${NIA_STATION_TRANSPORT:-none})"
  case "$NIA_STATION_TRANSPORT" in
    docker) "$S/station.sh" state || rc=1 ;;
    '') echo "not configured" ;;
    workbench) "$S/vm.sh" ps '$p=@(Get-Process station -ErrorAction SilentlyContinue); if($p.Count){ "station process running (" + $p.Count + ")" } else { "no station process running" }' 60 || rc=1 ;;
    *) echo "not checked yet for this transport" ;;
  esac
  if [ -n "${NIA_STATION_HOST:-}" ]; then
    echo "ports on the station address: Fox TLS $NIA_FOX_PORT $(port "$NIA_STATION_HOST" "$NIA_FOX_PORT"), web $NIA_WEB_PORT $(port "$NIA_STATION_HOST" "$NIA_WEB_PORT"), platform $NIA_PLATFORM_PORT $(port "$NIA_STATION_HOST" "$NIA_PLATFORM_PORT")"
  fi
  echo "licence, certificates: not checked yet"
  return "$rc"
}

case "${1:-}" in
  check) check ;;
  shot)  shift; exec "$S/vm.sh" shot "$@" ;;
  web)   shift; exec "$PY" "$S/nweb.py" "$@" ;;
  points) shift; exec "$PY" "$S/nweb.py" points "$@" ;;
  show)  p=${2:?nia.sh show: a slot path, e.g. /Logic}; v=${3:-wiresheet}
         case "$p" in /*) ;; *) p="/$p";; esac
         case "$v" in wiresheet) v="wiresheet:WireSheet";; property) v="workbench:PropertySheet";; esac
         # Ctrl+L is Workbench's "open ord" box, but not while a text field (the search box) has the focus: a click
         # on the empty part of the locator bar first. The ord of a station on this machine starts local:|foxs:
         wb=${NIA_WB_PROCESS:-wb_w}
         "$S/vm.sh" gui "front $wb" "wclick $wb -420 113" 'sleep 300' 'keys ^l' 'sleep 900' "text ${NIA_STATION_ORD:-local:|foxs:}|station:|slot:$p|view:$v" 'sleep 300' 'keys {ENTER}' 'sleep 2500' ;;
  zoom)  wb=${NIA_WB_PROCESS:-wb_w}; n=${3:-1}
         case "${2:-}" in in) x=819;; out) x=855;; reset) x=891; n=1;; *) echo "nia.sh zoom: out | in | reset [n]" >&2; exit 2;; esac
         args=("front $wb"); for _ in $(seq 1 "$n"); do args+=("wclick $wb $x 79" 'sleep 250'); done
         "$S/vm.sh" gui "${args[@]}" ;;        # the wire sheet's toolbar buttons, counted from the window's left edge
  load)  shift; exec "$S/station.sh" load "$@" ;;
  *) sed -n 2,23p "$0"; exit 2 ;;
esac
