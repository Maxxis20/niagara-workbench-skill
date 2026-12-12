  // PumpCore: the time-based part of the pump type. Fail-to-start (commanded, no run feedback for failTime s:
  // latched, also when the feedback is lost while running), drive trip (latched), flow proven (flow above proof
  // for proofTime s, off at once), run hours, starts, idle hours. lockOut drops the command (kitControl And).
  // A rising `reset` clears the latches (a trip only when its input is gone).
  double tS, tF; boolean lastRun, lastRst;
  void init() { tS = 0; tF = 0; lastRun = b("runFb"); lastRst = b("reset"); }
  void step(double dt) {
    boolean cmd = b("cmd"), run = b("runFb"), trip = b("trip"), rst = b("reset");
    boolean fail = b("failStart"), trp = b("tripped");
    if (rst && !lastRst) { fail = false; if (!trip) trp = false; }
    lastRst = rst;
    if (trip) trp = true;
    if (cmd && !run && !trp) { tS += dt; if (tS >= n("failTime")) fail = true; } else tS = 0;
    double fl = n("flow");
    if (run && fl > n("proof")) tF += dt; else tF = 0;
    boolean prov = tF >= n("proofTime");
    if (run) { out("runHours", n("runHours") + dt / 3600.0); out("idleHours", 0); }
    else out("idleHours", n("idleHours") + dt / 3600.0);
    if (run && !lastRun) out("starts", n("starts") + 1);
    lastRun = run;
    outB("failStart", fail); outB("tripped", trp); outB("lockOut", fail || trp); outB("flowProven", prov);
    out("state", trp ? 4 : fail ? 3 : run ? 2 : cmd ? 1 : 0);   // 0 off 1 starting 2 running 3 fail-to-start 4 tripped
  }
