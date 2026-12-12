  // KPI: cooling, electric power (model: chiller Q / COP(TT12), pumps P_nom x speed^3, fans n x kW x speed^3),
  // plant COP now (mean of the last full minute) and today (kWh / kWh), free-cooling hours (partial + full),
  // free-cooling kWh (HX01 heat), kWh saved = HX01 kWh / COP(outdoor + 8 K) - (P21 + fan kWh while free cooling),
  // share of free cooling today. `day` (model day of week) resets "today". FT01 bad (ftOk false): cooling and
  // the COPs show no value (status null), nothing is counted.
  String[] ps; double aQ, aE, aT, dQ, dE, dFc, dSav, fcH, fcHd; double lastDay;
  void init() { ps = getString("pumps").split(","); aQ = 0; aE = 0; aT = 0; dQ = 0; dE = 0; dFc = 0; dSav = 0; fcH = n("fcHours"); fcHd = 0; lastDay = n("day"); }
  static double cop(double tc) { return clamp(4.0 + 0.08 * (32 - tc), 2.5, 6.5); }
  void step(double dt) {
    if (n("day") != lastDay) { lastDay = n("day"); dQ = 0; dE = 0; dFc = 0; dSav = 0; fcHd = 0; }
    boolean ok = b("ftOk");
    double ft = n("ft"), q = ok ? Math.max(0, ft * 4.19 * (n("tt02") - n("tt01"))) : 0;
    double c = cop(n("tt12"));
    double eCh = (n("q1") + n("q2")) / c;
    double ePu = 0;
    for (int k = 0; k < ps.length; k++) { double s = n("s_" + ps[k]) / 100.0; ePu += p("pn_" + ps[k]) * s * s * s; }
    double fs = n("fan") / 100.0, eFa = n("fanN") * n("fanKw") * fs * fs * fs;
    double e = eCh + ePu + eFa;
    boolean fc = n("mode") >= 1;
    double qHx = ok ? Math.max(0, ft * 4.19 * (n("tt02") - n("tt03"))) : 0;
    double sP21 = n("s_P21") / 100.0, eFcAux = p("pn_P21") * sP21 * sP21 * sP21 + eFa;
    double fcSlot = n("fcHours");                    // the slot was written from outside (keep.py after an apply): take it
    if (Math.abs(fcSlot - Math.round(fcH * 1000) / 1000.0) > 0.0005) fcH = fcSlot;
    if (fc) { fcH += dt / 3600; fcHd += dt / 3600; }
    if (ok) {
      aQ += q * dt; aE += e * dt; aT += dt;
      dQ += q * dt / 3600; dE += e * dt / 3600;
      if (fc) { dFc += qHx * dt / 3600; dSav += (qHx / cop(n("oat") + 8) - eFcAux) * dt / 3600; }
    }
    if (aT >= 60) { if (aE > 0.01) out("copNow", Math.round(aQ / aE * 100) / 100.0); else outNull("copNow"); aQ = 0; aE = 0; aT = 0; }
    out("eChillers", Math.round(eCh * 100) / 100.0); out("ePumps", Math.round(ePu * 100) / 100.0); out("eFans", Math.round(eFa * 100) / 100.0);
    out("eTotal", Math.round(e * 100) / 100.0); out("copChiller", Math.round(c * 100) / 100.0);
    out("fcHours", Math.round(fcH * 1000) / 1000.0); out("fcHoursToday", Math.round(fcHd * 1000) / 1000.0);
    out("kwhCoolToday", Math.round(dQ * 10) / 10.0); out("kwhElecToday", Math.round(dE * 10) / 10.0);
    out("fcKwhToday", Math.round(dFc * 10) / 10.0); out("savedKwhToday", Math.round(dSav * 10) / 10.0);
    out("qHx", Math.round(qHx * 10) / 10.0);
    if (ok) {
      out("qCool", Math.round(q * 10) / 10.0);
      if (dE > 0.001) out("copToday", Math.round(dQ / dE * 100) / 100.0); else outNull("copToday");
      if (dQ > 0.001) out("fcShare", Math.round(dFc / dQ * 1000) / 10.0); else outNull("fcShare");
    } else { outNull("qCool"); outNull("copNow"); outNull("copToday"); outNull("fcShare"); }
    outB("valid", ok);
  }
