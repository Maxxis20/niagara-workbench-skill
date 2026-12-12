  // SiteBudget: the site power budget and the price signal (the full prompt, SITE). Every tick:
  //   flex   = present kW of the flexible loads: pOut (outlets), pSnowR + pSnowE (snow melting), pSauna, pDry (the
  //            drying heater), pEv (the EV points); avail = pmax - (pw - flex) (the full prompt, SITE: "available for flexible
  //            loads"); base = pw - flex. over = pw > pmax (pw = the main meter, kW).
  //   shed   over for shedS s -> the next step of the ladder `ids` (EV6, EVP, DRY, SAUNA, OUT, SNOW) that is not shed
  //          and has DEMAND; the timer starts again after each step (one step per shedS). Demand: the sauna's session
  //          (dSauna, when hasDS = 1) and the drying room's RH demand (dDry, when hasDD = 1): a thermostat or RH
  //          cycle that happens to be off at that instant is still the same load (shed kW = the rated kSauna / kDry
  //          when it is off); without those links, and for outlets, snow and EV, a load that drew power within the
  //          last memS s. OUT caps the outlets at what they draw minus the excess minus the margin (Outlet_kW_Max);
  //          SNOW caps melting at 50 % (never off) for at most snowMaxS, then it is back at 100 % and locked out of
  //          the ladder for the same time (a rising `reset` ends the lock). Over with nothing left to shed for shedS
  //          -> alm ("budget not reachable").
  //   restore the LAST shed step when it has been shed minOffS, restS have passed since the last change, the meter
  //          is good and pw + that step's kW (taken at the shed) <= pmax - margin: one step per restS, reverse order.
  //   meter  pw not valid (or pmax not above 0): no shed and no restore decision (the present state is held),
  //          meterBad after a 60 s start grace (alarm). No decision at all in the first 10 s after a start (inputs
  //          not yet linked read 0).
  //   price  priceIn 0 cheap / 1 normal / 2 expensive, written from outside together with priceBeat (+1 per write);
  //          a change of either after the first tick is a fresh write (the first tick only takes the values in, so a
  //          value kept over an apply is not "fresh"). Older than staleS (2 h) or not 0/1/2 -> 1 (normal); stale until
  //          the first write after a start. Effects here: EV at evMin (6 A) while expensive, evMax (16 A) else.
  // Outputs for the loads: snowCap (100 / 50 %), outMax (kW; noLimit = no cap from the site), saunaOk, dryOk, evA
  // (16 / 6 / 0 A), price (0/1/2 effective), priceText (CHEAP / NORMAL / EXPENSIVE / STALE). sh_<id> per step,
  // nShed, level (text), lockMin (minutes left of the snow lock), log "EV6+@<model s>" shed, "-" restore, "x" snow
  // back at its maximum time.
  String[] ids; int NS; boolean[] sh; double[] offT, kwShed; double overT, sinceChg, upS, snowLock, ageS, beat0, pin0, outCap;
  double seenOut, seenSnow, seenSauna, seenDry; boolean first = true, rst0 = true;
  int iEV6, iEVP, iDRY, iSAU, iOUT, iSNOW;
  String log;
  void init() {
    ids = getString("ids").split(","); NS = ids.length; sh = new boolean[NS]; offT = new double[NS]; kwShed = new double[NS];
    overT = 0; sinceChg = 1e9; upS = 0; snowLock = 0; ageS = 1e9; outCap = 0; log = "";
    seenOut = 1e9; seenSnow = 1e9; seenSauna = 1e9; seenDry = 1e9;
    iEV6 = ix("EV6"); iEVP = ix("EVP"); iDRY = ix("DRY"); iSAU = ix("SAUNA"); iOUT = ix("OUT"); iSNOW = ix("SNOW");
  }
  int ix(String s) { for (int k = 0; k < NS; k++) if (ids[k].equals(s)) return k; return -1; }
  boolean shd(int k) { return k >= 0 && sh[k]; }
  double pv(String s) { return valid(s) && !bad(n(s)) ? Math.max(0, n(s)) : 0; }
  void note(String s) { log = log + (log.length() > 0 ? " " : "") + s + "@" + Math.round(n("modelS")); if (log.length() > 600) log = log.substring(log.length() - 600); }
  void step(double dt) {
    upS += dt; sinceChg += dt;
    // ---- price
    double pin = n("priceIn"), beat = n("priceBeat");
    if (first) { beat0 = beat; pin0 = pin; first = false; }
    if (beat != beat0 || pin != pin0) { ageS = 0; beat0 = beat; pin0 = pin; } else ageS += dt;
    boolean stale = ageS >= n("staleS");
    boolean pValid = valid("priceIn") && (pin == 0 || pin == 1 || pin == 2);
    int price = (!stale && pValid) ? (int) pin : 1;
    double evMax = n("evMax"), evMin = n("evMin");
    double evNow = price == 2 ? evMin : evMax;
    // ---- budget
    double pOut = pv("pOut"), pSnow = pv("pSnowR") + pv("pSnowE"), pSauna = pv("pSauna"), pDry = pv("pDry"), pEv = pv("pEv");
    double flex = pOut + pSnow + pSauna + pDry + pEv;
    double mem = n("memS");
    seenOut = pOut > 0.1 ? 0 : seenOut + dt; seenSnow = pSnow > 0.1 ? 0 : seenSnow + dt;
    seenSauna = pSauna > 0.1 ? 0 : seenSauna + dt; seenDry = pDry > 0.1 ? 0 : seenDry + dt;
    boolean dSau = p("hasDS") > 0.5 ? (valid("dSauna") && b("dSauna")) : seenSauna < mem;
    boolean dDr = p("hasDD") > 0.5 ? (valid("dDry") && b("dDry")) : seenDry < mem;
    double pmax = n("pmax"), mg = n("margin");
    boolean pOk = valid("pw") && !bad(n("pw")) && pmax > 0;
    double pw = n("pw");
    boolean ready = upS >= 10;
    boolean over = pOk && ready && pw > pmax;
    for (int k = 0; k < NS; k++) if (sh[k]) offT[k] += dt;
    if (snowLock > 0) snowLock -= dt;
    boolean rst = valid("reset") && b("reset");
    if (rst && !rst0) snowLock = 0;
    rst0 = rst;
    if (shd(iSNOW) && offT[iSNOW] >= n("snowMaxS")) { sh[iSNOW] = false; snowLock = n("snowMaxS"); sinceChg = 0; note("SNOWx"); }
    if (over) overT += dt; else overT = 0;
    int f = -1;
    for (int k = 0; k < NS && f < 0; k++) {
      if (sh[k]) continue;
      boolean av = k == iEV6 ? (pEv > 0.5 && evNow > evMin) : k == iEVP ? pEv > 0.5 : k == iDRY ? dDr
          : k == iSAU ? dSau : k == iOUT ? seenOut < mem : k == iSNOW ? (seenSnow < mem && snowLock <= 0) : false;
      if (av) f = k;
    }
    if (over && overT >= n("shedS") && f >= 0) {
      double ex = pw - pmax;
      kwShed[f] = f == iEV6 ? pEv * (1 - evMin / Math.max(evMin, evMax)) : f == iEVP ? pEv
          : f == iDRY ? Math.max(pDry, n("kDry")) : f == iSAU ? Math.max(pSauna, n("kSauna"))
          : f == iOUT ? Math.min(pOut, ex + mg) : 0.5 * pSnow;
      if (f == iOUT) outCap = Math.max(0, Math.round((pOut - ex - mg) * 10) / 10.0);
      sh[f] = true; offT[f] = 0; overT = 0; sinceChg = 0; note(ids[f] + "+");
    }
    boolean alm = over && f < 0 && overT >= n("shedS") && upS >= 60;
    int last = -1;
    for (int k = 0; k < NS; k++) if (sh[k]) last = k;
    if (last >= 0 && pOk && ready && !over && offT[last] >= n("minOffS") && sinceChg >= n("restS")
        && pw + kwShed[last] <= pmax - mg) {
      sh[last] = false; sinceChg = 0; note(ids[last] + "-");
    }
    // ---- outputs
    int nSh = 0; String lv = "";
    for (int k = 0; k < NS; k++) { outB("sh_" + ids[k], sh[k]); if (sh[k]) { nSh++; lv = lv + (lv.length() > 0 ? " " : "") + ids[k]; } }
    double evA = shd(iEVP) ? 0 : shd(iEV6) ? evMin : evNow;
    out("snowCap", shd(iSNOW) ? 50 : 100);
    out("outMax", shd(iOUT) ? outCap : n("noLimit"));
    outB("saunaOk", !shd(iSAU)); outB("dryOk", !shd(iDRY)); out("evA", evA);
    out("price", price); outB("stale", stale); out("ageMin", ageS > 6e5 ? -1 : Math.round(ageS / 6.0) / 10.0);
    outS("priceText", stale ? "STALE" : !pValid ? "NORMAL (invalid)" : price == 0 ? "CHEAP" : price == 2 ? "EXPENSIVE" : "NORMAL");
    out("flex", Math.round(flex * 100) / 100.0); out("avail", Math.round((pmax - (pw - flex)) * 100) / 100.0);
    out("base", Math.round((pw - flex) * 100) / 100.0);
    outB("over", over); outB("alm", alm); outB("meterBad", !pOk && upS >= 60); out("nShed", nSh);
    out("lockMin", Math.max(0, Math.round(snowLock / 6.0) / 10.0));
    outS("level", nSh == 0 ? "nothing shed" : lv); outS("log", log);
  }
