#!/usr/bin/env bash
# station.sh - the Niagara station: start, stop, its config.bog, its console (scripts/config.sh).
#
# NIA_STATION_TRANSPORT=workbench  the station runs on the Workbench machine, under that machine's platform daemon.
#   Proven on Niagara 4.15. The platform commands go through Niagara's own `plat script`, which reads them from
#   stdin: the platform password (on Windows: the password of a Windows user) never is on a command line.
#   The password: one line on this script's stdin, or NIA_PLATFORM_PW_ENV names an environment variable holding it.
#   NIA_PLATFORM_USER is the platform user (default: NIAVM_USER).
#
#   station.sh list                         stations of the platform: running / idle, auto-start
#   station.sh start|stop [name]            start, stop (a stop saves the running station to config.bog first)
#   station.sh plat '<platform command>'... any command of `plat` (details, liststations, tellstation ...)
#   station.sh watch <name> [seconds]       the station's live console for some seconds (10)
#   station.sh console [name]               console.txt of the station folder: warnings and errors of its last start
#   station.sh config-get [name] <local>    fetch the station's config.bog (zip with one file.xml; read: nbog.py parse)
#   station.sh put [name] <local file> <path>   copy a file into the station's file space (its folder `shared`, the
#                                           ord file:^), e.g. px/Plant.px -> file:^px/Plant.px; works while the
#                                           station runs (graphics, images, nav files)
#   station.sh load [name] <gen.bog> <slot path>   stop, splice the generated components in under the slot path
#                                           (same-named ones are replaced), keep a backup, write, start
#   station.sh restore [name]               stop, put the newest backup back, start
#   No password needed: console, config-get, put. The station name may be left out when the platform has one station.
#
# NIA_STATION_TRANSPORT=docker     the station runs in Tridium's container on a Linux host with Docker: UNTESTED
#   station.sh sh '<shell>' | -       run a shell command on the station host ('-' = script on stdin)
#   station.sh docker <args...>       docker on the station host
#   station.sh exec '<shell>'         a shell command inside the station container
#   station.sh state                  the container: state, image, ports
#   station.sh logs [n]               the last n lines of the container's log (100)
set -euo pipefail
S=$(cd "$(dirname "$0")" && pwd); . "$S/config.sh"
C=$NIA_STATION_CONTAINER

case "$NIA_STATION_TRANSPORT" in
  docker|workbench) ;;
  '') echo "station.sh: no station host configured: set NIA_STATION_TRANSPORT (see scripts/config.sh)" >&2; exit 2 ;;
  *) echo "station.sh: unknown NIA_STATION_TRANSPORT=$NIA_STATION_TRANSPORT" >&2; exit 2 ;;
esac

if [ "$NIA_STATION_TRANSPORT" = workbench ]; then   # ---- station under the platform daemon of the Workbench machine
  PUSER=${NIA_PLATFORM_USER:-${NIAVM_USER:-}}
  PW=""
  readpw() {
    [ -n "$PW" ] && return 0
    if [ -n "${NIA_PLATFORM_PW_ENV:-}" ]; then PW=${!NIA_PLATFORM_PW_ENV:-}; else IFS= read -r PW || true; fi
    [ -n "$PW" ] || { echo "station.sh: no platform password: one line on stdin, or NIA_PLATFORM_PW_ENV names a variable" >&2; exit 2; }
  }
  # PowerShell: $nh = the Niagara install (the newest under C:\Niagara, or NIA_NIAGARA_HOME), $sd = the daemon's
  # stations folder (NIA_STATION_DIR, or the one under C:\ProgramData\Niagara4.*), $st = the station asked for
  # shellcheck disable=SC2016  # PowerShell text
  FIND='$nh="'"${NIA_NIAGARA_HOME:-}"'"; if(-not $nh){ $nh=(Get-ChildItem C:\Niagara -Directory -ErrorAction SilentlyContinue | ? { Test-Path "$($_.FullName)\bin\plat.exe" } | Sort-Object LastWriteTime | Select-Object -Last 1).FullName }
if(-not $nh){ "station.sh: no Niagara install with bin\plat.exe found (set NIA_NIAGARA_HOME)"; exit 2 }
$sd="'"${NIA_STATION_DIR:-}"'"; if(-not $sd){ $sd=(Get-Item "C:\ProgramData\Niagara4.*\*\stations" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1).FullName }
function St($n){ if(-not $n){ $all=@(Get-ChildItem $sd -Directory | % Name); if($all.Count -ne 1){ throw "station.sh: name the station, the platform has: $($all -join ", ")" }; $n=$all[0] }; if(-not (Test-Path "$sd\$n\config.bog")){ throw "station.sh: no station $n in $sd" }; $n }'
  # `plat script` reads commands from stdin; the first line sets host, user and password for all that follow. The
  # loopback platform port without TLS (3011) is used: over TLS plat stops at an invisible certificate question.
  # shellcheck disable=SC2016
  PLAT_PS='$pw=[Console]::In.ReadLine()
$cmds=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String("@CMDS@"))
$in="option -h:ip:localhost -usr:@USER@ -pwd:$pw -noinput`n" + (($cmds -split "`r?`n" | ? { $_.Trim() }) -join "`n") + "`nquit`n"
$si=New-Object Diagnostics.ProcessStartInfo "$nh\bin\plat.exe","script"
$si.UseShellExecute=$false; $si.RedirectStandardInput=$true; $si.RedirectStandardOutput=$true; $si.RedirectStandardError=$true; $si.CreateNoWindow=$true
$p=[Diagnostics.Process]::Start($si); $so=$p.StandardOutput.ReadToEndAsync(); $se=$p.StandardError.ReadToEndAsync()
$p.StandardInput.Write($in); $p.StandardInput.Flush()
$late = -not $p.WaitForExit(@SECS@ * 1000)
if($late){ $p.StandardInput.Close(); if(-not $p.WaitForExit(4000)){ $p.Kill() } }
$null=$so.Wait(5000); $null=$se.Wait(5000)
$o=("" + $so.Result + "`n" + $se.Result).Replace($pw,"***")
($o -split "`r?`n") | ? { $_.Trim() -and $_ -notmatch "^INFO \[[^\]]*\]\[(nre|sys|sys\.registry|crypto\.registry)\]|^INFO \[nre\]|^Type .quit. to exit|^(> )+$" } | % { $_ -replace "^(> )+","" }
if($late -and -not @WATCH@){ "station.sh: plat did not finish within @SECS@ s: stopped"; exit 124 }
if($o -match "Authentication failed|Invalid username|not authorized|NotAuthenticated"){ exit 1 }'
  plat() { # plat <secs> <watch: 0|1> '<command>'...
    local secs=$1 watch=$2 ps; shift 2; readpw
    ps=${PLAT_PS//@CMDS@/$(printf '%s\n' "$@" | base64 | tr -d '\n')}; ps=${ps//@SECS@/$secs}; ps=${ps//@USER@/$PUSER}
    if [ "$watch" = 1 ]; then ps=${ps//@WATCH@/\$true}; else ps=${ps//@WATCH@/\$false}; fi
    printf '%s\n' "$PW" | "$S/vm.sh" pipe $((secs + 40)) "$FIND"$'\n'"$ps"
  }
  name() { case "${1:-}" in ''|*[!A-Za-z0-9_]*) echo "station.sh: not a station name: ${1:-}" >&2; exit 2;; esac; }
  cfgget() { # cfgget <name or ''> <local>
    local n; n=$("$S/vm.sh" ps "$FIND"$'\n''St "'"$1"'"' 60 | tail -n 1 | tr -d '\r')
    case "$n" in ''|*' '*) echo "$n" >&2; return 1;; esac
    local dir; dir=$("$S/vm.sh" ps "$FIND"$'\n''$sd' 60 | tail -n 1 | tr -d '\r')
    "$S/vm.sh" get "$dir\\$n\\config.bog" "$2"; echo "$n"
  }
  cmd=${1:-}; [ $# -gt 0 ] && shift
  case "$cmd" in
    list)   plat 60 0 liststations ;;
    start)  [ -z "${1:-}" ] || name "$1"; plat 150 0 "startstation ${1:-}" ;;
    stop)   [ -z "${1:-}" ] || name "$1"; plat 150 0 "stopstation ${1:-}" ;;
    plat)   plat "${NIA_PLAT_SECS:-90}" 0 "$@" ;;
    watch)  n=${1:-}; [ -z "$n" ] || name "$n"
            if [ -z "$n" ]; then echo "station.sh watch: name the station" >&2; exit 2; fi
            plat "${2:-10}" 1 "watchstation $n" ;;
    console) [ -z "${1:-}" ] || name "$1"
            # shellcheck disable=SC2016
            "$S/vm.sh" ps "$FIND"$'\n''$n=St "'"${1:-}"'"; $f="$sd\$n\console.txt"; if(-not (Test-Path $f)){ "no console.txt yet (written when the station stops)"; exit 0 }
"console.txt of $n, written " + (Get-Item $f).LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss") + " (the start before the last stop; a running station: station.sh watch)"
Get-Content $f | ? { $_ -match "^(SEVERE|WARNING|ERROR)|Exception|\*\*\* Station|Loaded \(|Saved " } | Select-Object -Last 60' 60 ;;
    config-get) if [ $# -ge 2 ]; then name "$1"; cfgget "$1" "$2" >/dev/null; else cfgget "" "${1:?station.sh config-get: a local file}" >/dev/null; fi ;;
    put)    if [ $# -ge 3 ]; then n=$1; name "$n"; shift; else n=""; fi
            src=${1:?station.sh put: a local file}; rel=${2:?station.sh put: a path inside the file space of the station, e.g. px/Plant.px}
            [ -f "$src" ] || { echo "station.sh put: no such file: $src" >&2; exit 2; }
            case "$rel" in *..*|/*|*:*|config.bog*|*[!A-Za-z0-9_./-]*) echo "station.sh put: not a path inside the station folder: $rel" >&2; exit 2;; esac
            dir=$("$S/vm.sh" ps "$FIND"$'\n''$n=St "'"$n"'"; "$sd\$n\shared"' 60 | tail -n 1 | tr -d '\r')
            case "$dir" in [A-Za-z]:\\*) ;; *) echo "$dir" >&2; exit 1;; esac
            "$S/vm.sh" put "$src" "$dir\\$(printf '%s' "$rel" | tr / '\\')"; echo "file:^$rel" ;;
    load)   if [ $# -ge 3 ]; then n=$1; name "$n"; shift; else n=""; fi
            gen=${1:?station.sh load: a generated .bog}; path=${2:?station.sh load: a slot path, e.g. /Logic}
            [ -f "$gen" ] || { echo "station.sh load: no such file: $gen" >&2; exit 2; }
            readpw; t=$(mktemp -d)
            plat 150 0 "stopstation $n" || { echo "station.sh load: the station did not stop: nothing changed" >&2; exit 1; }
            n=$(cfgget "$n" "$t/config.bog")
            "$PY" "$S/nbog.py" splice "$t/config.bog" "$gen" "$path" -o "$t/new.bog" --replace \
              || { echo "station.sh load: splice failed: config.bog not changed; starting the station again" >&2; plat 150 0 "startstation $n"; exit 1; }
            "$S/vm.sh" put "$t/new.bog" "$NIA_WORK\\in\\$n-config.bog"
            # shellcheck disable=SC2016
            "$S/vm.sh" ps "$FIND"$'\n''$n="'"$n"'"; $b="'"$NIA_WORK"'\backup"; New-Item -ItemType Directory -Force $b | Out-Null
$k="$b\$n-config-" + (Get-Date).ToString("yyyyMMdd-HHmmss") + ".bog"; Copy-Item "$sd\$n\config.bog" $k -Force
Copy-Item "'"$NIA_WORK"'\in\$n-config.bog" "$sd\$n\config.bog" -Force; "backup $k; config.bog now " + (Get-Item "$sd\$n\config.bog").Length + " bytes"' 60
            plat 150 0 "startstation $n"; rm -rf "$t" ;;
    restore) [ -z "${1:-}" ] || name "$1"; readpw
            plat 150 0 "stopstation ${1:-}"
            # shellcheck disable=SC2016
            "$S/vm.sh" ps "$FIND"$'\n''$n=St "'"${1:-}"'"; $k=Get-ChildItem "'"$NIA_WORK"'\backup" -Filter "$n-config-*.bog" | Sort-Object Name | Select-Object -Last 1
if(-not $k){ "station.sh restore: no backup of $n"; exit 1 }; Copy-Item $k.FullName "$sd\$n\config.bog" -Force; "restored " + $k.Name' 60
            plat 150 0 "startstation ${1:-}" ;;
    *) sed -n 2,25p "$0"; exit 2 ;;
  esac
  exit 0
fi

sx() { # sx '<shell command line>': on the station host, stdin passed on
  if [ -n "${NIA_STATION_SSH:-}" ]; then
    # shellcheck disable=SC2086  # NIA_STATION_SSH is a command line: split on purpose
    $NIA_STATION_SSH -o BatchMode=yes "$1"
  else
    bash -c "$1"
  fi
}
q() { local a out=""; for a in "$@"; do out="$out $(printf '%q' "$a")"; done; printf '%s' "${out# }"; }

case "${1:-}" in
  sh)     s=${2:-}; if [ "$s" = - ]; then s=$(cat); fi; sx "$s" ;;
  docker) shift; sx "docker $(q "$@")" ;;
  exec)   sx "docker exec $(q "$C") sh -c $(q "${2:?station.sh exec: a command}")" ;;
  state)  sx "docker ps -a --filter name=^/$(q "$C")\$ --format '{{.Names}}  {{.State}}  {{.Status}}  {{.Image}}  {{.Ports}}'" \
            | grep . || { echo "station.sh: no container named $C on the station host"; exit 1; } ;;
  logs)   sx "docker logs --tail $(q "${2:-100}") $(q "$C") 2>&1" ;;
  *) sed -n 2,29p "$0"; exit 2 ;;
esac
