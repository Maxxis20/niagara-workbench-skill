  // ---- Delay: a pure dead time of L s (property) on a StatusNumeric, the status carried with the value: a sensor
  // and transport delay put into the wiring of a copy (the district heating copy, T13). L = 0: the input passes through unchanged.
  double[] bt_ = new double[4000]; double[] bv_ = new double[4000]; boolean[] bo_ = new boolean[4000];
  int bw_ = 0, bn_ = 0; double t_ = 0;
  void init() { }
  void halt() { }
  void step(double dt) {
    double v = n("in");
    boolean ok = valid("in") && !bad(v) && Math.abs(v) <= 1e9;   // a value that is no number travels as a fault (G17)
    if (!ok && (bad(v) || Math.abs(v) > 1e9)) v = 0.0;
    t_ += dt;
    bt_[bw_] = t_; bv_[bw_] = v; bo_[bw_] = ok; bw_ = (bw_ + 1) % 4000; if (bn_ < 4000) bn_++;
    double L = Math.max(0.0, bad(p("L")) ? 0.0 : p("L")), y = v; boolean yo = ok;
    for (int k = 1; k <= bn_; k++) {
      int j = (bw_ - k + 8000) % 4000;
      if (bt_[j] <= t_ - L + 1e-9) { y = bv_[j]; yo = bo_[j]; break; }
    }
    if (yo) out("out", r3(y)); else outFault("out", r3(y));
  }
  // ---- end of Delay
