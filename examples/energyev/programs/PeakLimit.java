  // PeakLimit: the peak power limit (the full prompt, "Peak power limit", "Shedding ladder"). The tariff period is
  // a FIXED window of periodMin model minutes from the model week's start (60 = the clock hour). Every tick:
  //   E    import energy of the running period, kWh (integral of max(pw, 0); pw = main meter kW, import positive)
  //   P1   mean import of the last 60 model s, kW;  tRem = seconds left in the period
  //   Pfc  = (E + P1 x tRem / 3600) / (T / 3600) kW;   lim = limit, or max(limit, mPeak) with `raise` (the month's
  //        highest period so far: a peak below one already billed costs nothing)
  //   shed: Pfc > lim x (1 - shedPct %) for shedS s -> the first stage (ladder order) that is not shed, has
  //        something to shed (av), is not inside its minimum on time and has not come back at max off this
  //        period; the timer starts again after each shed. Nothing left and still over for shedS -> alm
  //        ("peak limit not reachable"; the never-shed loads are not on the ladder at all).
  //   restore: the LAST shed stage, once its minimum off time is over, when Pfc + its kW x tRem / T < lim x (1 -
  //        restPct %) for restS s. Reverse order: one at a time, the timer starts again after each.
  //   max off: a shed stage that reaches its maximum off time comes back (even in the blocked minutes) and stays
  //        on for the rest of the period; the next stage is shed at once if still over.
  //   no shed or restore decision in the last blockS s of the period.
  // Ladder from property `lad` ("id:kind:kW:minOff:maxOff:minOn;..." s, maxOff 0 = none), ids in `stg`. Kinds:
  //   ev3 (EV class 3 to 0: available while a class-3 charger has an offer; its kW = their offers x 3 x 230 V),
  //   ev6 (every EV to 6 A: available while an offer is above 6 A; kW = the amperes above 6 x 3 x 230 V),
  //   loads (available while av_<id>, from the loads' commands; kW from the data). The kW is taken at the shed.
  // Per stage: sh_ shed, st_ 0 on / 1 shed / 2 minimum on running / 3 back at max off (locked this period),
  // lf_ seconds left of the running minimum or maximum time. log "S1+@model s" / "S1-@" / "S1x@" (max off).
  // The running period's energy survives a restart: `e` and the period id `pid` are output slots; init takes `e`
  // back when `pid` is the running period, and a value written into `e` from outside (keep.py after an apply) is
  // taken over; a `pid` written from outside that is not the running period drops it again. While pw is not valid
  // the energy goes on with the last good 1 min mean (a gap is not counted as 0 kW).
  String[] sg, ch, kind; int NS, N; double[] kw, mnOff, mxOff, mnOn, offT, onT, kwShed; boolean[] sh, lock, was;
  double[] bt = new double[512], bp = new double[512]; int bn;
  double e, ePrev, overT, restT, upS, p1Last, eW, pW; long lastPid; boolean forceNext; String log;
  void init() {
    sg = getString("stg").split(","); NS = sg.length; ch = getString("chs").split(","); N = ch.length;
    kind = new String[NS]; kw = new double[NS]; mnOff = new double[NS]; mxOff = new double[NS]; mnOn = new double[NS];
    String[] ld = getString("lad").split(";");
    for (int k = 0; k < NS; k++) {
      String[] f = ld[k].split(":");
      kind[k] = f[1]; kw[k] = Double.parseDouble(f[2]); mnOff[k] = Double.parseDouble(f[3]);
      mxOff[k] = Double.parseDouble(f[4]); mnOn[k] = Double.parseDouble(f[5]);
    }
    offT = new double[NS]; onT = new double[NS]; kwShed = new double[NS]; sh = new boolean[NS]; lock = new boolean[NS];
    was = new boolean[NS];
    for (int k = 0; k < NS; k++) onT[k] = 1e9;
    bn = 0; e = 0; ePrev = 0; overT = 0; restT = 0; upS = 0; lastPid = -1; forceNext = false; log = ""; p1Last = 0;
    long pid0 = (long) Math.floor(n("weekHour") * 3600 / Math.max(60, n("periodMin") * 60));
    if (n("pid") == pid0 && n("e") > 0) { e = n("e"); lastPid = pid0; }       // a restart inside the same period
    eW = n("e"); pW = n("pid");
  }
  void note(String s) { log = log + (log.length() > 0 ? " " : "") + s + "@" + Math.round(n("modelS")); if (log.length() > 600) log = log.substring(log.length() - 600); }
  boolean avail(int k) {
    if (kind[k].equals("ev3")) { for (int i = 0; i < N; i++) if (n("cl_" + ch[i]) >= 2.5 && n("of_" + ch[i]) > 0) return true; return false; }
    if (kind[k].equals("ev6")) { for (int i = 0; i < N; i++) if (n("of_" + ch[i]) > 6) return true; return false; }
    return b("av_" + sg[k]);
  }
  double kwNow(int k) {
    double s = 0;
    if (kind[k].equals("ev3")) { for (int i = 0; i < N; i++) if (n("cl_" + ch[i]) >= 2.5) s += n("of_" + ch[i]) * 0.69; return s; }
    if (kind[k].equals("ev6")) { for (int i = 0; i < N; i++) s += Math.max(0, n("of_" + ch[i]) - 6) * 0.69; return s; }
    return kw[k];
  }
  void step(double dt) {
    upS += dt;
    double T = Math.max(60, n("periodMin") * 60);
    double ws = n("weekHour") * 3600;
    long pid = (long) Math.floor(ws / T);
    double tRem = T - (ws - pid * T);
    double eS = n("e"), pS = n("pid");                         // written from outside since the last tick?
    if (pS != pW && pS != pid) { e = 0; lastPid = pid; }      // another period's energy: not this one
    else if (eS != eW && pS == pid) { e = eS; lastPid = pid; }
    if (pid != lastPid) {
      if (lastPid >= 0) ePrev = e;
      e = 0; lastPid = pid;
      for (int k = 0; k < NS; k++) lock[k] = false;
    }
    boolean pOk = valid("pw") && !bad(n("pw"));
    double pw = pOk ? n("pw") : 0;
    e += (pOk ? Math.max(0, pw) : p1Last) * dt / 3600;          // a gap: the last good 1 min mean
    // the 1 min mean: samples of (dt, P), the oldest dropped beyond 60 s (no samples while pw is not valid)
    if (pOk) {
      if (bn == 512) { for (int k = 1; k < 512; k++) { bt[k - 1] = bt[k]; bp[k - 1] = bp[k]; } bn = 511; }
      bt[bn] = dt; bp[bn] = pw; bn++;
    }
    double tt = 0, pe = 0;
    int first = 0;
    for (int k = bn - 1; k >= 0; k--) { tt += bt[k]; pe += bt[k] * bp[k]; if (tt >= 60) { first = k; break; } }
    if (first > 0) { for (int k = first; k < bn; k++) { bt[k - first] = bt[k]; bp[k - first] = bp[k]; } bn -= first; }
    double p1 = tt > 0 ? Math.max(0, pe / tt) : 0;
    if (pOk) p1Last = p1;
    double fc = (e + p1 * tRem / 3600) / (T / 3600);
    double lim = n("limit");
    if (b("raise") && valid("mPeak") && n("mPeak") > lim) lim = n("mPeak");
    boolean block = tRem <= n("blockS");
    boolean over = pOk && fc > lim * (1 - n("shedPct") / 100);
    for (int k = 0; k < NS; k++) { if (sh[k]) offT[k] += dt; else onT[k] += dt; }
    // ---- maximum off: back, locked for this period, the next one at once
    for (int k = 0; k < NS; k++) {
      if (sh[k] && mxOff[k] > 0 && offT[k] >= mxOff[k]) {
        sh[k] = false; onT[k] = 0; lock[k] = true; forceNext = true; note(sg[k] + "x");
      }
    }
    // ---- shed
    boolean exhausted = false;
    if (over && !block) overT += dt; else overT = 0;
    if (over && !block && (overT >= n("shedS") || forceNext)) {
      int f = -1;
      for (int k = 0; k < NS && f < 0; k++)
        if (!sh[k] && !lock[k] && !(was[k] && onT[k] < mnOn[k]) && avail(k)) f = k;
      if (f >= 0) {
        kwShed[f] = kwNow(f); sh[f] = true; was[f] = true; offT[f] = 0; overT = 0; restT = 0; note(sg[f] + "+");
      } else exhausted = true;
      forceNext = false;                                       // one stage for one return at max off
    }
    if (!over) forceNext = false;
    if (over) {
      boolean any = false;
      for (int k = 0; k < NS; k++) if (!sh[k] && !lock[k] && !(was[k] && onT[k] < mnOn[k]) && avail(k)) any = true;
      if (!any) exhausted = true;
    }
    boolean alm = over && exhausted && overT >= n("shedS");
    // ---- restore: the last shed stage
    int last = -1;
    for (int k = 0; k < NS; k++) if (sh[k]) last = k;
    if (last >= 0 && !block && pOk && offT[last] >= mnOff[last]
        && fc + kwShed[last] * tRem / T < lim * (1 - n("restPct") / 100)) restT += dt;
    else restT = 0;
    if (last >= 0 && restT >= n("restS")) { sh[last] = false; onT[last] = 0; restT = 0; overT = 0; note(sg[last] + "-"); }
    // ---- outputs
    int nSh = 0;
    for (int k = 0; k < NS; k++) {
      if (sh[k]) nSh++;
      int st = sh[k] ? 1 : lock[k] ? 3 : (was[k] && onT[k] < mnOn[k]) ? 2 : 0;
      double left = 0;
      if (sh[k]) left = mxOff[k] > 0 ? mxOff[k] - offT[k] : Math.max(0, mnOff[k] - offT[k]);
      else if (st == 2) left = mnOn[k] - onT[k];
      outB("sh_" + sg[k], sh[k]); out("st_" + sg[k], st); out("lf_" + sg[k], Math.max(0, Math.round(left)));
      outB("mo_" + sg[k], st == 2); outB("mx_" + sg[k], st == 3);
    }
    eW = Math.round(e * 1000) / 1000.0; pW = lastPid;
    out("e", eW); out("pid", pW); out("ePrev", Math.round(ePrev * 1000) / 1000.0);
    out("p1", Math.round(p1 * 100) / 100.0); out("fc", Math.round(fc * 100) / 100.0); out("lim", lim);
    out("tRem", Math.round(tRem)); out("nShed", nSh); outB("over", over); outB("block", block);
    outB("alm", alm && upS >= 60); outS("log", log);
    // ---- HMI outputs (the price page only; the ladder above does not read them): sf00..sf23 true for an hour of
    //      today (model clock) in which a stage was shed, kept until midnight; sf24..sf47 (tomorrow) stay false:
    //      the ladder plans nothing ahead. A restart of the Program forgets the past hours.
    double whH = n("weekHour");
    if (!bad(whH) && whH >= 0) {
      int dH = (int) Math.floor(whH / 24), hH = Math.min(23, (int) Math.floor(whH - 24 * dH));
      if (dH != shDayH) { java.util.Arrays.fill(shedH, false); shDayH = dH; }
      if (nSh > 0) shedH[hH] = true;
    }
    for (int k = 0; k < 48; k++) outB("sf" + hhH(k), shedH[k]);
    // ---- end of the HMI outputs
  }
  boolean[] shedH = new boolean[48]; int shDayH = -9;                 // HMI outputs: shed hours of today
  String hhH(int k) { return (k < 10 ? "0" : "") + k; }
