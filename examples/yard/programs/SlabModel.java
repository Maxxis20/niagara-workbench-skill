  // SlabModel: the bench model of one snow melting slab (the full prompt, PLANT MODEL). c dTs/dt = P/A - U (Ts - Tout) - q_melt
  // with U = uval (15 W/m2K), c = cap (81 kJ/m2K): tau = c / U = 1.5 h. Snow (kg/m2 = mm water) grows with the
  // snowfall; while snow lies and Ts would rise above 0 the surplus melts it (latent 334 kJ/kg) and Ts stays at 0.
  // Melt water and rain form a water film that dries at dryMmh (0.2 mm/h) while Ts > dryAbove (+2 C). Model choice
  // beyond the full prompt's PLANT MODEL: the film keeps at most filmMax (0.2 mm), the rest runs off to the drain (a ramp drains; with
  // all melt water kept, 2 mm of snow would dry for 10 h). Moisture sensor: wet = snow + film > 0.005 mm.
  // Faults: slabFault -> the slab temperature with status fault; wetFault -> the moisture sensor's fault contact.
  // reset (test): Ts := tout, no snow, no water (the equilibrium of an unheated slab, for a test's stage).
  // Latched for the tests (model s of `ms`, -1 = not yet): stopS (the snowfall stopped), clearS (the surface went
  // dry), faultS (slabFault or wetFault changed: the stimulus time of a sensor fault test).
  double ts, snow, water, stopS = -1, clearS = -1, faultS = -1; boolean lastSnow, lastWet, lastF;
  void init() { ts = n("tout"); if (bad(ts)) ts = 0; snow = 0; water = 0; }
  void step(double dt) {
    double tout = n("tout"), ms = n("ms");
    if (b("reset")) { ts = tout; snow = 0; water = 0; }
    double c = p("cap"), lat = p("latent");
    double q = Math.max(0, n("pKw")) * 1000.0 / Math.max(1, p("area"));
    ts += dt / c * (q - p("uval") * (ts - tout));
    boolean snowing = n("snowRate") > 0;
    if (!snowing && lastSnow) stopS = ms;
    lastSnow = snowing;
    snow += Math.max(0, n("snowRate")) * dt / 3600.0;
    water += Math.max(0, n("rainRate")) * dt / 3600.0;
    if (ts > 0 && snow > 0) {
      double e = c * ts, m = e / lat;
      if (m >= snow) { e -= snow * lat; water += snow; snow = 0; ts = e / c; }
      else { snow -= m; water += m; ts = 0; }
    }
    if (ts > p("dryAbove") && water > 0) water = Math.max(0, water - p("dryMmh") * dt / 3600.0);
    if (water > p("filmMax")) water = p("filmMax");
    if (bad(ts)) ts = 0;
    double t2 = Math.round(ts * 100) / 100.0;
    boolean f = b("slabFault") || b("wetFault");
    if (f != lastF) { faultS = ms; lastF = f; }
    if (b("slabFault")) outFault("slabT", t2); else out("slabT", t2);
    out("slabTrue", t2);
    boolean wet = snow + water > 0.005;
    if (!wet && lastWet) clearS = ms;
    lastWet = wet;
    outB("wet", wet);
    outB("wetFlt", b("wetFault"));
    out("snowMm", r3(snow));
    out("waterMm", r3(water));
    outB("clear", !wet);
    out("stopS", stopS); out("clearS", clearS); out("faultS", faultS);
  }
