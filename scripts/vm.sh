#!/usr/bin/env bash
# vm.sh - reach the Windows machine that runs Niagara Workbench. Three transports (scripts/config.sh):
#   local    the scripts run on that Windows machine itself, in Git Bash: PowerShell is started directly
#   ssh      the machine is reached with OpenSSH (key login, PowerShell as the remote shell, an administrator)
#   proxmox  the machine is a Windows VM on a Proxmox host, reached through the qemu guest agent (no password, no RDP)
#
#   vm.sh ps  '<powershell>' | - [s]  run PowerShell, no desktop needed (proxmox: as SYSTEM). '-' = script on stdin
#   vm.sh ui  '<powershell>' | - [s]  run in the logged-on user's desktop session, wait up to s seconds (120)
#   vm.sh pipe <s> '<powershell>'     run PowerShell with this command's stdin as its stdin (passwords travel this way)
#   vm.sh stopui                      end a ui script that hangs (after BUSY), in the middle of its work
#   vm.sh secret [n]                  type one line from stdin into the field that has the focus, n times with TAB
#                                     between (password + confirm = 2); not with the local transport
#   vm.sh put <local> <win path>      copy a file to the Workbench machine
#   vm.sh get <win path> <local>      copy a file from it
#   vm.sh shot [png]                  screenshot of the whole screen; prints the path, Read it
#   vm.sh gui 'click x y' 'keys {F5}' ...   mouse/keyboard on the desktop (see win/gui.ps1), then a screenshot path
#   vm.sh key <qemu key> ...          proxmox only: console keys, e.g. ret, esc, ctrl-alt-delete (names only:
#                                     a-z 0-9 _ -, first a-z 0-9; anything else refused, exit 2)
#
# 'ui' needs a user logged on at the screen. One ui command at a time.
# Every remote call prints a marker of its own first and the answer is used only when it carries that marker: a late
# answer of an earlier call that ran out of time is dropped (exit 3), never taken for this call's output.
# ps, ui and pipe also carry a start token of their own: a request the guest agent repeats after it has started the
# command is refused there (exit 126), so one call never runs its command twice. put compares a SHA-256 of the copy, get its size.
# Exit codes of the transport: 3 answer dropped (not this call's), 123 no answer from the guest agent for a minute
# (the command MAY HAVE STARTED: look before sending it again), 124 out of time (still runs there), 125 the start token
# or the script file could not be written, BUSY, or the script did not start (nothing ran), 126 a repeat refused. A
# script of your own can exit with the same numbers: go by the message, not by the code alone. The transport's own
# messages start with 'vm.sh:' on stderr; ALREADY STARTED (126), BUSY and the token or file failure (125) come from the
# Windows side, on stdout.
# Over ssh (NIA_TRANSPORT=ssh), not as on Proxmox: an ssh failure (exit 255, e.g. no connection) comes back as 255 and
# cannot be told apart from a command that may have run: look before sending it again. 'shot' is itself a ui call
# there: while a ui script runs it refuses with BUSY (exit 125, the text on stderr), and it cannot show what hangs.
# Proxmox transport only: a 'pipe' script that does not parse (or starts with 'using' or '#requires') prints nothing,
# not even the marker: NOT STARTED, exit 125 (it never ran); over ssh it ends with PowerShell's exit code and its
# error text. 'ps' and 'ui' run the script from a file, so they are not affected.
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
    stopui) echo "vm.sh stopui: not with the local transport (ui runs in this shell: interrupt it)" >&2; exit 2 ;;
    secret) echo "vm.sh secret: not with the local transport (type it yourself, or use the ssh / proxmox transport)" >&2; exit 2 ;;
    *) sed -n 2,19p "$0"; exit 2 ;;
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
    # PowerShell writes its own errors (a parse error) as CLIXML when nobody watches: keep their text, readable
    python3 -c '
import sys, re, html
raw = open(sys.argv[1], encoding="utf-8", errors="replace").read()
e = "\n".join(l for l in raw.splitlines() if not l.startswith(("#< CLIXML", "<Objs")))
e += "".join(html.unescape(x).replace("_x000D__x000A_", "\n") for x in re.findall(r"<S S=.Error.>(.*?)</S>", raw, re.S))
if e.strip(): sys.stderr.write(e.rstrip() + "\n")' "$err" || true; rm -f "$err"
    [ "$rc" = 142 ] && { echo "vm.sh: no answer from the Workbench machine within $((t + 20)) s" >&2; return 124; }
    return "$rc"
  }
else
  : "${NIAVM_NODE_IP:?set NIAVM_NODE_IP (and NIAVM_NODE, NIAVM_ID, NIAVM_USER) in $NIA_HOME/config, see scripts/config.sh}"
  NODE=${NIAVM_NODE:?NIAVM_NODE: name of the Proxmox node}; VMID=${NIAVM_ID:?NIAVM_ID: number of the VM}; IP=$NIAVM_NODE_IP
  # these reach the Proxmox host: the id and node name inside its root shell, the address as ssh's argument
  [[ $VMID =~ ^[0-9]+$ ]] || { echo "vm.sh: NIAVM_ID must be a number, not '$VMID'" >&2; exit 2; }
  [[ $NODE =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]] || { echo "vm.sh: NIAVM_NODE must be a node name (A-Z a-z 0-9 . -), not '$NODE'" >&2; exit 2; }
  [[ $IP =~ ^[A-Za-z0-9][A-Za-z0-9.:-]*$ ]] || { echo "vm.sh: NIAVM_NODE_IP must be an address or host name, not '$IP'" >&2; exit 2; }
  SSH=(ssh -o BatchMode=yes -o ControlMaster=auto -o "ControlPath=/tmp/niavm-%r@%h" -o ControlPersist=120 "root@$IP")   # one connection, reused
  PENDING=${TMPDIR:-/tmp}/niavm-$VMID.pending          # guest pids of calls that ran out of time, still running there

  # collect the status of earlier calls that ran out of time: the guest agent keeps a finished command's output until
  # it is fetched once. Fetched here and thrown away; a pid that is still running stays on the list.
  drain() {
    [ -s "$PENDING" ] || return 0
    local pids keep="" line p
    pids=$(grep -E '^[0-9]+$' "$PENDING" | tr '\n' ' ')   # numbers only: the list goes into the host's shell
    [ -n "$pids" ] || { : > "$PENDING"; return 0; }
    while IFS= read -r line; do
      p=${line%% *}
      case "$line" in *'"exited" : 0'*|*'"exited":0'*) keep="$keep$p"$'\n'
        echo "vm.sh: an earlier call (guest pid $p) is still running in the VM" >&2 ;; esac
    done < <("${SSH[@]}" "for p in $pids; do printf '%s ' \$p; qm guest exec-status $VMID \$p 2>&1 | tr -d '\n'; echo; done" 2>/dev/null || true)
    printf '%s' "$keep" > "$PENDING"
  }

  # guest exec with stdin, prints stdout, stderr to stderr, returns the guest exit code
  gxraw() { # gxraw <timeout> <command...>   (stdin is passed to the command)
    local t=$1 in out err try; shift
    # the last line of defence before the host's root shell: a whole number, and the command an encoded PowerShell
    [[ $t =~ ^[0-9]+$ ]] || { echo "vm.sh: a time in whole seconds, not '$t'" >&2; exit 2; }
    [[ "$*" =~ ^powershell\ -NoProfile\ -NonInteractive\ -ExecutionPolicy\ Bypass\ -EncodedCommand\ [A-Za-z0-9+/=]+$ ]] \
      || { echo "vm.sh: only an encoded PowerShell goes to the guest agent" >&2; exit 2; }
    in=$(cat); err=$(mktemp)
    drain
    # "guest agent is not running" usually means the command was not given, but under load the agent can also go quiet
    # after it has started it, at once or after a while. Asking again is safe only because of the start token (guard):
    # a command with side effects that already started refuses the second request; a read or a put piece is repeatable.
    for try in 1 2 3 4 5 6; do
      out=$(printf '%s' "$in" | "${SSH[@]}" "qm guest exec $VMID --pass-stdin 1 --timeout $t -- $*" 2>"$err") && break
      grep -q "guest agent is not running" "$err" || break
      [ $try = 6 ] || sleep 10
    done
    # quiet through every try: the first request may have started the command. Neither case can be told from here.
    if [ -z "$out" ] && grep -q "guest agent is not running" "$err"; then
      echo "vm.sh: MAY HAVE STARTED: the guest agent did not answer for a minute (the VM is off, starting or hung, or the agent went quiet after it started the command). Look at the machine before sending it again: a new call has a new start token and would run it a second time" >&2
      rm -f "$err"; return 123; fi
    if [ -z "$out" ] && [ -s "$err" ]; then
      echo "vm.sh: guest exec failed: $(head -1 "$err")" >&2   # also a connection lost in the middle of the command
      echo "vm.sh: the command may have run; look before sending it again" >&2; rm -f "$err"; return 1; fi
    grep -v -e "guest agent is not running" -e "timeout reached, returning pid" "$err" >&2 || true; rm -f "$err"
    printf '%s' "$out" | python3 -c '
import sys, json
try: d = json.load(sys.stdin)
except ValueError: sys.exit("vm.sh: the answer of the guest agent is not readable: the command may have run; look before sending it again")
if not d.get("exited") and "exitcode" not in d and "pid" in d:   # ran out of time: it goes on in the guest
    with open(sys.argv[1], "a") as f: f.write("%d\n" % d["pid"])
    sys.stderr.write("vm.sh: no answer within %s s; it goes on in the VM as pid %d, its output will be dropped\n" % (sys.argv[2], d["pid"]))
    sys.exit(124)
import re, html
raw = d.get("err-data", "")
e = "\n".join(l for l in raw.splitlines() if not l.startswith(("#< CLIXML", "<Objs")))
# PowerShell writes its own errors (a parse error) as CLIXML: keep their text, readable
e += "".join(html.unescape(x).replace("_x000D__x000A_", "\n") for x in re.findall(r"<S S=.Error.>(.*?)</S>", raw))
# every call prints its marker first: no output at all means it never began; unless the agent dropped the output
if not d.get("out-data") and d.get("exitcode") and not (d.get("out-truncated") or d.get("err-truncated")):
    sys.stderr.write("vm.sh: NOT STARTED: no output at all, not even the marker: the script does not parse (or begins with "
                     "using / #requires), or PowerShell did not start\n" + (e.strip() + "\n" if e.strip() else ""))
    sys.exit(125)
sys.stdout.write(d.get("out-data", "").replace("\r\n", "\n"))
if e.strip(): sys.stderr.write(e.rstrip() + "\n")
if d.get("out-truncated") or d.get("err-truncated"): sys.stderr.write("vm.sh: OUTPUT TRUNCATED by the guest agent\n")
sys.exit(d.get("exitcode", 1))' "$PENDING" "$t"
  }
fi

# The start token, one per call: the first request creates the file, a repeat of the same request finds it and stops.
guard() { cat <<PS
\$t='$WORK\\run\\tok-$(date +%s)-$$-$RANDOM$RANDOM'; New-Item -ItemType Directory -Force (Split-Path \$t) | Out-Null
try { [IO.File]::Open(\$t,'CreateNew').Close() } catch { if(Test-Path \$t){ 'ALREADY STARTED: the guest agent lost contact after the start; this command was not run twice, its output is lost'; exit 126 }; 'the token file could not be written, nothing was run: ' + \$_.Exception.Message; exit 125 }
Get-ChildItem (Split-Path \$t) -Filter 'tok-*' | ? { \$_.LastWriteTime -lt (Get-Date).AddDays(-1) } | Remove-Item -Force -ErrorAction SilentlyContinue
PS
}
enc() { printf '%s' "$1" | iconv -f utf-8 -t utf-16le | base64 | tr -d '\n'; }
pse() { echo "powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand $(enc "$1")"; }

# call <timeout> '<powershell>': run it there (stdin goes to it), print its stdout, return its exit code; but only an
# answer that starts with this call's own marker line counts. Anything else is dropped with exit 3.
call() {
  local t=$1 m res rc=0 first
  case "$t" in *[!0-9]*|'') echo "vm.sh: a time in whole seconds, not '$t'" >&2; exit 2;; esac   # goes into the host's shell
  m="MARK-$(date +%s)-$$-$RANDOM$RANDOM"
  res=$(mktemp)
  gxraw "$t" "$(pse "[Console]::Out.WriteLine('$m'); $2")" > "$res" || rc=$?
  first=$(head -n 1 "$res"); first=${first#$'\xef\xbb\xbf'}   # a byte-order mark before the marker is not an answer of its own
  if [ "$first" = "$m" ]; then tail -n +2 "$res"; rm -f "$res"; return "$rc"; fi
  if grep -q '^MARK-' "$res"; then
    echo "vm.sh: the answer belongs to another call ($(grep -m1 '^MARK-' "$res"), this one is $m): dropped; look, then ask again" >&2
    rc=3
  elif [ -s "$res" ] || [ "$rc" = 0 ]; then
    echo "vm.sh: the answer does not carry this call's marker: dropped (an answer of another command)" >&2; rc=3
  fi
  rm -f "$res"; return "$rc"
}

put() { # put <local> <win path>: base64 over stdin in 700 kB pieces
  local src=$1 dst=$2 part tmp off=0 want have
  tmp=$(mktemp -d); split -b 700000 "$src" "$tmp/p."   # the guest agent takes 1 MiB of input per call: 700 kB is 933 kB as base64
  for part in "$tmp"/p.*; do   # each piece goes to its own offset and none cuts the file: a repeated or late piece does no harm
    [ -e "$part" ] || continue                         # an empty file has no pieces
    base64 < "$part" | tr -d '\n' | call 120 "\$d=[Convert]::FromBase64String([Console]::In.ReadToEnd()); New-Item -ItemType Directory -Force (Split-Path '$dst') | Out-Null; \$f=[IO.File]::Open('$dst','OpenOrCreate'); \$null=\$f.Seek($off,'Begin'); \$f.Write(\$d,0,\$d.Length); \$f.Close()" \
      || { rm -rf "$tmp"; echo "vm.sh put: $dst is not complete (a piece failed)" >&2; return 1; }   # also where set -e is off
    off=$((off + $(wc -c < "$part")))
  done
  rm -rf "$tmp"
  # what an older, longer file left behind is cut off; then the content is compared: the size alone would hide a
  # missing piece (zeros fill it)
  want=$(shasum -a 256 "$src" | cut -c1-64)
  have=$(: | call 120 "New-Item -ItemType Directory -Force (Split-Path '$dst') | Out-Null; \$f=[IO.File]::Open('$dst','OpenOrCreate'); \$f.SetLength($off); \$f.Close(); (Get-FileHash -LiteralPath '$dst' -Algorithm SHA256).Hash.ToLower()" | tr -d '\r\n ') || true
  [ "$want" = "$have" ] || { echo "vm.sh put: $dst differs from $src after the copy" >&2; return 1; }
}
get() { # get <win path> <local>: base64 in 240 kB pieces
  local src=$1 dst=$2 off=0 n=240000 len have rc=0   # small pieces: the guest agent drops larger outputs
  # -ErrorAction Stop: without it the length of a missing file is that of nothing, 0 (an empty copy, exit 0)
  len=$(: | call 60 "(Get-Item -LiteralPath '$src' -ErrorAction Stop).Length" | tr -d '\r\n ') || rc=$?
  case "$rc,$len" in 0,|0,*[!0-9]*) echo "vm.sh get: no such file there: $src" >&2; return 1;;
                     [!0]*) echo "vm.sh get: cannot read $src there (no such file, or no answer: exit $rc)" >&2; return "$rc";; esac
  : > "$dst"
  while [ "$off" -lt "$len" ]; do
    : | call 120 "\$f=[IO.File]::OpenRead('$src'); \$null=\$f.Seek($off,'Begin'); \$b=New-Object byte[] $n; \$r=\$f.Read(\$b,0,$n); \$f.Close(); [Convert]::ToBase64String(\$b,0,\$r)" | base64 -d >> "$dst"
    off=$((off + n))
  done
  have=$(wc -c < "$dst" | tr -d ' ')
  [ "$have" = "$len" ] || { echo "vm.sh get: $dst has $have bytes, expected $len" >&2; return 1; }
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
       # a script file of its own per call, named after the start token: with one shared file two calls at a time could
       # run one script twice and the other never. A file that cannot be written runs nothing (not the one before it).
       # shellcheck disable=SC2016  # PowerShell text
       printf '%s' "$s" | base64 | tr -d '\n' | call "${3:-120}" "$(guard)"$'\n''$f="$t.ps1"; try { [IO.File]::WriteAllText($f, [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd())), (New-Object Text.UTF8Encoding $true)) } catch { "the script file could not be written, nothing was run: " + $_.Exception.Message; exit 125 }
try { & $f; $rc=$LASTEXITCODE } finally { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue }; exit $rc' ;;
  ui)  case "${3:-120}" in *[!0-9]*|'') echo "vm.sh: a time in whole seconds, not '$3'" >&2; exit 2;; esac   # arithmetic, PowerShell
       s=$(script "${2:-}")                        # the script travels on stdin of the same guest call that runs it
       # as the user without elevation (the user's mapped drives and stored share logins are there); NIA_UI_ELEVATED=1: elevated
       if [ "${NIA_UI_ELEVATED:-0}" = 1 ]; then lvl=Highest task=nia-agent-ui-high; else lvl=Limited task=nia-agent-ui; fi
       # the user name as sed replacement (\ / & kept: DOMAIN\user) and inside a PowerShell '...' string (' doubled)
       q="'"; wu=$(printf '%s' "${WUSER//$q/$q$q}" | sed -e 's/[\/&]/\\&/g')
       wrap=$(sed -e "s/@USER@/$wu/" -e "s/@SECS@/${3:-120}/" -e "s/@LEVEL@/$lvl/" -e "s/@TASK@/$task/g" <<'PS'
# a fresh output file per call: a program started by the script inherits the handle of the output file and keeps it
# open for as long as it runs, so a fixed name could not be replaced
# (the script too: ui-<id>.ps1, named after the start token)
$id = (Split-Path $t -Leaf).Substring(4); $ps = "$w\ui-$id.ps1"; $out = "$w\ui-$id.out"; $done = "$w\ui-$id.done"
Get-ChildItem $w -Filter 'ui-*' | ? { $_.LastWriteTime -lt (Get-Date).AddHours(-6) } | Remove-Item -Force -ErrorAction SilentlyContinue
# one ui script at a time, plain or elevated: both use the same run\ui.cmd, and none of its files is touched while one
# runs. The lock file covers the time between this check and the start; Windows frees it when this process ends
$lock = $null; try { $lock = [IO.File]::Open("$w\ui.lock",'OpenOrCreate','ReadWrite','None') } catch [IO.IOException] { } catch { 'the lock file could not be opened, nothing was run: ' + $_.Exception.Message; exit 125 }
if(-not $lock -or (Get-ScheduledTask -TaskName 'nia-agent-ui*' -ErrorAction SilentlyContinue | ? State -eq 'Running')){ 'BUSY: the previous ui command is still running in the desktop session; nothing was started. Look with: vm.sh shot (over ssh shot is a ui call too and gets this answer). If the old one hangs, end it in the middle of its work with: vm.sh stopui'; exit 125 }
try {
[IO.File]::WriteAllText($ps, [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd())), (New-Object Text.UTF8Encoding $true))
# hidden through wscript: a visible console would take the focus and sit on top of what the script clicks
Set-Content "$w\ui.vbs" ('CreateObject("WScript.Shell").Run "cmd /c " & WScript.Arguments(0), 0, True') -Encoding ASCII -ErrorAction Stop
Set-Content "$w\ui.cmd" ('powershell -NoProfile -ExecutionPolicy Bypass -File "' + $ps + '" > "' + $out + '" 2>&1 & echo done > "' + $done + '"') -Encoding ASCII -ErrorAction Stop
} catch { 'the script files could not be written, nothing was run: ' + $_.Exception.Message; exit 125 }
# made again when missing or made for another work folder (NIA_WORK changed: the old task ran the old folder's ui.cmd)
$old = Get-ScheduledTask -TaskName '@TASK@' -ErrorAction SilentlyContinue
if(-not $old -or -not ($old.Actions[0].Arguments -like ('*"' + $w + '\ui.cmd"*'))){
  $a = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument ('//B //Nologo "' + $w + '\ui.vbs" "' + $w + '\ui.cmd"')
  $p = New-ScheduledTaskPrincipal -UserId '@USER@' -LogonType Interactive -RunLevel @LEVEL@
  Register-ScheduledTask -TaskName '@TASK@' -Action $a -Principal $p -Force | Out-Null
}
Start-ScheduledTask -TaskName '@TASK@'
$end=(Get-Date).AddSeconds(@SECS@)
while(-not (Test-Path $done) -and (Get-Date) -lt $end){ Start-Sleep -Milliseconds 150 }
if(Test-Path $out){ Get-Content $out }
if(-not (Test-Path $done)){ "TIMEOUT (still running in the desktop session; its output so far is above, the rest goes to $out)"; exit 124 }
PS
)
       printf '%s' "$s" | base64 | tr -d '\n' | call $(( ${3:-120} + 30 )) "$(guard)"$'\n'"$runw"$'\n'"$wrap" ;;
  pipe) call "$2" "$(guard)"$'\n'"$3" ;;                          # caller's stdin -> the PowerShell process
  secret) n=${2:-1}; case "$n" in *[!0-9]*|'') echo "vm.sh secret: a count" >&2; exit 2;; esac
       # the line goes on stdin into a file only SYSTEM and the desktop user can read; the desktop session types it
       # and deletes the file. Nothing of it is on a command line or in an output.
       # shellcheck disable=SC2016  # PowerShell text
       call 60 "$runw"'; $f="$w\k.tmp"; $s=[Console]::In.ReadLine(); New-Item -ItemType File -Force $f | Out-Null; & icacls $f /inheritance:r /grant:r "SYSTEM:F" "'"$WUSER"':F" | Out-Null; [IO.File]::WriteAllText($f,$s)' >/dev/null
       # shellcheck disable=SC2016
       "$0" ui 'Add-Type -A System.Windows.Forms; $f="'"$WORK"'\run\k.tmp"; $s=([IO.File]::ReadAllText($f)).TrimEnd("`r","`n"); Remove-Item -LiteralPath $f -Force
$e=$s -replace "([+^%~(){}\[\]])","{`$1}"; foreach($i in 1..'"$n"'){ if($i -gt 1){ [Windows.Forms.SendKeys]::SendWait("{TAB}"); Start-Sleep -Milliseconds 300; [Windows.Forms.SendKeys]::SendWait("^a"); Start-Sleep -Milliseconds 200 }; [Windows.Forms.SendKeys]::SendWait($e); Start-Sleep -Milliseconds 300 }
"typed $($s.Length) characters, '"$n"' time(s)"' 60 ;;
  stopui) # ends the script itself: stopping only the scheduled task frees ui but leaves the script's PowerShell running
       # (it can still click). The task then ends by itself. Programs the script started stay.
       : | call 40 "\$p = @(Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | ? { \$_.CommandLine -like '*$WORK\\run\\ui*.ps1*' }); \$p | % { Stop-Process -Id \$_.ProcessId -Force -ErrorAction SilentlyContinue }; \"ended: \$(\$p.Count)\"" ;;
  put) put "$2" "$3" ;;
  get) get "$2" "$3" ;;
  shot) out=${2:-${TMPDIR:-/tmp}/vm$VMID-$(date +%H%M%S).png}
       if [ "$NIA_TRANSPORT" = ssh ]; then        # taken inside the desktop session, then fetched
         once "$S/win/shot.ps1" "$WORK\\run\\shot.ps1"
         o=$("$0" ui "& '$WORK\\run\\shot.ps1' '$WORK\\run\\shot.png' | Out-Null" 40) || { rc=$?
           printf '%s\n' "$o" >&2; echo "vm.sh shot: no screenshot (over ssh shot is a ui call: exit $rc)" >&2; exit "$rc"; }
         get "$WORK\\run\\shot.png" "$out"
       else
         "${SSH[@]}" "pvesh create /nodes/$NODE/qemu/$VMID/monitor --command 'screendump /tmp/vm$VMID.ppm' >/dev/null && cat /tmp/vm$VMID.ppm" \
           | python3 -c 'import sys,PIL.Image as I; I.open(sys.stdin.buffer).save(sys.argv[1])' "$out"
       fi; echo "$out" ;;
  gui) shift; once "$S/win/gui.ps1" "$WORK\\run\\gui.ps1"
       args=""; for a in "$@"; do args="$args '${a//\'/\'\'}'"; done
       "$0" ui "& '$WORK\\run\\gui.ps1' $args" 90; sleep 1
       "$0" shot "${NIAVM_SHOT:-${TMPDIR:-/tmp}/vm$VMID-gui.png}" ;;
  key) [ "$NIA_TRANSPORT" = proxmox ] || { echo "vm.sh key: only with the proxmox transport" >&2; exit 2; }
       shift
       # the key names go into the Proxmox host's root shell: only names (ret, esc, ctrl-alt-delete), nothing else
       for k in "$@"; do [[ $k =~ ^[a-z0-9][a-z0-9_-]*$ ]] || { echo "vm.sh key: bad key name: '$k' (a-z 0-9 _ -, not first '-' or '_')" >&2; exit 2; }; done
       for k in "$@"; do "${SSH[@]}" "qm sendkey $VMID $k"; done ;;
  *) sed -n 2,19p "$0"; exit 2 ;;
esac
