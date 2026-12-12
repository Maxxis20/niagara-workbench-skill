  // Monitor (test): while `arm` is true it keeps, evaluated every tick in the station (not sampled from outside),
  // what the tests judge. arm false: everything resets (to the present values). Per phase from the model's
  // physical currents: highest main current (maxMain), highest main minus iSet (maxOver), the armed time of the
  // last moment any phase was above iSet + tol (lastOverS, -1 never), highest EV imbalance (maxImb). Per charger in
  // `chs` (offer of_X, state st_X, class cl_X, session energy wh_X from the model): charging seconds chgS_X,
  // energy since arming dWh_X, finished pauses nP_X and the shortest one minP_X (s, -1 none), reversals of the offer's
  // direction rev_X, largest single offer increase maxUp_X. violClass latches when, for longer than `grace` s, a
  // candidate of class c waits or is paused (state 1 or 3) while a charger of a higher class number charges.
  // Stage B (T9, a day at warp): overS = armed seconds with any phase above iSet + tol, runMax = the longest such
  // run (s).
  String[] cs; int N; double ta, mxMain, mxOver, lastOver, mxImb, vT, ovS, run, runMx; boolean viol;
  double[] chg, wh0, minP, nP, rev, mxUp, lastOff, pT; int[] dir; boolean[] inP;
  void init() {
    cs = getString("chs").split(","); N = cs.length;
    chg = new double[N]; wh0 = new double[N]; minP = new double[N]; nP = new double[N]; rev = new double[N];
    mxUp = new double[N]; lastOff = new double[N]; pT = new double[N]; dir = new int[N]; inP = new boolean[N];
    reset();
  }
  void reset() {
    ta = 0; mxMain = 0; mxOver = -999; lastOver = -1; mxImb = 0; vT = 0; viol = false; ovS = 0; run = 0; runMx = 0;
    for (int i = 0; i < N; i++) {
      chg[i] = 0; wh0[i] = n("wh_" + cs[i]); minP[i] = -1; nP[i] = 0; rev[i] = 0; mxUp[i] = 0;
      lastOff[i] = n("of_" + cs[i]); pT[i] = 0; dir[i] = 0; inP[i] = false;
    }
  }
  void step(double dt) {
    if (!b("arm")) { reset(); }
    else {
      ta += dt;
      double[] tr = {n("tr1"), n("tr2"), n("tr3")}, ev = {n("ev1"), n("ev2"), n("ev3")};
      boolean ov = false;
      for (int p = 0; p < 3; p++) {
        mxMain = Math.max(mxMain, tr[p]); mxOver = Math.max(mxOver, tr[p] - n("iSet"));
        if (tr[p] > n("iSet") + n("tol")) { lastOver = ta; ov = true; }
      }
      if (ov) { ovS += dt; run += dt; runMx = Math.max(runMx, run); } else run = 0;
      mxImb = Math.max(mxImb, Math.max(ev[0], Math.max(ev[1], ev[2])) - Math.min(ev[0], Math.min(ev[1], ev[2])));
      boolean v = false;
      for (int i = 0; i < N; i++) {
        String c = cs[i];
        int st = (int) Math.round(n("st_" + c));
        if (st == 2) chg[i] += dt;
        boolean pz = st == 3;
        if (pz) pT[i] += dt;
        if (!pz && inP[i]) { nP[i] += 1; minP[i] = minP[i] < 0 ? pT[i] : Math.min(minP[i], pT[i]); pT[i] = 0; }
        if (!pz) pT[i] = 0;
        inP[i] = pz;
        double o = n("of_" + c);
        if (o != lastOff[i]) {
          int d = o > lastOff[i] ? 1 : -1;
          if (dir[i] != 0 && d != dir[i]) rev[i] += 1;
          dir[i] = d;
          if (d > 0) mxUp[i] = Math.max(mxUp[i], o - lastOff[i]);
          lastOff[i] = o;
        }
        if (st == 1 || st == 3) {
          for (int j = 0; j < N; j++)
            if (j != i && (int) Math.round(n("st_" + cs[j])) == 2 && n("cl_" + cs[j]) > n("cl_" + c)) v = true;
        }
      }
      if (v) { vT += dt; if (vT > n("grace")) viol = true; } else vT = 0;
    }
    out("armedS", Math.round(ta)); out("maxMain", r3(mxMain)); out("maxOver", r3(mxOver));
    out("lastOverS", Math.round(lastOver * 10) / 10.0); out("maxImb", r3(mxImb)); outB("violClass", viol);
    out("overS", Math.round(ovS)); out("runMax", Math.round(runMx));
    for (int i = 0; i < N; i++) {
      String c = cs[i];
      out("chgS_" + c, Math.round(chg[i])); out("dWh_" + c, Math.round(n("wh_" + c) - wh0[i]));
      out("nP_" + c, nP[i]); out("minP_" + c, Math.round(minP[i])); out("rev_" + c, rev[i]); out("maxUp_" + c, mxUp[i]);
    }
  }
