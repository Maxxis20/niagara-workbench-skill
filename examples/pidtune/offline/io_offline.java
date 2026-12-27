  // ---- io_offline: the bench's stand-in for io_station.java (the loop's components are Bench.Loop fields)
  Bench.Loop L;
  String bindCheck() { return L == null ? "no loop" : L.unbound ? "pidOrd not found: (test)" : ""; }
  double lpD(String s) { return L.lpD(s); }
  void lpSetD(String s, double v) { L.lpSetD(s, v); }
  double lpN(String s) { return s.equals("controlledVariable") ? L.pv : s.equals("setpoint") ? L.sp : L.lpOut; }
  boolean lpOk(String s) { return s.equals("controlledVariable") ? L.pvOk : true; }
  boolean lpReverse() { return L.reverse; }
  double actOut() { if (L.fail) throw new ClassCastException("test: a failing tick"); return L.act; }
  boolean actLevel(int i) { return !Double.isNaN(L.lvl[i]); }
  double cmdGet() { return L.cmd; }
  void cmdClear() { if (!L.cmdHeld) L.cmd = 0; }           // cmdHeld: the point held at a higher level (test)
  void cmdClearIf(double seen) { if (L.cmd == seen) cmdClear(); }   // offline: one thread, the same as cmdClear
  boolean cmdOk() { return true; }
  String grpGet() { return L.grp[0]; }
  void grpSet(String s) { L.grp[0] = s; }
  void grpRelease(String tag) { if (lkHolder(grpGet()).equals(tag)) grpSet(""); }
  String nowText() { return "t+" + Math.round(L.bench.t) + "s"; }
  double nowS() { return L.bench.t; }
  // ---- end of io_offline
