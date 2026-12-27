  // ---- PidTune 1.0: one relay auto-tuner (TuneCore above) bound to one kitControl:LoopPoint. The binding:
  //  - reads the loop through the LoopPoint itself (its controlledVariable, setpoint, out, loopAction, limits and
  //    tuning; property `pidOrd`), the actuator point the LoopPoint drives (`actOrd`: its out and which of its
  //    priority levels are set) and the loop's own enable (input `en`, linked from what enables the LoopPoint);
  //  - drives the output on the actuator's priority level 9 (output `drv`, linked into the actuator's in9; null
  //    while the tuner does not drive): the LoopPoint keeps level 10, an operator's override (in8) and any
  //    interlock (in1..in7) still win. No change inside the loop. A LoopPoint has no tracking input: where the
  //    loop's enable can be AND-ed with output `free`, the LoopPoint is held while the tuner drives (disableAction
  //    hold) and takes over without a jump; where not (a finished example that stays unchanged), it integrates on;
  //  - units: normalised Kp (% output per % of span) = proportionalConstant (% per engineering unit) x span / 100;
  //    Ti s = 60 / integralConstant (repeats per minute); Td s = derivativeConstant x tdUnitS (60: minutes);
  //  - Apply writes the proposal into the LoopPoint and keeps the old values, Undo (one level) puts them back. The
  //    result, the proposal, the old values and the time of the last tuning are the Program's own slots: they are in
  //    the station's config and come back after a restart.
  // Commands: the point at `cmdOrd` (a NumericWritable the pop-up sets): 1 start 2 abort / close 3 apply 4 undo
  // 11..13 rule, 21..26 Kp -/+ 0.1, Ti -/+ 10 s, Td -/+ 10 s (inside the limits); the tuner reads it and sets it back to 0. Group lock: the StringWritable at `grpOrd` holds
  // "<tag>@<seconds>" of the tuner that runs in that group, the time refreshed every 2 s while it runs or hands back. A
  // start finds a lock of another tag stale when its time is more than LOCK_STALE_S off (or it has none: written by a
  // client, or left over): it logs that, releases it and goes on. A running test still ends (16) on any other tag there.
  // The result keeps the span (pvLo, pvHi) and the direction (loopAction) the test ran with (slots rLo, rHi, rRev):
  // Apply is refused (21) when either changed since, and the pop-up shows no proposal for it. Apply checks the
  // values it will write: Kp a number > 0 and not above kpMax, Ti 0 (no integral) or at least 1 s, Td 0..tiMax. Undo
  // puts back what the controller had, also outside today's limits (it says so in its log line); it refuses only what
  // cannot be written: Kp not above 0, Ti negative or so small that 60 / Ti is infinite, Td negative.
  int rule = 1, seqOld = -1;
  boolean hbOn = false; double hbT = 0, hbSign = 0;            // the hand-back: Out0 held until the PV crosses the set value
  double seqV = 0;                                             // the steps of the last test as digits: 1234 = Check, Settle, Relay, Result
  String lastEv = "", pend = "";                              // the log lines of this tick, written once (one COV entry)
  int cmdOld = 0, mis = 0;                                     // last raw command; ticks the actuator did not follow drv
  boolean cmdStuck = false, fresh = true, lastDrive = false;   // fresh: the first tick after init (Cmd from before it ignored)
  double lastDv = 0, rDz = 0;                                  // last drive value; the relay step of the valid result
  double kLo = 0, kHi = 0; boolean kRev = false;               // span and direction of the valid result (rLo, rHi, rRev)
  String holdTxt = "";                                         // who holds the group lock, for refusal / abort 16
  static final double LOCK_STALE_S = 10.0, LOCK_REFRESH_S = 2.0;
  static final String[] STEPS = {"Idle", "Check", "Settle", "Relay", "Result", "", "", "", "", "Aborted"};
  static final String[] COND = {"waiting for Start", "loop in Auto, PV good, output room for d",
      "PV steady inside the band for the settle time", "3 cycles in a row within 10 %", "proposal ready: Apply or close",
      "", "", "", "", "see the reason; Start again or close"};

  static String reasonText(int r) {
    switch (r) {
      case 1: return "aborted by the operator";
      case 2: return "PV bad: the loop's own bad-value action rules";
      case 3: return "PV guard: PV left set value +- guard";
      case 4: return "time-out: no oscillation within TMax";
      case 5: return "loop left Auto (operator or enable)";
      case 6: return "loop interlocked or driven by something else";
      case 7: return "cycles not repeatable";
      case 8: return "loop not steady before the test";
      case 9: return "output too near its limit for the relay step";
      case 10: return "swing no wider than the hysteresis: no dead time to measure";
      case 11: return "start refused: loop not in Auto (operator or enable)";
      case 12: return "start refused: PV bad";
      case 13: return "binding lost: a component of the loop not found";
      case 14: return "start refused: output too near its limit (d < 2 %)";
      case 15: return "start refused: loop interlocked or driven by something else";
      case 16: return "another loop of the group is being tuned (start refused, or the lock taken over)";
      case 17: return "start refused: the tuner already runs";
      case 18: return "a setting not a number or out of order (limits, d, h, guard, times, tuning)";
      case 20: return "a tick of the tuner failed or its Program stopped: test ended, valve let go";
      case 19: return "PV too noisy for this guard (2 x hysteresis >= guard): nothing was moved";
      case 21: return "span or direction changed since the test: run the test again";
      default: return "";
    }
  }

  // reason 16 with the holder of the lock, when it is known
  String rText(int r) { return r == 16 && holdTxt.length() > 0 ? reasonText(16) + ": " + holdTxt : reasonText(r); }

  // the group lock "<tag>@<seconds>": its holder, and its time (NaN when it has none)
  static String lkHolder(String g) { int i = g.indexOf('@'); return i < 0 ? g : g.substring(0, i); }
  static double lkTime(String g) {
    int i = g.indexOf('@');
    if (i < 0) return Double.NaN;
    try { return Double.parseDouble(g.substring(i + 1)); } catch (Exception ex) { return Double.NaN; }
  }
  String grpPath() { String o = getString("grpOrd"); int k = o.lastIndexOf("slot:"); return k >= 0 ? o.substring(k + 5) : o; }

  // what Apply or Undo would write, checked before it is written: "" = fine, else why not (the controller unchanged)
  String wrBad(double kp, double ti, double td, double span) {
    double kpHi = fin(p("kpMax")) && p("kpMax") > 0 ? p("kpMax") : 1000.0;
    double tdHi = fin(p("tiMax")) && p("tiMax") > 0 ? p("tiMax") : 3600.0;
    double kn = kp * span / 100.0;
    if (!fin(kp) || !(kp > 0) || !fin(kn) || kn > kpHi) return "Kp " + kp + ": not above 0, or above kpMax " + kpHi + " (normalised)";
    if (!fin(ti) || (ti != 0 && !(ti >= 1.0))) return "Ti " + ti + " s: neither 0 (no integral) nor at least 1 s";
    if (!fin(td) || td < 0 || td > tdHi) return "Td " + td + " s not within 0.." + tdHi + " s";
    return "";
  }

  // what Undo would write that cannot be written at all ("" = fine); the tuner's limits do not apply to Undo (S3)
  static String undoBad(double kp, double ti, double td) {
    if (!fin(kp) || !(kp > 0)) return "Kp " + kp + " not above 0";
    if (!fin(ti) || ti < 0 || (ti > 0 && !fin(60.0 / ti))) return "Ti " + ti + " s: negative, or too small to write (60 / Ti)";
    if (!fin(td) || td < 0) return "Td " + td + " s negative";
    return "";
  }

  static String ruleText(int r) { return r == 2 ? "fast PI (Ziegler-Nichols)" : r == 3 ? "PID (Tyreus-Luyben)" : "calm PI (Tyreus-Luyben)"; }

  // G17: a slot is memory a client can write past the pins. The step chain, timers and peaks are Java fields (not
  // slots); the slots read back are the kept result (init), the kept old tuning (every tick) and the settings (okSet).
  // A kept number that is no number (NaN, infinite, or beyond +-1e9) is thrown away: the result is void, the old
  // tuning is dropped (no Undo), and the slots are written again from the tuner's own fields every tick.
  static boolean sane(double x) { return fin(x) && Math.abs(x) <= 1e9; }

  void init() {
    cKu = n("ku"); cTu = n("tu"); cAmp = n("amp"); cHz = n("hz"); cDz = n("dz"); cOut0 = n("out0");
    rDz = n("rDz");
    kLo = n("rLo"); kHi = n("rHi"); kRev = b("rRev");
    boolean keptOk = sane(cKu) && sane(cTu) && sane(cAmp) && sane(cHz) && sane(cDz) && sane(cOut0) && sane(rDz)
        && sane(kLo) && sane(kHi);
    cValid = b("valid") && keptOk && cKu > 0 && cTu > 0;
    if (!keptOk) {                                             // the kept result is no number: thrown away
      cKu = 0; cTu = 0; cAmp = 0; cHz = 0; cDz = 0; cOut0 = 0; rDz = 0; kLo = 0; kHi = 0; cValid = false;
      out("rDz", 0.0); out("rLo", 0.0); out("rHi", 0.0); outB("valid", false);
    }
    rule = (int) Math.round(n("rule"));
    if (rule < 1 || rule > 3) rule = 1;
    cStep = 0; cRunning = false; cTrkOn = false; cRefused = 0; cReason = 0;   // whatever instance: nothing runs after a start
    hbOn = false; mis = 0; lastDrive = false; fresh = true; cmdStuck = false; cmdOld = 0; pend = "";
  }

  void log(String s) {
    pend = pend.length() == 0 ? nowText() + " " + getString("tag") + " " + s : pend + " | " + s;
  }

  void flush() {
    if (pend.length() > 0) { lastEv = pend; outS("log", pend); pend = ""; }
  }

  // the Program stops (onStop) or a tick failed: let go of the valve and the group lock at once
  void halt() {
    if (cRunning || hbOn) {                                    // a test that runs ends here (20), never resumes
      cStep = 9; cReason = 20; cRunning = false; cTrkOn = false; hbOn = false;
      log("abort 20: " + reasonText(20));
      try { flush(); } catch (Exception ex) { }
      out("step", cStep); out("reason", cReason); outS("reasonText", reasonText(20)); outB("running", false);
      outS("stepLine", "9 Aborted"); outS("stepText", STEPS[9]); outS("condText", COND[9]);
    }
    outNull("drv"); outB("free", true); outB("marker", false); outB("handBack", false); outB("lock", false);
    try { grpRelease(getString("tag")); } catch (Exception ex) { }
    cTrkOn = false; hbOn = false; lastDrive = false;
  }

  void step(double dt) {
    String why = bindCheck();
    outS("bind", why.length() == 0 ? "ok" : why);
    if (why.length() > 0) {                                   // lost while running: an abort of its own (13)
      if (cRunning || hbOn) {
        cStep = 9; cReason = 13; cRunning = false; cTrkOn = false; hbOn = false;
        log("abort 13: " + reasonText(13) + " (" + why + ")");
        grpRelease(getString("tag"));
        out("step", cStep); out("reason", cReason); outS("reasonText", reasonText(13)); outB("running", false);
        outS("stepLine", "9 Aborted"); outS("stepText", STEPS[9]); outS("condText", COND[9]); outB("marker", false);
        outB("handBack", false); outB("lock", false);
      }
      if (cmdOk()) {                                          // a command now would be taken when the binding comes back
        double cD = cmdGet(); int c = (int) Math.round(cD);
        if (c != 0) { cmdClearIf(cD); log("refused 13: command " + c + " while the binding is lost"); }
      }
      grpRelease(getString("tag"));                            // a lock of ours, also one kept over a restart
      lastDrive = false; mis = 0;
      outNull("drv"); outB("free", true); flush(); return;
    }
    String tag = getString("tag");
    boolean okSpan = fin(p("pvLo")) && fin(p("pvHi")) && p("pvHi") > p("pvLo");
    double span = okSpan ? p("pvHi") - p("pvLo") : 100.0;
    boolean rev = lpReverse();
    boolean same = kLo == p("pvLo") && kHi == p("pvHi") && kRev == rev;   // the valid result's span and direction still
    double pv = lpN("controlledVariable"), sp = lpN("setpoint");
    boolean pvBad = b("pvBad") || !valid("pvBad") || !lpOk("controlledVariable") || bad(pv) || bad(sp);
    boolean enOk = b("en") && valid("en");                     // an enable of bad status counts as off
    double e = pvBad ? 0.0 : (rev ? (sp - pv) : (pv - sp)) / span * 100.0;
    double u = actOut();
    boolean man = actLevel(8);
    boolean held = false;
    for (int i = 1; i <= 7; i++) if (actLevel(i)) held = true;
    boolean okTdu = fin(p("tdUnitS")) && p("tdUnitS") >= 1.0;
    double tdu = okTdu ? p("tdUnitS") : 60.0;
    double kpL = lpD("proportionalConstant"), ki = lpD("integralConstant"), kd = lpD("derivativeConstant");
    double tiS = tiOf(ki), tdS = kd * tdu;
    // the settings a test and an edit rely on: numbers, in order (a NaN typed in Workbench or written into the
    // LoopPoint refuses the start, ends a running test and refuses an edit; the old value stays)
    double oLo = lpD("minimumOutput"), oHi = lpD("maximumOutput");
    boolean okLim = fin(p("kpMin")) && fin(p("kpMax")) && fin(p("tiMin")) && fin(p("tiMax")) && p("kpMin") > 0
        && p("kpMin") < p("kpMax") && p("tiMin") > 0 && p("tiMin") < p("tiMax");
    boolean okSet = okLim && okSpan && okTdu && fin(u) && fin(oLo) && fin(oHi) && oLo < oHi && fin(kpL) && fin(ki) && fin(kd)
        && p("d") > 0 && p("h") > 0 && p("tSet") > 0 && p("band") > 0 && p("tMax") > 0 && p("guard") > 0
        && fin(p("d")) && fin(p("h")) && fin(p("tSet")) && fin(p("band")) && fin(p("tMax")) && fin(p("guard"));

    // ---- the kept old tuning (Undo): no number -> thrown away, Undo no longer offered (G17)
    if (!(sane(n("oldKp")) && sane(n("oldTi")) && sane(n("oldTd")))) {
      if (b("hasOld")) log("old tuning kept for Undo is no number: thrown away, Undo not possible");
      out("oldKp", 0.0); out("oldTi", 0.0); out("oldTd", 0.0); outB("hasOld", false);
    }
    out("rDz", r3(rDz)); out("rLo", kLo); out("rHi", kHi); outB("rRev", kRev);   // the kept result: from its fields

    // ---- commands: one value per tick, acted on when it appears. The same value in the next tick again means the point
    // is held at a higher level than the fallback the tuner clears (an override, a link): ignored until released.
    double rawD = cmdGet(); int raw = (int) Math.round(rawD), cmd = 0;
    if (raw != 0) cmdClearIf(rawD);
    if (fresh) { if (raw != 0) log("command " + raw + " from before the start ignored"); }
    else if (raw != 0 && raw == cmdOld) {
      if (!cmdStuck) log("Cmd held at " + raw + " by a higher level than its fallback: commands ignored until released");
      cmdStuck = true;
    } else { cmd = raw; cmdStuck = false; }
    if (raw == 0) cmdStuck = false;
    cmdOld = raw; fresh = false;
    boolean start = cmd == 1, cancel = cmd == 2;
    boolean hbStop = cancel && hbOn && !cRunning;              // Abort during the hand-back: it ends; the Result stays
    if (hbStop) cancel = false;
    if (cmd >= 11 && cmd <= 13 && !cRunning) { rule = cmd - 10; log("rule " + ruleText(rule)); }
    else if (cmd >= 11 && cmd <= 13) log("rule refused: a test runs");
    else if (cmd >= 21 && cmd <= 26 && cRunning) log("edit refused: a test runs");
    else if (cmd == 3 && !(cValid && cStep == 4)) log("apply refused: no result of this test (Apply only in Result)");
    else if (cmd == 4 && !b("hasOld")) log("undo refused: nothing to undo");
    else if (cmd == 4 && cRunning) log("undo refused: a test runs");
    double sw = cValid && rDz > 0 ? cAmp * p("d") / rDz : p("guard");
    outS("ask", "output steps +- " + r1(p("d")) + " %, PV may swing about +- " + r1(sw) + " % of span");
    double now0 = cmd <= 22 ? kpL : cmd <= 24 ? tiS : tdS;
    if (cmd >= 21 && cmd <= 26 && !cRunning && (!okLim || !okSpan || !okTdu || !fin(now0) || (cmd == 23 && tiS < 0))) {
      log("edit refused: " + (!okLim ? "the tuner's limits kpMin / kpMax / tiMin / tiMax not valid" : !okSpan || !okTdu
          ? "pvLo / pvHi / tdUnitS not valid" : cmd == 23 && tiS < 0 ? "Ti is negative: set it with +10" : "the present value is not a number"));
    } else if (cmd >= 21 && cmd <= 26 && !cRunning) {        // the pop-up's edit buttons, inside the limits (> 0)
      double k2 = kpL, t2 = tiS, d2 = tdS;
      if (cmd == 21) k2 = kpL - 0.1; else if (cmd == 22) k2 = kpL + 0.1;
      else if (cmd == 23) t2 = tiS - 10.0; else if (cmd == 24) t2 = tiS > 0 ? tiS + 10.0 : 10.0;
      else if (cmd == 25) d2 = tdS - 10.0; else d2 = tdS + 10.0;
      k2 = clamp(k2, p("kpMin") * 100.0 / span, p("kpMax") * 100.0 / span);
      t2 = clamp(t2, p("tiMin"), p("tiMax"));
      d2 = clamp(d2, 0.0, p("tiMax"));
      // only the value the button changes: a loop without an integral (integralConstant 0) keeps none when Kp or
      // Td is edited, and Ti -10 on it does nothing (Ti +10 gives it one)
      if (cmd <= 22) {
        lpSetD("proportionalConstant", Math.round(k2 * 1000) / 1000.0);
        log("edit: Kp " + r3(kpL) + " -> " + r3(k2));
      } else if (cmd <= 24) {
        if (!(tiS == 0 && cmd == 23)) {
          lpSetD("integralConstant", 60.0 / t2);
          log("edit: Ti " + r1(tiS) + " -> " + r1(t2) + " s");
        }
      } else {
        lpSetD("derivativeConstant", d2 / tdu);
        log("edit: Td " + r1(tdS) + " -> " + r1(d2) + " s");
      }
      kpL = lpD("proportionalConstant"); ki = lpD("integralConstant"); kd = lpD("derivativeConstant");
      tiS = tiOf(ki); tdS = kd * tdu;
    }
    String wA = cmd == 3 && cValid && cStep == 4 ? wrBad(cPKp * 100.0 / span, cPTi > 0 ? cPTi : 0.0, cPTd, span) : "";
    String wU = cmd == 4 && b("hasOld") ? undoBad(n("oldKp"), n("oldTi"), n("oldTd")) : "";
    String wUlim = cmd == 4 && b("hasOld") && wU.length() == 0 ? wrBad(n("oldKp"), n("oldTi"), n("oldTd"), span) : "";
    if (cmd == 3 && cValid && cStep == 4 && hbOn) {
      log("apply refused: wait until the hand-back ends (a few s)");
    } else if (cmd == 3 && cValid && cStep == 4 && !okSet) {
      log("apply refused 18: " + reasonText(18));
    } else if (cmd == 3 && cValid && cStep == 4 && !same) {
      log("apply refused 21: " + reasonText(21) + " (test: span " + r3(kLo) + ".." + r3(kHi) + ", " + (kRev ? "reverse" : "direct")
          + "; now " + r3(p("pvLo")) + ".." + r3(p("pvHi")) + ", " + (rev ? "reverse" : "direct") + ")");
    } else if (cmd == 3 && cValid && cStep == 4 && wA.length() > 0) {
      log("apply refused: the proposal would write " + wA + "; the controller is unchanged");
    } else if (cmd == 3 && cValid && cStep == 4) {          // only in Result: never in Idle, after an abort or twice
      out("oldKp", kpL); out("oldTi", tiS); out("oldTd", tdS); outB("hasOld", true);
      lpSetD("proportionalConstant", cPKp * 100.0 / span);       // normalised -> % output per engineering unit
      lpSetD("integralConstant", cPTi > 0 ? 60.0 / cPTi : 0.0);
      lpSetD("derivativeConstant", cPTd / tdu);
      outS("tApply", nowText());
      log("apply " + ruleText(rule) + ": Kp " + r3(kpL) + " -> " + r3(cPKp * 100.0 / span) + ", Ti " + r1(tiS) + " -> "
          + r1(cPTi) + " s, Td " + r1(tdS) + " -> " + r1(cPTd) + " s");
      cancel = true;                                           // Apply closes the result view
      kpL = lpD("proportionalConstant"); ki = lpD("integralConstant"); kd = lpD("derivativeConstant");
      tiS = tiOf(ki); tdS = kd * tdu;
    } else if (cmd == 4 && b("hasOld") && !cRunning && !(fin(n("oldKp")) && fin(n("oldTi")) && fin(n("oldTd")))) {
      log("undo refused: the old values are not numbers");
    } else if (cmd == 4 && b("hasOld") && !cRunning && wU.length() > 0) {
      log("undo refused: the old values would write " + wU + "; the controller is unchanged");
    } else if (cmd == 4 && b("hasOld") && !cRunning) {
      double ok = n("oldKp"), ot = n("oldTi"), od = n("oldTd");
      lpSetD("proportionalConstant", ok);
      lpSetD("integralConstant", ot != 0 ? 60.0 / ot : 0.0);   // ot 0, or > 0 with 60 / ot finite (undoBad)
      lpSetD("derivativeConstant", od / tdu);
      outB("hasOld", false);
      log("undo: Kp " + r3(kpL) + " -> " + r3(ok) + ", Ti " + r1(tiS) + " -> " + r1(ot) + " s"
          + (wUlim.length() > 0 ? " (the earlier tuning, outside today's limits: " + wUlim + ")" : ""));
      kpL = ok; tiS = ot; tdS = od;
    }

    // ---- the core, with the group lock around it
    String g = grpGet(), gh = lkHolder(g);
    double now = nowS(), age = now - lkTime(g);                // NaN: a lock with no time
    boolean mine = g.length() > 0 && gh.equals(tag);
    if (start && !cRunning && g.length() > 0 && !mine && !(Math.abs(age) <= LOCK_STALE_S)) {
      log("group lock of " + gh + " released (stale: " + (bad(age) ? "no time, written by a client or left over"
          : "not refreshed for " + Math.round(age) + " s") + ")");
      grpSet(""); g = ""; gh = "";
    }
    boolean gBusy = g.length() > 0 && !mine;
    if (gBusy) holdTxt = gh + " holds the group lock " + grpPath();
    // the actuator must follow drv (link drv -> actuator.in9, the same point as actOrd): 3 ticks off in Relay = abort 6
    if (lastDrive && cStep == 3) mis = Math.abs(u - lastDv) > 0.5 ? mis + 1 : 0; else mis = 0;
    if (mis == 3) log("the actuator does not follow drv: is drv linked to " + getString("actOrd") + " in9?");
    core(start, cancel, e, u, oLo, oHi, enOk && !man, pvBad, held || mis >= 3, gBusy, okSet,
         p("d"), p("h"), p("tSet"), p("band"), p("tMax"), p("guard"), rule, p("kpMin"), p("kpMax"), p("tiMin"),
         p("tiMax"), dt);
    if (cRunning && !mine && !gBusy) { g = tag + "@" + Math.round(now); grpSet(g); mine = true; }
    else if ((cRunning || hbOn) && mine && !(age >= 0 && age < LOCK_REFRESH_S)) { g = tag + "@" + Math.round(now); grpSet(g); }

    if (cEvent == 2) {                                         // the result, with the span and direction it ran with
      rDz = cDz; out("rDz", r3(rDz));
      kLo = p("pvLo"); kHi = p("pvHi"); kRev = rev; out("rLo", kLo); out("rHi", kHi); outB("rRev", kRev); same = true;
    }
    if (cEvent == 1) { seqV = 1; seqOld = 1; }
    if (cStep != seqOld && cStep != 0 && seqV > 0 && seqV < 1e8) { seqV = seqV * 10 + cStep; }
    seqOld = cStep;
    out("seq", seqV);

    // ---- drive. A LoopPoint has no tracking: released while the error is large, its P term moves the output by
    // Kp x e at once. So at a Result the relay goes on at its last level (high: a Result comes at an up-switch)
    // until the PV crosses the set value (about a quarter cycle, at most one Tu), and the output is handed back at
    // Out0 in that tick: the LoopPoint takes over with e near 0. At once on PV bad, a mode change, an interlock,
    // the PV guard, a new start or the operator's Abort / close (then at Out0 in that tick). An abort the tuner drove
    // into hands back at Out0 in its own tick; PV bad, a mode change and an interlock release at once.
    boolean drive = cTrkOn;
    double dv = cTrkVal;
    if (cEvent == 2 && cTrkOn) { hbOn = true; hbT = 0; hbSign = Math.signum(e); drive = true; dv = cOut0 + cDz; }
    else if (hbOn) {
      hbT += dt;
      boolean stop = pvBad || man || held || !enOk || cRunning || !okSet;
      boolean cross = Math.signum(e) != hbSign || hbT >= (cTu > 0 ? cTu : 60.0) || Math.abs(e) > p("guard") || hbStop;
      hbOn = false;
      if (!stop && cross) { drive = true; dv = cOut0; }               // the hand-back tick: Out0
      else if (!stop) { hbOn = true; drive = true; dv = cOut0 + cDz; }
      if (hbStop && !stop) log("hand-back stopped by the operator: Out0; the result stays for Apply");
    }
    if (drive && !(oLo < oHi)) drive = false;                  // limits crossed or NaN: no hand-back tick, let go
    if (drive) dv = clamp(dv, oLo, oHi);                       // never past the controller's present limits
    if (drive && bad(dv)) drive = false;                       // never a NaN
    if (drive) out("drv", dv); else outNull("drv");
    lastDrive = drive; lastDv = dv;
    outB("free", !drive);
    outB("handBack", hbOn);
    outB("marker", cRunning || hbOn);
    if (!cRunning && !hbOn && mine) { grpSet(""); g = ""; mine = false; }   // the group lock: held until the hand-back ends
    outB("lock", mine);

    // ---- events
    if (cEvent == 1) log("start: d " + r1(p("d")) + " %, h " + r1(p("h")) + " %, rule " + ruleText(rule));
    else if (cEvent == 2) {
      outS("tLast", nowText());
      log("result: Ku " + r3(cKu) + ", Tu " + r1(cTu) + " s, a " + r3(cAmp) + " %, h " + r3(cHz) + " %, d " + r1(cDz)
          + " %; proposal Kp " + r3(cPKp * 100.0 / span) + ", Ti " + r1(cPTi) + " s");
    } else if (cEvent == 3) log("abort " + cReason + ": " + rText(cReason));
    else if (cEvent == 4) log("refused " + cRefused + ": " + rText(cRefused));

    // ---- outputs: the step chain
    out("step", cStep); out("stepT", r1(cStepT)); out("runT", r1(cRunT));
    outS("stepText", STEPS[cStep < 0 || cStep > 9 ? 0 : cStep]);
    outS("condText", COND[cStep < 0 || cStep > 9 ? 0 : cStep]);
    outB("running", cRunning);
    outS("stepLine", cStep + " " + STEPS[cStep < 0 || cStep > 9 ? 0 : cStep]);
    outS("cycleText", cStep == 3 ? "cycle " + cGood + " of 3 (" + cCycle + " counted)" : cStep == 4 ? "3 of 3" : "");
    outS("stepTime", Math.round(cStepT) + " s");
    outS("limText", r1(lpD("minimumOutput")) + " .. " + r1(lpD("maximumOutput")) + " %");
    out("cycle", cCycle); out("good", cGood); out("progress", r1(cProgress));
    out("reason", cReason); out("refused", cRefused);
    outS("reasonText", cRefused > 0 ? rText(cRefused) : rText(cReason));
    // ---- the measurement (normalised) and the proposal
    out("out0", r3(cOut0)); out("dz", r3(cDz)); out("hz", r3(cHz)); out("noise", r3(cNoise));
    out("halfMin", r1(cHalfMin)); out("ku", r3(cKu)); out("tu", r3(cTu)); out("amp", r3(cAmp));
    outB("valid", cValid); outB("clamp", cStep == 4 && cValid && cClamp);
    out("rule", rule); outS("ruleText", ruleText(rule));
    out("pKpN", r3(cPKp));
    // ---- in the LoopPoint's own units, beside the present values
    double pk = cPKp * 100.0 / span;
    out("kp", rn(kpL, 1000)); out("ti", rn(tiS, 10)); out("td", rn(tdS, 10)); out("kpN", rn(kpL * span / 100.0, 1000));
    out("ki", rn(ki, 1000));
    out("pKp", r3(pk)); out("pTi", r1(cPTi)); out("pTd", r1(cPTd)); out("pKi", cPTi > 0 ? r3(60.0 / cPTi) : 0.0);
    out("chKp", cValid && kpL > 0 ? r1((pk - kpL) / kpL * 100.0) : 0.0);
    out("chTi", cValid && tiS > 0 ? r1((cPTi - tiS) / tiS * 100.0) : 0.0);
    out("chTd", cValid && tdS > 0 ? r1((cPTd - tdS) / tdS * 100.0) : 0.0);
    // the pop-up's result block: this test's result only in Result; otherwise the last valid one, marked so, and
    // no proposal (Apply is accepted only in Result)
    boolean now4 = cStep == 4 && cValid && same;
    outS("resHead", now4 ? "result of this test" : cStep == 4 && cValid ? "result void: span or direction changed since the test"
        : cValid ? "last result " + str("tLast") + " (not this run)" : "no result");
    outS("sDz", cValid ? "" + r1(rDz) : "-");
    outS("sKu", cValid ? "" + r3(cKu) : "-"); outS("sTu", cValid ? "" + r1(cTu) : "-"); outS("sAmp", cValid ? "" + r3(cAmp) : "-");
    outS("sPKp", now4 ? "" + r3(pk) : "-"); outS("sPTi", now4 ? "" + r1(cPTi) : "-"); outS("sPTd", now4 ? "" + r1(cPTd) : "-");
    outS("sChKp", now4 && kpL > 0 ? "" + r1((pk - kpL) / kpL * 100.0) : "-");
    outS("sChTi", now4 && tiS > 0 ? "" + r1((cPTi - tiS) / tiS * 100.0) : "-");
    outS("sChTd", now4 && tdS > 0 ? "" + r1((cPTd - tdS) / tdS * 100.0) : "-");
    // ---- the loop, for the pop-up and its trend
    out("pv", r3(pv)); out("sp", r3(sp)); out("u", r3(u)); out("err", r3(pvBad ? 0.0 : (pv - sp)));
    out("errPct", r3(e)); out("outLo", lpD("minimumOutput")); out("outHi", lpD("maximumOutput"));
    outS("mode", man ? "Manual" : held ? "Held" : enOk ? (hbOn ? "Auto, tuner hands back" : cTrkOn ? "Auto, tuner drives" : "Auto") : "Off");
    outS("dirText", rev ? "reverse (heating)" : "direct (cooling)");
    flush();
  }
  static double r1(double x) { return Math.round(x * 10) / 10.0; }
  static double rn(double x, double f) { return bad(x) ? x : Math.round(x * f) / f; }   // a NaN shown as NaN, not 0
  static boolean fin(double x) { return !bad(x); }
  // Ti from the LoopPoint's integralConstant (repeats per minute): 0 = no integral; a negative one shown negative
  // (not as 0), so it is seen
  static double tiOf(double ki) { return ki != 0 ? 60.0 / ki : 0.0; }
  // ---- end of PidTune
