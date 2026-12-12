  // LightGroup: one lighting group (the full prompt, LIGHTGROUP; one class for all 8, `kind` 0 plain, 1 yard, 2 stair). The
  // demand level only; the operator's hand on / hand off come after it as kitControl switches (Level).
  //   plain: dark -> 100 %, else 0.
  //   yard:  dark -> 100 %, 30 % (yardPct) between nightFrom (23:00) and nightTo (05:00); stretch: the yard PIR
  //          brings 100 % for yardPirS (300 s) while dark.
  //   stair: PIR or push button -> 100 % held holdS (180 s, a stairwell timer; day or night), else 10 % (stairPct)
  //          while dark as orientation, off by day.
  // Burn hours and the lamp fault from levelOut (the level that really goes out) and amps (the group's current):
  // per-100 % current I / (level / 100) learned as the mean of the first learnH (10) lit hours; then lit and
  // I < lampRatio (0.7) x nominal x level / 100 for lampS (60 s) -> lampFault, cleared after lampS with the current
  // back. Learning and judging skip 5 s after every level change (the current follows a tick later) and the first
  // 10 s real after a start (an apply starts the Program before its links).
  // States: 0 OFF, 1 ON, 2 NIGHT DIM, 3 ORIENTATION, 4 HELD (PIR / button), 5 HAND ON, 6 HAND OFF.
  // Latched for the tests (-1 = not yet): onEdgeH / offEdgeH (hour of day the applied level rose from 0 / fell to 0;
  // cleared by a jump of the model clock), onEdgeS / offEdgeS (the same in model s of `ms`), chgH / chgFrom / chgTo
  // (hour of day and levels of the last change of the demand), trigOffS (the PIR / button released), holdEndS (the
  // hold ran out), lowStartS (the current first judged low), faultEdgeS (lampFault rose).
  double held, burn, learnS, sum, nom, lowS, okS, sinceChg, lastLv, upR, lastHr = -1, lastDem = -1;
  double onH = -1, offH = -1, onS = -1, offS = -1, chgH = -1, chgFrom = -1, chgTo = -1, trigOff = -1, holdEnd = -1,
      lowStart = -1, faultE = -1;
  boolean fault, lastTrig;
  void init() { held = 0; burn = 0; learnS = 0; sum = 0; nom = 0; lowS = 0; okS = 0; sinceChg = 0; lastLv = -1; upR = 0; fault = false; }
  void step(double dt) {
    double tfv = n("tf"); if (!(tfv >= 0.1)) tfv = 1; if (tfv > 120) tfv = 120;
    upR += dt / tfv;
    double ms = n("ms");
    int kind = (int) Math.round(p("kind"));
    boolean dark = b("dark"), trig = b("pir") || b("button");
    double hr = n("hour"), nf = n("nightFrom"), nt = n("nightTo");
    if (lastHr >= 0) {                                   // a jump of the model clock clears the latched edges
      double dh = hr - lastHr - dt / 3600.0; dh -= 24.0 * Math.round(dh / 24.0);
      if (Math.abs(dh) > 0.05) { onH = -1; offH = -1; chgH = -1; chgFrom = -1; chgTo = -1; }
    }
    lastHr = hr;
    boolean night = nf > nt ? (hr >= nf || hr < nt) : (hr >= nf && hr < nt);
    if (!trig && lastTrig) trigOff = ms;
    lastTrig = trig;
    double h0 = held;
    if (kind == 2 && trig) held = n("holdS");
    else if (kind == 1 && trig && dark) held = n("yardPirS");
    else held = Math.max(0, held - dt);
    if (h0 > 0 && held == 0) holdEnd = ms;
    double lv = 0; int st = 0;
    if (kind == 0) { if (dark) { lv = 100; st = 1; } }
    else if (kind == 1) {
      if (dark) { if (held > 0) { lv = 100; st = 4; } else if (night) { lv = n("yardPct"); st = 2; } else { lv = 100; st = 1; } }
    } else {
      if (held > 0) { lv = 100; st = 4; } else if (dark) { lv = n("stairPct"); st = 3; }
    }
    if (lastDem >= 0 && lv != lastDem) { chgH = hr; chgFrom = lastDem; chgTo = lv; }
    lastDem = lv;
    if (b("manOff")) st = 6; else if (b("manOn")) st = 5;
    // ---- burn hours, learning, lamp fault (on the applied level)
    double lo = n("levelOut"), I = n("amps");
    if (lastLv >= 0 && lo > 0.5 && lastLv <= 0.5) { onH = hr; onS = ms; }
    if (lastLv > 0.5 && lo <= 0.5) { offH = hr; offS = ms; }
    if (Math.abs(lo - lastLv) > 0.5) { sinceChg = 0; lastLv = lo; } else sinceChg += dt;
    boolean lit = lo > 0.5, ok = upR >= 10 && valid("amps") && valid("levelOut") && sinceChg >= 5;
    if (lit) burn += dt / 3600.0;
    double learnT = n("learnH") * 3600.0;
    if (lit && ok && learnS < learnT) { sum += I / (lo / 100.0) * dt; learnS += dt; nom = sum / learnS; }
    boolean learned = learnS >= learnT && nom > 0;
    if (learned && lit && ok) {
      if (I < n("lampRatio") * nom * lo / 100.0) { if (lowS == 0) lowStart = ms; lowS += dt; okS = 0; } else { okS += dt; lowS = 0; }
      if (lowS >= n("lampS") && !fault) { fault = true; faultE = ms; }
      if (fault && okS >= n("lampS")) fault = false;
    }
    String[] tx = {"OFF", "ON", "NIGHT DIM", "ORIENTATION", "HELD", "HAND ON", "HAND OFF"};
    out("level", lv);
    out("state", st);
    outS("stateText", tx[st] + (st == 4 ? " " + (int) Math.ceil(held) + " s" : ""));
    out("burnH", r3(burn));
    out("nomA", r3(nom));
    outB("learned", learned);
    outB("lampFault", fault);
    out("heldS", Math.ceil(held));
    out("onEdgeH", r3(onH)); out("offEdgeH", r3(offH)); out("onEdgeS", onS); out("offEdgeS", offS);
    out("chgH", r3(chgH)); out("chgFrom", chgFrom); out("chgTo", chgTo);
    out("trigOffS", trigOff); out("holdEndS", holdEnd); out("lowStartS", lowStart); out("faultEdgeS", faultE);
  }
