  // ---- Fopdt: first order plus dead time, tau dy/dt = K u(t - L) + load - y; y in % of span, u in %.
  // u around uref scaled by the input gainF (plant gain x 5, x 8, 0 = stuck valve). Starts steady at uref.
  // Test inputs: noise (+- % of span, uniform), dist (a step added to y), bad (y with status fault).
  // Properties K, tau, L, uref, load, seed. Exact discretisation of the lag; the dead time is a buffer of
  // (model time, u) pairs read at now - L.
  double[] bt_ = new double[4000]; double[] bu_ = new double[4000];
  int bw_ = 0, bn_ = 0; double t_ = 0, y_ = 0; long seed_ = 1; boolean ini_ = false;
  // G17: a slot written with no number (NaN, infinite, beyond +-1e6) is not taken: a property keeps its last good
  // value, an input counts as absent (u: uref, gainF: 1, noise and dist: 0); a state that is no number starts again
  // from the inputs (steady at the present input). The plant never puts out a value that is no number.
  double gK_ = 1, gTau_ = 60, gL_ = 0, gUref_ = 50, gLoad_ = 0;
  static boolean ok(double x) { return !bad(x) && Math.abs(x) <= 1e6; }
  double pk(String s, double last) { double x = p(s); return ok(x) ? x : last; }
  double in(String s, double dflt) { double x = n(s); return valid(s) && ok(x) ? x : dflt; }
  void init() { }
  void halt() { }
  void step(double dt) {
    gK_ = pk("K", gK_); gTau_ = pk("tau", gTau_); gL_ = pk("L", gL_); gUref_ = pk("uref", gUref_); gLoad_ = pk("load", gLoad_);
    double K = gK_, tau = Math.max(0.1, gTau_), L = Math.max(0.0, gL_), uref = gUref_, load = gLoad_;
    double u = in("u", uref);
    if (!ini_) {
      y_ = K * uref + load; double sd = p("seed"); seed_ = (ok(sd) ? (long) sd : 0) + 1; ini_ = true;
      for (int i = 0; i < 4000; i++) { bt_[i] = -1e9; bu_[i] = uref; }
    }
    t_ += dt;
    bt_[bw_] = t_; bu_[bw_] = u; bw_ = (bw_ + 1) % 4000; if (bn_ < 4000) bn_++;
    double ud = u, tw = t_ - L;                       // the newest sample not younger than now - L
    for (int k = 1; k <= bn_; k++) {
      int j = (bw_ - k + 8000) % 4000;
      if (bt_[j] <= tw + 1e-9) { ud = bu_[j]; break; }
    }
    double ue = uref + in("gainF", 1.0) * (ud - uref);
    double yss = K * ue + load;
    if (!ok(y_)) y_ = yss;                                // a state that is no number: start again from the inputs
    y_ = yss + (y_ - yss) * Math.exp(-dt / tau);
    if (!ok(y_)) y_ = ok(yss) ? yss : K * uref + load;
    seed_ = (seed_ * 75 + 74) % 65537;
    double y = y_ + in("dist", 0.0) + in("noise", 0.0) * (2.0 * seed_ / 65536.0 - 1.0);
    if (!ok(y)) y = y_;
    if (b("bad")) outFault("y", r3(y)); else out("y", r3(y));
    out("yClean", r3(y_));
  }
  // ---- end of Fopdt
