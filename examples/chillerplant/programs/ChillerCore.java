  // ChillerCore: the chiller type's state machine. 0 off, 1 waiting for flow (own primary pump requested),
  // 2 starting (unit enabled, running expected within failTime), 3 running, 4 stopping (primary pump run-on),
  // 5 locked out (unit fault, fail-to-start or no flow at a running chiller: latched until reset).
  // Min run and min off are kept here, for every source of a request. waitOn: 0 none, 1 no evaporator flow,
  // 2 no glycol flow, 3 min off, 4 reset needed. viol* latch if a run ended before minRun (other than by a
  // fault) or a start came before minOff: evaluated here, on the running feedback (cleared by violReset).
  int st; double tSt, tRun, tOff, tRo, tNf; boolean lastRst, lastRun, first;
  void init() { st = 0; tSt = 0; tRun = 0; tOff = 1e9; tRo = 1e9; tNf = 0; lastRst = b("reset"); lastRun = false; first = true; }
  void go(int s) { if (s != st) { if (s == 4 || s == 5) tRo = 0; st = s; tSt = 0; } }
  void step(double dt) {
    boolean req = b("req"), ev = b("evapOk"), gl = b("glyOk"), run = b("running"), flt = b("fault"), rst = b("reset");
    boolean fs = b("failStart"), fl = b("faultLatched"), nf = b("noFlow");
    double minRun = n("minRun"), minOff = n("minOff"), runOn = n("runOn");
    if (rst && !lastRst && !flt) { fs = false; fl = false; nf = false; }
    lastRst = rst;
    if (b("violReset")) { outB("violMinRun", false); outB("violMinOff", false); }
    if (flt) fl = true;
    if ((st == 2 || st == 3) && (!ev || !gl)) { tNf += dt; if (tNf >= n("noFlowTime")) nf = true; } else tNf = 0;
    boolean locked = fs || fl || nf;
    tSt += dt; tRo += dt;
    if (run) {
      if (!lastRun) { out("starts", n("starts") + 1); if (!first && tOff < minOff - 1) outB("violMinOff", true); first = false; tRun = 0; }
      tRun += dt; tOff = 0; out("runHours", n("runHours") + dt / 3600.0);
    } else {
      // a stop by the flow interlock is a protective stop, not a short run of the staging (ev && gl)
      if (lastRun && !locked && !flt && ev && gl && tRun < minRun - 1) outB("violMinRun", true);
      tOff += dt;
    }
    lastRun = run;
    switch (st) {
      case 0: if (locked) go(5); else if (req && tOff >= minOff) go(1); break;
      case 1: if (locked) go(5); else if (!req) go(0); else if (ev && gl) go(2); break;
      case 2: if (locked) go(5); else if (run) go(3); else if (tSt >= n("failTime")) { fs = true; go(5); } else if (!req) go(4); break;
      // flow lost at a running chiller: the hard interlock (Enable_Out) stops the unit within a tick, so `run`
      // drops at once. Stay here while the flow is missing: tNf goes on counting and after noFlowTime the no-flow
      // latch locks the unit out (alarm A, not available: staging takes the next stage without it).
      case 3: if (locked) go(5); else if (!run && tSt > 5 && ev && gl) go(4); else if (!req && tRun >= minRun) go(4); break;
      case 4: if (locked) go(5); else if (tRo >= runOn) go(0); break;
      case 5: if (!locked) go(tRo >= runOn ? 0 : 4); break;
    }
    boolean en = st == 2 || st == 3;
    boolean pr = st == 1 || en || ((st == 4 || st == 5) && tRo < runOn);
    outB("enableOut", en); outB("pumpReq", pr);
    outB("failStart", fs); outB("faultLatched", fl); outB("noFlow", nf);
    locked = fs || fl || nf;
    outB("lockOut", locked); outB("available", !locked);
    out("state", st);
    out("waitOn", st == 1 && !ev ? 1 : st == 1 && !gl ? 2 : st == 0 && req && !locked && tOff < minOff ? 3 : locked ? 4 : 0);
    out("minOffLeft", run ? 0 : Math.max(0, Math.round(minOff - Math.min(tOff, 1e6))));
    out("minRunLeft", run ? Math.max(0, Math.round(minRun - tRun)) : 0);
  }
