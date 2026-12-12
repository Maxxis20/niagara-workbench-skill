  // Glycol: dry cooler DC01, plate exchanger HX01 and the glycol loop (0.5 m3 lumped, 3.7 kJ/kgK, 1040 kg/m3).
  // C = P21 flow x 1.04 x 3.7 kW/K. HX01: effectiveness 0.75 on the smaller capacity flow (glycol C x V01, water
  // FT01 x 4.19); TT03 = TT02 - Q_hx / C_w; TT12 = TT11 + Q_hx / C; into DC01: TT12 + condenser heat / C;
  // DC01 out = OAT + (T_in - OAT) exp(-UA / C), UA = 2 + 28 x fan speed (kW/K). The lumped glycol (TT11) follows
  // with its heat balance; without flow it drifts to the outdoor temperature (UA 2). preset: TT11 = OAT.
  double tg;
  void init() { tg = n("tt11"); if (!(tg > -50 && tg < 80)) tg = n("oat"); }
  void step(double dt) {
    double oat = n("oat");
    if (b("preset")) tg = oat;
    double C = Math.max(0, n("f21")) * 1.04 * 3.7, M = 500 * 1.04 * 3.7;
    double cw = Math.max(0, n("qSec")) * 4.19, cg = C * clamp(n("v01") / 100.0, 0, 1);
    double cmin = Math.min(cw, cg), tret = n("tRet");
    double fan = clamp(n("fan") / 100.0, 0, 1), ua = 2 + 28 * fan;
    double qhx = 0, t12 = tg, tin = tg, tout = tg;
    double h = 0;
    while (h < dt) {
      double d = Math.min(1.0, dt - h); h += d;
      qhx = cmin > 0.001 ? 0.75 * cmin * (tret - tg) : 0;
      if (C > 0.01) {
        t12 = tg + qhx / C;
        tin = t12 + Math.max(0, n("qCond")) / C;
        tout = oat + (tin - oat) * Math.exp(-ua / C);
        tg += C * (tout - tg) * d / M;
      } else {
        t12 = tg; tin = tg; tout = tg;
        tg += 2 * (oat - tg) * d / M;
      }
    }
    double t03 = cw > 0.001 ? tret - qhx / cw : tret;
    out("tt11", Math.round(tg * 1000) / 1000.0); out("tt12", Math.round(t12 * 1000) / 1000.0);
    out("tt03", Math.round(t03 * 1000) / 1000.0); out("qHx", Math.round(qhx * 100) / 100.0);
    out("tDcIn", Math.round(tin * 1000) / 1000.0); out("qDc", Math.round(C * (tin - tout) * 100) / 100.0);
  }
