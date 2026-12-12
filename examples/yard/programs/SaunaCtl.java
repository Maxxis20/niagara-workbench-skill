  // SaunaCtl: the common sauna (the full prompt, SAUNA and LAUNDRY). Inputs from the booking (live: a booked slot runs now; minToNext:
  // minutes to the next booked slot's start), the room sensor `temp`, the door contact `door` (true = open), the
  // operator values (setT 80, hyst 2 K, heatMin 50 = heat-up time, maxOnH 6, tripT 100), `reset` (operator, a
  // rising edge), `budgetOk` (the site budget: false = sauna shed).
  //   window   = live OR 0 <= minToNext <= heatMin: start at slot start - heat-up time; contiguous slots keep the
  //              window open; it closes at the end of the last one.
  //   session  starts on the window's rising edge, only with the door CLOSED: open -> no start for this window
  //            (noStart note until the window closes; the door shut later does not start it: a timed start is
  //            the moment the heater may come on unattended). The door opening during a session is normal.
  //   maxOn    the session's heater time (window open and started) reaches maxOnH -> off, note, until the window
  //            closes (a design safety cap; a real heater follows its own approval, EN 60335-2-53).
  //   trip     room > tripT, or the sensor bad (status not ok, not a number, outside -40..150) for 2 s after a 60 s
  //            start grace -> heater off, LATCHED; cleared by a rising edge of `reset` only while the room is at
  //            or below tripT and the sensor good. A bad sensor switches the heater off at once (no grace).
  //   dem      = session AND thermostat (on below setT - hyst, off at setT) AND sensor good AND NOT trip AND
  //              budgetOk. The sheet puts the trip latch and the budget once more after it (Heater_Cmd).
  // Latched for the tests and the page (clock `hour`, the final contactor `heater` read back): onH the hour of day of
  // the first heater-on edge in the window, offH the hour at which the window closed with the heater off, tStart the
  // room temperature when the slot went live (-1 / -99 = not yet; cleared when the next window opens). session =
  // started and not at max on-time: the sauna's DEMAND for the site budget (the thermostat cycles the power).
  // Start grace: no over-temperature latch and no session start in the first 10 s after a start (inputs not yet linked read 0 / null).
  // State: 0 idle, 1 heat-up, 2 in slot, 3 shed by the budget, 4 no start (door), 5 max on-time, 6 TRIP,
  // 7 sensor fault. lastHeatMin: the last heat-up from below 30 to 75 degC, minutes (for a later learned heat-up).
  boolean win0, run, noStart, maxOn, trip, heat, rst0, hu, h0, live0, offPend; double onS, badS, upS, huS, lastHu;
  double onH = -1, offH = -1, tStart = -99;
  void init() { win0 = false; run = false; noStart = false; maxOn = false; trip = false; heat = false; rst0 = true;
                onS = 0; badS = 0; upS = 0; hu = false; huS = 0; lastHu = 0; h0 = false; live0 = false; offPend = false; }
  void step(double dt) {
    upS += dt;
    double T = n("temp");
    boolean tOk = valid("temp") && !bad(T) && T > -40 && T < 150;
    if (tOk) badS = 0; else badS += dt;
    if (tOk && T > n("tripT") && upS >= 10) trip = true;
    if (!tOk && badS >= 2 && upS >= 60) trip = true;
    boolean rst = valid("reset") && b("reset");
    if (rst && !rst0 && tOk && T <= n("tripT")) trip = false;
    rst0 = rst;
    double mtn = n("minToNext");
    boolean live = valid("live") && b("live");
    boolean win = live || (valid("minToNext") && mtn >= 0 && mtn <= n("heatMin"));
    if (upS < 10) win = false;                                    // start grace: the door and booking links first
    boolean door = !valid("door") || b("door");                   // no door reading = treated as open
    if (win && !win0) {
      onS = 0; maxOn = false; onH = -1; offH = -1; tStart = -99; offPend = false;
      if (door) { noStart = true; run = false; } else { noStart = false; run = true; hu = tOk && T < 30; huS = 0; }
    }
    if (!win && win0) offPend = true;
    if (!win) { run = false; noStart = false; maxOn = false; hu = false; }
    win0 = win;
    boolean htr = valid("heater") && b("heater");
    double hr = n("hour");
    if (htr && !h0 && win && onH < 0) onH = hr;
    if (offPend && !htr) { offH = hr; offPend = false; }
    h0 = htr;
    if (live && !live0) tStart = tOk ? T : -99;
    live0 = live;
    if (run) { onS += dt; if (onS >= n("maxOnH") * 3600) { run = false; maxOn = true; } }
    if (tOk) { if (T < n("setT") - n("hyst")) heat = true; else if (T >= n("setT")) heat = false; } else heat = false;
    if (hu) { huS += dt; if (tOk && T >= 75) { lastHu = huS / 60.0; hu = false; } }
    boolean ok = !valid("budgetOk") || b("budgetOk");            // no budget reading: not shed (the sheet decides)
    boolean dem = run && heat && tOk && !trip && ok;
    int st = trip ? 6 : (!tOk && win) ? 7 : maxOn ? 5 : noStart ? 4 : (run && !ok) ? 3 : (run && live) ? 2 : run ? 1 : 0;
    String[] tx = {"idle", "heat-up", "in slot", "shed (power budget)", "no start: door open", "max on-time reached",
                   "TRIP: over-temperature or sensor (reset)", "sensor fault"};
    outB("dem", dem); outB("trip", trip); outB("noStart", noStart); outB("maxOn", maxOn); outB("window", win);
    outB("sensBad", !tOk && upS >= 60); outB("session", run);
    out("onH", r3(onH)); out("offH", r3(offH)); out("tStart", Math.round(tStart * 10) / 10.0);
    out("state", st); outS("stateText", tx[st]); out("onMin", Math.round(onS / 6.0) / 10.0);
    out("lastHeatMin", Math.round(lastHu * 10) / 10.0);
  }
