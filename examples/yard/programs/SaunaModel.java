  // SaunaModel: the sauna room of the bench (the full prompt, PLANT MODEL): C dT/dt = P - UA (T - amb) - door x UAd (T - amb),
  // C = 290 kJ/K, UA = 75 W/K, P = 9 kW while `heater` (the final contactor) is on: 20 -> 80 degC in about 45 min.
  // Test inputs: holdT >= -40 holds the room at that value (the base state: 20 degC; -99 = free), forceT >= -40 makes
  // the SENSOR read that value while the room goes on by itself (an over-temperature test), fault = the sensor
  // reading with status fault. Outputs: t (the sensor), tRoom (the model's room), pKw; tripOffS (latched): model
  // seconds from the sensor reading first above tripC to the heater contactor reading off (the whole chain: sensor
  // point, control, interlock blocks, contactor point), -1 until the first such event; a new crossing starts again.
  double T, hiS = -1, tripOff = -1; boolean hi0;
  void init() { T = p("amb"); }
  void step(double dt) {
    double h = n("holdT");
    boolean on = valid("heater") && b("heater");
    double P = on ? p("kw") * 1000.0 : 0.0;
    if (h >= -40) T = h;
    else {
      double ua = p("ua") + ((valid("door") && b("door")) ? p("uaDoor") : 0.0);
      double left = dt;
      while (left > 0) { double s = Math.min(left, 5.0); T += s * (P - ua * (T - p("amb"))) / (p("c") * 1000.0); left -= s; }
    }
    double f = n("forceT");
    double sens = f >= -40 ? f : T;
    sens = Math.round(sens * 10) / 10.0;
    boolean hi = sens > p("tripC");
    if (hi && !hi0) { hiS = 0; tripOff = -1; }
    if (hi && hiS >= 0) { if (!on && tripOff < 0) tripOff = hiS; hiS += dt; }
    if (!hi) hiS = -1;
    hi0 = hi;
    out("tripOffS", Math.round(tripOff * 10) / 10.0);
    if (valid("fault") && b("fault")) outFault("t", sens); else out("t", sens);
    out("tRoom", Math.round(T * 100) / 100.0);
    out("pKw", P / 1000.0);
  }
