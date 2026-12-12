  // GarageModel: the bench model of one garage zone's air (the full prompt, PLANT MODEL). dc/dt = G/V - (Q/V)(c - c_out) for CO
  // and NO2 in ppm: G from car movements (moves per h x coG 5 g CO, no2G 0.2 g NO2 per movement, cold start, rule of
  // thumb), 1 ppm CO = 1.15 mg/m3, NO2 = 1.88 mg/m3; Q = fan speed / 100 x q100 (4.0 m3/s at 100 %) + leakage
  // (leakAch 0.2 air changes per hour, a model choice: without it a still garage fills for ever). Test inputs:
  // coHold / no2Hold >= 0 hold the concentration there (a direct ppm setting; < 0 = the model runs free), coAdd /
  // no2Add add their value once when it changes to > 0 (a direct injection), coFault / no2Fault give the reading a
  // fault status (bad sensor). Latched for the tests (model s of `ms`, -1 = not yet): coSetS / no2SetS (a hold or
  // an injection of that gas changed: the stimulus time), faultS (a fault input changed).
  double co, no2, lastCoAdd, lastNo2Add, lastCoH = -9, lastNo2H = -9, coSet = -1, no2Set = -1, faultS = -1;
  boolean lastF;
  void init() { co = p("coOut"); no2 = p("no2Out"); lastCoAdd = 0; lastNo2Add = 0; }
  void step(double dt) {
    double V = p("vol"), ms = n("ms");
    double q = clamp(n("speed"), 0, 100) / 100.0 * p("q100") + p("leakAch") * V / 3600.0;
    double mv = Math.max(0, n("moves")) / 3600.0;            // movements per s
    co += dt * (mv * p("coG") * 1000.0 / p("coMg") / V - q / V * (co - p("coOut")));
    no2 += dt * (mv * p("no2G") * 1000.0 / p("no2Mg") / V - q / V * (no2 - p("no2Out")));
    double a = n("coAdd"), b2 = n("no2Add"), ch = n("coHold"), nh = n("no2Hold");
    if (a != lastCoAdd) { if (a > 0) co += a; lastCoAdd = a; coSet = ms; }
    if (b2 != lastNo2Add) { if (b2 > 0) no2 += b2; lastNo2Add = b2; no2Set = ms; }
    if (ch != lastCoH) { if (lastCoH != -9) coSet = ms; lastCoH = ch; }
    if (nh != lastNo2H) { if (lastNo2H != -9) no2Set = ms; lastNo2H = nh; }
    if (ch >= 0) co = ch;
    if (nh >= 0) no2 = nh;
    if (bad(co) || co < 0) co = 0;
    if (bad(no2) || no2 < 0) no2 = 0;
    boolean f = b("coFault") || b("no2Fault");
    if (f != lastF) { faultS = ms; lastF = f; }
    double c2 = Math.round(co * 100) / 100.0, n2 = Math.round(no2 * 1000) / 1000.0;
    if (b("coFault")) outFault("co", c2); else out("co", c2);
    if (b("no2Fault")) outFault("no2", n2); else out("no2", n2);
    out("flow", Math.round(q * 1000));
    out("coSetS", coSet); out("no2SetS", no2Set); out("faultS", faultS);
  }
