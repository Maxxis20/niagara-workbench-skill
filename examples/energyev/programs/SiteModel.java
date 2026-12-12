  // SiteModel: the bench model of the site, stage B (the full prompt, "Plant model"; no I/O). mode (Test/Bldg_Mode):
  //   0 = stage A: the building is MeterModel's fixed amperes (bA1..3 in, power = I x 230 V x cos phi), no PV, no
  //       lifts, the sheddable loads not modelled (tests 1-8 unchanged);
  //   1 = the weekday profile (property `prof`): night / day kW, kitchen + kW in its hours, lift pulses (lift kW
  //       for liftS s, liftN per hour by day, a fifth of that by night), unmetered kW; +-noise % (a new target
  //       every noiseS s, filtered noiseS s); weekend days at the night level; plus the sheddable loads; PV on;
  //   2 = a fixed building kW (bkw) without noise or lifts, plus the sheddable loads; PV on.
  //   The step input `step` (kW) adds in modes 1 and 2. Sheddable loads (`lds` "id:kW:meter;...", their final
  //   commands o_<id>; VENT also v_VENT = speed %: power x (speed / 100)^3). The building is split over the
  //   sub-meters: lighting and kitchen by their profile shares, lifts, unmetered, the rest and the loads HVAC.
  //   Phases: building current per phase = P / (3 x 230 x cos phi) x (1 + skew %) (skew +10 / 0 / -10, property);
  //   PV current = P_pv / (3 x 230) (cos phi 1). x1..x3 = building - PV per phase: MeterModel adds the EV currents
  //   (main per phase = building + EV - PV, signed, import positive). useX = mode >= 1.
  //   PV = kWp x loss x sin(pi x (h - sunrise) / day length)^1.5 x (1 - 0.75 x cloud), cloud filtered cloudS s.
  //   pw (main kW) = building + EV - PV, EV = (ev1 + ev2 + ev3) x 230 / 1000 (MeterModel's EV currents).
  //   Hot water tank: T' = (heaters on x kW - loss - draw) / (litres x 4.186 / 3600) K/h.
  //   Registers (`mtr`, `mdat` as Metering): whole Wh = (start + energy) mod maximum; imp / exp from pw, pv, and
  //   the sub-meters. regSet rising: meter number regM (1 = the first in `mtr`) jumps to regWh (a swap or the
  //   start of an injected wrap); oldF = its reading just before. True energies: tp_<m> previous clock hour,
  //   tpd_<m> previous day (Wh, unrounded), tud / tupd unmetered today / previous day.
  //   arm (Test/Arm): evImp = EV energy covered by import (min(EV, max(pw, 0))), evWh = EV energy since arming (Wh).
  String[] ms, kind, ld, ldM; int NM, NL; double[] mx, acc, te, teH, teD, tp, tpd, ldKw;
  double t, nz, nzT, nzNext, lift, cloudF, hwT, unmD, unmPD, evImp, evWh, seed, oldF; int lastHour, lastDay; boolean lastSet;
  double nightKw, dayKw, dayFrom, dayTo, kitKw, kitFrom, kitTo, liftKw, liftS, liftN, unmKw, noisePct, noiseS, pf, lightD, lightN, kitD, kitN;
  double[] sk = new double[3];
  void init() {
    ms = getString("mtr").split(","); NM = ms.length; kind = new String[NM]; mx = new double[NM];
    acc = new double[NM]; te = new double[NM]; teH = new double[NM]; teD = new double[NM]; tp = new double[NM]; tpd = new double[NM];
    String[] md = getString("mdat").split(";");
    for (int i = 0; i < NM; i++) { String[] f = md[i].split(":"); kind[i] = f[1]; mx[i] = Double.parseDouble(f[2]); acc[i] = Double.parseDouble(f[4]); }
    String[] l = getString("lds").split(";"); NL = l.length; ld = new String[NL]; ldM = new String[NL]; ldKw = new double[NL];
    for (int k = 0; k < NL; k++) { String[] f = l[k].split(":"); ld[k] = f[0]; ldKw[k] = Double.parseDouble(f[1]); ldM[k] = f[2]; }
    String[] q = getString("prof").split(",");
    double[] v = new double[q.length];
    for (int k = 0; k < q.length; k++) v[k] = Double.parseDouble(q[k].trim());
    nightKw = v[0]; dayKw = v[1]; dayFrom = v[2]; dayTo = v[3]; kitKw = v[4]; kitFrom = v[5]; kitTo = v[6]; liftKw = v[7];
    liftS = v[8]; liftN = v[9]; unmKw = v[10]; noisePct = v[11]; noiseS = v[12]; pf = v[13]; sk[0] = v[14]; sk[1] = v[15];
    sk[2] = v[16]; lightD = v[17]; lightN = v[18]; kitD = v[19]; kitN = v[20];
    t = 0; nz = 0; nzT = 0; nzNext = 0; lift = 0; cloudF = n("cloud"); hwT = p("hwT0"); unmD = 0; unmPD = 0; evImp = 0; evWh = 0;
    seed = 4242; oldF = 0; lastHour = (int) Math.floor(n("weekHour")); lastDay = (int) Math.round(n("day")); lastSet = b("regSet");
  }
  double rnd() { seed = (seed * 16807.0) % 2147483647.0; return seed / 2147483647.0; }
  int idx(String m) { for (int i = 0; i < NM; i++) if (ms[i].equals(m)) return i; return -1; }
  void add(String m, double kw, double dt) { int i = idx(m); if (i >= 0) { double w = Math.max(0, kw) * dt / 3.6; acc[i] += w; te[i] += w; } }
  void step(double dt) {
    t += dt;
    int mode = (int) Math.round(n("mode"));
    double h = n("hour"); int day = (int) Math.round(n("day"));
    boolean weekend = day >= 5;
    // ---- building
    double light, kit, lifts = 0, unm, base, kitX = 0;
    if (mode == 1) {
      boolean dayT = !weekend && h >= dayFrom && h < dayTo;
      base = dayT ? dayKw : nightKw;
      light = dayT ? lightD : lightN; kit = dayT ? kitD : kitN;
      if (!weekend && h >= kitFrom && h < kitTo) kitX = kitKw;
      nzT += dt;
      if (nzT >= noiseS) { nzT = 0; nzNext = (rnd() * 2 - 1) * noisePct / 100.0; }
      nz += (nzNext - nz) * (1 - Math.exp(-dt / Math.max(1, noiseS)));
      double rate = (dayT ? liftN : liftN / 5.0) / 3600.0;
      if (lift <= 0 && rnd() < rate * dt) lift = liftS;
      if (lift > 0) { lifts = liftKw; lift -= dt; }
      unm = unmKw;
      base = base * (1 + nz);
    } else {
      if (mode == 2) base = n("bkw");
      else base = (n("bA1") + n("bA2") + n("bA3")) * 230 * pf / 1000.0;
      light = base * lightD / dayKw; kit = base * kitD / dayKw; unm = base * unmKw / dayKw;
    }
    double extra = mode >= 1 ? n("step") : 0;
    double loads = 0, hwOn = 0;
    for (int k = 0; k < NL && mode >= 1; k++) {
      if (!b("o_" + ld[k])) continue;
      double kw = ldKw[k];
      if (ld[k].equals("VENT")) { double sp = clamp(n("v_VENT"), 0, 100) / 100.0; kw = kw * sp * sp * sp; }
      if (ld[k].startsWith("HW")) hwOn += kw;
      loads += kw;
    }
    double hvac = Math.max(0, base + extra - light - kit - unm);
    double bk = base + extra + kitX + lifts + (mode >= 1 ? loads : 0);
    // ---- PV
    double cl = clamp(n("cloud"), 0, 1);
    cloudF += (cl - cloudF) * (1 - Math.exp(-dt / Math.max(1, p("cloudS"))));
    double pv = 0;
    if (mode >= 1) {
      double sx = Math.sin(Math.PI * (h - p("sunrise")) / p("dayLen"));
      if (sx > 0 && h >= p("sunrise") && h <= p("sunrise") + p("dayLen")) pv = Math.max(0, n("kwp")) * p("loss") * Math.pow(sx, 1.5) * (1 - 0.75 * cloudF);
    }
    // ---- currents and main power
    double evKw = (n("ev1") + n("ev2") + n("ev3")) * 230 / 1000.0;
    double ib = bk * 1000.0 / (3 * 230 * pf), ip = pv * 1000.0 / (3 * 230);
    for (int p2 = 0; p2 < 3; p2++) out("x" + (p2 + 1), r3(ib * (1 + sk[p2] / 100.0) - ip));
    outB("useX", mode >= 1);
    double pw = bk + evKw - pv;
    // ---- hot water tank
    double cap = p("hwL") * 4.186 / 3600.0;
    hwT += (hwOn - p("hwLoss") - n("draw")) * dt / 3600.0 / cap;
    hwT = clamp(hwT, 5, 95);
    // ---- registers
    add("HVAC", mode >= 1 ? hvac + loads : hvac, dt); add("LIGHT", light, dt); add("KITCHEN", kit + kitX, dt); add("LIFTS", lifts, dt);
    add("EV", evKw, dt); add("PV", pv, dt);
    for (int i = 0; i < NM; i++) {
      if (kind[i].equals("imp")) { double w = Math.max(0, pw) * dt / 3.6; acc[i] += w; te[i] += w; }
      if (kind[i].equals("exp")) { double w = Math.max(0, -pw) * dt / 3.6; acc[i] += w; te[i] += w; }
    }
    unmD += unm * dt / 3.6;
    boolean rs = b("regSet");
    if (rs && !lastSet) {
      int i = (int) Math.round(n("regM")) - 1;
      if (i >= 0 && i < NM) { oldF = Math.floor(acc[i]) % mx[i]; acc[i] = n("regWh"); }
    }
    lastSet = rs;
    int hNow = (int) Math.floor(n("weekHour"));
    if (hNow != lastHour) { for (int i = 0; i < NM; i++) { tp[i] = te[i] - teH[i]; teH[i] = te[i]; } lastHour = hNow; }
    if (day != lastDay) { for (int i = 0; i < NM; i++) { tpd[i] = te[i] - teD[i]; teD[i] = te[i]; } unmPD = unmD; unmD = 0; lastDay = day; }
    for (int i = 0; i < NM; i++) {
      while (acc[i] >= mx[i]) acc[i] -= mx[i];
      out("rg_" + ms[i], Math.floor(acc[i]));
      out("tp_" + ms[i], Math.round(tp[i] * 10) / 10.0); out("tpd_" + ms[i], Math.round(tpd[i] * 10) / 10.0);
    }
    if (b("arm")) { evImp += Math.min(evKw, Math.max(0, pw)) * dt / 3.6; evWh += evKw * dt / 3.6; } else { evImp = 0; evWh = 0; }
    out("pw", r3(pw)); out("bldKw", r3(bk)); out("pv", r3(pv)); out("ev", r3(evKw)); out("hwT", Math.round(hwT * 100) / 100.0);
    out("cloudF", r3(cloudF)); outB("lift", lifts > 0); out("oldF", oldF); out("tud", Math.round(unmD)); out("tupd", Math.round(unmPD));
    out("evImp", Math.round(evImp * 10) / 10.0); out("evWh", Math.round(evWh * 10) / 10.0);
  }
