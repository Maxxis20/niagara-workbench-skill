  // MeterCheck: the main meter's three phase currents (A, signed, import positive) before the load management
  // uses them (the full prompt, "Lost main meter"). lost = a bad status (not valid: fault, down, stale, null), NaN, a value
  // outside lo..hi, or no new value for staleT s (the update counter `cnt` has not moved; useCnt false: a driver
  // without a counter, its own stale status counts). A steady value with a moving counter is NOT lost (a quiet
  // meter reads flat). dyn = the dynamic budget may be used: true after goodT s of good values, false at once when
  // lost (and after a start, until goodT s good). v1..v3 hold the last good values: a bad value never leaves here.
  // Elapsed timers are latched (a later change of staleT / goodT does not undo them): stale stays until a new
  // value arrives, dyn stays until the meter is lost again.
  double age, good, lastCnt, v1, v2, v3, up; boolean stale, dyn, wasGood;
  void init() { up = 0; wasGood = false; age = 0; good = 0; lastCnt = n("cnt"); v1 = n("v1"); v2 = n("v2"); v3 = n("v3"); stale = false; dyn = false; }
  boolean ok(String s) { double x = n(s); return valid(s) && !bad(x) && x >= n("lo") && x <= n("hi"); }
  void step(double dt) {
    boolean useCnt = b("useCnt");
    double c = n("cnt");
    if (!useCnt || (c != lastCnt && valid("cnt"))) { age = 0; stale = false; lastCnt = c; } else age += dt;
    if (useCnt && age >= n("staleT")) stale = true;
    boolean bd = !ok("raw1") || !ok("raw2") || !ok("raw3");
    boolean lost = bd || stale;
    up += dt;
    if (!lost) { wasGood = true; v1 = n("raw1"); v2 = n("raw2"); v3 = n("raw3"); good += dt; if (good >= n("goodT")) dyn = true; }
    else { good = 0; dyn = false; }
    out("v1", r3(v1)); out("v2", r3(v2)); out("v3", r3(v3));
    // the alarm: not for the first 60 s after a start (an apply links the inputs some seconds after the Programs
    // run; the budget is static all that time: `lost` itself has no grace), unless the meter had been good already
    outB("alm", lost && (wasGood || up >= 60));
    outB("bad", bd); outB("stale", stale); outB("lost", lost); outB("dyn", dyn);
    out("age", Math.round(age * 10) / 10.0); out("goodFor", Math.round(good));
  }
