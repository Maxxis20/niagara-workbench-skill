  // LoadMgmt: dynamic load management of the chargers named in `chs` (the full prompt, "Load management"), one decision per 1 s of
  // model time. Per charger X the inputs cd_X (candidate: plugged, enabled, requesting, no fault, not lost), ls_X
  // (comms lost), cl_X (class 1..3), ar_X (arrival, model s), dl_X (hours to departure, -1 unknown), rq_X (car
  // request A), mx_X (charger max A), cp_X (cap from the peak limit / schedule / PV mode: stage B, 16 until then),
  // fs_X (failsafe A; a candidate whose cap is 0 counts as no candidate: it waits, it is not paused),
  // sm_X (grid phases of the session, bits L1 1, L2 2, L3 4), g1_X..g3_X (actual A per grid
  // phase); outputs of_X (offer A: 0 or 6..16), pz_X (paused after having charged), cm_X (charged minutes in this
  // scarcity episode).
  //
  //  A[p] = I_set - (I_main[p] - EV actual on p) - reserve[p] (dyn), or staticA - reserve[p] (meter lost); >= 0.
  //         reserve[p] = for every lost charger on its phases what it could still ADD: its failsafe current less
  //         the current it had when it was lost (that one stays in "main minus EV", EV actual counts only chargers
  //         with comms); with the meter lost as well: the whole failsafe current. The meter and the chargers are not read at the same instant, so
  //         "main minus EV" jumps for a cycle when a car stops or starts (seen offline: the jump paused a second
  //         car at every rotation). The building part per phase is therefore the MEDIAN of main minus EV over the
  //         last skewS s (the upper one of an even count): a one-cycle jump is ignored, a real building step
  //         counts after about half of skewS.
  //  Water-fill per phase (the full prompt, steps 3..6): n[p] = members using p, the tightest
  //         phase sets the level s = min A[p] / n[p]; a member whose cap (request, max, cp, 16 A) is below s gets its
  //         cap and leaves; s >= 6 A: the members ON THE TIGHTEST PHASE get floor(s) (a three-phase charger one
  //         current for all its phases) and leave, A reduced on their phases, and the rest go on with what is left
  //         on their own phases (a single-phase car is limited only by its phase); s < 6 A: infeasible. Also infeasible: the planned EV current per phase differs by more than imbLim
  //         (then a single-phase car on the highest phase is paused first).
  //  Pausing (step 6) takes the first in pause order AMONG THE CARS ON THE PHASE THAT LIMITS s (for three-phase
  //         cars that is everyone; a single-phase car on another phase would free nothing there).
  //  Pause order: class 3 before 2 before 1; (only when re-choosing: a car inside its minimum run after the
  //         unprotected ones; a car paused for maxPause or longer last); most charged minutes in this episode
  //         first; then the strategy key (0 first-come: latest arrival first; 1 earliest-departure-first: latest
  //         departure first, unknown departure counts as latest); then the higher index.
  //  When: the pause set is RE-CHOSEN at a rotation slot (every slotS s while an episode lasts) and when a new
  //         candidate arrives (min run protects, min pause excludes). Every other cycle the set only SHRINKS when
  //         the budget forces it (falling A: min run does not protect, the fuse wins), or GROWS to everyone when
  //         everyone has fitted for upHold s (the scarcity is over: an increase, so it waits like one; min pause
  //         still excludes).
  //  Offers: lower at once (the next cycle); higher only when every phase of the charger has had headroom
  //         (A[p] minus the offers on p) above upHead for upHold s, then +rampStep per charger every rampS s up
  //         to its share (the gate is latched for that ramp: a charger that started one beat late is not left
  //         1 A short when the others have taken the headroom below upHead; a lower share closes it again); a
  //         charger starting (or restarting) gets restartA first. The increases go out together on a common beat
  //         (every rampS s), each charger at most once per rampS s, so the last ampere of a share is not lost to
  //         the order in which chargers were plugged (seen offline: 13 / 13 / 12 A without the beat).
  //  Episode: from the first cycle with a candidate left out until endS s without one (or no candidates).
  //  Every elapsed timer is latched until its own reset edge (min run, min pause, headroom hold, ramp step).
  String[] ch; int N;
  double[] off, al, cap, cls, arr, dep, fs, runT, pauseT, cmS, upT; int[] mask;
  boolean[] cand, lost, inS, wasCand, paused, hasCh, runOk, pauseOk, rampOk, imbP, gate;
  double cyc, slotT, calm, lastS, nEvents, beatT, fitT, now; boolean episode, fitOk; int lastP;
  double[][] evH = new double[3][16]; double[] evT = new double[16]; int evN;
  double[] A = new double[3], res = new double[3], evK = new double[3], head = new double[3], hd = new double[3];
  boolean[] hdOk = new boolean[3];
  String log = "";
  void init() {
    ch = getString("chs").split(","); N = ch.length;
    off = new double[N]; al = new double[N]; cap = new double[N]; cls = new double[N]; arr = new double[N];
    dep = new double[N]; fs = new double[N]; runT = new double[N]; pauseT = new double[N]; cmS = new double[N];
    upT = new double[N]; mask = new int[N];
    cand = new boolean[N]; lost = new boolean[N]; inS = new boolean[N]; wasCand = new boolean[N];
    paused = new boolean[N]; hasCh = new boolean[N]; runOk = new boolean[N]; pauseOk = new boolean[N];
    rampOk = new boolean[N]; imbP = new boolean[N]; gate = new boolean[N];
    cyc = 0; slotT = 0; calm = 0; lastS = 0; nEvents = 0; episode = false; beatT = 0; fitT = 0; fitOk = false;
    now = 0; evN = 0;
  }
  void note(String s) {
    nEvents += 1;
    log = s + (log.length() > 0 ? " | " + log : "");
    if (log.length() > 400) log = log.substring(0, 400);
  }
  boolean uses(int i, int p) { return (mask[i] & (1 << p)) != 0; }
  int bits(int m) { return (m & 1) + ((m >> 1) & 1) + ((m >> 2) & 1); }
  // ---- water-fill on the set `in`: al[] filled, true if feasible (s >= 6 A and phase balance within imbLim)
  boolean wf(boolean[] in) {
    double[] av = new double[3];
    for (int p = 0; p < 3; p++) av[p] = A[p];
    boolean[] r = new boolean[N];
    for (int i = 0; i < N; i++) { r[i] = in[i]; al[i] = 0; }
    while (true) {
      int[] nn = new int[3]; int cnt = 0;
      for (int i = 0; i < N; i++) if (r[i]) { cnt++; for (int p = 0; p < 3; p++) if (uses(i, p)) nn[p]++; }
      if (cnt == 0) { lastS = 99; return true; }
      double s = 1e9;                           // the tightest phase sets the level
      for (int p = 0; p < 3; p++) if (nn[p] > 0 && av[p] / nn[p] < s) { s = av[p] / nn[p]; lastP = p; }
      boolean any = false;
      for (int i = 0; i < N; i++) if (r[i] && cap[i] < s) {
        al[i] = cap[i]; r[i] = false; any = true;
        for (int p = 0; p < 3; p++) if (uses(i, p)) av[p] -= cap[i];
      }
      if (any) continue;
      lastS = s;
      if (s < 6.0) return false;
      // the chargers on the tightest phase get its level (one current for all their phases); the others go on
      // with what is left on their own phases
      for (int i = 0; i < N; i++) if (r[i] && uses(i, lastP)) {
        al[i] = Math.floor(s); r[i] = false;
        for (int p = 0; p < 3; p++) if (uses(i, p)) av[p] -= al[i];
      }
    }
  }
  double[] plan() {
    double[] pp = new double[3];
    for (int i = 0; i < N; i++) if (inS[i]) for (int p = 0; p < 3; p++) if (uses(i, p)) pp[p] += al[i];
    return pp;
  }
  int highPhase(double[] pp) { int h = 0; for (int p = 1; p < 3; p++) if (pp[p] > pp[h]) h = p; return h; }
  double spread(double[] pp) {
    double mx = Math.max(pp[0], Math.max(pp[1], pp[2])), mn = Math.min(pp[0], Math.min(pp[1], pp[2]));
    return mx - mn;
  }
  boolean prot(int i) { return off[i] > 0 && !runOk[i]; }
  boolean longP(int i) { return paused[i] && pauseT[i] >= n("maxPause"); }
  double key(int i) {
    if (n("strategy") >= 0.5) return dep[i] < 0 ? 1e9 : dep[i];
    return arr[i];
  }
  // true if i is paused before j
  boolean before(int i, int j, boolean protect) {
    if (cls[i] != cls[j]) return cls[i] > cls[j];
    if (protect && prot(i) != prot(j)) return !prot(i);
    if (protect && longP(i) != longP(j)) return !longP(i);
    double ci = Math.floor(cmS[i] / 60.0), cj = Math.floor(cmS[j] / 60.0);
    if (ci != cj) return ci > cj;
    if (key(i) != key(j)) return key(i) > key(j);
    return i > j;
  }
  // the first in pause order among `set`; single >= 0: only single-phase cars on that phase; on >= 0: only cars
  // using that phase (pausing a car off the phase that limits the share would not raise it)
  int first(boolean[] set, boolean protect, int single, int on) {
    int best = -1;
    for (int i = 0; i < N; i++) {
      if (!set[i]) continue;
      if (single >= 0 && !(bits(mask[i]) == 1 && uses(i, single))) continue;
      if (on >= 0 && !uses(i, on)) continue;
      if (best < 0 || before(i, best, protect)) best = i;
    }
    return best;
  }
  // pause members of inS (pause order) until the set is feasible
  void reduce(boolean protect, String why) {
    for (int guard = 0; guard <= N; guard++) {
      boolean ok = wf(inS);
      if (ok && spread(plan()) <= n("imbLim")) return;
      int k;
      if (!ok) { k = first(inS, protect, -1, lastP); if (k < 0) return; note(why + " pause " + ch[k] + " (share " + Math.round(lastS * 10) / 10.0 + " A)"); }
      else {
        k = first(inS, false, highPhase(plan()), -1);
        if (k < 0) return;                      // imbalance not reducible by pausing a single-phase car
        imbP[k] = true; note("imbalance pause " + ch[k]);
      }
      inS[k] = false;
    }
  }
  void step(double dt) {
    cyc += dt;
    if (cyc < 1.0) return;
    double ct = cyc; cyc = 0; now += ct;
    boolean dyn = b("dyn");
    double[] m = {n("m1"), n("m2"), n("m3")};
    for (int p = 0; p < 3; p++) { evK[p] = 0; res[p] = 0; }
    boolean arrival = false, anyCand = false;
    for (int i = 0; i < N; i++) {
      String c = ch[i];
      cand[i] = b("cd_" + c); lost[i] = b("ls_" + c);
      cls[i] = n("cl_" + c); arr[i] = n("ar_" + c); dep[i] = n("dl_" + c); fs[i] = n("fs_" + c);
      mask[i] = ((int) Math.round(n("sm_" + c))) & 7; if (mask[i] == 0) mask[i] = 7;
      double cp = Math.min(Math.min(n("rq_" + c), n("mx_" + c)), Math.min(n("cp_" + c), 16.0));
      cap[i] = Math.floor(Math.max(0, cp)); if (cap[i] > 0 && cap[i] < 6) cap[i] = 6;
      if (cap[i] <= 0) cand[i] = false;         // capped to 0 (schedule wait, peak stage): not a member, nothing to pause
      double[] g = {n("g1_" + c), n("g2_" + c), n("g3_" + c)};
      for (int p = 0; p < 3; p++) {
        if (!lost[i]) evK[p] += g[p];
        else if (uses(i, p)) res[p] += dyn ? Math.max(0, fs[i] - Math.max(0, g[p])) : fs[i];
      }
      if (cand[i] && !wasCand[i]) { arrival = true; note("arrival " + c); }
      if (!cand[i]) {                           // unplugged, full, disabled, fault or lost: out of the game
        if (off[i] > 0 || paused[i]) note("leave " + c);
        off[i] = 0; inS[i] = false; paused[i] = false; hasCh[i] = false; runOk[i] = false; pauseOk[i] = false;
        runT[i] = 0; pauseT[i] = 0; upT[i] = 0; rampOk[i] = false; imbP[i] = false; gate[i] = false;
      }
      anyCand |= cand[i];
      wasCand[i] = cand[i];
    }
    // building part per phase = main minus EV; its median over the last skewS s (one entry per cycle)
    if (evN == 16) { for (int k = 1; k < 16; k++) { evT[k - 1] = evT[k]; for (int p = 0; p < 3; p++) evH[p][k - 1] = evH[p][k]; } evN = 15; }
    evT[evN] = now; for (int p = 0; p < 3; p++) evH[p][evN] = m[p] - evK[p]; evN++;
    double[] bl = new double[3];
    for (int p = 0; p < 3; p++) {
      double[] w = new double[16]; int nw = 0;
      for (int k = 0; k < evN; k++) if (evT[k] >= now - n("skewS") - 1e-6) w[nw++] = evH[p][k];
      Arrays.sort(w, 0, nw);
      bl[p] = nw == 0 ? m[p] - evK[p] : w[nw / 2];         // the upper median for an even count (safe side)
    }
    if (!dyn) evN = 0;                          // back to dynamic: a fresh history, no old meter values
    for (int p = 0; p < 3; p++) {
      A[p] = dyn ? n("iSet") - bl[p] - res[p] : n("staticA") - res[p];
      if (!(A[p] > 0)) A[p] = 0;
      double o = 0;
      for (int i = 0; i < N; i++) if (off[i] > 0 && uses(i, p)) o += off[i];
      head[p] = A[p] - o;
      if (head[p] > n("upHead")) { hd[p] += ct; if (hd[p] >= n("upHold")) hdOk[p] = true; }
      else { hd[p] = 0; hdOk[p] = false; }
    }
    // ---- who charges
    boolean slot = episode && slotT >= n("slotS");
    boolean[] elig = new boolean[N];
    for (int i = 0; i < N; i++) elig[i] = cand[i] && !(paused[i] && !pauseOk[i]);
    if (slot || arrival) {
      for (int i = 0; i < N; i++) inS[i] = elig[i];
      reduce(true, slot ? "rotation:" : "arrival:");
      if (slot) { slotT = 0; note("rotation slot"); }
    } else {
      boolean all = wf(elig) && spread(planOf(elig)) <= n("imbLim");
      boolean more = false;
      for (int i = 0; i < N; i++) if (elig[i] && !inS[i]) more = true;
      if (all && more) { fitT += ct; if (fitT >= n("upHold")) fitOk = true; } else { fitT = 0; fitOk = false; }
      if (all && (fitOk || !more)) { for (int i = 0; i < N; i++) inS[i] = elig[i]; if (more) note("all fit: resume"); fitT = 0; fitOk = false; }
      else {
        for (int i = 0; i < N; i++) inS[i] = inS[i] && cand[i];
        reduce(false, "forced:");
      }
    }
    wf(inS);
    // ---- offers
    beatT += ct;
    boolean beat = beatT >= n("rampS");
    if (beat) beatT = 0;
    boolean scarce = false;
    int nC = 0, nP = 0;
    for (int i = 0; i < N; i++) {
      if (!cand[i]) continue;
      if (!inS[i]) {
        scarce = true;
        if (off[i] > 0) { paused[i] = true; pauseT[i] = 0; pauseOk[i] = false; }
        off[i] = 0;
        if (hasCh[i]) paused[i] = true;
        if (paused[i]) { pauseT[i] += ct; if (pauseT[i] >= n("minPause")) pauseOk[i] = true; nP++; }
        continue;
      }
      double a = al[i];
      if (off[i] <= 0) {                        // start or restart: restartA first
        off[i] = Math.min(a, n("restartA")); runT[i] = 0; runOk[i] = false; upT[i] = 0; rampOk[i] = false; gate[i] = false;
        hasCh[i] = true; paused[i] = false; pauseT[i] = 0; pauseOk[i] = false; imbP[i] = false;
      } else if (a < off[i]) {
        off[i] = a; upT[i] = 0; rampOk[i] = false; gate[i] = false;
      } else if (a > off[i]) {
        upT[i] += ct; if (upT[i] >= n("rampS")) rampOk[i] = true;
        boolean hdAll = true;
        for (int p = 0; p < 3; p++) if (uses(i, p) && !hdOk[p]) hdAll = false;
        if (hdAll) gate[i] = true;                // latched: this ramp goes on to its target (see the head)
        boolean up = rampOk[i] && beat && gate[i];
        if (up) { off[i] = Math.min(a, off[i] + n("rampStep")); upT[i] = 0; rampOk[i] = false; }
      } else { upT[i] = 0; rampOk[i] = false; gate[i] = false; }
      runT[i] += ct; if (runT[i] >= n("minRun")) runOk[i] = true;
      if (episode) cmS[i] += ct;
      nC++;
    }
    // ---- scarcity episode and rotation slot
    if (scarce) {
      if (!episode) { episode = true; slotT = 0; for (int i = 0; i < N; i++) cmS[i] = 0; note("episode start"); }
      calm = 0;
    } else if (episode) {
      calm += ct;
      if (calm >= n("endS") || !anyCand) { episode = false; slotT = 0; for (int i = 0; i < N; i++) cmS[i] = 0; note("episode end"); }
    }
    if (episode) slotT += ct;
    // ---- outputs
    boolean imb = false;
    for (int i = 0; i < N; i++) {
      out("of_" + ch[i], off[i]); outB("pz_" + ch[i], cand[i] && paused[i]);
      out("cm_" + ch[i], Math.floor(cmS[i] / 60.0));
      imb |= imbP[i] && cand[i] && !inS[i];
    }
    double[] ev = new double[3];
    for (int p = 0; p < 3; p++) ev[p] = evK[p];
    out("a1", r3(A[0])); out("a2", r3(A[1])); out("a3", r3(A[2]));
    out("r1", res[0]); out("r2", res[1]); out("r3", res[2]);
    out("h1", r3(head[0])); out("h2", r3(head[1])); out("h3", r3(head[2]));
    out("ev1", r3(ev[0])); out("ev2", r3(ev[1])); out("ev3", r3(ev[2]));
    out("imbMeas", r3(spread(ev))); outB("imbAct", imb);
    outB("stat", !dyn); outB("epi", episode);
    out("slotLeft", episode ? Math.max(0, Math.round(n("slotS") - slotT)) : 0);
    out("nChg", nC); out("nPause", nP); out("share", r3(Math.min(lastS, 99))); out("events", nEvents);
    outS("log", log);
  }
  double[] planOf(boolean[] set) {
    double[] pp = new double[3];
    for (int i = 0; i < N; i++) if (set[i]) for (int p = 0; p < 3; p++) if (uses(i, p)) pp[p] += al[i];
    return pp;
  }
