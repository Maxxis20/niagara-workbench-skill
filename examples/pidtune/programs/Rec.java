  // ---- Rec: the test recorder of one loop (the same text offline and on the station), so a test reads numbers
  // made every tick however slowly it polls. Rising edge of input `arm`: everything cleared, sp0 = sp now.
  // seq: the tuner's steps seen since arm as digits (1234 = Check, Settle, Relay, Result); pvMax / pvMin; eAbsDrv:
  // the largest |pv - sp| (% of span) while the tuner drove; j0: change of the actuator in the tick the tuner began to
  // drive minus d is judged by the test; eb: pv - sp (% of span) in that same tick; jb: the actuator two ticks after the tuner let go minus out0; tx: s from arm
  // to the first |pv - sp| > guard % of span; ta: s from arm to step 9; step response on the set value change since
  // arm: over (% of the step), tIn (s from the change to the last time outside +- band % of span), rt (s since it).
  double jh_, eb_, t_, sp0_, lastAct_, pvMax_, pvMin_, eAbs_, j0_, jb_, tx_, ta_, tChg_, tIn_, over_, sp1_;
  int seq_, lastStep_ = -1, rel_ = -1, k0_ = 0; boolean armOld_, drvOld_, chg_; double base_, relT_;
  // On the station Rec samples every 0.1 s (input tf 5, property div 5: its own time stays in seconds), five times per
  // tuner tick: the tuner's one Out0 tick and the start are then seen whatever the phase of the two timers.
  void init() { }
  void halt() { }
  void step(double dt) {
    if (p("div") > 0) dt = dt / p("div");
    double span = p("span") > 0 ? p("span") : 100.0;
    double pv = n("pv"), sp = n("sp"), act = n("act");
    // G17: a sample with an input that is no number (NaN, infinite, beyond +-1e9) is skipped, so no peak, time or
    // sequence keeps it; the arming edge waits for a good sample
    if (!(ok(pv) && ok(sp) && ok(act) && ok(n("tstep")) && ok(n("out0")))) return;
    int st = (int) Math.round(n("tstep"));
    boolean drv = valid("drv");
    boolean arm = b("arm");
    if (arm && !armOld_) {
      t_ = 0; sp0_ = sp; pvMax_ = pv; pvMin_ = pv; eAbs_ = 0; j0_ = 0; jb_ = 0; jh_ = 0; eb_ = 0; tx_ = 0; ta_ = 0; seq_ = 0;
      lastStep_ = st; chg_ = false; tIn_ = 0; over_ = 0; rel_ = -1; tChg_ = 0;
    }
    armOld_ = arm;
    if (!arm) { lastAct_ = act; drvOld_ = drv; return; }
    t_ += dt;
    pvMax_ = Math.max(pvMax_, pv); pvMin_ = Math.min(pvMin_, pv);
    if (st != lastStep_) { if (st != 0 && seq_ < 100000000) seq_ = seq_ * 10 + st; if (st == 9 && ta_ == 0) ta_ = t_; lastStep_ = st; }
    double e = Math.abs(pv - sp) / span * 100.0;
    if (drv) eAbs_ = Math.max(eAbs_, e);
    if (tx_ == 0 && e > p("guard")) tx_ = t_;
    if (drv && !drvOld_) { base_ = lastAct_; k0_ = 2; }              // j0: the largest change in the first two samples
    if (k0_ > 0) { if (Math.abs(act - base_) > Math.abs(j0_)) j0_ = act - base_; k0_--; }
    if (!drv && drvOld_) { rel_ = 0; relT_ = 0; jh_ = lastAct_ - n("out0"); }   // jh: the actuator in the last sample the tuner drove - out0
    else if (rel_ >= 0) {   // from the next sample on; jb after the PID's first own tick
      relT_ += dt; if (relT_ >= p("jbAfter")) { jb_ = act - n("out0"); eb_ = (pv - sp) / span * 100.0; rel_ = -1; }
    }
    if (!chg_ && Math.abs(sp - sp0_) > 1e-6) { chg_ = true; tChg_ = t_; sp1_ = sp; }
    if (chg_) {
      double stp = sp1_ - sp0_;
      double o = stp > 0 ? (pv - sp1_) / stp * 100.0 : (sp1_ - pv) / -stp * 100.0;
      over_ = Math.max(over_, o);
      if (Math.abs(pv - sp1_) / span * 100.0 > p("band")) tIn_ = t_ - tChg_;
    }
    lastAct_ = act; drvOld_ = drv;
    out("t", r1(t_)); out("seq", seq_); out("pvMax", r3(pvMax_)); out("pvMin", r3(pvMin_)); out("eAbsDrv", r3(eAbs_));
    out("j0", r3(j0_)); out("jb", r3(jb_)); out("eb", r3(eb_)); out("jh", r3(jh_)); out("tx", r1(tx_)); out("ta", r1(ta_)); out("over", r3(over_));
    out("tIn", r1(tIn_)); out("rt", r1(chg_ ? t_ - tChg_ : 0)); out("sp0", r3(sp0_));
  }
  static double r1(double x) { return Math.round(x * 10) / 10.0; }
  static boolean ok(double x) { return !bad(x) && Math.abs(x) <= 1e9; }
  // ---- end of Rec
