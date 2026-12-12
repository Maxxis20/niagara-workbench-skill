  // KPI: the site's key figures (the full prompt, "Metering, KPIs"). Inputs: tImp / tExp (Metering: booked import and
  // export totals, Wh), dImp dExp dPv and mImp mExp mPv (Metering: today's Wh and this month's kWh), spot / eNow /
  // cNow (Spot: c/kWh spot, export credit = spot - export fee, import cost = spot + margin + fee + tax; null when
  // not valid), co2 (g/kWh), the clock (weekHour, day, station = Clock_Station), monthRoll (test: a new month on
  // its rising edge), property mDays (model days per month). Per charger X: kw_X its EV power (kW).
  //   The month: with the station clock, the calendar month; with the model clock, a new month every mDays model
  //   days since the start or on monthRoll. `month` counts months (0 = the one running at the start).
  //   Each clock hour: import kWh (from the booked total's increase), cost (c) = import x cost price - export x
  //   export credit at the hour's price (energy without a valid price is counted in `unpriced`). At the end of an
  //   hour its import kWh is a peak candidate: the month's highest hour (mPeak kWh = its mean kW, with its time)
  //   and the three highest on different days (top3: the best hour of each day, the three best days). An hour in
  //   which the import register was flagged (flImp: Metering held an implausible reading at any time in it) is no
  //   peak candidate: energy held back and booked later lands in one hour and is no real peak.
  //   Self-consumption (PV - export) / PV and self-sufficiency (PV - export) / consumption, today and this month
  //   (status null without PV / consumption). CO2 today = import x co2 / 1000 kg.
  //   Per charger: EV kWh this hour, today, this month (eh_X, ed_X, em_X) from its power.
  String[] ch; int N; double[] eh, ed, em; double lastImp, lastExp, hImp, costH, costP, costD, costM, unpr, co2D, mPeak;
  double[] dayBest = new double[40]; String[] dayStamp = new String[40]; int nd; String peakT;
  int lastHour, lastDay, month, dayCount, lastRealMonth; boolean lastRoll; boolean first, flg;
  void init() {
    ch = getString("chs").split(","); N = ch.length; eh = new double[N]; ed = new double[N]; em = new double[N];
    lastImp = n("tImp"); lastExp = n("tExp"); hImp = 0; costH = 0; costP = 0; costD = 0; costM = 0; unpr = 0; co2D = 0;
    mPeak = 0; nd = 0; peakT = "-"; lastHour = (int) Math.floor(n("weekHour")); lastDay = (int) Math.round(n("day"));
    month = 0; dayCount = 0; lastRealMonth = -1; lastRoll = b("monthRoll"); first = true; flg = false;
    for (int k = 0; k < 40; k++) { dayBest[k] = -1; dayStamp[k] = ""; }
  }
  String two(int k) { return (k < 10 ? "0" : "") + k; }
  String stamp(int hourOfWeek) {
    String[] dn = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"};
    int h = ((hourOfWeek % 168) + 168) % 168;
    if (b("station")) { BAbsTime a = BAbsTime.now(); return two(a.getDay()) + "." + two(a.getMonth().getOrdinal() + 1) + " " + two(h % 24) + ":00"; }
    return "day " + (dayCount + 1) + " " + dn[h / 24] + " " + two(h % 24) + ":00";     // model day of the month
  }
  void newMonth() {
    month += 1; mPeak = 0; peakT = "-"; nd = 0; costM = 0;
    for (int k = 0; k < 40; k++) { dayBest[k] = -1; dayStamp[k] = ""; }
    for (int i = 0; i < N; i++) em[i] = 0;
  }
  void step(double dt) {
    double wk = n("weekHour");
    int hNow = (int) Math.floor(wk), dNow = (int) Math.round(n("day"));
    // ---- hour end: peak candidate
    if (hNow != lastHour) {
      double kwh = flg ? -1 : hImp / 1000.0;                    // a flagged hour: no candidate
      flg = false;
      if (kwh > mPeak) { mPeak = kwh; peakT = stamp(lastHour); }
      if (kwh >= 0 && (nd == 0 || kwh > dayBest[nd - 1] || dayBest[nd - 1] < 0)) {
        if (nd == 0) nd = 1;
        if (kwh > dayBest[nd - 1]) { dayBest[nd - 1] = kwh; dayStamp[nd - 1] = stamp(lastHour); }
      }
      hImp = 0; costP = costH; costH = 0; lastHour = hNow;
      for (int i = 0; i < N; i++) eh[i] = 0;
    }
    if (b("flImp")) flg = true;
    // ---- day end, month
    if (dNow != lastDay) {
      dayCount += 1; lastDay = dNow; co2D = 0; costD = 0;
      for (int i = 0; i < N; i++) ed[i] = 0;
      if (nd < 40) { nd += 1; dayBest[nd - 1] = -1; dayStamp[nd - 1] = ""; }
      if (!b("station") && dayCount % Math.max(1, (int) Math.round(p("mDays"))) == 0) newMonth();
    }
    boolean roll = b("monthRoll");
    if (roll && !lastRoll) newMonth();
    lastRoll = roll;
    if (b("station")) { int rm = BAbsTime.now().getMonth().getOrdinal(); if (lastRealMonth >= 0 && rm != lastRealMonth) newMonth(); lastRealMonth = rm; }
    // ---- energy and cost from the booked totals
    double ti = n("tImp"), te = n("tExp");
    double di = ti - lastImp, de = te - lastExp;
    if (first || di < 0 || di > 1e6) di = 0;
    if (first || de < 0 || de > 1e6) de = 0;
    first = false; lastImp = ti; lastExp = te;
    hImp += di;
    boolean pOk = valid("cNow") && valid("eNow");
    if (pOk) {
      double c = di / 1000.0 * n("cNow") - de / 1000.0 * n("eNow");
      costH += c; costD += c / 100.0; costM += c / 100.0;
    } else unpr += (di + de) / 1000.0;
    co2D += di / 1000.0 * n("co2") / 1000.0;
    for (int i = 0; i < N; i++) {
      double k = Math.max(0, n("kw_" + ch[i])) * dt / 3600.0;
      eh[i] += k; ed[i] += k; em[i] += k;
      out("eh_" + ch[i], Math.round(eh[i] * 1000) / 1000.0); out("ed_" + ch[i], Math.round(ed[i] * 100) / 100.0);
      out("em_" + ch[i], Math.round(em[i] * 10) / 10.0);
    }
    // ---- top three on different days
    double[] b3 = {-1, -1, -1}; String[] s3 = {"", "", ""};
    for (int k = 0; k < nd; k++) {
      double v = dayBest[k];
      if (v > b3[0]) { b3[2] = b3[1]; s3[2] = s3[1]; b3[1] = b3[0]; s3[1] = s3[0]; b3[0] = v; s3[0] = dayStamp[k]; }
      else if (v > b3[1]) { b3[2] = b3[1]; s3[2] = s3[1]; b3[1] = v; s3[1] = dayStamp[k]; }
      else if (v > b3[2]) { b3[2] = v; s3[2] = dayStamp[k]; }
    }
    String top = "";
    double tsum = 0; int tn = 0;
    for (int k = 0; k < 3; k++) if (b3[k] >= 0) { top += (top.length() > 0 ? " / " : "") + (Math.round(b3[k] * 10) / 10.0) + " kWh " + s3[k]; tsum += b3[k]; tn++; }
    // ---- self-consumption, self-sufficiency
    double dPv = n("dPv"), dEx = n("dExp"), dCons = n("dImp") - dEx + dPv;
    double mPv = n("mPv"), mEx = n("mExp"), mCons = n("mImp") - mEx + mPv;
    if (dPv > 0) out("scDay", Math.round((dPv - dEx) / dPv * 1000) / 10.0); else outNull("scDay");
    if (dCons > 0) out("ssDay", Math.round((dPv - dEx) / dCons * 1000) / 10.0); else outNull("ssDay");
    if (mPv > 0) out("scMonth", Math.round((mPv - mEx) / mPv * 1000) / 10.0); else outNull("scMonth");
    if (mCons > 0) out("ssMonth", Math.round((mPv - mEx) / mCons * 1000) / 10.0); else outNull("ssMonth");
    out("hImp", Math.round(hImp) / 1000.0); out("mPeak", Math.round(mPeak * 1000) / 1000.0); outS("mPeakT", peakT);
    outS("top3", top.length() > 0 ? top : "-"); out("top3Mean", tn > 0 ? Math.round(tsum / tn * 100) / 100.0 : 0);
    out("costH", Math.round(costH * 10) / 10.0); out("costP", Math.round(costP * 10) / 10.0);
    out("costD", Math.round(costD * 100) / 100.0); out("costM", Math.round(costM * 100) / 100.0);
    out("unpriced", Math.round(unpr * 1000) / 1000.0); out("co2D", Math.round(co2D * 10) / 10.0);
    out("month", month); out("dayCount", dayCount);
  }
