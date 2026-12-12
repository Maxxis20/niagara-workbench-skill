  // FCMode: free-cooling mode. 0 mechanical, 1 partial (V01 and fans 100 %, chillers trim), 2 full free (chillers
  // off). Mechanical -> partial: outdoor <= return - partIn for `delay`; back: outdoor >= return - partOut for
  // `delay`. Partial -> full: outdoor <= set value - fullIn for `delay`, not blocked. Full -> partial: supply >
  // set value + fallK for fallDelay with fans and V01 at 100 % (atMax); then full is blocked for `block` s unless
  // the outdoor fell blockFall K more. At least minMode s in a mode. Safety (safeOk false: free cooling disabled,
  // a sensor bad, frost trip) -> mechanical at once; fullOk false (supply sensor bad) -> partial at once.
  // log: transitions as "model-s:from>to".
  int mode; double tM, tA, tB, tC, tD, blockT, fallOat, tm; String log;
  void init() { mode = 0; tM = 1e9; tA = 0; tB = 0; tC = 0; tD = 0; blockT = 0; fallOat = 99; tm = 0; log = ""; }
  void change(int m, int why) {
    String e = Math.round(tm) + ":" + mode + ">" + m + (why >= 8 ? "s" : "");
    log = log.length() == 0 ? e : log + "," + e;
    if (log.length() > 400) log = log.substring(log.indexOf(',') + 1);
    mode = m; tM = 0; tA = 0; tB = 0; tC = 0; tD = 0;
    out("reason", why);
  }
  void step(double dt) {
    tm += dt; tM += dt;
    double ret = n("tRet"), oat = n("tOut"), sup = n("tSup"), sp = n("sp"), dl = n("delay"), mm = n("minMode");
    if (blockT > 0) blockT -= dt;
    if (!b("safeOk")) { if (mode != 0) change(0, 8); }
    else if (mode == 2 && !b("fullOk")) change(1, 9);
    else {
      tA = oat <= ret - n("partIn") ? tA + dt : 0;
      tB = oat >= ret - n("partOut") ? tB + dt : 0;
      tC = oat <= sp - n("fullIn") ? tC + dt : 0;
      tD = sup > sp + n("fallK") && b("atMax") ? tD + dt : 0;
      boolean blocked = blockT > 0 && !(oat <= fallOat - n("blockFall"));
      if (mode == 0 && tA >= dl && tM >= mm) change(1, 1);
      else if (mode == 1 && tB >= dl && tM >= mm) change(0, 2);
      else if (mode == 1 && tC >= dl && tM >= mm && !blocked && b("fullOk")) change(2, 3);
      else if (mode == 2 && tD >= n("fallDelay") && tM >= mm) { change(1, 4); blockT = n("block"); fallOat = oat; }
    }
    out("mode", mode);
    out("timeInMode", Math.round(Math.min(Math.min(tM, tm), 1e7)));   // never changed yet: the time since the start
    out("blockLeft", Math.round(Math.max(0, blockT)));
    out("pending", Math.round(mode == 0 ? tA : mode == 1 ? Math.max(tB, tC) : tD));
    outS("log", log);
  }
