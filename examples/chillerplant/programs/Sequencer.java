  // Sequencer: plant start-up and shut-down as steps. 0 off; 1 secondary duty pump (wait: its flow proven);
  // 2 glycol pump P21 (wait: flow proven); 3 V01 by mode; 4 running (chillers by staging); 5 chillers off
  // (each keeps its min run; wait: none running); 6 run-on (V01 0 %, P21 and fans for p21RunOn s, secondary pump
  // for secRunOn s after the last chiller stopped). Steps 1 and 2 time out after stepTimeout s: stepFail
  // (alarm), the step keeps waiting. Demand back during 5 or 6: back to 4. sinceStart: model s in step 4 since the
  // start-up (for the reset freeze and the alarm suppression).
  int st; double tSt, tSince;
  void init() { st = 0; tSt = 0; tSince = 0; }
  void go(int s) { if (s != st) { st = s; tSt = 0; } }
  void step(double dt) {
    boolean dem = b("demand") && b("plantAuto");
    boolean sec = b("secProven"), p21 = b("p21Proven");
    tSt += dt;
    switch (st) {
      case 0: if (dem) { go(1); tSince = 0; } break;
      case 1: if (!dem) go(6); else if (sec) go(2); break;
      case 2: if (!dem) go(6); else if (p21) go(3); break;
      case 3: go(4); break;
      case 4: if (!dem) go(5); break;
      case 5: if (dem) go(4); else if (!b("anyChRun")) go(6); break;
      case 6: if (dem) { if (sec && p21) go(4); else { go(1); tSince = 0; } } else if (tSt >= n("secRunOn")) go(0); break;
    }
    if (st == 4 || st == 5) tSince += dt;
    if (st == 0) tSince = 0;
    boolean ro = st == 6;
    boolean fail = b("stepFail");
    if ((st == 1 || st == 2) && tSt > n("stepTimeout")) fail = true;
    if (st == 0 || st == 4) fail = false;
    outB("stepFail", fail);
    outB("secReq", (st >= 1 && st <= 5) || (ro && tSt < n("secRunOn")) || b("frostTrip"));
    boolean p = (st >= 2 && st <= 5) || (ro && tSt < n("p21RunOn"));
    outB("p21Req", p); outB("fansAllowed", p);
    outB("v01Allow", st >= 3 && st <= 5);
    outB("stagingEn", st == 4);
    outB("running", st != 0);
    out("step", st); out("stepTime", Math.round(tSt)); out("sinceStart", Math.round(tSince));
  }
