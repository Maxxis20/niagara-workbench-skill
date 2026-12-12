  // ---- common part of every Program of the chiller plant (plantlib.py puts it in front of each source) ----
  // A Program runs on its own clock ticket (no executeOnChange inputs), every 0.5 s / tf real (0.1 .. 0.5 s).
  // Each tick: dt = real seconds since the last tick x the model time factor `tf` (a linked input; 1 = real
  // time), capped at 5 s real.
  // step(dt) is the Program's own work in model seconds. Inputs are read by slot name, outputs written only
  // when they change.
  Clock.Ticket tk_; long last_, per_;
  public void onStart() throws Exception { last_ = Clock.ticks(); init(); sched_(500L); }
  public void onStop() throws Exception { if (tk_ != null) tk_.cancel(); tk_ = null; }
  void sched_(long ms) {                        // the tick: 0.5 s / tf, at least 0.1 s (a loop sees the same
    if (tk_ != null) tk_.cancel();              // model step at tf 1..5; above that the steps grow)
    per_ = ms;
    tk_ = Clock.schedulePeriodically(getComponent(), BRelTime.make(ms), BProgram.execute, null);
  }
  public void onExecute() throws Exception {
    long now = Clock.ticks(); double dr = (now - last_) / 1000.0; last_ = now;
    if (dr <= 0) return;
    if (dr > 5) dr = 5;
    double tf = n("tf"); if (!(tf >= 0.1)) tf = 1; if (tf > 120) tf = 120;
    step(dr * tf);
    long want = Math.max(100L, Math.min(500L, Math.round(500.0 / tf)));
    if (want != per_) sched_(want);
  }
  double n(String s) { BStatusNumeric v = (BStatusNumeric) get(s); double x = v.getValue(); return x; }
  double p(String s) { return getDouble(s); }
  boolean b(String s) { return ((BStatusBoolean) get(s)).getValue(); }
  boolean valid(String s) { return ((BStatusValue) get(s)).getStatus().isValid(); }
  void out(String s, double v) {
    BStatusNumeric o = (BStatusNumeric) get(s);
    if (o.getValue() != v || !o.getStatus().isOk()) set(s, new BStatusNumeric(v));
  }
  void outNull(String s) {                       // "no value": status null (a KPI without valid input)
    BStatusNumeric o = (BStatusNumeric) get(s);
    if (!o.getStatus().isNull()) set(s, new BStatusNumeric(o.getValue(), BStatus.nullStatus));
  }
  void outB(String s, boolean v) {
    BStatusBoolean o = (BStatusBoolean) get(s);
    if (o.getValue() != v || !o.getStatus().isOk()) set(s, new BStatusBoolean(v));
  }
  void outS(String s, String v) {
    BStatusString o = (BStatusString) get(s);
    if (!o.getValue().equals(v) || !o.getStatus().isOk()) set(s, new BStatusString(v));
  }
  static double clamp(double x, double lo, double hi) { return x < lo ? lo : x > hi ? hi : x; }
  static boolean bad(double x) { return Double.isNaN(x) || Double.isInfinite(x); }
  // ---- end of the common part ----
