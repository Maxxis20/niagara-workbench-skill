  // GroupLimit: the outlet feeder's power limit over every place in `ids` (outlets.json). Units: each place's engine
  // heater (rq_<id>, planned kW kwE_<id>) and cabin socket (rc_<id>, kwC_<id>). The limit = min(feederKw, flexKw)
  // (flexKw: what the site budget leaves for the outlets). Rank: engines before cabins, then closest departure
  // (pr_<id> minutes, in prBin bins so similar departures share), then the least served in this session (rotation).
  // Over the limit: the worst-ranked granted units off at once. While some unit waits, every `sliceS` the set is
  // planned again from the rank (the served ones go to the back): the rest rotate. Starts: at most maxStarts per
  // startWinS. Grants g_<id> / gc_<id> feed the contactor And blocks of each place.
  String[] ids;
  boolean[] gE, gC;
  double[] sE, sC;
  double sliceT, rot, now;
  double[] starts = new double[64];
  int ns;
  String log = "";
  double maxSt; boolean lastArm;
  void init() {
    ids = getString("ids").split(",");
    gE = new boolean[ids.length]; gC = new boolean[ids.length]; sE = new double[ids.length]; sC = new double[ids.length];
  }
  int recent() {
    int c = 0;
    for (int i = 0; i < ns; i++) if (now - starts[i] < n("startWinS")) c++;
    return c;
  }
  void started() {
    if (ns == starts.length) { System.arraycopy(starts, 1, starts, 0, ns - 1); ns--; }
    starts[ns++] = now;
  }
  // rank key: lower is better
  double key(int i, boolean cab) {
    double pr = n("pr_" + ids[i]);
    double bin = Math.floor(Math.max(0, Math.min(pr, 9000)) / Math.max(1, n("prBin")));
    return (cab ? 1e9 : 0) + bin * 1e5 + Math.min(99999, cab ? sC[i] : sE[i]);
  }
  void step(double dt) {
    now += dt;
    int m = ids.length;
    double lim = Math.min(n("feederKw"), n("flexKw"));
    if (!(lim >= 0)) lim = n("feederKw");
    double sum = 0;
    int wait = 0;
    for (int i = 0; i < m; i++) {
      String id = ids[i];
      if (!b("rq_" + id)) { gE[i] = false; sE[i] = 0; }
      if (!b("rc_" + id)) { gC[i] = false; sC[i] = 0; }
      if (gE[i]) { sum += n("kwE_" + id); sE[i] += dt; }
      if (gC[i]) { sum += n("kwC_" + id); sC[i] += dt; }
      if (b("rq_" + id) && !gE[i]) wait++;
      if (b("rc_" + id) && !gC[i]) wait++;
    }
    // ---- over the limit: the worst granted off at once
    while (sum > lim + 1e-6) {
      int w = -1; boolean wc = false; double wk = -1;
      for (int i = 0; i < m; i++) {
        if (gC[i] && key(i, true) > wk) { wk = key(i, true); w = i; wc = true; }
        if (gE[i] && key(i, false) > wk) { wk = key(i, false); w = i; wc = false; }
      }
      if (w < 0) break;
      if (wc) { gC[w] = false; sum -= n("kwC_" + ids[w]); } else { gE[w] = false; sum -= n("kwE_" + ids[w]); }
      wait++;
    }
    // ---- rotation: every slice while units wait, plan the set again by rank
    if (wait > 0) sliceT += dt; else sliceT = 0;
    if (wait > 0 && sliceT >= n("sliceS")) {
      sliceT = 0; rot++;
      boolean[] dE = new boolean[m], dC = new boolean[m], cE = new boolean[m], cC = new boolean[m];
      double s2 = 0;
      for (int pass = 0; pass < 2 * m; pass++) {      // greedy by rank over every requesting unit
        int bi = -1; boolean bc = false; double bk = 1e18;
        for (int i = 0; i < m; i++) {
          if (b("rq_" + ids[i]) && !cE[i] && key(i, false) < bk) { bk = key(i, false); bi = i; bc = false; }
          if (b("rc_" + ids[i]) && !cC[i] && key(i, true) < bk) { bk = key(i, true); bi = i; bc = true; }
        }
        if (bi < 0) break;
        if (bc) cC[bi] = true; else cE[bi] = true;
        double kw = n((bc ? "kwC_" : "kwE_") + ids[bi]);
        if (s2 + kw > lim + 1e-6) continue;
        if (bc) dC[bi] = true; else dE[bi] = true;
        s2 += kw;
      }
      int off = 0;
      for (int i = 0; i < m; i++) {
        if (gE[i] && !dE[i]) { gE[i] = false; sum -= n("kwE_" + ids[i]); off++; }
        if (gC[i] && !dC[i]) { gC[i] = false; sum -= n("kwC_" + ids[i]); off++; }
      }
      log = "rotation " + (long) rot + ": " + off + " unit(s) off, " + wait + " waiting";
    }
    // ---- fill: waiting units by rank into the free capacity, at most maxStarts per window
    for (int pass = 0; pass < 2 * m; pass++) {
      if (recent() >= (int) n("maxStarts")) break;
      int bi = -1; boolean bc = false; double bk = 1e18;
      for (int i = 0; i < m; i++) {
        String id = ids[i];
        if (b("rq_" + id) && !gE[i] && sum + n("kwE_" + id) <= lim + 1e-6 && key(i, false) < bk) { bk = key(i, false); bi = i; bc = false; }
        if (b("rc_" + id) && !gC[i] && sum + n("kwC_" + id) <= lim + 1e-6 && key(i, true) < bk) { bk = key(i, true); bi = i; bc = true; }
      }
      if (bi < 0) break;
      if (bc) { gC[bi] = true; sum += n("kwC_" + ids[bi]); } else { gE[bi] = true; sum += n("kwE_" + ids[bi]); }
      started();
    }
    int on = 0, wt = 0;
    for (int i = 0; i < m; i++) {
      String id = ids[i];
      outB("g_" + id, gE[i]); outB("gc_" + id, gC[i]);
      if (gE[i]) on++;
      if ((b("rq_" + id) && !gE[i]) || (b("rc_" + id) && !gC[i])) wt++;
    }
    out("limitKw", r3(lim)); out("plannedKw", r3(sum)); out("nOn", on); out("nWait", wt);
    boolean a = b("arm");
    if (a && !lastArm) maxSt = 0;
    lastArm = a;
    if (a && recent() > maxSt) maxSt = recent();
    out("starts10", recent()); out("maxStarts10", maxSt); out("rotations", rot);
    outS("log", log);
  }
