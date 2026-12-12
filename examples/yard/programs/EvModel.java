  // EvModel: the four EV points' cars on the bench (minimal: the full prompt, SITE; their scheduling is in STRETCH). A plugged car (pl_<id>)
  // draws the point's set current a_<id> on three phases at once (a car below 6 A pauses: 0 A); kw_<id> =
  // 3 x 230 V x I / 1000, kw the sum. A car that is full is not modelled.
  String[] ids; int N;
  void init() { ids = getString("ids").split(","); N = ids.length; }
  void step(double dt) {
    double s = 0;
    for (int k = 0; k < N; k++) {
      String id = ids[k];
      boolean pl = valid("pl_" + id) && b("pl_" + id);
      double a = valid("a_" + id) ? n("a_" + id) : 0;
      double I = pl && a >= 6 ? Math.min(a, 32) : 0;
      double kw = Math.round(3 * 230 * I / 10.0) / 100.0;
      out("i_" + id, I); out("kw_" + id, kw); s += kw;
    }
    out("kw", Math.round(s * 100) / 100.0);
  }
