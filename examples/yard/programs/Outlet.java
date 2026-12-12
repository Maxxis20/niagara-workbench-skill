  // Outlet: ONE parking place's car heating outlet (the OUTLET type; one copy per outlets.json entry).
  // Session: the next departure (weekday table dep0..dep6 = Mon..Sun in hours of the day, < 0 = none; a one-off
  // request replaces that day's time once). Lead from the outdoor temperature by the editable curve (ct1..ct5 degC,
  // ch1..ch5 h, linear between, ch5 below ct5; 0 h at T >= warmT, back below warmT - 1 K). Heat from departure - lead
  // to departure + offMin; cabin socket (has cabin, allowed) only the last cabinMin before departure and only below
  // cabinT. Manual on (rising edge): a session without departure. Max on-time per session, then off and a note.
  // Load supervision (current meter): on and I < noLoadA for noLoadS -> note, planned kW 0 (share freed); I > ovlA
  // for ovlS -> overload, latched until a rising reset edge. Energy per month (12 buckets, roll-over when the
  // clock's month changes): meter kind 0 current (230 V x I), 1 energy register, 2 none (on-time x estKw, marked
  // estimated). Outputs to the group limiter: rq / rc (engine / cabin wanted), kwE / kwC (planned kW), pr (minutes
  // to departure: closest first). The contactors are kitControl And blocks after this (grant, not tripped, enabled).
  static final String[] ST = {"IDLE", "WAITING", "HEATING", "QUEUED", "NO LOAD", "OVERLOAD", "MAX TIME", "OFF", "WARM"};
  double[] mon = new double[13];
  boolean warm, started, manualSess, maxed, ovl, noLoad, lastMan, lastReset, oneOffPend, est;
  double sessDep = -1, sessOnS, lostS, heatedS, noLoadT, ovlT, ooVal = -1, lastOo, ooDay = -1, eBase = -1, lastMonth = -1;
  double total, onEdge = -1, offEdge = -1, cOnEdge = -1;
  boolean lastHeat, lastCab;
  double lastYh = -1, runS;
  String note = "", lastK = "";
  void init() {
    lastOo = n("oneOff"); lastMan = b("manual"); lastReset = b("reset");
    lastK = str("monthsIn");                        // kept over an apply (keep.py writes it back)
    if (lastK.length() > 0) adopt(lastK);
  }
  void adopt(String k) {
    try {
      String[] a = k.split(";");
      for (int i = 0; i < a.length && i < 12; i++) mon[i + 1] = Double.parseDouble(a[i]);
    } catch (Exception e) { }
  }
  double lead(double t) {
    double[] T = {n("ct1"), n("ct2"), n("ct3"), n("ct4"), n("ct5")};
    double[] H = {n("ch1"), n("ch2"), n("ch3"), n("ch4"), n("ch5")};
    if (t >= T[0]) return H[0];
    for (int i = 1; i < 5; i++)
      if (t >= T[i]) return H[i - 1] + (H[i] - H[i - 1]) * (T[i - 1] - t) / (T[i - 1] - T[i]);
    return H[4];
  }
  double depOf(int day, double dayIdx) {             // departure hour of a weekday, the one-off if it is for that day
    if (ooDay >= 0 && dayIdx == ooDay) return ooVal;     // that day's time replaced, also after its use
    return n("dep" + day);
  }
  String hhmm(double h) {
    if (h < 0) return "--:--";
    while (h >= 24) h -= 24;
    int hh = (int) Math.floor(h + 1e-6), mm = (int) Math.round((h - hh) * 60); if (mm == 60) { hh++; mm = 0; }
    return (hh < 10 ? "0" : "") + hh + ":" + (mm < 10 ? "0" : "") + mm;
  }
  void step(double dt) {
    double yh = n("yearH"), hr = n("hour"), t = n("tout");
    int wd = (int) Math.round(n("wday"));
    double today = Math.floor(yh / 24.0);
    boolean en = b("enabled"), heatOut = b("heatOut"), cabOut = b("cabinOut"), curM = p("meterKind") == 0;
    double iA = n("iA"), offH = n("offMin") / 60.0;
    String k = str("monthsIn");                     // keep.py writes the kept months after an apply
    if (k.length() > 0 && !k.equals(lastK)) { lastK = k; adopt(k); }
    // ---- one-off request: a new value >= 0 is for today if still ahead, else for tomorrow
    double oo = n("oneOff");
    if (oo != lastOo) {
      lastOo = oo;
      if (oo >= 0 && oo < 24) { oneOffPend = true; ooVal = oo; ooDay = oo > hr ? today : today + 1; }
      else { oneOffPend = false; ooDay = -1; }          // cancelled: the weekday time again
    }
    // ---- warm: no heating at all
    if (t >= n("warmT")) warm = true; else if (t < n("warmT") - 1.0) warm = false;
    double ld = warm ? 0 : lead(t);
    // ---- the session's departure: earliest event (yesterday, today, tomorrow) whose off time is still ahead
    double dep = -1;
    for (int d = -1; d <= 1; d++) {
      int wdd = ((wd + d) % 7 + 7) % 7;
      double h = depOf(wdd, today + d);
      if (h < 0) continue;
      double ev = (today + d) * 24 + h;
      if (ev + offH > yh && (dep < 0 || ev < dep)) dep = ev;
    }
    // ---- manual on: rising edge starts a session without departure; falling edge ends it
    boolean man = b("manual");
    if (man && !lastMan && en) { manualSess = true; maxed = false; sessOnS = 0; lostS = 0; heatedS = 0; note = ""; }
    if (!man && lastMan) manualSess = false;
    lastMan = man;
    // ---- scheduled session
    if (dep >= 0 && dep != sessDep) {                 // a new departure: a new session
      if (!manualSess) { started = false; maxed = false; sessOnS = 0; lostS = 0; heatedS = 0; }
      sessDep = dep;
    }
    // a clock jump (a test, a clock set) ends the running session: its window is planned again from the new time
    boolean jumped = lastYh >= 0 && Math.abs(yh - lastYh - dt / 3600.0) > 0.02;
    if (jumped) { started = false; sessDep = dep; maxed = false; sessOnS = 0; lostS = 0; heatedS = 0; }
    boolean inWin = dep >= 0 && ld > 0 && yh >= dep - ld && yh < dep + offH;
    if (started && dep >= 0 && yh < dep - ld - 1.0 / 60.0) started = false;     // never on before its window
    if (inWin && en && !warm) started = true;
    if (dep < 0 || yh >= dep + offH || warm || !en) started = false;
    if (oneOffPend && ooDay < today) oneOffPend = false;
    if (oneOffPend && yh >= ooDay * 24 + ooVal + offH) oneOffPend = false;      // its departure + off time passed
    boolean want = (started || manualSess) && en && !maxed;
    // ---- max on-time per session
    if (want) sessOnS += dt;
    if (want && sessOnS >= n("maxOnH") * 3600.0) {
      maxed = true; want = false; manualSess = false; note = "max on-time " + n("maxOnH") + " h reached at " + hhmm(hr);
    }
    boolean cab = want && p("hasCabin") > 0 && b("cabinEn") && !manualSess && dep >= 0 && t < n("cabinT")
                  && yh >= dep - n("cabinMin") / 60.0 && yh < dep;
    // ---- load supervision (current meter only). An apply starts the Program before its links: every parameter
    // reads 0 then. Supervise only after a 10 s start grace, with sane limits and a valid current.
    runS += dt;
    boolean sup = curM && runS >= 10 && n("ovlA") > 0 && n("ovlS") > 0 && n("noLoadS") > 0 && valid("iA");
    if (sup && heatOut && iA < n("noLoadA")) noLoadT += dt; else noLoadT = 0;
    if (noLoadT >= n("noLoadS") && !noLoad) { noLoad = true; note = "no load at " + hhmm(hr) + ": not plugged, heater broken or breaker tripped"; }
    if (noLoad && (!heatOut || iA >= n("noLoadA"))) noLoad = false;
    if (sup && iA > n("ovlA")) ovlT += dt; else ovlT = 0;
    if (ovlT >= n("ovlS") && !ovl) { ovl = true; note = "overload " + Math.round(iA * 10) / 10.0 + " A at " + hhmm(hr) + ": reset needed"; }
    boolean rs = b("reset");
    if (rs && !lastReset && ovl && iA <= n("ovlA")) { ovl = false; note = "overload reset at " + hhmm(hr); }
    lastReset = rs;
    // ---- planned kW for the group limiter
    double cabKw = n("cabinKw"), estKw = n("estKw");
    double kwE;
    if (noLoad) kwE = 0;
    else if (curM && heatOut) kwE = Math.max(0, 0.23 * iA - (cabOut ? cabKw : 0));
    else kwE = estKw;
    // a jump of the model clock (a test) clears the latched edges
    if (jumped) { onEdge = -1; offEdge = -1; cOnEdge = -1; }
    lastYh = yh;
    // ---- edges of the contactors, latched as hours of the day (the tests read them at a high time factor)
    if (heatOut && !lastHeat) onEdge = hr;
    if (!heatOut && lastHeat) offEdge = hr;
    if (cabOut && !lastCab) cOnEdge = hr;
    lastHeat = heatOut; lastCab = cabOut;
    // ---- time accounting of the session (for the tests and the rotation)
    boolean gE = b("grantE");
    if (want && !gE) lostS += dt;
    if (heatOut) heatedS += dt;
    // ---- energy and billing
    int month = (int) Math.round(n("month"));
    if (lastMonth < 0) lastMonth = month;
    if (month != lastMonth) { mon[month] = 0; lastMonth = month; }
    double de = 0;
    int kind = (int) p("meterKind");
    est = kind == 2;
    if (kind == 0) de = 0.23 * Math.max(0, iA) * dt / 3600.0;
    else if (kind == 1) {
      double reg = n("eReg");
      if (valid("eReg") && reg > 0) {
        if (eBase < 0) eBase = reg;
        double inc = reg - eBase;
        if (inc >= 0 && inc <= 2.5 * Math.max(dt, 1) / 3600.0 * 3 + 0.01) de = inc;   // plausible (<= 3 x 2.5 kW)
        eBase = reg;
      }
    } else de = ((heatOut ? estKw : 0) + (cabOut ? cabKw : 0)) * dt / 3600.0;
    mon[month] += de; total += de;
    // ---- outputs
    int st;
    if (!en) st = 7; else if (ovl) st = 5; else if (maxed && (man || inWin)) st = 6;
    else if (noLoad) st = 4; else if (want && !gE) st = 3; else if (want) st = 2; else if (warm && dep >= 0) st = 8;
    else if (dep >= 0 && ld > 0) st = 1; else st = 0;
    outB("rq", want && !ovl);
    outB("rc", cab && !ovl);
    out("kwE", r3(kwE)); out("kwC", r3(cab ? cabKw : 0));
    double ttd = dep >= 0 ? (dep - yh) * 60.0 : -1;
    out("ttd", Math.round(ttd * 10) / 10.0);
    out("pr", manualSess ? 9999 : (dep >= 0 ? Math.round(ttd * 10) / 10.0 : 9999));
    out("lead", r3(ld));
    out("onAt", dep >= 0 && ld > 0 ? r3(((dep - ld) % 24 + 24) % 24) : -1);
    out("depAt", dep >= 0 ? r3(((dep % 24) + 24) % 24) : -1);
    out("state", st);
    outS("stateText", ST[st] + (st == 1 ? " on " + hhmm(dep - ld) : "") + (st == 2 && dep >= 0 && !manualSess ? " to " + hhmm(dep) : ""));
    outB("ovl", ovl); outB("noLoadNote", noLoad); outB("maxNote", maxed); outB("oneOffPending", oneOffPend);
    out("oneOffAt", oneOffPend ? ooVal : -1);
    out("lostS", Math.floor(lostS)); out("heatedS", Math.floor(heatedS)); out("sessOnS", Math.floor(sessOnS));
    out("eMonth", r3(mon[month])); out("eLast", r3(mon[month == 1 ? 12 : month - 1])); out("eTotal", r3(total));
    outB("estimated", est);
    StringBuffer sb = new StringBuffer();
    for (int i = 1; i <= 12; i++) { if (i > 1) sb.append(";"); sb.append(r3(mon[i])); }
    outS("months", sb.toString());
    outS("note", note);
    // page: current shown only where a current meter exists (-1 = no meter), load seen (a car plugged and drawing:
    // only a current meter can tell), whether a departure is set
    out("iShow", curM && valid("iA") ? Math.round(iA * 100) / 100.0 : -1);
    outB("loadSeen", curM && heatOut && iA >= n("noLoadA"));
    outB("hasDep", dep >= 0);
    out("onEdge", r3(onEdge)); out("offEdge", r3(offEdge)); out("cabOnEdge", r3(cOnEdge));
  }
