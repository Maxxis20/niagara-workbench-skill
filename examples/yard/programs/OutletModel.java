  // OutletModel: the bench model of every parking place in `ids` (the full prompt, PLANT MODEL: engine heater engKw, cabin heater
  // cabKw, I = P / 230 V, resistive). A place draws when its car is plugged (plug_<id>) and its contactor is on
  // (heat_<id>, cab_<id>). Fault injection flt_<id>: 1 no load (plugged but nothing drawn: heater broken or breaker
  // tripped), 2 overload (ovlA amperes while the contactor is on). Outputs per place: current i_<id> (A), energy
  // register e_<id> (kWh, for the places with an energy meter; starts at a per-place offset), actual kW pw_<id>,
  // true energy tk_<id> (kWh, the model's own integral: the billing test's reference). Group: total kW, and a monitor
  // armed by `arm` (rising edge resets): the highest total kW and the longest continuous time above `limKw`.
  String[] ids;
  double[] reg, tk, t2, trip;
  double now;
  double overT, maxOver, maxKw;
  boolean lastArm;
  void init() {
    ids = getString("ids").split(",");
    reg = new double[ids.length]; tk = new double[ids.length]; t2 = new double[ids.length]; trip = new double[ids.length];
    for (int i = 0; i < ids.length; i++) { t2[i] = -1; trip[i] = -1; }
    for (int i = 0; i < ids.length; i++) reg[i] = 1000.0 + 37.0 * i;
  }
  void step(double dt) {
    double tot = 0;
    now += dt;
    for (int i = 0; i < ids.length; i++) {
      String id = ids[i];
      boolean pl = b("plug_" + id), h = b("heat_" + id), c = b("cab_" + id);
      int f = (int) Math.round(n("flt_" + id));
      double kw = 0, ia;
      if (pl && f != 1) kw = (h ? p("engKw") : 0) + (c ? p("cabKw") : 0);
      ia = kw * 1000.0 / 230.0;
      if (f == 2 && (h || c)) { ia = p("ovlA"); kw = ia * 0.23; }
      // overload trip delay: from the injection (flt 2 with a contactor on) to both contactors off, latched
      if (f == 2 && (h || c) && t2[i] < 0) { t2[i] = now; trip[i] = -1; }
      if (f != 2) t2[i] = -1;
      if (t2[i] >= 0 && !h && !c && trip[i] < 0) trip[i] = now - t2[i];
      out("trip_" + id, Math.round(trip[i] * 10) / 10.0);
      reg[i] += kw * dt / 3600.0; tk[i] += kw * dt / 3600.0;
      tot += kw;
      out("i_" + id, Math.round(ia * 1000) / 1000.0);
      out("e_" + id, Math.round(reg[i] * 1000) / 1000.0);
      out("pw_" + id, r3(kw));
      out("tk_" + id, Math.round(tk[i] * 10000) / 10000.0);
    }
    boolean a = b("arm");
    if (a && !lastArm) { overT = 0; maxOver = 0; maxKw = 0; }
    lastArm = a;
    if (tot > n("limKw") + 1e-6) overT += dt; else overT = 0;
    if (a) { if (overT > maxOver) maxOver = overT; if (tot > maxKw) maxKw = tot; }
    out("kw", r3(tot));
    out("maxOverS", Math.round(maxOver * 10) / 10.0);
    out("maxKw", r3(maxKw));
  }
