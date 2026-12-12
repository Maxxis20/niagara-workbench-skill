  // Monitor (test): while `arm` is true it keeps the extremes the tests judge, evaluated every tick in the
  // station, not by sampling from outside: supply minus set value (max, min), lowest TT03, largest dp error in %
  // of its set value, and the armed model time. arm false: everything follows the present values.
  double mx, mn, t3, dpe, ta;
  void init() { mx = -99; mn = 99; t3 = 99; dpe = 0; ta = 0; }
  void step(double dt) {
    double d = n("tt01") - n("sp"), e = n("dpSp") > 1 ? Math.abs(n("dp") - n("dpSp")) / n("dpSp") * 100 : 0;
    if (!b("arm")) { mx = d; mn = d; t3 = n("tt03"); dpe = e; ta = 0; }
    else { mx = Math.max(mx, d); mn = Math.min(mn, d); t3 = Math.min(t3, n("tt03")); dpe = Math.max(dpe, e); ta += dt; }
    out("maxDev", Math.round(mx * 1000) / 1000.0); out("minDev", Math.round(mn * 1000) / 1000.0);
    out("minTT03", Math.round(t3 * 1000) / 1000.0); out("maxDpErr", Math.round(dpe * 10) / 10.0);
    out("armedS", Math.round(ta));
  }
