  // Delay: on and off delay of a boolean in model seconds (kitControl's BooleanDelay runs in real time only).
  double tOn, tOff;
  void init() { tOn = 0; tOff = 0; }
  void step(double dt) {
    boolean in = b("in"), o = b("out");
    if (in) { tOn += dt; tOff = 0; if (tOn >= n("onDelay")) o = true; }
    else { tOff += dt; tOn = 0; if (tOff >= n("offDelay")) o = false; }
    outB("out", o);
    out("elapsed", Math.round(in ? tOn : tOff));
  }
