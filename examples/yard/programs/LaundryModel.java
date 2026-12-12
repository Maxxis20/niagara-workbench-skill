  // LaundryModel: the laundry machines and the drying room of the bench (the full prompt, PLANT MODEL: laundry currents).
  // Machines from `ids` with `mdat` "id:progMin:highA:highMin:lowA;..." (site.json): go_<id> (a resident presses
  // start; level) starts one program when the machine is enabled (en_<id>) and not already running; pm_<id> > 0
  // replaces the program's minutes. While running: current highA for highMin, then lowA, until progMin; the enable
  // dropping cuts it (current 0, the program lost). A finished program waits for go_<id> to go false before the next.
  // i_<id> current (A), e_<id> sub-meter register (kWh, 230 V x I, power factor 1), pKw all machines, eSum (kWh) the
  // model's own integral of every machine (the reference of test 14). Latched (clock `hour`): startH_<id> / doneH_<id>
  // the hour of day the last program started / finished by itself (-1 = none; a cut program sets no doneH).
  // Drying room: hangKg (a change = that many kg of wet laundry hung up now; 0 = the room empty). Water left m
  // dries at dm/dt = -m (0.2 + 0.8 fan + 1.6 heat) / h; RH goes to 40 + 45 x min(1, m / 5) x (fan 0.75) x (heat
  // 0.6) %RH with a 5 min lag. rhFault: the RH reading with status fault.
  String[] ids; int N; double[] t, e, pm, hiA, hiM, loA, stH, dnH; boolean[] run, done; double m, rh, hang0, eSum;
  void init() {
    ids = getString("ids").split(","); N = ids.length;
    t = new double[N]; e = new double[N]; pm = new double[N]; hiA = new double[N]; hiM = new double[N]; loA = new double[N];
    run = new boolean[N]; done = new boolean[N]; stH = new double[N]; dnH = new double[N];
    for (int k = 0; k < N; k++) { stH[k] = -1; dnH[k] = -1; }
    String[] d = getString("mdat").split(";");
    for (int k = 0; k < N; k++) {
      String[] f = d[k].split(":");
      pm[k] = Double.parseDouble(f[1]); hiA[k] = Double.parseDouble(f[2]); hiM[k] = Double.parseDouble(f[3]);
      loA[k] = Double.parseDouble(f[4]);
    }
    m = 0; rh = 40; hang0 = n("hangKg"); eSum = 0;
  }
  void step(double dt) {
    double pw = 0;
    for (int k = 0; k < N; k++) {
      String id = ids[k];
      boolean en = valid("en_" + id) && b("en_" + id), go = valid("go_" + id) && b("go_" + id);
      if (!go) done[k] = false;
      if (!run[k] && en && go && !done[k]) { run[k] = true; t[k] = 0; stH[k] = n("hour"); dnH[k] = -1; }
      if (run[k] && !en) run[k] = false;
      double I = 0;
      double len = n("pm_" + id) > 0 ? n("pm_" + id) : pm[k];
      if (run[k]) {
        I = t[k] < hiM[k] * 60 ? hiA[k] : loA[k];
        t[k] += dt;
        if (t[k] >= len * 60) { run[k] = false; done[k] = true; dnH[k] = n("hour"); }
      }
      double kw = 0.23 * I;
      e[k] += kw * dt / 3600.0; eSum += kw * dt / 3600.0; pw += kw;
      out("startH_" + id, r3(stH[k])); out("doneH_" + id, r3(dnH[k]));
      out("i_" + id, I); out("e_" + id, Math.round(e[k] * 10000) / 10000.0);
    }
    out("pKw", Math.round(pw * 1000) / 1000.0); out("eSum", Math.round(eSum * 10000) / 10000.0);
    double h = n("hangKg");
    if (h != hang0) { m = Math.max(0, h); hang0 = h; }
    boolean fan = valid("fan") && b("fan"), heat = valid("heat") && b("heat");
    double left = dt;
    while (left > 0) {
      double s = Math.min(left, 10.0);
      m -= m * (0.2 + (fan ? 0.8 : 0) + (heat ? 1.6 : 0)) * s / 3600.0;
      double eq = 40 + 45 * Math.min(1, m / 5.0) * (fan ? 0.75 : 1) * (heat ? 0.6 : 1);
      rh += (eq - rh) * Math.min(1, s / 300.0);
      left -= s;
    }
    double r = Math.round(rh * 10) / 10.0;
    if (valid("rhFault") && b("rhFault")) outFault("rh", r); else out("rh", r);
    out("wetKg", Math.round(m * 100) / 100.0);
  }
