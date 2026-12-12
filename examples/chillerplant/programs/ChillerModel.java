  // ChillerModel: a packaged chiller. Enabled with evaporator flow, it runs after startDelay s; Q -> min(m cp
  // (T_in - SP), Q_nom) as a first-order lag of tau s (15 s when stopping); T_leave = T_in - Q / (m cp);
  // COP = 4.0 + 0.08 (32 - TT12) within 2.5..6.5; condenser heat Q (1 + 1 / COP). trip: unit fault (test).
  double q, tDel;
  void init() { q = 0; tDel = 0; }
  void step(double dt) {
    double f = n("flow"), tin = n("tIn"), sp = n("sp");
    boolean trip = b("trip");
    boolean run;
    if (!trip && b("en") && f > 0.1) { tDel += dt; run = tDel >= n("startDelay"); } else { tDel = 0; run = false; }
    double h = 0;
    while (h < dt) {
      double d = Math.min(1.0, dt - h); h += d;
      double tgt = run ? clamp(f * 4.19 * (tin - sp), 0, n("qNom")) : 0;
      q += (tgt - q) * (1 - Math.exp(-d / (run ? n("tau") : 15.0)));
    }
    if (f < 0.05) q = 0;
    double tl = f > 0.05 ? tin - q / (f * 4.19) : tin;
    double cop = clamp(4.0 + 0.08 * (32 - n("tCond")), 2.5, 6.5);
    outB("running", run); outB("fault", trip);
    out("q", Math.round(q * 100) / 100.0); out("load", Math.round(q / n("qNom") * 1000) / 10.0);
    out("tLeave", Math.round(tl * 1000) / 1000.0); out("tEnter", Math.round(tin * 1000) / 1000.0);
    out("cop", Math.round(cop * 100) / 100.0); out("qCond", Math.round(q * (1 + 1 / cop) * 100) / 100.0);
    out("elec", Math.round(q / cop * 100) / 100.0);
  }
