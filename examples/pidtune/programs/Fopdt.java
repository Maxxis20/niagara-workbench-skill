  // ---- Fopdt: first order plus dead time, tau dy/dt = K u(t - L) + load - y; y in % of span, u in %.
  // u around uref scaled by the input gainF (plant gain x 5, x 8, 0 = stuck valve). Starts steady at uref.
  // Test inputs: noise (+- % of span, uniform), dist (a step added to y), bad (y with status fault).
  // Properties K, tau, L, uref, load, seed. Exact discretisation of the lag; the dead time is a buffer of
  // (model time, u) pairs read at now - L.
  double[] bt_ = new double[4000]; double[] bu_ = new double[4000];
  int bw_ = 0, bn_ = 0; double t_ = 0, y_ = 0; long seed_ = 1; boolean ini_ = false;
  void init() { }
  void halt() { }
  void step(double dt) {
    double K = p("K"), tau = Math.max(0.1, p("tau")), L = Math.max(0.0, p("L")), uref = p("uref"), load = p("load");
    double u = n("u");
    if (!valid("u") || bad(u)) u = uref;
    if (!ini_) {
      y_ = K * uref + load; seed_ = (long) p("seed") + 1; ini_ = true;
      for (int i = 0; i < 4000; i++) { bt_[i] = -1e9; bu_[i] = uref; }
    }
    t_ += dt;
    bt_[bw_] = t_; bu_[bw_] = u; bw_ = (bw_ + 1) % 4000; if (bn_ < 4000) bn_++;
    double ud = u, tw = t_ - L;                       // the newest sample not younger than now - L
    for (int k = 1; k <= bn_; k++) {
      int j = (bw_ - k + 8000) % 4000;
      if (bt_[j] <= tw + 1e-9) { ud = bu_[j]; break; }
    }
    double ue = uref + n("gainF") * (ud - uref);
    double yss = K * ue + load;
    y_ = yss + (y_ - yss) * Math.exp(-dt / tau);
    seed_ = (seed_ * 75 + 74) % 65537;
    double y = y_ + n("dist") + n("noise") * (2.0 * seed_ / 65536.0 - 1.0);
    if (b("bad")) outFault("y", r3(y)); else out("y", r3(y));
    out("yClean", r3(y_));
  }
  // ---- end of Fopdt
