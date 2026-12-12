  // TrimRespond: the plant reset variable R 0..100 % (as in ASHRAE Guideline 36). Disabled: R = rStart. For
  // `freeze` s after start-up R holds; then every `interval` s: requests <= ignore -> R + trim (trim is negative),
  // else R + min(respond x (requests - ignore), maxResp). R 0..50 %: dp set value dpMin -> dpMax at chwMax;
  // R 50..100 %: chilled water set value chwMax -> chwMin at dpMax. Limits guarded (no zero or negative span).
  double r, tI;
  void init() { r = n("rStart"); tI = 0; }
  void step(double dt) {
    if (!b("en")) { r = n("rStart"); tI = 0; }
    else if (n("sinceStart") < n("freeze")) { tI = 0; }
    else {
      tI += dt;
      double iv = Math.max(10, n("interval"));
      if (tI >= iv) {
        tI -= iv;
        double q = Math.round(n("requests")), ig = n("ignore");
        if (q <= ig) r += n("trim"); else r += Math.min(n("respond") * (q - ig), n("maxResp"));
        r = clamp(r, 0, 100);
      }
    }
    double dl = n("dpMin"), dh = Math.max(n("dpMax"), dl + 1), cl = n("chwMin"), ch = Math.max(n("chwMax"), cl + 0.5);
    double dp = r < 50 ? dl + (dh - dl) * r / 50 : dh;
    double cw = r < 50 ? ch : ch - (ch - cl) * (r - 50) / 50;
    out("r", Math.round(r * 100) / 100.0); out("dpSp", Math.round(dp * 100) / 100.0); out("chwSp", Math.round(cw * 1000) / 1000.0);
    out("nextIn", b("en") ? Math.round(Math.max(0, Math.max(10, n("interval")) - tI)) : 0);
  }
