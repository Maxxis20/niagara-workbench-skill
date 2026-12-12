  // GarageZone: the extract fan of one garage zone (the full prompt, GARAGE; one class for both zones). Gas stage by the worst
  // sensor: 1 at CO >= co1 (30 ppm) or NO2 >= n1 (0.5), 2 at CO >= co2 (50) or NO2 >= n2 (1.0); up at once, down
  // one stage at a time when both gases are below down (0.8) x that stage's thresholds and the stage has run
  // minStage (10 min). Minimum air change: stage 1 for the first airMin (20) minutes of every hour from airFrom (06)
  // to airTo (22). Sensor fault (coBad / no2Bad from the blocks: status or range): stage 2 (the blocks force 100 %
  // after this demand as well), the gas stage restarts at 2 so the minimum time also runs after the fault; a bad
  // reading counts as 0 ppm here (the fault alarm covers it).
  // Gas alarm: CO >= coa (75) or NO2 >= na (2.0) for alarmS (60 s), each gas only while its own sensor is good (a
  // bad NO2 sensor does not hide a CO alarm); off when both are below down x those.
  // Speed: stage 1 spd1 (50 %), stage 2 spd2 (100 %). lampMode: 2 flashing (gas alarm), 1 steady (sensor fault), 0.
  // States (stateText): GOOD, STAGE 1, STAGE 2, AIR CHANGE, SENSOR FAULT, ALARM. Timers in model seconds.
  // Start grace 10 s real (an apply starts the Program before its links): no fault, no stage, no alarm. A set value
  // that reads 0 or less (a link not there yet) takes the full prompt's value (GARAGE). Latched for the tests (model s of `ms`,
  // -1 = not yet): stgEdgeS (the gas stage last changed), stgFrom / stgTo, lastStageS (how long the stage just left
  // had run), highStartS (a gas first at or above its alarm level), almEdgeS (the alarm rose), faultEdgeS (the fault
  // changed).
  int gas; double inS, highS, upS, upR, stgE = -1, stgFrom = -1, stgTo = -1, lastStg = -1, highE = -1, almE = -1,
      faultE = -1;
  boolean alarm, lastFault;
  void init() { gas = 0; inS = 1e9; highS = 0; upS = 0; upR = 0; alarm = false; }
  double v(String s, double dflt) { double x = n(s); return x > 0 ? x : dflt; }
  int want(double co, double no2, double k) {
    if (co >= k * v("co2", 50) || no2 >= k * v("n2", 1.0)) return 2;
    if (co >= k * v("co1", 30) || no2 >= k * v("n1", 0.5)) return 1;
    return 0;
  }
  void stage(int s, double ms) {
    if (s == gas) return;
    stgFrom = gas; stgTo = s; stgE = ms; lastStg = Math.min(inS, upS); gas = s; inS = 0;
  }
  void step(double dt) {
    double tfv = n("tf"); if (!(tfv >= 0.1)) tfv = 1; if (tfv > 120) tfv = 120;
    upR += dt / tfv;
    boolean grace = upR < 10;
    double co = n("co"), no2 = n("no2"), dn = v("down", 0.8), ms = n("ms");
    boolean cBad = !grace && (b("coBad") || !valid("co")), nBad = !grace && (b("no2Bad") || !valid("no2"));
    boolean fault = cBad || nBad;
    if (fault != lastFault) { faultE = ms; lastFault = fault; }
    if (cBad || grace) co = 0;
    if (nBad || grace) no2 = 0;
    upS += dt; inS += dt;
    int w = want(co, no2, 1.0);
    if (fault) stage(2, ms);
    else if (w > gas) stage(w, ms);
    else if (gas > 0 && inS >= v("minStage", 10) * 60.0 && want(co, no2, dn) < gas) stage(gas - 1, ms);
    double hr = n("hour"), mn = (hr - Math.floor(hr)) * 60.0;
    boolean air = !grace && hr >= n("airFrom") && hr < n("airTo") && mn < n("airMin");
    int st = Math.max(gas, air ? 1 : 0);
    boolean high = (!cBad && co >= v("coa", 75)) || (!nBad && no2 >= v("na", 2.0));
    if (high) { if (highS == 0) highE = ms; highS += dt; } else highS = 0;
    if (highS >= v("alarmS", 60) && !alarm) { alarm = true; almE = ms; }
    if (alarm && !high && co < dn * v("coa", 75) && no2 < dn * v("na", 2.0)) alarm = false;
    double spd = st == 2 ? n("spd2") : st == 1 ? n("spd1") : 0;
    String t = alarm ? "ALARM" : fault ? "SENSOR FAULT (" + (cBad && nBad ? "CO, NO2" : cBad ? "CO" : "NO2") + ")"
        : gas == 2 ? "STAGE 2" : gas == 1 ? "STAGE 1" : air ? "AIR CHANGE" : grace ? "START" : "GOOD";
    out("stage", st);
    out("gasStage", gas);
    out("speed", spd);
    outB("alarm", alarm);
    outB("airChange", air && gas == 0);
    outB("fault", fault);
    out("stageMin", Math.floor(Math.min(inS, upS) / 60.0));
    outS("stateText", t);
    out("lampMode", alarm ? 2 : fault ? 1 : 0);
    out("stgEdgeS", stgE); out("stgFrom", stgFrom); out("stgTo", stgTo); out("lastStageS", Math.round(lastStg));
    out("highStartS", highE); out("almEdgeS", almE); out("faultEdgeS", faultE);
  }
