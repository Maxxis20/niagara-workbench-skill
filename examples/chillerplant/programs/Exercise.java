  // Exercise: off-season run of idle pumps. On evExe every pump (names in `pumps`) idle >= idleLim h runs
  // runTime s; while the plant is off, V01 strokes 0 -> 100 -> 0 % in the same time with the duty secondary pump
  // running (strokeSec), so V01 moves with secondary flow. An exercised pump not running after 15 s: failed
  // (latched until reset).
  String[] ps; boolean[] ex; double t; boolean act, stroke, lastEv, lastRst;
  void init() { ps = getString("pumps").split(","); ex = new boolean[ps.length]; t = 0; act = false; stroke = false; lastEv = b("ev"); lastRst = b("reset"); }
  void step(double dt) {
    boolean ev = b("ev"), rst = b("reset"), fail = b("failed");
    if (rst && !lastRst) fail = false;
    lastRst = rst;
    if (ev && !lastEv && !act) {
      t = 0; act = false;
      for (int k = 0; k < ps.length; k++) { ex[k] = n("idle_" + ps[k]) >= n("idleLim"); act |= ex[k]; }
      stroke = !b("plantRun");
      act |= stroke;
    }
    lastEv = ev;
    double rt = Math.max(20, n("runTime")), v = 0;
    if (act) {
      t += dt;
      if (stroke) v = t < rt / 2 ? 100 * t / (rt / 2) : Math.max(0, 100 * (rt - t) / (rt / 2));
      for (int k = 0; k < ps.length; k++) if (ex[k] && t > 15 && !b("run_" + ps[k])) fail = true;
      if (t >= rt) { act = false; stroke = false; for (int k = 0; k < ps.length; k++) ex[k] = false; }
    }
    for (int k = 0; k < ps.length; k++) outB("ex_" + ps[k], act && ex[k]);
    outB("active", act); outB("strokeSec", act && stroke); out("v01", Math.round(v * 10) / 10.0); outB("failed", fail);
  }
