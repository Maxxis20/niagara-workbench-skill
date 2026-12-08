#!/usr/bin/env bash
# vm.sh - reach the Windows machine that runs Niagara Workbench. Three transports (scripts/config.sh):
#   local    the scripts run on that Windows machine itself, in Git Bash: PowerShell is started directly
#   ssh      the machine is reached with OpenSSH (key login, PowerShell as the remote shell, an administrator)
#   proxmox  the machine is a Windows VM on a Proxmox host, reached through the qemu guest agent (no password, no RDP)
#
#   vm.sh ps  '<powershell>' | - [s]  run PowerShell, no desktop needed (proxmox: as SYSTEM). '-' = script on stdin
#   vm.sh ui  '<powershell>' | - [s]  run in the logged-on user's desktop session, wait up to s seconds (120)
#   vm.sh pipe <s> '<powershell>'     run PowerShell with this command's stdin as its stdin (passwords travel this way)
#   vm.sh secret [n]                  type one line from stdin into the field that has the focus, n times with TAB
#                                     between (password + confirm = 2); not with the local transport
#   vm.sh put <local> <win path>      copy a file to the Workbench machine
#   vm.sh get <win path> <local>      copy a file from it
#   vm.sh shot [png]                  screenshot of the whole screen; prints the path, Read it
#   vm.sh gui 'click x y' 'keys {F5}' ...   mouse/keyboard on the desktop (see win/gui.ps1), then a screenshot path
#   vm.sh key <qemu key> ...          proxmox only: console keys, e.g. ret, esc, ctrl-alt-delete
#
# 'ui' needs a user logged on at the screen. One ui command at a time.
# Every remote call prints a marker of its own first and the answer is used only when it carries that marker: a late
# answer of an earlier call that ran out of time is dropped (exit 3), never taken for this call's output.
set -euo pipefail
S=$(cd "$(dirname "$0")" && pwd); . "$S/config.sh"
WORK=$NIA_WORK

if [ "$NIA_TRANSPORT" = local ]; then            # ---- on the Workbench machine itself -----------------------------
  w() { cygpath -w "$1" 2>/dev/null || printf '%s\n' "$1"; }
  u() { cygpath -u "$1" 2>/dev/null || printf '%s\n' "$1"; }
  script() { local s=${1:-}; [ "$s" = - ] && s=$(cat); printf '%s' "$s"; }
  runps() { local t rc; t=$(mktemp); mv "$t" "$t.ps1"; printf '\xef\xbb\xbftry { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}\n%s\n' "$1" > "$t.ps1"   # with BOM: read as UTF-8
            powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(w "$t.ps1")" </dev/null | tr -d '\r'; rc=${PIPESTATUS[0]}; rm -f "$t.ps1"; return "$rc"; }
  case "${1:-}" in
    ps|ui) runps "$(script "${2:-}")" ;;
    pipe)  powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand "$(printf '%s' "$3" | iconv -f utf-8 -t utf-16le | base64 | tr -d '\n')" | tr -d '\r' ;;
    put)   mkdir -p "$(dirname "$(u "$3")")"; cp "$2" "$(u "$3")" ;;
    get)   cp "$(u "$2")" "$3" ;;
    shot)  out=${2:-${TMPDIR:-/tmp}/nia-$(date +%H%M%S).png}
           powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(w "$S/win/shot.ps1")" "$(w "$out")" </dev/null >/dev/null; echo "$out" ;;
    gui)   shift; powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(w "$S/win/gui.ps1")" "$@" </dev/null | tr -d '\r'; sleep 1
           "$0" shot "${NIAVM_SHOT:-${TMPDIR:-/tmp}/nia-gui.png}" ;;
    key)   echo "vm.sh key: only with the proxmox transport" >&2; exit 2 ;;
    secret) echo "vm.sh secret: not with the local transport (type it yourself, or use the ssh / proxmox transport)" >&2; exit 2 ;;
    *) sed -n 2,18p "$0"; exit 2 ;;
  esac
  exit
fi

# ---- another machine: over ssh, or a Windows VM on a Proxmox host through the guest agent -----------------------------
WUSER=${NIAVM_USER:?NIAVM_USER: Windows user at the screen}
if [ "$NIA_TRANSPORT" = ssh ]; then
  : "${NIA_SSH:?NIA_SSH: the ssh command that reaches the machine, e.g. \"ssh -i ~/.ssh/key admin@host\" (in $NIA_HOME/config)}"
  VMID=ssh
  # run a command line there with this call's stdin, print its stdout, return its exit code
  gxraw() { # gxraw <timeout> <command...>
    local t=$1 err rc; shift; err=$(mktemp)
    # shellcheck disable=SC2086  # NIA_SSH is a command line: split on purpose
    perl -e 'alarm shift; exec @ARGV' $((t + 20)) $NIA_SSH "$*" 2>"$err" | tr -d '\r'; rc=${PIPESTATUS[0]}
    grep -v -e '^#< CLIXML' -e '^<Objs' "$err" >&2 || true; rm -f "$err"
    [ "$rc" = 142 ] && { echo "vm.sh: no answer from the Workbench machine within $((t + 20)) s" >&2; return 124; }
    return "$rc"
  }
else
  : "${NIAVM_NODE_IP:?set NIAVM_NODE_IP (and NIAVM_NODE, NIAVM_ID, NIAVM_USER) in $NIA_HOME/config, see scripts/config.sh}"
  NODE=${NIAVM_NODE:?NIAVM_NODE: name of the Proxmox node}; VMID=${NIAVM_ID:?NIAVM_ID: number of the VM}; IP=$NIAVM_NODE_IP
  SSH=(ssh -o BatchMode=yes -o ControlMaster=auto -o "ControlPath=/tmp/niavm-%r@%h" -o ControlPersist=120 "root@$IP")   # one connection, reused
  PENDING=${TMPDIR:-/tmp}/niavm-$VMID.pending          # guest pids of calls that ran out of time, still running there

  # collect the status of earlier calls that ran out of time: the guest agent keeps a finished command's output until
  # it is fetched once. Fetched here and thrown away; a pid that is still running stays on the list.
  drain() {
    [ -s "$PENDING" ] || return 0
    local pids keep="" line p
    pids=$(tr '\n' ' ' < "$PENDING")
    while IFS= read -r line; do
      p=${line%% *}
      case "$line" in *'"exited" : 0'*|*'"exited":0'*) keep="$keep$p"$'\n'
        echo "vm.sh: an earlier call (guest pid $p) is still running in the VM" >&2 ;; esac
    done < <("${SSH[@]}" "for p in $pids; do printf '%s ' \$p; qm guest exec-status $VMID \$p 2>&1 | tr -d '\n'; echo; done" 2>/dev/null || true)
    printf '%s' "$keep" > "$PENDING"
  }

  # guest exec with stdin, prints stdout, stderr to stderr, returns the guest exit code
  gxraw() { # gxraw <timeout> <command...>   (stdin is passed to the command)
    local t=$1 in out err try; shift; in=$(cat); err=$(mktemp)
    drain
    local t0
    for try in 1 2 3 4 5 6; do          # a guest agent that is not running was not given the command: asking again is safe,
      t0=$(date +%s)                    # but only when the refusal came at once. The same message after a long wait
      out=$(printf '%s' "$in" | "${SSH[@]}" "qm guest exec $VMID --pass-stdin 1 --timeout $t -- $*" 2>"$err") && break
      grep -q "guest agent is not running" "$err" || break
      if [ $(( $(date +%s) - t0 )) -gt 20 ]; then   # means the command was given and its answer was lost: never send twice
        echo "vm.sh: the guest agent stopped answering after the command was given: it may still run in the VM; look before asking again" >&2
        rm -f "$err"; return 124
      fi
      [ $try = 6 ] || sleep 10
    done
    if [ -z "$out" ] && [ -s "$err" ] && ! grep -q "guest agent is not running" "$err"; then
      echo "vm.sh: guest exec failed: $(head -1 "$err")" >&2; rm -f "$err"; return 1; fi
    grep -v -e "guest agent is not running" -e "timeout reached, returning pid" "$err" >&2 || true; rm -f "$err"
    printf '%s' "$out" | python3 -c '
import sys, json
try: d = json.load(sys.stdin)
except ValueError: sys.exit("vm.sh: the Workbench machine does not answer (guest agent not running for a minute: the VM is off, starting or hung)")
if "exited" not in d and "pid" in d:               # ran out of time: the command goes on in the guest
    with open(sys.argv[1], "a") as f: f.write("%d\n" % d["pid"])
    sys.stderr.write("vm.sh: no answer within %s s; it goes on in the VM as pid %d, its output will be dropped\n" % (sys.argv[2], d["pid"]))
    sys.exit(124)
sys.stdout.write(d.get("out-data", "").replace("\r\n", "\n"))
e = "\n".join(l for l in d.get("err-data", "").splitlines() if not l.startswith(("#< CLIXML", "<Objs")))
if e.strip(): sys.stderr.write(e + "\n")
if d.get("out-truncated") or d.get("err-truncated"): sys.stderr.write("vm.sh: OUTPUT TRUNCATED by the guest agent\n")
sys.exit(d.get("exitcode", 1))' "$PENDING" "$t"
  }
fi

enc() { printf '%s' "$1" | iconv -f utf-8 -t utf-16le | base64 | tr -d '\n'; }
pse() { echo "powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand $(enc "$1")"; }

# call <timeout> '<powershell>': run it there (stdin goes to it), print its stdout, return its exit code; but only an
# answer that starts with this call's own marker line counts. Anything else is dropped with exit 3.
call() {
  local t=$1 m res rc=0 first
  m="MARK-$(date +%s)-$$-$RANDOM$RANDOM"
  res=$(mktemp)
  gxraw "$t" "$(pse "[Console]::Out.WriteLine('$m'); $2")" > "$res" || rc=$?
  first=$(head -n 1 "$res")
  if [ "$first" = "$m" ]; then tail -n +2 "$res"; rm -f "$res"; return "$rc"; fi
  if grep -q '^MARK-' "$res"; then
    echo "vm.sh: the answer belongs to another call ($(grep -m1 '^MARK-' "$res"), this one is $m): dropped; look, then ask again" >&2
    rc=3
  elif [ -s "$res" ] || [ "$rc" = 0 ]; then
    echo "vm.sh: the answer does not carry this call's marker: dropped" >&2; rc=3
  fi
  rm -f "$res"; return "$rc"
}

put() { # put <local> <win path>: base64 over stdin in 700 kB pieces
  local src=$1 dst=$2 first=1 part mode tmp
  tmp=$(mktemp -d); split -b 700000 "$src" "$tmp/p."   # the guest agent takes 1 MiB of input per call: 700 kB is 933 kB as base64
  for part in "$tmp"/p.*; do
    [ -e "$part" ] || continue
    if [ $first = 1 ]; then mode=Create; else mode=Append; fi; first=0
    base64 < "$part" | tr -d '\n' | call 120 "\$d=[Convert]::FromBase64String([Console]::In.ReadToEnd()); New-Item -ItemType Directory -Force (Split-Path '$dst') | Out-Null; \$f=[IO.File]::Open('$dst','$mode'); \$f.Write(\$d,0,\$d.Length); \$f.Close()"
  done
  if [ $first = 1 ]; then : | call 60 "New-Item -ItemType Directory -Force (Split-Path '$dst') | Out-Null; New-Item -ItemType File -Force '$dst' | Out-Null"; fi
  rm -rf "$tmp"
}
get() { # get <win path> <local>: base64 in 240 kB pieces
  local src=$1 dst=$2 off=0 n=240000 len   # small pieces: the guest agent drops larger outputs
  len=$(: | call 60 "(Get-Item -LiteralPath '$src').Length" | tr -d '\r\n ')
  case "$len" in ''|*[!0-9]*) echo "vm.sh get: no such file there: $src" >&2; return 1;; esac
  : > "$dst"
  while [ "$off" -lt "$len" ]; do
    : | call 120 "\$f=[IO.File]::OpenRead('$src'); \$null=\$f.Seek($off,'Begin'); \$b=New-Object byte[] $n; \$r=\$f.Read(\$b,0,$n); \$f.Close(); [Convert]::ToBase64String(\$b,0,\$r)" | base64 -d >> "$dst"
    off=$((off + n))
  done
}
once() { # once <local> <win path>: put, unless this exact file went up in the last hour
  local h m; h=$(shasum "$1" | cut -c1-16); m="/tmp/niavm-$VMID-$(basename "$1")-$h"
  [ -n "$(find "$m" -mmin -60 2>/dev/null)" ] && return 0
  put "$1" "$2" && touch "$m"
}
script() { local s=${1:-}; [ "$s" = - ] && s=$(cat); printf '%s' "$s"; }
runw="\$w='$WORK\\run'; New-Item -ItemType Directory -Force \$w | Out-Null"   # PowerShell: the run folder in \$w

case "${1:-}" in
  ps)  s=$(script "${2:-}")
       # shellcheck disable=SC2016  # PowerShell text
       printf '%s' "$s" | base64 | tr -d '\n' | call "${3:-120}" "$runw"'; [IO.File]::WriteAllText("$w\sys.ps1", [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd())), (New-Object Text.UTF8Encoding $true)); & "$w\sys.ps1"; exit $LASTEXITCODE' ;;
  ui)  s=$(script "${2:-}")                        # the script travels on stdin of the same guest call that runs it
       # as the user without elevation (the user's mapped drives and stored share logins are there); NIA_UI_ELEVATED=1: elevated
       if [ "${NIA_UI_ELEVATED:-0}" = 1 ]; then lvl=Highest task=nia-agent-ui-high; else lvl=Limited task=nia-agent-ui; fi
       wrap=$(sed -e "s/@USER@/$WUSER/" -e "s/@SECS@/${3:-120}/" -e "s/@LEVEL@/$lvl/" -e "s/@TASK@/$task/g" <<'PS'
# a fresh output file per call: a program started by the script inherits the handle of the output file and keeps it
# open for as long as it runs, so a fixed name could not be replaced
$id = [DateTime]::Now.ToString('HHmmssfff'); $out = "$w\ui-$id.out"; $done = "$w\ui-$id.done"
Get-ChildItem $w -Filter 'ui-*' | ? { $_.LastWriteTime -lt (Get-Date).AddHours(-6) } | Remove-Item -Force -ErrorAction SilentlyContinue
[IO.File]::WriteAllText("$w\ui.ps1", [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd())), (New-Object Text.UTF8Encoding $true))
# hidden through wscript: a visible console would take the focus and sit on top of what the script clicks
Set-Content "$w\ui.vbs" ('CreateObject("WScript.Shell").Run "cmd /c " & WScript.Arguments(0), 0, True') -Encoding ASCII
Set-Content "$w\ui.cmd" ('powershell -NoProfile -ExecutionPolicy Bypass -File "' + $w + '\ui.ps1" > "' + $out + '" 2>&1 & echo done > "' + $done + '"') -Encoding ASCII
if(-not (Get-ScheduledTask -TaskName '@TASK@' -ErrorAction SilentlyContinue)){
  $a = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument ('//B //Nologo "' + $w + '\ui.vbs" "' + $w + '\ui.cmd"')
  $p = New-ScheduledTaskPrincipal -UserId '@USER@' -LogonType Interactive -RunLevel @LEVEL@
  Register-ScheduledTask -TaskName '@TASK@' -Action $a -Principal $p -Force | Out-Null
}
if((Get-ScheduledTask -TaskName '@TASK@').State -eq 'Running'){ 'BUSY: the previous ui command is still running in the desktop session'; exit 125 }
Start-ScheduledTask -TaskName '@TASK@'
$end=(Get-Date).AddSeconds(@SECS@)
while(-not (Test-Path $done) -and (Get-Date) -lt $end){ Start-Sleep -Milliseconds 150 }
if(Test-Path $out){ Get-Content $out }
if(-not (Test-Path $done)){ "TIMEOUT (still running in the desktop session; its output so far is above, the rest goes to $out)"; exit 124 }
PS
)
       printf '%s' "$s" | base64 | tr -d '\n' | call $(( ${3:-120} + 30 )) "$runw"$'\n'"$wrap" ;;
  pipe) call "$2" "$3" ;;                          # caller's stdin -> the PowerShell process
  secret) n=${2:-1}; case "$n" in *[!0-9]*|'') echo "vm.sh secret: a count" >&2; exit 2;; esac
       # the line goes on stdin into a file only SYSTEM and the desktop user can read; the desktop session types it
       # and deletes the file. Nothing of it is on a command line or in an output.
       # shellcheck disable=SC2016  # PowerShell text
       call 60 "$runw"'; $f="$w\k.tmp"; $s=[Console]::In.ReadLine(); New-Item -ItemType File -Force $f | Out-Null; & icacls $f /inheritance:r /grant:r "SYSTEM:F" "'"$WUSER"':F" | Out-Null; [IO.File]::WriteAllText($f,$s)' >/dev/null
       # shellcheck disable=SC2016
       "$0" ui 'Add-Type -A System.Windows.Forms; $f="'"$WORK"'\run\k.tmp"; $s=([IO.File]::ReadAllText($f)).TrimEnd("`r","`n"); Remove-Item -LiteralPath $f -Force
$e=$s -replace "([+^%~(){}\[\]])","{`$1}"; foreach($i in 1..'"$n"'){ if($i -gt 1){ [Windows.Forms.SendKeys]::SendWait("{TAB}"); Start-Sleep -Milliseconds 300; [Windows.Forms.SendKeys]::SendWait("^a"); Start-Sleep -Milliseconds 200 }; [Windows.Forms.SendKeys]::SendWait($e); Start-Sleep -Milliseconds 300 }
"typed $($s.Length) characters, '"$n"' time(s)"' 60 ;;
  put) put "$2" "$3" ;;
  get) get "$2" "$3" ;;
  shot) out=${2:-${TMPDIR:-/tmp}/vm$VMID-$(date +%H%M%S).png}
       if [ "$NIA_TRANSPORT" = ssh ]; then        # taken inside the desktop session, then fetched
         once "$S/win/shot.ps1" "$WORK\\run\\shot.ps1"
         "$0" ui "& '$WORK\\run\\shot.ps1' '$WORK\\run\\shot.png' | Out-Null" 40 >/dev/null; get "$WORK\\run\\shot.png" "$out"
       else
         "${SSH[@]}" "pvesh create /nodes/$NODE/qemu/$VMID/monitor --command 'screendump /tmp/vm$VMID.ppm' >/dev/null && cat /tmp/vm$VMID.ppm" \
           | python3 -c 'import sys,PIL.Image as I; I.open(sys.stdin.buffer).save(sys.argv[1])' "$out"
       fi; echo "$out" ;;
  gui) shift; once "$S/win/gui.ps1" "$WORK\\run\\gui.ps1"
       args=""; for a in "$@"; do args="$args '${a//\'/\'\'}'"; done
       "$0" ui "& '$WORK\\run\\gui.ps1' $args" 90; sleep 1
       "$0" shot "${NIAVM_SHOT:-${TMPDIR:-/tmp}/vm$VMID-gui.png}" ;;
  key) [ "$NIA_TRANSPORT" = proxmox ] || { echo "vm.sh key: only with the proxmox transport" >&2; exit 2; }
       shift; for k in "$@"; do "${SSH[@]}" "qm sendkey $VMID $k"; done ;;
  *) sed -n 2,18p "$0"; exit 2 ;;
esac
