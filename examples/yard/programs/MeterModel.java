  // MeterModel: the site's main meter on the bench: pw = the sum of every registered load's present power p_<id>
  // (kW; ids = every name registered with ctx.power, the base load among them) - one model of the whole site.
  // fault: the reading with status fault (a meter test). A load input that is not valid counts 0.
  String[] ids; int N;
  void init() { ids = getString("ids").split(","); N = ids.length; }
  void step(double dt) {
    double s = 0;
    for (int k = 0; k < N; k++) { String id = ids[k]; if (valid("p_" + id) && !bad(n("p_" + id))) s += n("p_" + id); }
    s = Math.round(s * 100) / 100.0;
    if (valid("fault") && b("fault")) outFault("pw", s); else out("pw", s);
  }
