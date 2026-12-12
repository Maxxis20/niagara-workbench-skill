  // Tank: buffer tank TK01, 4 layers of `layer` l, plug flow. The chillers deliver to the bottom and draw from the
  // top; the supply leaves the bottom, the return (after HX01, TT03) enters the top; the net flow moves the
  // layers (upwind mixing per layer). t1 top .. t4 bottom; tSup = t4, tTop = t1 (the chillers' inlet).
  // preset true: every layer = presetT (test).
  double[] t = new double[4];
  void init() { for (int i = 0; i < 4; i++) { t[i] = n("t" + (i + 1)); if (!(t[i] > 0.5 && t[i] < 60)) t[i] = 12; } }
  void step(double dt) {
    if (b("preset")) for (int i = 0; i < 4; i++) t[i] = n("presetT");
    double V = Math.max(50, n("layer"));
    double ms = Math.max(0, n("qSec")), f1 = Math.max(0, n("f1")), f2 = Math.max(0, n("f2")), mp = f1 + f2;
    double tch = mp > 0.001 ? (f1 * n("tl1") + f2 * n("tl2")) / mp : t[3];
    double tr = n("tIn");
    double h = 0;
    while (h < dt) {
      double d = Math.min(1.0, dt - h); h += d;
      double[] dT = new double[4];
      if (mp >= ms) {
        double up = mp - ms;
        dT[3] = mp * (tch - t[3]);
        dT[2] = up * (t[3] - t[2]);
        dT[1] = up * (t[2] - t[1]);
        dT[0] = up * (t[1] - t[0]) + ms * (tr - t[0]);
      } else {
        double dn = ms - mp;
        dT[0] = ms * (tr - t[0]);
        dT[1] = dn * (t[0] - t[1]);
        dT[2] = dn * (t[1] - t[2]);
        dT[3] = dn * (t[2] - t[3]) + mp * (tch - t[3]);
      }
      for (int i = 0; i < 4; i++) t[i] += dT[i] * d / V;
    }
    for (int i = 0; i < 4; i++) out("t" + (i + 1), Math.round(t[i] * 1000) / 1000.0);
    out("tSup", Math.round(t[3] * 1000) / 1000.0); out("tTop", Math.round(t[0] * 1000) / 1000.0);
  }
