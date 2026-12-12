  // SessLog: the session log of every charger in `chs` (the full prompt, "Metering, KPIs": charger, start, end, kWh,
  // cost, pauses, departure met; a ring of 200). Per charger X: pl_X plugged, sw_X session Wh (the charger's
  // register), pa_X pauses (ChargerCore), dh_X Departure_h, rk_X Req_kWh, rs_X at risk (Scheduler). Site: spot
  // (Spot pNow, c/kWh, null when not valid), cost (Spot cNow: spot + margin + fee + tax), weekHour, modelS.
  //   A session runs from plug-in to unplug. Each tick the register's increase is priced at the running hour:
  //   spot cost (c) and total cost (c); without a valid price the energy is counted in `unpriced` kWh.
  //   Departure: when it passes while plugged (hours to it jump from below 1 to above 160), met = delivered >=
  //   Req_kWh - 0.05 kWh, judged then; else at the unplug. No departure or no kWh: "-".
  //   Unplug: one line "CH05 Mon 18:00:00 - Tue 07:00:00 kWh 30.012 spot 71.4 c cost 344.6 c unpriced 0.000 kWh
  //   pauses 0 dep met" (+ " risk" when the scheduler had called it at risk) into the ring (200 lines, kept in
  //   this Program: an apply restarts it empty; the station's other copy is the newest lines below).
  // Outputs: sc_X / sk_X spot and total cost of the running session (c); count (all lines since the start), newest
  // (the last line), pgText (input `page`): lines page x 10 .. + 9, newest first, joined by " | ".
  String[] ch; int N; boolean[] act, passed, met, rsk; double[] lastSw, spotC, costC, unpr, lastDl; String[] start;
  String[] ring = new String[200]; int rn, rh; double count;
  void init() {
    ch = getString("chs").split(","); N = ch.length;
    act = new boolean[N]; passed = new boolean[N]; met = new boolean[N]; rsk = new boolean[N];
    lastSw = new double[N]; spotC = new double[N]; costC = new double[N]; unpr = new double[N]; lastDl = new double[N];
    start = new String[N]; rn = 0; rh = 0; count = 0;
    for (int i = 0; i < N; i++) { lastDl[i] = -1; start[i] = "-"; }
  }
  String wtext(double w) {
    String[] dn = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"};
    if (!(w >= 0 && w < 168)) return "-";
    int d = (int) Math.floor(w / 24.0); double h = w - d * 24;
    int hh = (int) Math.floor(h), mm = (int) Math.floor((h - hh) * 60), ss = (int) Math.floor(((h - hh) * 60 - mm) * 60);
    return dn[d] + " " + (hh < 10 ? "0" : "") + hh + ":" + (mm < 10 ? "0" : "") + mm + ":" + (ss < 10 ? "0" : "") + ss;
  }
  double dl(String c) {
    double d = n("dh_" + c);
    if (!(d >= 0 && d < 168)) return -1;
    return ((d - n("weekHour")) % 168 + 168) % 168;
  }
  void add(String line) { ring[rh] = line; rh = (rh + 1) % 200; if (rn < 200) rn++; count += 1; }
  String newest(int k) { return k < rn ? ring[((rh - 1 - k) % 200 + 200) % 200] : null; }
  void step(double dt) {
    double wk = n("weekHour");
    boolean pOk = valid("spot") && valid("cost") && !bad(n("spot"));
    for (int i = 0; i < N; i++) {
      String c = ch[i];
      boolean pl = b("pl_" + c);
      double sw = n("sw_" + c), rk = n("rk_" + c), d = dl(c);
      if (pl && !act[i]) {
        act[i] = true; passed[i] = false; met[i] = false; rsk[i] = false; start[i] = wtext(wk);
        lastSw[i] = sw; spotC[i] = 0; costC[i] = 0; unpr[i] = 0;
      }
      if (act[i]) {
        double de = sw - lastSw[i];
        if (de > 0 && de < 200000) {
          if (pOk) { spotC[i] += de / 1000.0 * n("spot"); costC[i] += de / 1000.0 * n("cost"); }
          else unpr[i] += de / 1000.0;
        }
        lastSw[i] = sw;
        if (b("rs_" + c)) rsk[i] = true;
        if (!passed[i] && d >= 0 && lastDl[i] >= 0 && lastDl[i] < 1 && d > 160) {
          passed[i] = true; met[i] = rk > 0 && sw / 1000.0 >= rk - 0.05;
        }
      }
      if (!pl && act[i]) {
        act[i] = false;
        String dep;
        if (!(n("dh_" + c) >= 0) || rk <= 0) dep = "-";
        else { if (!passed[i]) met[i] = sw / 1000.0 >= rk - 0.05; dep = met[i] ? "met" : "MISSED"; }
        add(c + " " + start[i] + " - " + wtext(wk) + " kWh " + r3(sw / 1000.0) + " spot " + Math.round(spotC[i] * 10) / 10.0
            + " c cost " + Math.round(costC[i] * 10) / 10.0 + " c unpriced " + r3(unpr[i]) + " kWh pauses "
            + Math.round(n("pa_" + c)) + " dep " + dep + (rsk[i] ? " risk" : ""));
      }
      lastDl[i] = d;
      out("sc_" + c, Math.round(spotC[i] * 10) / 10.0); out("sk_" + c, Math.round(costC[i] * 10) / 10.0);
    }
    int pg = (int) Math.max(0, Math.round(n("page")));
    StringBuilder sb = new StringBuilder();
    for (int k = pg * 10; k < pg * 10 + 10; k++) { String l = newest(k); if (l == null) break; if (sb.length() > 0) sb.append(" | "); sb.append(l); }
    out("count", count); String nw = newest(0); outS("newest", nw == null ? "" : nw); outS("pgText", sb.toString());
  }
