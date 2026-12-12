  // PI: a PI controller in model time with tracking (kitControl's LoopPoint has none). out = kp x (e + 1/ti x
  // integral e dt), limited lo..hi; direct: e = pv - sp, else sp - pv. While `track` is true, or the loop is
  // disabled, the output follows `trackVal` and the integral is set so that the next enabled step starts there:
  // bumpless after hand, interlock, limit, mode change or changeover. Integration stops while the output sits
  // at a limit in the direction of the error (no wind-up).
  double i;
  void init() { i = n("trackVal") - 0; }
  void step(double dt) {
    double kp = n("kp"), ti = n("ti"), lo = n("lo"), hi = n("hi");
    if (!(hi > lo)) hi = lo + 1;
    double e = b("direct") ? n("pv") - n("sp") : n("sp") - n("pv");
    if (bad(e)) e = 0;
    double o;
    if (!b("en") || b("track")) {
      o = clamp(n("trackVal"), lo, hi);
      i = o - kp * e;
    } else {
      double pr = kp * e;
      double di = ti > 0 ? kp * e * dt / ti : 0;
      double un = pr + i + di;
      if (!((un > hi && di > 0) || (un < lo && di < 0))) i += di;
      o = clamp(pr + i, lo, hi);
      i = clamp(i, lo - Math.abs(pr), hi + Math.abs(pr));
    }
    out("out", Math.round(o * 100) / 100.0);
  }
