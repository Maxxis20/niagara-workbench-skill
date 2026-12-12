  // ChargerCore: one charger's own logic (the CHARGER type, the full prompt). Inputs as the charger reports them:
  // plugged, the car's requested current `req` (A, 0 = full), actual current per CHARGER phase i1..i3 (A), the
  // session energy register `wh` (Wh, reset by the charger at plug-in), a heartbeat `alive` that moves with every
  // new reading, the charger's own fault `faultIn` (pilot E/F); `offerOut` is the final offer that goes to the
  // charger, `paused` the load management's decision. Property `rot`: 0 L1L2L3, 1 L2L3L1, 2 L3L1L2 (charger phase
  // k feeds grid phase (k + rot) mod 3).
  //   lost  = no new heartbeat for commsT s (latched until a new one arrives), or the charger's data bad (status
  //           not valid, NaN, a current outside -1..80 A) for commsT s: comms lost; the values are held.
  //   state 0 available, 1 waiting (B), 2 charging (C), 3 paused, 4 full (car requests 0), 5 fault, 6 comms lost
  //   cand  = may get current: plugged, enabled by the operator, requesting, no fault, not lost
  //   g1..g3 actual current per GRID phase; mask the grid phases above 1 A now; smask the grid phases of this
  //   session (learnt after 10 s of charging on the same phases; 7 = all three until known)
  //   arr   model s of the plug-in (-1 none); depLeft hours to the departure (-1 unknown)
  //   on unplug: one log line (sessions + 1) with the register's kWh and this Core's own estimate (sum of I x U)
  //   trail: the last 8 state changes as "state@model s" (a short state such as waiting is kept as evidence)
  double lastAlive, age, bdT, est, sessWh, arr, learnT, i1, i2, i3, req, wh, plugWh, up;
  boolean stale, badLatched, plugged, wasCharging, wasGood; int smask, lmask, pauses, sessions, sessOut, lastSt; String plugText, trail;
  void init() {
    up = 0; wasGood = false; lastAlive = n("alive"); age = 0; bdT = 0; stale = false; badLatched = false;
    plugged = b("plugged"); arr = plugged ? n("modelS") : -1; est = n("estWh"); sessWh = n("sessWh");
    smask = 7; lmask = 0; learnT = 0; pauses = 0; sessions = (int) n("sessions"); sessOut = sessions; wasCharging = false;
    i1 = 0; i2 = 0; i3 = 0; req = 0; wh = 0; plugWh = 0; plugText = "-"; lastSt = -1; trail = "";
  }
  boolean okI(String s) { double x = n(s); return valid(s) && !bad(x) && x >= -1 && x <= 80; }
  String wtext(double w) {
    String[] dn = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"};
    if (!(w >= 0 && w < 168)) return "-";
    int d = (int) Math.floor(w / 24.0); double h = w - d * 24;
    int hh = (int) Math.floor(h), mm = (int) Math.floor((h - hh) * 60), ss = (int) Math.floor(((h - hh) * 60 - mm) * 60);
    return dn[d] + " " + (hh < 10 ? "0" : "") + hh + ":" + (mm < 10 ? "0" : "") + mm + ":" + (ss < 10 ? "0" : "") + ss;
  }
  void step(double dt) {
    // the session counter is the operator's too (keep.py writes it back after an apply): take the slot when it
    // differs from what this Program wrote last
    int sIn = (int) Math.round(n("sessions")); if (sIn != sessOut) { sessions = sIn; sessOut = sIn; }
    // ---- comms and data validity
    double a = n("alive");
    if (a != lastAlive && valid("alive")) { lastAlive = a; age = 0; stale = false; } else age += dt;
    if (age >= n("commsT")) stale = true;
    boolean dataOk = okI("i1") && okI("i2") && okI("i3") && valid("req") && !bad(n("req")) && n("req") >= 0
        && n("req") <= 80 && valid("plugged") && valid("faultIn") && valid("wh") && !bad(n("wh"));
    if (dataOk) { bdT = 0; badLatched = false; } else { bdT += dt; if (bdT >= n("commsT")) badLatched = true; }
    boolean lost = stale || badLatched;
    up += dt; if (dataOk && !stale) wasGood = true;
    if (dataOk && !stale) { i1 = n("i1"); i2 = n("i2"); i3 = n("i3"); req = n("req"); wh = n("wh"); }
    // ---- grid phases
    int rot = (int) Math.round(p("rot"));
    double[] g = new double[3];
    g[(0 + rot) % 3] = i1; g[(1 + rot) % 3] = i2; g[(2 + rot) % 3] = i3;
    int live = 0;
    for (int k = 0; k < 3; k++) if (Math.abs(g[k]) > 1.0) live |= 1 << k;
    // ---- plug-in and unplug (only on good data)
    boolean pl = plugged;
    if (dataOk && !stale) pl = b("plugged");
    double ms = n("modelS"), wk = n("weekHour");
    if (pl && !plugged) {                                   // plug-in: a new session
      arr = ms; est = 0; pauses = 0; smask = 7; learnT = 0; lmask = 0; plugWh = wh; plugText = wtext(wk);
      wasCharging = false;
    }
    if (!pl && plugged) {                                   // unplug: one log line
      sessions += 1;
      outS("log", getString("cid") + " plug " + plugText + " unplug " + wtext(wk) + " kWh "
          + (Math.round(sessWh) / 1000.0) + " est " + (Math.round(est) / 1000.0) + " pauses " + pauses);
      out("lastWh", Math.round(sessWh));
      out("lastEstWh", Math.round(est));
      arr = -1;
    }
    plugged = pl;
    if (plugged && dataOk && !stale) {
      sessWh = wh;
      est += (Math.abs(i1) + Math.abs(i2) + Math.abs(i3)) * n("volts") * dt / 3600.0;
    }
    // ---- state
    boolean flt = b("faultIn");
    double off = n("offerOut");
    int st;
    if (lost) st = 6;
    else if (flt) st = 5;
    else if (!plugged) st = 0;
    else if (req <= 0) st = 4;
    else if (off >= 6) st = 2;
    else if (b("paused")) st = 3;
    else st = 1;
    if (st != lastSt) {
      trail = trail + (trail.length() > 0 ? " " : "") + st + "@" + Math.round(ms);
      String[] tt = trail.split(" ");
      if (tt.length > 8) { trail = ""; for (int k = tt.length - 8; k < tt.length; k++) trail += (trail.length() > 0 ? " " : "") + tt[k]; }
      lastSt = st;
    }
    if (st == 3 && wasCharging) pauses += 1;
    wasCharging = (st == 2);
    if (st == 3) wasCharging = false;
    // the session's phases: the same live mask for 10 s of charging
    if (st == 2 && live != 0) {
      if (live == lmask) learnT += dt; else { lmask = live; learnT = 0; }
      if (learnT >= 10) smask = lmask;
    } else learnT = 0;
    boolean cand = plugged && b("enabled") && req > 0 && !flt && !lost;
    // ---- outputs
    // the alarm waits 60 s after a start (an apply links the inputs some seconds after the Programs run), unless
    // the charger had answered already; `lost` itself (state, reserve) has no grace
    outB("almLost", lost && (wasGood || up >= 60));
    out("state", st); outB("cand", cand); outB("lost", lost); outB("fault", flt && !lost);
    out("g1", r3(g[0])); out("g2", r3(g[1])); out("g3", r3(g[2]));
    out("mask", live); out("smask", plugged ? smask : 7); out("req1", r3(req));
    out("arr", plugged ? Math.floor(arr) : -1);
    double dep = n("depH");
    out("depLeft", (plugged && dep >= 0 && dep < 168) ? Math.round(((dep - wk) % 168 + 168) % 168 * 100) / 100.0 : -1);
    out("sessWh", Math.round(sessWh)); out("estWh", Math.round(est * 10) / 10.0);
    out("sessions", sessions); sessOut = sessions; out("pauses", pauses); out("age", Math.round(age * 10) / 10.0);
    outS("trail", trail);
  }
