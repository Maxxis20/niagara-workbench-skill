  // ---- io_station: the binding's contact with the station (offline/io_offline.java is the bench's stand-in).
  // Components are found by their ords (properties pidOrd, actOrd, cmdOrd, grpOrd: "station:|slot:/PidTune/Model_A/Pid" and the like), resolved
  // once, again after a failure and again when its ord changes; a missing one stops the tuner with the reason in slot
  // `bind` (abort 13 while it runs).
  BComponent lp_, act_, cmd_, grp_;
  String lpO_ = "", actO_ = "", cmdO_ = "", grpO_ = "";
  BComponent res_(String prop) {
    String o = getString(prop);
    if (o == null || o.length() == 0) return null;
    try { return (BComponent) javax.baja.naming.BOrd.make(o).get(getComponent()); } catch (Exception ex) { return null; }
  }
  String bindCheck() {
    if (lp_ == null || !lp_.isRunning() || !lpO_.equals(getString("pidOrd"))) { lp_ = res_("pidOrd"); lpO_ = getString("pidOrd"); }
    if (act_ == null || !act_.isRunning() || !actO_.equals(getString("actOrd"))) { act_ = res_("actOrd"); actO_ = getString("actOrd"); }
    if (cmd_ == null || !cmd_.isRunning() || !cmdO_.equals(getString("cmdOrd"))) { cmd_ = res_("cmdOrd"); cmdO_ = getString("cmdOrd"); }
    if (grp_ == null || !grp_.isRunning() || !grpO_.equals(getString("grpOrd"))) { grp_ = res_("grpOrd"); grpO_ = getString("grpOrd"); }
    if (lp_ == null) return "pidOrd not found: " + getString("pidOrd");
    if (act_ == null) return "actOrd not found: " + getString("actOrd");
    if (cmd_ == null) return "cmdOrd not found: " + getString("cmdOrd");
    if (grp_ == null) return "grpOrd not found: " + getString("grpOrd");
    return "";
  }
  double lpD(String s) { return ((BDouble) lp_.get(s)).getDouble(); }
  void lpSetD(String s, double v) { lp_.set(s, BDouble.make(v)); }
  double lpN(String s) { return ((BStatusNumeric) lp_.get(s)).getValue(); }
  boolean lpOk(String s) { return ((BStatusNumeric) lp_.get(s)).getStatus().isValid(); }
  boolean lpReverse() { return "reverse".equals(((BEnum) lp_.get("loopAction")).getTag()); }
  double actOut() { return ((BStatusNumeric) act_.get("out")).getValue(); }
  boolean actLevel(int i) { return !((BStatusNumeric) act_.get("in" + i)).getStatus().isNull(); }
  boolean cmdOk() { return cmd_ != null && cmd_.isRunning(); }
  double cmdGet() { BStatusNumeric v = (BStatusNumeric) cmd_.get("out"); return v.getStatus().isValid() ? v.getValue() : 0.0; }
  void cmdClear() { cmd_.invoke(cmd_.getAction("set"), BDouble.make(0.0)); }
  // clear the command point only if it still holds the press that was read: a client write lands inside an execute
  // (measured), and a second press that came after the read must not be wiped by our clear (G18, lesson 23). It is
  // then read in the next tick. Compared on the FALLBACK, which the set action writes at once: `out` follows only when
  // the point executes, so a press already in the fallback can still show the old `out` (first form: 6 of 500 lost).
  void cmdClearIf(double seen) {
    BStatusNumeric f = (BStatusNumeric) cmd_.get("fallback");
    if (f != null && f.getValue() == seen) cmdClear();
  }
  String grpGet() { BStatusString v = (BStatusString) grp_.get("out"); return v.getValue() == null ? "" : v.getValue(); }
  void grpSet(String s) { grp_.invoke(grp_.getAction("set"), BString.make(s)); }
  void grpRelease(String tag) { if (grp_ != null && grp_.isRunning() && lkHolder(grpGet()).equals(tag)) grpSet(""); }
  String nowText() { return BAbsTime.now().toString(); }
  double nowS() { return BAbsTime.now().getMillis() / 1000.0; }   // the group lock's time: the station's clock, s
  // ---- end of io_station
