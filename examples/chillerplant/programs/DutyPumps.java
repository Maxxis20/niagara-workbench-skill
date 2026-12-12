  // DutyPumps: duty / standby of the two secondary pumps. Changeover on a fault of the duty pump (its lockOut,
  // or speed > lowSpeed with dp < lowFrac x set value for lowTime s): the standby starts at once, the low-dp fault
  // is latched (coFault: "pump fault with standby running") until reset. Weekly changeover on evChg while the
  // plant runs: the standby starts, the duty stops `overlap` s after the standby runs; if the standby does not
  // run within chgTimeout s: chgFailed (latched), the duty stays. Plant off at that time: duty swaps directly.
  // dutySel 1 / 2 fixes the duty (while that pump is available).
  int duty, cs; double tLow, tC; boolean lastChg, lastRst, dpf1, dpf2;
  void init() { duty = 1; cs = 0; tLow = 0; tC = 0; lastChg = b("chg"); lastRst = b("reset"); dpf1 = false; dpf2 = false; }
  boolean ok(int p) { return p == 1 ? b("av11") && !b("lock11") && !dpf1 : b("av12") && !b("lock12") && !dpf2; }
  boolean run(int p) { return p == 1 ? b("run11") : b("run12"); }
  void step(double dt) {
    boolean req = b("req"), rst = b("reset");
    boolean co = b("coFault"), cf = b("chgFailed");
    if (rst && !lastRst) { dpf1 = false; dpf2 = false; co = false; cf = false; }
    lastRst = rst;
    int sel = (int) Math.round(n("dutySel"));
    if ((sel == 1 || sel == 2) && ok(sel) && cs == 0) duty = sel;
    if (req && run(duty) && b("dpOk") && n("speed") > n("lowSpeed") && n("dp") < n("lowFrac") * n("dpSp")) tLow += dt; else tLow = 0;
    if (tLow >= n("lowTime")) { if (duty == 1) dpf1 = true; else dpf2 = true; tLow = 0; }
    if (!ok(duty) && ok(3 - duty)) { if (req) co = true; duty = 3 - duty; cs = 0; }
    boolean ch = b("chg");
    if (ch && !lastChg && sel == 0 && ok(3 - duty)) {
      if (req) { cs = 1; tC = 0; } else duty = 3 - duty;
    }
    lastChg = ch;
    if (cs == 1) { tC += dt; if (run(3 - duty)) { cs = 2; tC = 0; } else if (tC >= n("chgTimeout")) { cs = 0; cf = true; } }
    else if (cs == 2) { tC += dt; if (tC >= n("overlap")) { duty = 3 - duty; cs = 0; } }
    if (!req) cs = 0;
    boolean c1 = req && (duty == 1 || cs > 0), c2 = req && (duty == 2 || cs > 0);
    outB("cmd11", c1); outB("cmd12", c2);
    out("duty", duty); outB("coFault", co); outB("chgFailed", cf); outB("chgActive", cs > 0);
    outB("dpFault11", dpf1); outB("dpFault12", dpf2);
  }
