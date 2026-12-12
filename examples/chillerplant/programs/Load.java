  // Load: the building's cooling load and the stand-in valves. Profile (mode 0): Mon-Fri 00-07 10 kW, 09 90,
  // 12 140, 15 165, 18 80, 22 10 kW, linear between; weekend 10 kW; times `scale`. Manual (mode 1): `manual` kW.
  // Split over the consumers (names in `cons`) by weight w_<name>. Stand-in valve of each: v = clamp(Q_i / Q_des,i
  // x 6 / max(13 - TT01, 1), 0, 1) in %.
  String[] cs;
  static final double[] HX = {0, 7, 9, 12, 15, 18, 22, 24};
  static final double[] HY = {10, 10, 90, 140, 165, 80, 10, 10};
  void init() { cs = getString("cons").split(","); }
  void step(double dt) {
    double hr = n("hour"), day = n("day"), q;
    if (n("mode") >= 0.5) q = n("manual");
    else {
      double v = 10;
      if (day < 5) for (int i = 0; i < HX.length - 1; i++) if (hr >= HX[i] && hr <= HX[i + 1]) { v = HY[i] + (HY[i + 1] - HY[i]) * (hr - HX[i]) / (HX[i + 1] - HX[i]); break; }
      q = v * n("scale");
    }
    q = Math.max(0, q);
    double ws = 0;
    for (int k = 0; k < cs.length; k++) ws += p("w_" + cs[k]);
    double f = 6.0 / Math.max(13 - n("tSup"), 1.0);
    for (int k = 0; k < cs.length; k++) {
      String c = cs[k];
      double qi = ws > 0 ? q * p("w_" + c) / ws : 0;
      out("q_" + c, Math.round(qi * 100) / 100.0);
      out("v_" + c, Math.round(clamp(qi / p("qd_" + c) * f, 0, 1) * 1000) / 10.0);
    }
    out("qTot", Math.round(q * 100) / 100.0);
  }
