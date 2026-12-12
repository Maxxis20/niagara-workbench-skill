  // SnowZone: the control of one snow melting zone (the full prompt, SNOWZONE; one class for every zone). The demand only: the
  // site cap (Minimum), the cold cut-out and the operator enable (NumericSwitch) come after it as kitControl blocks.
  // Melt mode = the surface is wet (moisture sensor) or the after-run runs (60 min after the sensor goes dry, only
  // if the zone heated in that wet period). In melt mode a thermostat on the slab: on below onC (+3), off above
  // offC (+4). Hold (option, operator): slab held at holdC (-2) while tout <= holdMaxC (the cut-out covers -15),
  // not while the price is expensive (2), by a feed-forward on the slab loss plus 50 %/K. Sensor fault (slab or
  // moisture, from the blocks: bad status or out of range): fallback, wet := snowing AND tout < fbC (+2), full
  // output, no thermostat; the after-run likewise, cancelled at tout >= fbC. States: 0 IDLE, 1 HOLD, 2 MELT,
  // 3 AFTER-RUN, 4 BLOCKED (cold cut-out), 5 FALLBACK. Energy and on-hours from pKw (the zone's real power, after
  // every block). All timers in model seconds.
  // Start grace: an apply starts the Program before its links arrive: for the first 10 s real no demand and no
  // fault (the alarm Alm_Sensor is this Program's `fault`). Latched for the tests (model s of the clock's modelS
  // input `ms`, -1 = not yet): wetEdgeS (the melt wet condition rose), onEdgeS / offEdgeS (demand > 0 rose / fell),
  // aftStartS / aftEndS (after-run started at the dry edge / ran out), aftLastMin (length of the last finished
  // after-run), faultEdgeS (fault changed), fbEdgeS (the fallback rule's wet condition changed).
  double aft, kwh, onh, upR, wetEdge = -1, onEdge = -1, offEdge = -1, aftStart = -1, aftEnd = -1, aftLast = -1,
      faultEdge = -1, fbEdge = -1;
  boolean heat, wetSeen, heatedWet, lastDem, lastFault, lastFb;
  void init() { aft = 0; kwh = 0; onh = 0; upR = 0; heat = false; wetSeen = false; heatedWet = false; }
  void step(double dt) {
    double tfv = n("tf"); if (!(tfv >= 0.1)) tfv = 1; if (tfv > 120) tfv = 120;
    upR += dt / tfv;
    boolean grace = upR < 10;
    double ms = n("ms"), slab = n("slabT"), tout = n("tout");
    boolean sBad = b("slabBad") || !valid("slabT"), wBad = b("wetBad") || !valid("wet"), cut = b("cut");
    boolean fault = !grace && (sBad || wBad);
    double fbC = n("fbC");
    boolean fbWet = b("snowing") && tout < fbC;
    if (fbWet != lastFb) { fbEdge = ms; lastFb = fbWet; }
    if (fault != lastFault) { faultEdge = ms; lastFault = fault; }
    boolean wetNow = !grace && (fault ? fbWet : b("wet"));
    if (wetNow) { if (!wetSeen) wetEdge = ms; wetSeen = true; aft = 0; }
    else if (wetSeen) {
      wetSeen = false;
      if (heatedWet) { aft = Math.max(0, n("afterMin")) * 60.0; aftStart = ms; aftEnd = -1; }
      heatedWet = false;
    }
    else if (aft > 0) { aft = Math.max(0, aft - dt); if (aft == 0) { aftEnd = ms; aftLast = (aftEnd - aftStart) / 60.0; } }
    if (fault && tout >= fbC) aft = 0;
    boolean melt = wetNow || aft > 0;
    double dem = 0; int st; boolean hold = false;
    if (cut) { heat = false; st = 4; }
    else if (melt) {
      if (fault) heat = true;
      else if (slab < n("onC")) heat = true;
      else if (slab > n("offC")) heat = false;
      if (heat && wetNow) heatedWet = true;
      dem = heat ? 100 : 0;
      st = fault ? 5 : (wetNow ? (heatedWet ? 2 : 0) : 3);
    } else {
      heat = false;
      double hc = n("holdC");
      hold = b("hold") && !fault && !grace && tout <= n("holdMaxC") && Math.round(n("price")) != 2;
      if (hold) {
        double wm2 = p("kw") * 1000.0 / Math.max(1, p("area"));
        double ff = p("uval") * (hc - tout) / Math.max(1, wm2) * 100.0;
        dem = clamp(ff + 50.0 * (hc - slab), 0, 100);
        st = 1;
      } else st = fault ? 5 : 0;
    }
    if (grace) dem = 0;
    boolean on = dem > 0;
    if (on && !lastDem) onEdge = ms;
    if (!on && lastDem) offEdge = ms;
    lastDem = on;
    double pk = n("pKw");
    if (pk > 0) { kwh += pk * dt / 3600.0; onh += dt / 3600.0; }
    String[] tx = {"IDLE", "HOLD", "MELT", "AFTER-RUN", "BLOCKED (cold cut-out)", "FALLBACK"};
    String t = tx[st];
    if (st == 0 && wetNow && !fault) t = "IDLE (wet, ground warm)";
    if (st == 2 && !heat) t = "MELT (ground warm, waiting)";
    if (st == 3) t = "AFTER-RUN " + (int) Math.ceil(aft / 60.0) + " min";
    if (st == 5) t = "FALLBACK (" + (sBad ? "ground" : "moisture") + " sensor): " + (dem > 0 ? (aft > 0 && !wetNow ? "AFTER-RUN" : "MELT") : "OFF");
    if (grace) t = "START";
    out("demand", dem);
    out("state", st);
    outS("stateText", t);
    out("kWh", r3(kwh));
    out("onH", r3(onh));
    out("aftMin", Math.ceil(aft / 60.0));
    outB("fault", fault);
    outB("holding", st == 1);
    outB("melt", melt && !cut && (st == 2 || (st == 5 && wetNow)));
    outB("aftRun", aft > 0 && !wetNow && !cut);
    out("wetEdgeS", wetEdge); out("onEdgeS", onEdge); out("offEdgeS", offEdge);
    out("aftStartS", aftStart); out("aftEndS", aftEnd); out("aftLastMin", r3(aftLast));
    out("faultEdgeS", faultEdge); out("fbEdgeS", fbEdge);
  }
