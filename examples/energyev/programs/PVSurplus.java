  // PVSurplus: the PV surplus mode per charger (the full prompt, "PV surplus mode"). pw = main meter kW (import
  // positive). Per charger X: pm_X PV_Mode (0 off, 1 surplus only, 2 blend: 6 A from the grid + surplus on top),
  // cd_X candidate (ChargerCore), sm_X session phase mask, kw_X the charger's EV power now (kW), pn_X the scheduler
  // says this hour is planned or cheap (then full current, the plan wins).
  //   surplus = export + EV power of the PV cars = -pw + sum of kw_X over the PV cars (a blend car without its
  //   6 A grid part). It is handed out in charger order; each car takes what it gets, the next car sees the rest.
  //   Surplus only (mode 1): state 1 waiting: its share >= startKw (startKw1 single-phase) for startS -> 2
  //   charging at floor(share A), 16 at most; a share below 6 A but >= stopKw: 6 A (a small import, so a passing
  //   dip does not stop it); below stopKw: 0 at once (no grid import), state 3 low, and after stopS in state 3 it
  //   is back to 1 (the next start waits startS again); share back to 6 A within stopS: charging at once.
  //   Blend (mode 2): 6 A + floor(surplus share), 16 at most: holds 6 A without surplus.
  //   Mode 0, not a candidate: 16 (no limit from here). pn_X: 16, state 4.
  // Outputs per charger: cp_X (Cap_PV, A), ps_X (0 off, 1 waiting for surplus, 2 on surplus, 3 surplus low, 4 planned
  // / cheap, 5 blend), pt_X seconds of its running start or stop timer. sur = the surplus kW, nPv = cars on surplus.
  String[] ch; int N; int[] st; double[] tS;
  void init() { ch = getString("chs").split(","); N = ch.length; st = new int[N]; tS = new double[N]; }
  int phases(double m) { int x = (int) Math.round(m); int c = (x & 1) + ((x >> 1) & 1) + ((x >> 2) & 1); return c == 1 ? 1 : 3; }
  void step(double dt) {
    boolean pOk = valid("pw") && !bad(n("pw"));
    double sur = pOk ? -n("pw") : 0;
    for (int i = 0; i < N; i++) {
      String c = ch[i];
      int m = (int) Math.round(n("pm_" + c));
      if (m < 1 || !b("cd_" + c)) continue;
      double k = Math.max(0, n("kw_" + c));
      sur += m == 2 ? Math.max(0, k - 6 * phases(n("sm_" + c)) * 0.23) : k;
    }
    double rem = sur;
    int nPv = 0;
    for (int i = 0; i < N; i++) {
      String c = ch[i];
      int m = (int) Math.round(n("pm_" + c));
      int ph = phases(n("sm_" + c));
      double cap = 16;
      if (m < 1 || m > 2 || !b("cd_" + c)) { st[i] = 0; tS[i] = 0; }
      else if (b("pn_" + c)) { st[i] = 4; tS[i] = 0; rem -= 16 * ph * 0.23; }
      else if (!pOk) { cap = m == 2 ? 6 : 0; st[i] = m == 2 ? 5 : 1; tS[i] = 0; }
      else {
        double share = rem * 1000.0 / (230.0 * ph);
        if (m == 2) { cap = clamp(6 + Math.floor(Math.max(0, share)), 6, 16); st[i] = 5; tS[i] = 0; rem -= (cap - 6) * ph * 0.23; }
        else {
          double startKw = ph == 1 ? n("startKw1") : n("startKw"), stopKw = ph == 1 ? n("stopKw1") : n("stopKw");
          if (st[i] == 0 || st[i] == 4 || st[i] == 5) { st[i] = 1; tS[i] = 0; }
          if (st[i] == 1) {
            cap = 0;
            if (rem >= startKw) { tS[i] += dt; if (tS[i] >= n("startS")) { st[i] = 2; tS[i] = 0; } } else tS[i] = 0;
          }
          if (st[i] == 2 || st[i] == 3) {
            if (share >= 6) { st[i] = 2; tS[i] = 0; cap = Math.min(16, Math.floor(share)); }
            else if (rem >= stopKw) { st[i] = 2; tS[i] = 0; cap = 6; }
            else {
              if (st[i] == 2) { st[i] = 3; tS[i] = 0; }
              tS[i] += dt; cap = 0;
              if (tS[i] >= n("stopS")) { st[i] = 1; tS[i] = 0; }
            }
          }
          rem -= cap * ph * 0.23;
          if (st[i] == 2) nPv++;
        }
      }
      out("cp_" + c, cap); out("ps_" + c, st[i]); out("pt_" + c, Math.round(tS[i]));
    }
    out("sur", Math.round(sur * 100) / 100.0); out("nPv", nPv);
  }
