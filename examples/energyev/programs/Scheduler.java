  // Scheduler: the EV scheduler over the chargers in `chs` (the full prompt, "EV scheduler"). Prices: `prices` = the
  // 48 spot prices of today and tomorrow from Spot (c/kWh, "" = not known); planOk from Spot (valid, and tomorrow
  // there after 18:00). Hours are counted from today's model midnight (0..47); `hour` = the model hour of day.
  // Per charger X: pl_X plugged (the charger's own point: earlier than ChargerCore), cl_X class, dh_X Departure_h
  // (operator, hour of the model week, -1 none; hours to it from weekHour), rk_X Req_kWh, sw_X session Wh (the charger's register), sm_X session phase mask (one
  // bit = single-phase), pv_X PV_Mode (0 off, 1 surplus, 2 blend).
  //   Plan (on plug-in, a changed departure or kWh, a new price array, planOk changing, every hour, and when the
  //   charger has learnt the car's phases: until then a car counts as three-phase): the cars with
  //   a departure and kWh, in departure order; each gets the cheapest hours before its departure that deliver what
  //   it still needs at its expected power (kw3 three-phase, kw1 single-phase; the running hour and the departure
  //   hour count with their part), the last one partial, out of an hourly EV capacity = limit x (1 - margin %) -
  //   the forecast building load of that hour (property fc, 24 kW values from site.json), so twelve cars do not all
  //   take 02:00. Hours without a known price come after every known one. Not enough before the departure:
  //   "at risk", charge at once (it takes no capacity from the others).
  //   Cap (cs_X, A): 16 = no limit from the schedule; 0 = wait. Not plugged, planOk false, no departure or no kWh,
  //   or at risk: 16 (at once), except class 3 without a departure: cheap hours only (sig = 1) unless a PV mode is
  //   on. Planned: 16 in a planned hour until the session has the kWh, 0 otherwise. A PV-mode car gets 16 always
  //   (PVSurplus decides) and pn_X tells PVSurplus that this hour is planned / cheap (full current then).
  //   "Has the kWh" counts the energy still coming after a stop: the car's power x (leadS + 1.5 ticks) (the load
  //   management's next cycle, the pilot's dead time, the car's lag: seen offline as 70 Wh too much at warp 60).
  //   A planned hour gives current only until the car has had that hour's planned share (counted from the hour's
  //   start or the last replan): a partial hour stays partial, whatever its place in time.
  //   Phases not learnt yet (the session has not charged 100 Wh): planned at three-phase power, but the plan must
  //   also be feasible at single-phase power; if not, the car charges at once (cs 16, pn) until its phases are
  //   learnt and is then planned again with them (seen offline: a single-phase car planned as three-phase waited
  //   and missed its departure).
  //   At once overrides the PV mode: an at-risk car, and a car with a departure while the prices are not valid,
  //   get pn (PVSurplus then gives full current).
  // Outputs per charger: cs_, pn_, rs_ (at risk), pt_ (plan text "Tue 02:00 11.0 | ..."). evPlan: planned EV kWh per
  // hour (48, for the price page); nPlan, nRisk, replans, log.
  String[] ch; int N; double[][] plan; double[] pr = new double[48], cap = new double[48], fcK = new double[24];
  double[] lastDh, lastRk, lastSm, sinceP, hStart; boolean[] lastPl, risk, probe, lastLn; String lastCsv, log; int lastH0; boolean lastOk; double replans;
  void init() {
    ch = getString("chs").split(","); N = ch.length;
    plan = new double[N][48]; lastDh = new double[N]; lastRk = new double[N]; lastSm = new double[N]; sinceP = new double[N]; lastPl = new boolean[N]; risk = new boolean[N];
    hStart = new double[N]; probe = new boolean[N]; lastLn = new boolean[N];
    String[] f = getString("fc").split(",");
    for (int k = 0; k < 24; k++) fcK[k] = Double.parseDouble(f[k].trim());
    lastCsv = null; log = ""; lastH0 = -1; lastOk = false; replans = 0;
  }
  String two(int k) { return (k < 10 ? "0" : "") + k; }
  String dname(int d) { String[] dn = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"}; return dn[((d % 7) + 7) % 7]; }
  double dl(String c) {                           // hours to the departure, -1 none
    double d = n("dh_" + c);
    if (!(d >= 0 && d < 168)) return -1;
    return ((d - n("weekHour")) % 168 + 168) % 168;
  }
  int phases(double m) { int x = (int) Math.round(m); int c = (x & 1) + ((x >> 1) & 1) + ((x >> 2) & 1); return c == 1 ? 1 : 3; }
  double cur(int i) { return sinceP[i] < 5 ? 0 : n("sw_" + ch[i]); }               // the session's Wh (0 while it restarts)
  boolean learnt(int i) { return cur(i) > 100; }                                    // has charged: ChargerCore knows its phases
  void replan(double hr, double limit) {
    replans += 1;
    int h0 = (int) Math.floor(hr);
    for (int k = 0; k < 48; k++) cap[k] = k < h0 ? 0 : Math.max(0, limit * (1 - n("margin") / 100) - fcK[k % 24]);
    // the cars to plan, in departure order
    int[] ord = new int[N]; int no = 0;
    for (int i = 0; i < N; i++) {
      String c = ch[i];
      for (int k = 0; k < 48; k++) plan[i][k] = 0;
      risk[i] = false; probe[i] = false; hStart[i] = cur(i);
      if (b("pl_" + c) && dl(c) >= 0 && n("rk_" + c) > 0) ord[no++] = i;
    }
    for (int a = 1; a < no; a++) for (int b2 = a; b2 > 0 && dl(ch[ord[b2]]) < dl(ch[ord[b2 - 1]]); b2--) {
      int t = ord[b2]; ord[b2] = ord[b2 - 1]; ord[b2 - 1] = t;
    }
    for (int q = 0; q < no; q++) {
      int i = ord[q]; String c = ch[i];
      double need = n("rk_" + c) - (sinceP[i] < 5 ? 0 : n("sw_" + c) / 1000.0);   // a new session: its register restarts
      if (need <= 0) continue;
      double pk = phases(n("sm_" + c)) == 1 ? n("kw1") : n("kw3");
      double end = hr + dl(c);
      double after = Math.max(0, end - 48) * pk;                   // beyond the known two days: full power, no price
      int hEnd = (int) Math.min(48, Math.ceil(end));
      int nh = Math.max(0, hEnd - h0);
      int[] hs = new int[nh]; double[] use = new double[nh];
      double tot = after;
      for (int j = 0; j < nh; j++) {
        int k = h0 + j;
        double frac = Math.min(k + 1, end) - Math.max(k, hr);
        hs[j] = k; use[j] = Math.max(0, Math.min(pk * Math.max(0, frac), cap[k])); tot += use[j];
      }
      if (tot < need - 0.01) { risk[i] = true; note(c + " at risk: " + r3(need) + " kWh, " + r3(tot) + " possible"); continue; }
      if (!learnt(i) && pk > n("kw1")) {               // phases not known: feasible at single-phase power too?
        double t1 = Math.max(0, end - 48) * n("kw1");
        for (int j = 0; j < nh; j++) {
          int k = h0 + j;
          t1 += Math.max(0, Math.min(n("kw1") * Math.max(0, Math.min(k + 1, end) - Math.max(k, hr)), cap[k]));
        }
        if (t1 < need - 0.01) { probe[i] = true; note(c + " phases unknown, not feasible single-phase: charging until learnt"); continue; }
      }
      // cheapest first (unknown prices last, by time)
      for (int a = 1; a < nh; a++) for (int b2 = a; b2 > 0 && cheaper(hs[b2], hs[b2 - 1]); b2--) {
        int t = hs[b2]; hs[b2] = hs[b2 - 1]; hs[b2 - 1] = t; double u = use[b2]; use[b2] = use[b2 - 1]; use[b2 - 1] = u;
      }
      double left = need;
      for (int j = 0; j < nh && left > 0.0001; j++) {
        double x = Math.min(use[j], left);
        if (x <= 0) continue;
        plan[i][hs[j]] = x; cap[hs[j]] -= x; left -= x;
      }
    }
  }
  boolean cheaper(int a, int b2) {
    boolean ka = !bad(pr[a]), kb = !bad(pr[b2]);
    if (ka && kb) return pr[a] < pr[b2] || (pr[a] == pr[b2] && a < b2);
    if (ka != kb) return ka;
    return a < b2;
  }
  void note(String s) { log = log + (log.length() > 0 ? " | " : "") + s; if (log.length() > 600) log = log.substring(log.length() - 600); }
  void step(double dt) {
    String csv = str("prices");
    if (lastCsv == null || !csv.equals(lastCsv)) {
      String[] f = csv.split(",", -1);
      for (int k = 0; k < 48; k++) {
        pr[k] = Double.NaN;
        if (k < f.length && f[k].trim().length() > 0) { try { pr[k] = Double.parseDouble(f[k].trim()); } catch (Exception e) { pr[k] = Double.NaN; } }
      }
    }
    boolean ok = b("planOk") && valid("planOk");
    double hr = n("hour");
    int h0 = (int) clamp(Math.floor(hr), 0, 23);
    int day = (int) Math.round(n("day"));
    boolean again = lastCsv == null || !csv.equals(lastCsv) || h0 != lastH0 || ok != lastOk;
    for (int i = 0; i < N; i++) {
      String c = ch[i];
      boolean pl = b("pl_" + c);
      if (pl && !lastPl[i]) sinceP[i] = 0;
      boolean was5 = sinceP[i] >= 5;
      if (pl) sinceP[i] += dt;
      if (pl && !was5 && sinceP[i] >= 5) again = true;         // once more when the session's register has restarted
      if ((pl && !lastPl[i]) || n("dh_" + c) != lastDh[i] || n("rk_" + c) != lastRk[i] || n("sm_" + c) != lastSm[i]) again = true;
      lastPl[i] = pl; lastDh[i] = n("dh_" + c); lastRk[i] = n("rk_" + c); lastSm[i] = n("sm_" + c);
      boolean ln = pl && learnt(i);
      if (ln && !lastLn[i]) again = true;                       // the phases are known now: plan with them
      lastLn[i] = ln;
    }
    double limit = valid("limit") ? n("limit") : 0;
    if (again) replan(hr, limit);
    lastCsv = csv; lastH0 = h0; lastOk = ok;
    // ---- caps and texts
    double[] evh = new double[48];
    int nP = 0, nR = 0;
    for (int i = 0; i < N; i++) {
      String c = ch[i];
      boolean pl = b("pl_" + c);
      int cls = (int) Math.round(n("cl_" + c)), pvm = (int) Math.round(n("pv_" + c));
      boolean hasDep = dl(c) >= 0 && n("rk_" + c) > 0;
      double need = n("rk_" + c) - (sinceP[i] < 5 ? 0 : n("sw_" + c) / 1000.0);
      double pk = phases(n("sm_" + c)) == 1 ? n("kw1") : n("kw3");
      double tail = pk * (n("leadS") + 1.5 * dt) / 3600.0;           // kWh still to come after a stop now
      double cs = 16; boolean pn = false; String tx;
      if (!pl) { tx = "-"; risk[i] = false; }
      else if (!ok) { pn = hasDep; tx = "at once: no valid price plan"; }
      else if (!hasDep) {
        if (cls >= 3) { pn = n("sig") == 1; cs = (pn || pvm > 0) ? 16 : 0; tx = "class 3: cheap hours" + (pvm > 0 ? " or PV surplus" : "") + (pn ? " (cheap now)" : ""); }
        else tx = "at once: no departure or kWh";
      }
      else if (risk[i]) { pn = true; tx = "AT RISK: departure not reachable, charging at once"; nR++; }
      else if (probe[i]) { pn = true; tx = "at once until the car's phases are known (not feasible single-phase)"; }
      else if (need <= tail) { cs = 0; tx = "done: " + r3(n("rk_" + c)) + " kWh delivered"; }
      else {
        StringBuilder sb = new StringBuilder();
        for (int k = 0; k < 48; k++) if (plan[i][k] > 0) {
          if (sb.length() > 0) sb.append(" | ");
          sb.append(dname(day + k / 24)).append(' ').append(two(k % 24)).append(":00 ").append(Math.round(plan[i][k] * 10) / 10.0);
          if (bad(pr[k])) sb.append(" ?");
          evh[k] += plan[i][k];
        }
        pn = plan[i][h0] > 0 && (cur(i) - hStart[i]) / 1000.0 < plan[i][h0] - tail;   // this hour's share only
        cs = (pn || pvm > 0) ? 16 : 0;
        tx = sb.length() > 0 ? sb.toString() : "no hour planned";
        nP++;
      }
      out("cs_" + c, cs); outB("pn_" + c, pn); outB("rs_" + c, pl && ok && risk[i]); outS("pt_" + c, tx);
    }
    StringBuilder ev = new StringBuilder();
    for (int k = 0; k < 48; k++) { if (k > 0) ev.append(','); ev.append(Math.round(evh[k] * 10) / 10.0); }
    outS("evPlan", ev.toString()); out("nPlan", nP); out("nRisk", nR); out("replans", replans); outS("log", log);
    // ---- HMI outputs (the price page only): ev00..ev47 planned EV kWh of all chargers per hour (evPlan's numbers)
    for (int k = 0; k < 48; k++) out("ev" + two(k), Math.round(evh[k] * 10) / 10.0);
    // ---- end of the HMI outputs
  }
