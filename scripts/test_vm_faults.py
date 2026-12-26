#!/usr/bin/env python3
"""test_vm_faults.py - offline tests of vm.sh against nine faults found in other copies of the shared transport script
(one test per fault, r1..r9). No network: a stand-in for ssh on the PATH plays the Proxmox host and its guest agent
(`qm guest exec` answers as JSON), or the Windows machine itself (ssh transport). The PowerShell side does not run
here: where a fault lives in the PowerShell text, the test reads the text that would have been sent.

  python3 test_vm_faults.py            tests the vm.sh beside this file
  VM_SH=<path> python3 test_vm_faults.py   tests another copy
Exit 0 = all passed. Standard library only.
"""
import base64, json, os, pathlib, re, subprocess, tempfile, unittest

VM = pathlib.Path(os.environ.get("VM_SH") or pathlib.Path(__file__).resolve().parent / "vm.sh").resolve()

# STEPS: what the n-th request gets, comma separated (the last one repeats):
#   ok      a good answer with this call's marker (ANSWER; LEN for a size query, B64 for a piece)
#   quiet   "guest agent is not running" (the agent may have started the command before it went quiet)
#   vmoff   "VM n is not running"          pidgone  "PID n does not exist"
#   gone    "Configuration file ... does not exist"
#   fail    the marker, then exit code 1
#   clixml  PowerShell's parse error as CLIXML on stderr, exit code 1, no output
# MISSING=1: the file of a size query does not exist; PowerShell 3 and later answer 0 for $null.Length, exit code 0,
# unless the query stops on the error (-ErrorAction Stop): then exit code 1 and the error.
# TRANSPORT=ssh: the stand-in is the Windows machine (raw output and stderr), else the Proxmox host (JSON).
SSH = r'''#!/usr/bin/env python3
import base64, json, os, re, sys
cmd = sys.argv[-1]; sys.stdin.read(); logd = os.environ["LOGD"]
if "exec-status" in cmd: sys.exit(0)
n = len([f for f in os.listdir(logd) if f.isdigit()])
open(os.path.join(logd, str(n)), "w").write(cmd)
steps = os.environ.get("STEPS", "ok").split(","); step = steps[min(n, len(steps) - 1)]
ssh = os.environ.get("TRANSPORT") == "ssh"
def err(text, rc): sys.stderr.write(text + "\n"); sys.exit(rc)
if step == "quiet": err("QEMU guest agent is not running", 255)
if step == "vmoff": err("VM %s is not running" % os.environ["NIAVM_ID"], 2)
if step == "pidgone": err("Agent error: PID 4242 does not exist", 255)
if step == "gone": err("Configuration file 'nodes/n/qemu-server/100.conf' does not exist", 2)
clix = '#< CLIXML\r\n<Objs Version="1.1"><S S="Error">Missing closing &apos;}&apos; in statement block._x000D__x000A_</S></Objs>'
if step == "clixml":
    if ssh: sys.stderr.write(clix); sys.exit(1)
    print(json.dumps({"exited": 1, "exitcode": 1, "out-data": "", "err-data": clix})); sys.exit(0)
ps = base64.b64decode(re.search(r"-EncodedCommand (\S+)", cmd).group(1)).decode("utf-16le")
m = re.match(r"\[Console\]::Out\.WriteLine\('(MARK-[0-9-]+)'\)", ps).group(1)
out, e, rc = os.environ.get("ANSWER", "ok"), "", 0
if step == "fail": out, rc = "", 1
elif "ToBase64String" in ps: out = os.environ.get("B64", "")
elif ".Length" in ps and os.environ.get("MISSING") == "1":
    e = "Get-Item : Cannot find path 'C:\\x\\none' because it does not exist."
    out, rc = ("", 1) if "-ErrorAction Stop" in ps else ("0", 0)
elif ".Length" in ps: out = os.environ.get("LEN", "0")
if "nia-agent-ui" in ps and os.environ.get("UI_RC"): out, rc = os.environ.get("UI_ANSWER", ""), int(os.environ["UI_RC"])
if ssh:
    sys.stdout.write(m + "\r\n" + out); sys.stderr.write(e); sys.exit(rc)
print(json.dumps({"exited": 1, "exitcode": rc, "out-data": m + "\r\n" + out, "err-data": e}))
'''


def call(*args, inp="x", **env_extra):
    """run vm.sh with the stand-in; returns the result and the PowerShell text of every request sent"""
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d); (d / "bin").mkdir(); (d / "log").mkdir(); (d / "cfg").write_text("")
        for name, text in (("ssh", SSH), ("sleep", "#!/bin/bash\n")):
            (d / "bin" / name).write_text(text); (d / "bin" / name).chmod(0o755)
        env = dict(os.environ, PATH=f"{d}/bin:{os.environ['PATH']}", LOGD=str(d / "log"), TMPDIR=str(d),
                   NIA_CONFIG=str(d / "cfg"), NIA_TRANSPORT=env_extra.get("TRANSPORT", "proxmox"),
                   NIA_SSH="ssh u@192.0.2.1", NIAVM_NODE="n", NIAVM_NODE_IP="192.0.2.1", NIAVM_ID="100",
                   NIAVM_USER="u")
        env.pop("NIA_WORK", None); env.update({k: str(v) for k, v in env_extra.items()})
        r = subprocess.run([str(VM), *args], input=inp, capture_output=True, text=True, env=env)
        logs = sorted((f for f in (d / "log").iterdir() if f.name.isdigit()), key=lambda f: int(f.name))
        raw = [f.read_text() for f in logs]
        sent = [base64.b64decode(re.search(r"-EncodedCommand (\S+)", s).group(1)).decode("utf-16le") for s in raw]
        return r, sent, raw


def resolve(ps, expr):
    """the path a PowerShell expression of the sent text names, with $t, $w, $id, $f and $ps filled in"""
    v = {"t": re.search(r"\$t='([^']+)'", ps).group(1)}
    w = re.search(r"\$w='([^']+)'", ps); v["w"] = w.group(1) if w else v["t"].rsplit("\\", 1)[0]
    if "(Split-Path $t -Leaf).Substring(4)" in ps: v["id"] = v["t"].rsplit("\\", 1)[1][4:]
    elif "$id = [DateTime]::Now" in ps: v["id"] = "<time of the call>"
    sub = lambda s: re.sub(r"\$(\w+)", lambda x: v.get(x.group(1), x.group(0)), s.strip().strip('"'))
    for name in ("f", "ps"):
        a = re.search(r"\$%s ?= ?\"([^\"]+)\"" % name, ps)
        if a: v[name] = sub(a.group(1))
    return sub(expr)


def script_file(ps):
    """(the file the caller's script is written to, the file that is run) in a ps or ui request"""
    written = resolve(ps, re.search(r"WriteAllText\(([^,]+),", ps).group(1))
    run = re.search(r"& (\$f|\"\$w\\sys\.ps1\");", ps)                                 # ps: run directly
    if run: return written, resolve(ps, run.group(1))
    cmd = re.search(r"-File \"(.+?)\" >", ps).group(1)                                   # ui: ui.cmd runs it
    return written, resolve(ps, cmd.replace("' + ", "").replace(" + '", ""))


class Nine(unittest.TestCase):
    def test_r1_config_values_checked(self):
        # the VM id, node and address go into the Proxmox host's root shell (or are ssh's argument)
        for k, bad in (("NIAVM_ID", "100; id"), ("NIAVM_ID", "$(id)"), ("NIAVM_ID", "1\nid"), ("NIAVM_NODE", "n;id"),
                       ("NIAVM_NODE", "-x"), ("NIAVM_NODE_IP", "-oProxyCommand=id"), ("NIAVM_NODE_IP", "h id")):
            for args in (("ps", "1"), ("key", "ret"), ("shot",)):
                r, sent, raw = call(*args, **{k: bad})
                self.assertEqual((r.returncode, raw), (2, []), (k, bad, args, r.stderr))

    def test_r2_quiet_try_then_another_refusal(self):
        # try 1: the agent goes quiet (it may have started the command); try 2: something else. Never "nothing started"
        for second in ("vmoff", "gone", "pidgone"):
            for args in (("ps", "1"), ("pipe", "5", "x"), ("ui", "1", "5")):
                r, sent, raw = call(*args, STEPS="quiet," + second)
                self.assertEqual(len(raw), 2, (second, args, r.stderr)); self.assertNotEqual(r.returncode, 0)
                self.assertNotRegex(r.stderr, r"(?i)nothing (was|ran|was run|was started)|NOT STARTED", (second, args))
                self.assertRegex(r.stderr, r"may have run|MAY HAVE STARTED", (second, args))

    def test_r3_vm_off_or_pid_gone_is_no_refusal(self):
        # qm also says these when the VM or its agent went away while it waited for the end of the command
        for step in ("vmoff", "pidgone"):
            for args in (("ps", "1"), ("pipe", "5", "x"), ("ui", "1", "5")):
                r, sent, raw = call(*args, STEPS=step)
                self.assertEqual(len(raw), 1); self.assertNotEqual(r.returncode, 0)
                self.assertNotRegex(r.stderr, r"(?i)nothing (was|ran|was run|was started)|NOT STARTED", (step, args))
                self.assertRegex(r.stderr, r"may have run|MAY HAVE STARTED", (step, args))

    def test_r4_a_script_file_per_call(self):
        # two calls at a time must not share the file that holds the caller's script
        for args in (("ps", "1"), ("ui", "1", "5")):
            (wa, ra), (wb, rb) = (script_file(call(*args)[1][0]) for _ in range(2))
            self.assertEqual((wa, wb), (ra, rb), args)            # the file written is the file run
            self.assertNotEqual(wa, wb, args)                       # and it is the call's own

    def test_r5_unwritten_script_file_runs_nothing(self):
        # a failed write must end the call (exit 125, "nothing was run"), not go on to run the file of the call before
        for args, start in ((("ps", "1"), re.compile(r"& \$f|& \"\$w\\sys\.ps1\"")), (("ui", "1", "5"), re.compile(r"Start-ScheduledTask"))):
            ps = call(*args)[1][0]
            wr = ps.index("WriteAllText"); go = start.search(ps).start()
            tr = ps.rfind("try {", 0, wr)
            self.assertNotIn("catch", ps[tr:wr], args)              # the write is inside a try of its own
            self.assertRegex(ps[wr:go], r"catch \{[^\n]*nothing was run[^\n]*exit 125", args)
            for sc in re.findall(r"Set-Content [^\n]*", ps): self.assertIn("-ErrorAction Stop", sc, args)

    def test_r6_ui_busy_check_and_start_under_one_lock(self):
        ps = call("ui", "1", "5")[1][0]
        busy = ps.index("BUSY")
        lock = re.search(r"\[IO\.File\]::Open\(\"\$w\\ui\.lock\",'OpenOrCreate','ReadWrite','None'\)", ps)
        self.assertTrue(lock, "no lock file opened without sharing")
        self.assertLess(lock.start(), busy)                        # taken before the check, held to the end
        self.assertIn("-not $lock -or", ps[lock.end():busy + 200])
        for w in ("WriteAllText", "Set-Content \"$w\\ui.cmd\"", "Set-Content \"$w\\ui.vbs\"", "Start-ScheduledTask"):
            self.assertLess(busy, ps.index(w), w)                  # nothing of a running ui script is touched
        stop = call("stopui", ANSWER="ended: 0")[1][0]
        self.assertIn("-like '*C:\\agentwork\\niagara\\run\\ui*.ps1*'", stop)   # matches ui-<id>.ps1

    def test_ui_task_follows_the_work_folder(self):
        # with NIA_WORK changed (e.g. to a network share), the task made for the old folder kept running the old ui.cmd
        # and every ui call timed out; the task is made again when its action names another folder
        ps = call("ui", "1", "5", NIA_WORK="\\\\fs\\share\\w")[1][0]
        reg = ps.index("Register-ScheduledTask")
        self.assertIn("-not $old -or -not ($old.Actions[0].Arguments -like", ps[:reg])
        self.assertIn("$w + '\\ui.cmd", ps[:reg])
        self.assertIn("$w='\\\\fs\\share\\w\\run'", ps)

    def test_s1_ssh_shot_says_busy(self):
        # over ssh shot is a ui call: a BUSY answer must reach the caller (it went to /dev/null, exit 125 silent)
        import hashlib                                   # shot.ps1 counts as sent already (vm.sh's once)
        h = hashlib.sha1((VM.parent / "win" / "shot.ps1").read_bytes()).hexdigest()[:16]
        m = pathlib.Path(f"/tmp/niavm-ssh-shot.ps1-{h}"); m.touch()   # over ssh vm.sh names it "ssh"
        r, sent, _ = call("shot", TRANSPORT="ssh", NIA_TRANSPORT="ssh", UI_RC="125",
                          UI_ANSWER="BUSY: the previous ui command is still running")
        m.unlink()
        self.assertEqual(r.returncode, 125)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("BUSY", r.stderr)
        self.assertIn("vm.sh shot: no screenshot", r.stderr)

    def test_s2_domain_user_kept(self):
        for user, want in (("DOM\\max", "-UserId 'DOM\\max'"), (".\\max", "-UserId '.\\max'"),
                           ("a/b&c", "-UserId 'a/b&c'"), ("o'neil", "-UserId 'o''neil'")):
            ps = call("ui", "1", "5", NIAVM_USER=user)[1][0]
            self.assertIn(want, ps, user)

    def test_r7_get_of_a_missing_file(self):
        with tempfile.TemporaryDirectory() as d:
            dst = pathlib.Path(d) / "f"
            r, sent, raw = call("get", r"C:\x\none", str(dst), MISSING=1)
            self.assertNotEqual(r.returncode, 0, r.stderr); self.assertFalse(dst.exists(), "an empty copy was made")
            self.assertIn("Cannot find path", r.stderr); self.assertEqual(len(raw), 1)
            r = call("get", r"C:\x\f", str(dst), LEN=5, B64=base64.b64encode(b"hello").decode())[0]
            self.assertEqual((r.returncode, dst.read_bytes()), (0, b"hello"), r.stderr)    # a file that is there

    def test_r8_get_stops_at_a_failed_piece(self):
        with tempfile.TemporaryDirectory() as d:
            dst = pathlib.Path(d) / "f"
            # size, piece 1, piece 2 fails: no piece 3 is asked for, and the exit code is not 0
            r, sent, raw = call("get", r"C:\x\f", str(dst), LEN=600000, B64=base64.b64encode(b"a" * 240000).decode(), STEPS="ok,ok,fail,ok")
            self.assertNotEqual(r.returncode, 0, r.stderr); self.assertEqual(len(raw), 3, r.stderr)

    def test_r9_powershell_error_text_kept(self):
        # a script that does not parse: PowerShell's own words, out of the CLIXML, over both transports
        for tr in ("proxmox", "ssh"):
            r, sent, raw = call("pipe", "5", "if(1){ ", STEPS="clixml", TRANSPORT=tr)
            self.assertNotEqual(r.returncode, 0, tr); self.assertEqual(r.stdout, "", tr)
            self.assertIn("Missing closing '}' in statement block.", r.stderr, tr)
            self.assertNotIn("<Objs", r.stderr, tr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
