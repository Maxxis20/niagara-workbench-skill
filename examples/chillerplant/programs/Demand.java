  // Demand: plant demand and trim-and-respond requests from the consumers' valves (names in `cons`; inputs
  // v_<name> in %, bad_<name> valve signal faulted). Demand on: a good valve >= onPct for onDelay s; off: every good
  // valve < offPct for offDelay s. A consumer requests while its valve is > reqHi, releases below reqLo; the
  // consumer named in `ahu` counts double while ahuDev (supply air minus set value, K) > ahuK for ahuDelay s.
  // A faulted valve gives no request and no demand.
  String[] cs; boolean[] rq; double tOn, tOff, tAhu;
  void init() { cs = getString("cons").split(","); rq = new boolean[cs.length]; tOn = 0; tOff = 0; tAhu = 0; }
  void step(double dt) {
    boolean anyOn = false, allLow = true;
    if (n("ahuDev") > n("ahuK")) tAhu += dt; else tAhu = 0;
    boolean dbl = tAhu >= n("ahuDelay");
    int req = 0;
    String ahu = getString("ahu");
    for (int k = 0; k < cs.length; k++) {
      String c = cs[k];
      double v = n("v_" + c);
      if (b("bad_" + c)) { rq[k] = false; outB("r_" + c, false); continue; }
      if (v >= n("onPct")) anyOn = true;
      if (v >= n("offPct")) allLow = false;
      if (v > n("reqHi")) rq[k] = true; else if (v < n("reqLo")) rq[k] = false;
      outB("r_" + c, rq[k]);
      if (rq[k]) req += (c.equals(ahu) && dbl) ? 2 : 1;
    }
    if (anyOn) tOn += dt; else tOn = 0;
    if (allLow) tOff += dt; else tOff = 0;
    boolean d = b("demand");
    if (!d && tOn >= n("onDelay")) d = true;
    if (d && tOff >= n("offDelay")) d = false;
    outB("demand", d); out("requests", req); outB("ahuDouble", dbl);
    out("offTimer", Math.round(tOff));
  }
