#!/usr/bin/env bash
# test_vm_key.sh - vm.sh key takes key names only, and ps / ui / pipe a time in whole seconds only: anything else
# never reaches the Proxmox host's shell.
# No network: a stub ssh on PATH records what would have been sent. Exit 0 = pass.
D=$(cd "$(dirname "$0")" && pwd); T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
printf '#!/bin/sh\nfor a; do last=$a; done\necho "$last" >> "%s/sent"\n' "$T" > "$T/ssh"; chmod +x "$T/ssh"
export PATH="$T:$PATH" NIA_HOME="$T" NIA_TRANSPORT=proxmox NIAVM_NODE_IP=host.invalid NIAVM_NODE=node NIAVM_ID=100 NIAVM_USER=u
fail=0
"$D/vm.sh" key 'ret; touch /tmp/pwned' 2>"$T/err"; rc=$?
if [ $rc = 2 ] && grep -q 'bad key name' "$T/err" && [ ! -s "$T/sent" ]; then echo "ok   'ret; <cmd>' refused, nothing sent"
else echo "FAIL 'ret; <cmd>': exit $rc, sent: $(cat "$T/sent" 2>/dev/null)"; fail=1; fi
for bad in 'ret$(id)' 'ret`id`' 'a b' 'ret|id' 'ret&&id' 'RET' '' '-ret' '--help' '_x'; do
  : > "$T/sent"; "$D/vm.sh" key ret "$bad" 2>/dev/null; rc=$?
  if [ $rc = 2 ] && [ ! -s "$T/sent" ]; then echo "ok   '$bad' refused, nothing sent (not even the good name before it)"
  else echo "FAIL '$bad': exit $rc, sent: $(cat "$T/sent")"; fail=1; fi
done
: > "$T/sent"; "$D/vm.sh" key ret ctrl-alt-delete esc; rc=$?
if [ $rc = 0 ] && [ "$(cat "$T/sent")" = "$(printf 'qm sendkey 100 ret\nqm sendkey 100 ctrl-alt-delete\nqm sendkey 100 esc')" ]; then
  echo "ok   good names go through: $(tr '\n' ',' < "$T/sent")"; else echo "FAIL good names: exit $rc, sent: $(cat "$T/sent")"; fail=1; fi
: > "$T/sent"; NIAVM_ID='100; id' "$D/vm.sh" key ret 2>/dev/null; rc=$?
if [ $rc = 2 ] && [ ! -s "$T/sent" ]; then echo "ok   NIAVM_ID not a number refused"; else echo "FAIL NIAVM_ID: exit $rc"; fail=1; fi
for v in "ps x" "ui x" "pipe"; do
  : > "$T/sent"; set -- $v; if [ "$1" = pipe ]; then "$D/vm.sh" pipe '5; id' x </dev/null 2>/dev/null; else "$D/vm.sh" "$1" x '5; id' 2>/dev/null; fi; rc=$?
  if [ $rc = 2 ] && ! grep -q 'id' "$T/sent"; then echo "ok   $1 with time '5; id' refused, nothing sent"
  else echo "FAIL $1 time: exit $rc, sent: $(cat "$T/sent")"; fail=1; fi
done
# config values: the node name and the address
for kv in 'NIAVM_NODE=n;id' 'NIAVM_NODE=-x' 'NIAVM_NODE_IP=-oProxyCommand=id' 'NIAVM_NODE_IP=h;id'; do
  : > "$T/sent"; env "$kv" "$D/vm.sh" key ret 2>/dev/null; rc=$?
  if [ $rc = 2 ] && [ ! -s "$T/sent" ]; then echo "ok   $kv refused, nothing sent"; else echo "FAIL $kv: exit $rc"; fail=1; fi
done
# the list of earlier pids (a file under TMPDIR) goes into the host's shell: only numbers
export TMPDIR="$T"; printf '12\n1; id\n$(id)\n34\n' > "$T/niavm-100.pending"
: > "$T/sent"; "$D/vm.sh" ps '1+1' 5 >/dev/null 2>&1
if grep -q 'for p in 12 34 ;' "$T/sent" && ! grep -q 'id' "$T/sent"; then echo "ok   pending pids: numbers only reach the host ($(grep -o 'for p in [^;]*' "$T/sent" | head -1))"
else echo "FAIL pending pids: $(head -2 "$T/sent")"; fail=1; fi
# ps / pipe / put / get / shot / gui: what reaches the host is the encoded PowerShell (base64), never the caller's text
: > "$T/sent"; "$D/vm.sh" ps "'; id; '" 5 >/dev/null 2>&1; "$D/vm.sh" pipe 5 '$(id)' </dev/null >/dev/null 2>&1
"$D/vm.sh" get 'C:\x$(id).txt' "$T/g" >/dev/null 2>&1; echo x > "$T/p"; "$D/vm.sh" put "$T/p" 'C:\a;id' >/dev/null 2>&1
if [ -s "$T/sent" ] && ! grep -v -E '^(qm guest exec 100 --pass-stdin 1 --timeout [0-9]+ -- powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand [A-Za-z0-9+/=]+|for p in [0-9 ]*; do .*)$' "$T/sent" | grep -q .
then echo "ok   ps / pipe / get / put: every host command is the fixed form with an encoded script ($(wc -l < "$T/sent" | tr -d ' ') sent)"
else echo "FAIL a host command outside the fixed form:"; grep -v -E 'EncodedCommand [A-Za-z0-9+/=]+$' "$T/sent" | head -3; fail=1; fi
[ $fail = 0 ] && echo "ALL PASSED" || echo "SOME FAILED"; exit $fail
