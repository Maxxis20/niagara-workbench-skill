  // EvseModel: one charger and the car on it (the full prompt, "Plant model", the car part; stage A uses no
  // clock-driven arrival: the test plugs the car). Inputs: plug, phases (1 or 3), carMax (A), soc0 (% at plug-in),
  // batt (kWh), the controller's final offer and enable, test faults cut (comms) and fault, failsafe (A) and wdog
  // (s: the charger's own watchdog), volts. Property rot as in ChargerCore.
  //  - The pilot reaches the car 2 s after a change (dead time, a queue); the car follows with a 3 s lag; after a
  //    pause (pilot below 6 A once the session had charged) the car needs 30 s to wake up; pilot below 6 A or
  //    enable off: the current is cut at once (contactor) after the dead time.
  //  - The car draws min(pilot, carMax, taper): from 80 % SOC linearly to 0 at 100 %; its request is
  //    min(carMax, taper) (0 = full). A single-phase car draws on charger phase `carPh` (1 = the usual wiring).
  //  - Comms cut: what the controller reads freezes (heartbeat, currents, register); the charger no longer gets
  //    the controller's offer and falls back to `failsafe` after `wdog` s. The physical current goes on (gl1..gl3:
  //    what the main meter sees, mapped by the model's own copy of the rotation).
  //  - Stage B, clock-driven car (`auto` true, Test/Arrivals): plugged from arrH to depH (model hour of day; arrH
  //    after depH = over midnight; arrH < 0 = no car on this charger), with aPh phases and aSoc % at plug-in
  //    (properties from site.json). The manual `plug` works as before and wins (either plugs).
  double[] qt = new double[64], qv = new double[64]; int qn;
  double dl, t, cur, soc, wh, trueWh, alive, aliveT, wake, cutT, lastOff, pilot; boolean plugged, hadCharge, wasLow;
  void init() {
    qn = 0; dl = 0; t = 0; cur = 0; soc = n("soc0"); wh = 0; trueWh = 0; alive = 0; aliveT = 0; wake = 0; cutT = 0;
    lastOff = -1; pilot = 0; plugged = false; hadCharge = false; wasLow = true;
  }
  void push(double v) {
    if (qn == 64) { for (int k = 1; k < 64; k++) { qt[k - 1] = qt[k]; qv[k - 1] = qv[k]; } qn = 63; }
    qt[qn] = t; qv[qn] = v; qn++;
  }
  double delayed() {                            // the value sent 2 s ago (the newest entry at least 2 s old)
    int k = -1;
    for (int j = 0; j < qn; j++) if (qt[j] <= t - 2.0) k = j;
    if (k >= 0) {
      dl = qv[k];
      for (int j = k; j < qn; j++) { qt[j - k] = qt[j]; qv[j - k] = qv[j]; }
      qn -= k;
    }
    return dl;
  }
  void step(double dt) {
    t += dt;
    boolean cut = b("cut");
    double hr = n("hour"), a0 = p("arrH"), d0 = p("depH");
    boolean win = a0 >= 0 && (a0 <= d0 ? (hr >= a0 && hr < d0) : (hr >= a0 || hr < d0));
    boolean au = b("auto") && win && !b("plug");
    boolean pl = b("plug") || au;
    if (pl && !plugged) { soc = au ? p("aSoc") : n("soc0"); wh = 0; hadCharge = false; wasLow = true; qn = 0; dl = 0; push(0); }
    plugged = pl;
    // what reaches the charger: the controller's offer, or after the watchdog its failsafe
    double sent = b("enable") ? n("offer") : 0;
    if (cut) { cutT += dt; if (cutT >= n("wdog")) sent = n("failsafe"); else sent = lastOff < 0 ? 0 : lastOff; }
    else { cutT = 0; lastOff = sent; }
    if (qn == 0 || qv[qn - 1] != sent) push(sent);
    pilot = plugged ? delayed() : 0;
    boolean flt = b("fault");
    double cm = n("carMax"), ph = (au ? p("aPh") : n("phases")) >= 2 ? 3 : 1;
    double taper = soc >= 80 ? cm * (100 - soc) / 20.0 : cm;
    if (taper < 0) taper = 0;
    double req = (!plugged || soc >= 100) ? 0 : Math.min(cm, taper);
    boolean low = pilot < 6 || flt || !plugged;
    if (!low && wasLow && hadCharge) wake = 30;
    wasLow = low;
    double tgt = low ? 0 : Math.min(Math.min(pilot, cm), taper);
    if (wake > 0) { wake -= dt; tgt = 0; }
    if (tgt <= 0) cur = 0;
    else cur += (tgt - cur) * (1 - Math.exp(-dt / 3.0));
    if (cur > 0.5) hadCharge = true;
    double pw = cur * ph * n("volts");                         // W
    trueWh += pw * dt / 3600.0;
    if (plugged) { wh += pw * dt / 3600.0; soc += pw * dt / 3600.0 / (n("batt") * 1000.0) * 100.0; }
    if (soc > 100) soc = 100;
    double[] ic = {ph > 1 ? cur : 0, ph > 1 ? cur : 0, ph > 1 ? cur : 0};
    if (ph == 1) ic[(int) clamp(Math.round(n("carPh")), 1, 3) - 1] = cur;   // which charger phase a 1-phase car uses
    int rot = (int) Math.round(p("rot"));
    double[] g = new double[3];
    for (int k = 0; k < 3; k++) g[(k + rot) % 3] = ic[k];
    out("gl1", r3(g[0])); out("gl2", r3(g[1])); out("gl3", r3(g[2]));
    out("soc", Math.round(soc * 100) / 100.0); out("trueWh", Math.round(trueWh * 100) / 100.0);
    out("sessTrueWh", Math.round(wh * 100) / 100.0); out("pilot", pilot);
    // what the controller reads (frozen while the comms are cut)
    if (!cut) {
      aliveT += dt; if (aliveT >= 1.0) { aliveT = 0; alive = (alive + 1) % 10000; }
      outB("plugged", plugged); out("req", Math.round(req * 10) / 10.0);
      out("i1", r3(ic[0])); out("i2", r3(ic[1])); out("i3", r3(ic[2]));
      out("wh", Math.round(wh)); out("alive", alive); outB("faultOut", flt);
    }
  }
