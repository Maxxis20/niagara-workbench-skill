  // Staging: which chillers run. Stage sets as masks (1 CH01, 2 CH02, 3 both); lead CH01: 1 -> 2 -> 3, lead CH02:
  // 2 -> 3. Only stages whose chillers are all available count. Up: supply > sp + upK for upDelay, or summed
  // load >= upLoad x stage capacity for upDelay (only with useLoad), or supply > sp + fastK for fastDelay. Down:
  // load < downLoad x capacity of the next lower stage for downDelay and supply <= sp + downK. At least `gap` s
  // between changes. A chiller that becomes unavailable leaves at once: the smallest stage without it that has
  // the same capacity or more (else the largest) is taken. Changing sets: the new chillers start first, the old
  // ones are dropped once all new ones run (CH01 -> CH02). Rotation: on evRot at stage <= 1 with leadSel auto,
  // the lead swaps if it has rotThr h more than the other. tSup bad (tOk false): the stage holds.
  // log: the last stage changes as "model-s:mask" (the test checks the gaps from it).
  int cur, lead; double tUp, tUpL, tFast, tDown, tGap, tm; boolean lastRot; String log;
  void init() { cur = 0; lead = 1; tUp = 0; tUpL = 0; tFast = 0; tDown = 0; tGap = 1e9; tm = 0; lastRot = b("rot"); log = ""; }
  double cap(int m) { return ((m & 1) != 0 ? n("cap1") : 0) + ((m & 2) != 0 ? n("cap2") : 0); }
  int[] table(int avail) {
    int[] t = lead == 1 ? new int[] {1, 2, 3} : new int[] {2, 3};
    int k = 0; int[] r = new int[t.length];
    for (int i = 0; i < t.length; i++) if ((t[i] & ~avail) == 0) r[k++] = t[i];
    int[] o = new int[k]; for (int i = 0; i < k; i++) o[i] = r[i];
    return o;
  }
  int idx(int[] t, int m) { for (int i = 0; i < t.length; i++) if (t[i] == m) return i; return -1; }
  void change(int m, boolean normal) {
    if (m == cur) return;
    cur = m; tUp = 0; tUpL = 0; tFast = 0; tDown = 0;
    if (normal) tGap = 0;
    String e = Math.round(tm) + ":" + m + (normal ? "" : "f");
    log = log.length() == 0 ? e : log + "," + e;
    if (log.length() > 400) log = log.substring(log.indexOf(',') + 1);
    out("changes", n("changes") + 1);
  }
  void step(double dt) {
    tm += dt; tGap += dt;
    int avail = (b("av1") ? 1 : 0) | (b("av2") ? 2 : 0);
    int runm = (b("run1") ? 1 : 0) | (b("run2") ? 2 : 0);
    int ls = (int) Math.round(n("leadSel"));
    if ((ls == 1 || ls == 2) && (ls & avail) != 0) lead = ls;   // a lead fixed by the operator holds only while that chiller is available
    else if ((lead & avail) == 0 && ((3 - lead) & avail) != 0) lead = 3 - lead;
    int[] t = table(avail);
    boolean rot = b("rot");
    if (rot && !lastRot && ls == 0 && (cur == 0 || cur == lead)) {
      double h1 = n("h1"), h2 = n("h2");
      double hl = lead == 1 ? h1 : h2, ho = lead == 1 ? h2 : h1;
      if (hl - ho >= n("rotThr") && ((3 - lead) & avail) != 0) {
        lead = 3 - lead; t = table(avail);
        if (cur != 0) change(lead, false);
        outS("rotLog", Math.round(tm) + ": lead CH0" + lead);
      }
    }
    lastRot = rot;
    if (!b("en") || t.length == 0) { if (cur != 0) change(0, false); }
    else {
      if (cur == 0) change(t[0], false);
      else if ((cur & ~avail) != 0) {           // a chiller of the stage left the table
        int best = -1;
        for (int i = 0; i < t.length; i++) if (cap(t[i]) >= cap(cur) - 0.01) { best = t[i]; break; }
        if (best < 0) best = t[t.length - 1];
        change(best, false);
      }
      int i = idx(t, cur);
      if (i < 0) { change(t[0], false); i = 0; }
      double ts = n("tSup"), sp = n("sp");
      double load = (b("run1") ? n("load1") * n("cap1") / 100 : 0) + (b("run2") ? n("load2") * n("cap2") / 100 : 0);
      boolean tok = b("tOk");
      boolean settled = (runm & cur) == cur;
      if (tok && settled) {
        tUp = ts > sp + n("upK") ? tUp + dt : 0;
        tFast = ts > sp + n("fastK") ? tFast + dt : 0;
        tUpL = b("useLoad") && load >= n("upLoad") * cap(cur) ? tUpL + dt : 0;
        boolean lower = i > 0;
        tDown = lower && load < n("downLoad") * cap(t[i - 1]) && ts <= sp + n("downK") ? tDown + dt : 0;
        boolean up = i < t.length - 1 && (tUp >= n("upDelay") || tUpL >= n("upDelay") || tFast >= n("fastDelay"));
        if (up && tGap >= n("gap")) change(t[i + 1], true);
        else if (lower && tDown >= n("downDelay") && tGap >= n("gap")) change(t[i - 1], true);
      } else { tUp = 0; tUpL = 0; tFast = 0; tDown = 0; }
    }
    int req = cur | (((runm & cur) == cur) ? 0 : (runm & ~cur & avail));
    outB("req1", (req & 1) != 0); outB("req2", (req & 2) != 0);
    out("stage", cur == 0 ? 0 : idx(t, cur) + 1); out("mask", cur); out("stageCap", cap(cur)); out("lead", lead);
    out("upTimer", Math.round(Math.max(tUp, Math.max(tUpL, tFast)))); out("downTimer", Math.round(tDown));
    out("sinceChange", Math.round(Math.min(tGap, 1e6)));
    outS("log", log);
  }
