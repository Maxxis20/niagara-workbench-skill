  // LuxSense: the yard lux sensor's judgement (the full prompt, LIGHTGROUP). Dark below darkLx (20 lx) for darkS (120 s), light
  // above lightLx (40 lx) for lightS (300 s); between, the last judgement holds. Stuck-dark fault: below faultLx
  // (5 lx) for faultH (2 h) counted while the sun (sunEl, from AstroClock) is above faultEl (+10 deg); the count
  // pauses while the sun is lower and restarts when the sensor reads >= faultLx with the sun high. The fault clears
  // when the sensor reads above lightLx for lightS. A bad status (luxBad, invalid input) is a fault at once.
  // While faulted luxDark is false: the clock alone decides (the blocks after it: Dark = clock OR (lux AND NOT fault)).
  // All times in model seconds. Start grace 10 s real: no fault (an apply starts the Program before its links).
  // Latched for the tests (model s of `ms`, -1 = not yet): lowEdgeS (lux went below darkLx), darkEdgeS (judged
  // dark), highEdgeS (lux went above lightLx), lightEdgeS (judged light), stuckStartS (the stuck count started from
  // 0), faultEdgeS (the fault rose).
  double lowS, highS, stuckS, okS, upR, lowE = -1, darkE = -1, highE = -1, lightE = -1, stuckE = -1, faultE = -1;
  boolean dark, stuck, lastF;
  void init() { lowS = 0; highS = 0; stuckS = 0; okS = 0; upR = 0; dark = false; stuck = false; }
  void step(double dt) {
    double tfv = n("tf"); if (!(tfv >= 0.1)) tfv = 1; if (tfv > 120) tfv = 120;
    upR += dt / tfv;
    double lux = n("lux"), ms = n("ms");
    boolean bad = upR >= 10 && (b("luxBad") || !valid("lux") || bad(lux));
    if (bad || upR < 10) { lowS = 0; highS = 0; }
    else {
      if (lux < n("darkLx")) { if (lowS == 0) lowE = ms; lowS += dt; } else lowS = 0;
      if (lux > n("lightLx")) { if (highS == 0) highE = ms; highS += dt; } else highS = 0;
      if (!dark && lowS >= n("darkS")) { dark = true; darkE = ms; }
      if (dark && highS >= n("lightS")) { dark = false; lightE = ms; }
      boolean high = n("sunEl") > n("faultEl");
      if (high && lux < n("faultLx")) { if (stuckS == 0) stuckE = ms; stuckS += dt; }
      else if (high) stuckS = 0;
      if (!stuck && stuckS >= n("faultH") * 3600.0) stuck = true;
      if (stuck) { if (lux > n("lightLx")) okS += dt; else okS = 0; if (okS >= n("lightS")) { stuck = false; stuckS = 0; okS = 0; } }
    }
    boolean fault = bad || stuck;
    if (fault && !lastF) faultE = ms;
    lastF = fault;
    outB("luxDark", dark && !fault);
    outB("luxFault", fault);
    out("stuckMin", Math.floor(stuckS / 60.0));
    outS("stateText", bad ? "SENSOR BAD (clock alone)" : stuck ? "STUCK DARK (clock alone)" : dark ? "DARK" : "LIGHT");
    out("lowEdgeS", lowE); out("darkEdgeS", darkE); out("highEdgeS", highE); out("lightEdgeS", lightE);
    out("stuckStartS", stuckE); out("faultEdgeS", faultE);
  }
