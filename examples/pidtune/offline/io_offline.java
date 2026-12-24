  // ---- io_offline: the bench's stand-in for io_station.java (the loop's components are Bench.Loop fields)
  Bench.Loop L;
  String bindCheck() { return L == null ? "no loop" : L.unbound ? "pidOrd not found: (test)" : ""; }
  double lpD(String s) { return L.lpD(s); }
  void lpSetD(String s, double v) { L.lpSetD(s, v); }
  double lpN(String s) { return s.equals("controlledVariable") ? L.pv : s.equals("setpoint") ? L.sp : L.lpOut; }
  boolean lpOk(String s) { return s.equals("controlledVariable") ? L.pvOk : true; }
  boolean lpReverse() { return L.reverse; }
  double actOut() { return L.act; }
  boolean actLevel(int i) { return !Double.isNaN(L.lvl[i]); }
  double cmdGet() { return L.cmd; }
  void cmdClear() { L.cmd = 0; }
  String grpGet() { return L.grp[0]; }
  void grpSet(String s) { L.grp[0] = s; }
  void grpRelease(String tag) { if (grpGet().equals(tag)) grpSet(""); }
  String nowText() { return "t+" + Math.round(L.bench.t) + "s"; }
  // ---- end of io_offline
