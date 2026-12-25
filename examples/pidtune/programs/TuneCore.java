  // ---- TuneCore 1.0 (Java port of the TuneCore of the PLCnext Engineer skill's pidtune example, plain IEC ST -> plain Java, same maths, same codes)
  // Relay auto-tuner (Astrom and Hagglund), the maths and the step chain only. No Niagara types: the same text runs
  // in the Program on the station and in the offline bench (offline/Bench.java).
  // Everything normalised: E and the band in % of the PV span (positive = the output must rise), the output in %.
  // Steps: 0 Idle -> 1 Check -> 2 Settle -> 3 Relay -> 4 Result; from 1 back to 0 when the start is refused;
  // from 2 or 3 to 9 Aborted. 4 and 9 stay until the next Start, or Cancel (close) -> 0.
  // Relay: output Out0 + Dz while E > -Hz, Out0 - Dz while E < +Hz (switch when E crosses the other side).
  // Ku = 4 Dz / (pi sqrt(a^2 - h^2)); Tu = period. Discard the first cycle, then 3 in a row within 10 %; a result
  // only with a >= 2 h (else reason 10).
  // Abort reasons: 1 operator 2 PV bad 3 PV guard 4 time-out 5 mode 6 held 7 not repeatable 8 not steady
  //   9 output limit (too near at the end of Settle, or narrowed into the relay's levels during it) 10 swing no
  //   wider than the hysteresis 18 a setting not a number or out of order 19 too noisy for the guard (2 h >= guard:
  //   found at the end of Settle, nothing moved). Refused: 11 not Auto 12 PV bad 14 output near limit 15 held
  //   16 group busy 17 running 18 a setting not a number or out of order (`okSet` false). 16 is also an abort: the
  //   group lock names another tuner while this one runs. An operator's Abort in the same tick as PV bad, a mode
  //   change or an interlock counts as that (2, 5, 6: the tuner lets go, no Out0 tick). Close clears the reason.
  //   20 (PidTune.halt, not here): a tick failed or the Program stopped while a test ran.
  // A refused start leaves a waiting Result or Aborted view as it was (only Idle shows the refusal as the step).
  // The refusal text (cRefused) stays until the test that was running ends, the view is closed or a start is taken.
  int cStep, cRefused, cReason, cCycle, cGood, cEvent;          // cEvent one call: 1 started 2 result 3 aborted 4 refused
  double cStepT, cRunT, cProgress, cSetT, cOut0, cDz, cHz, cNoise, cHalfMin, cKu, cTu, cAmp, cPKp, cPTi, cPTd, cTrkVal;
  boolean cRunning, cTrkOn, cClamp, cValid;
  boolean zHi, zUp, zSw1, zNIni;
  double zTUp, zTSw, zEMax, zEMin, zP1, zP2, zP3, zA1, zA2, zA3, zSumU, zNU, zEF, zN, zNHi, zNLo;
  int zStepOld = -1;

  void core(boolean start, boolean cancel, double e, double u, double outLo, double outHi, boolean auto,
            boolean pvBad, boolean held, boolean groupBusy, boolean okSet, double d0, double h0, double tSet,
            double band, double tMax, double guard, int rule, double kpMin, double kpMax, double tiMin, double tiMax,
            double ts) {
    cEvent = 0;
    int ab = 0;
    boolean hb = false;
    cTrkOn = false;
    double x;
    int back = 0;                                              // the view a refused start returns to

    // ---- commands
    if (start) {
      if (cRunning) { cRefused = 17; cEvent = 4; }
      else {
        back = cStep == 4 || cStep == 9 ? cStep : 0;
        cStep = 1; cRefused = 0;
      }
    } else if (cancel) {
      if (cRunning) { if (!pvBad && auto && !held) { ab = 1; hb = cStep == 3; } }   // else their own abort below (no drive)
      else { cStep = 0; cRefused = 0; cReason = 0; }           // close Result / Aborted
    }

    // ---- 1 Check (nothing of the last test is cleared before the start is taken)
    if (cStep == 1) {
      if (!auto) cRefused = 11;
      else if (pvBad) cRefused = 12;
      else if (held) cRefused = 15;
      else if (groupBusy) cRefused = 16;
      else if (!okSet) cRefused = 18;
      else {
        x = Math.min(d0, Math.min(u - outLo, outHi - u));
        if (!(x >= 2.0)) cRefused = 14;
      }
      if (cRefused > 0) { cStep = back; cEvent = 4; }
      else {
        cRunT = 0; cReason = 0; cEvent = 1; cCycle = 0; cGood = 0; cHalfMin = 0; cSetT = 0;
        cStep = 2; zSumU = 0; zNU = 0; zEF = e; zN = 0; zNIni = false;
      }
    }
    if (cStep == 2 || cStep == 3) cRunT += ts;

    // ---- aborts common to Settle and Relay
    if ((cStep == 2 || cStep == 3) && ab == 0) {
      if (pvBad) ab = 2;                                       // the controller's own bad-value action rules: no hand-back
      else if (!auto) ab = 5;                                  // the operator's mode and manual output stand
      else if (held) ab = 6;
      else if (!okSet) { ab = 18; hb = cStep == 3 && outLo < outHi; }   // crossed / NaN limits: let go at once
      else if (groupBusy) { ab = 16; hb = cStep == 3; }        // the group lock holds another tag: two tests at once
      else if (cStep == 3 && (cOut0 + cDz > outHi + 0.01 || cOut0 - cDz < outLo - 0.01)) { ab = 9; hb = true; }
    }

    // ---- 2 Settle: steady for TSet, mean output and noise
    if (cStep == 2 && ab == 0) {
      zEF = zEF + (e - zEF) * ts / (5.0 + ts);
      if (Math.abs(e) < band) {
        cSetT += ts; zSumU += u * ts; zNU += ts;
        if (cSetT > Math.min(5.0, tSet / 2.0)) {               // noise = half the peak-to-peak of E minus its slow filter
          x = e - zEF;
          if (zNIni) { zNHi = Math.max(zNHi, x); zNLo = Math.min(zNLo, x); }
          else { zNHi = x; zNLo = x; zNIni = true; }
          zN = (zNHi - zNLo) / 2.0;
        }
      } else { cSetT = 0; zSumU = 0; zNU = 0; zN = 0; zNIni = false; }
      if (cSetT >= tSet && zNU > 0) {
        cOut0 = zSumU / zNU;
        cNoise = zN;
        cHz = Math.max(h0, 3.0 * zN);
        cDz = Math.min(d0, Math.min(cOut0 - outLo, outHi - cOut0));
        if (!(cDz >= 2.0)) ab = 9;
        else if (2.0 * cHz >= guard) ab = 19;                  // a swing of 2 h would pass the guard: nothing moved
        else {
          cStep = 3; zHi = e >= 0; zUp = false; zSw1 = false; zTSw = cRunT; zEMax = e; zEMin = e; cCycle = 0;
        }
      } else if (cRunT >= tMax) ab = 8;
    }

    // ---- 3 Relay
    if (cStep == 3 && ab == 0) {
      if (e > guard || e < -guard) { ab = 3; hb = true; }
      else {
        boolean sw = false, swUp = false;
        if (zHi && e < -cHz) { zHi = false; sw = true; }
        else if (!zHi && e > cHz) { zHi = true; sw = true; swUp = true; }
        if (sw) {
          if (zSw1) {                                          // a whole half cycle lies behind this switch
            x = cRunT - zTSw;
            if (cHalfMin <= 0 || x < cHalfMin) cHalfMin = x;
          }
          zSw1 = true; zTSw = cRunT;
        }
        if (swUp) {
          if (zUp) {
            cCycle++;
            zP1 = zP2; zP2 = zP3; zP3 = cRunT - zTUp;
            zA1 = zA2; zA2 = zA3; zA3 = (zEMax - zEMin) / 2.0;
            // the display "cycle n of 3": cycles in a row that agree (period and swing within 10 % of their mean);
            // cycle 1 is discarded, a cycle that differs starts the count again at 1
            if (cCycle <= 1) cGood = 0;
            else if (cCycle == 2) cGood = 1;
            else if (Math.abs(zP3 - zP2) <= 0.05 * (zP3 + zP2) && Math.abs(zA3 - zA2) <= 0.05 * (zA3 + zA2)) cGood = Math.min(2, cGood + 1);
            else cGood = 1;
            if (cCycle >= 4) {                                 // cycle 1 discarded, the last three compared
              double pm = (zP1 + zP2 + zP3) / 3.0, am = (zA1 + zA2 + zA3) / 3.0;
              boolean ok = (Math.max(zP1, Math.max(zP2, zP3)) - Math.min(zP1, Math.min(zP2, zP3)) <= 0.1 * pm)
                  && (Math.max(zA1, Math.max(zA2, zA3)) - Math.min(zA1, Math.min(zA2, zA3)) <= 0.1 * am);
              if (ok && am >= 2.0 * cHz) {                     // a result only with a >= 2 h
                cTu = pm; cAmp = am;
                cKu = 4.0 * cDz / (Math.PI * Math.sqrt(cAmp * cAmp - cHz * cHz));
                cValid = true; cStep = 4; cEvent = 2; cGood = 3;
                cTrkOn = true; cTrkVal = cOut0;                // this call at Out0, the next one the controller takes over
              } else if (ok) { ab = 10; hb = true; }           // repeatable, but a < 2 h: no dead time to measure
              else if (cCycle >= 10) { ab = 7; hb = true; }
            }
          }
          zUp = true; zTUp = cRunT; zEMax = e; zEMin = e;
        }
        zEMax = Math.max(zEMax, e);
        zEMin = Math.min(zEMin, e);
        if (cStep == 3) {
          if (cRunT >= tMax) { ab = 4; hb = true; }
          else { cTrkOn = true; cTrkVal = zHi ? cOut0 + cDz : cOut0 - cDz; }
        }
      }
    }

    // ---- aborted: hand back at Out0 where the tuner drove the output, else let go at once
    if (ab > 0) {
      cReason = ab; cStep = 9; cEvent = 3;
      if (hb) { cTrkOn = true; cTrkVal = cOut0; } else cTrkOn = false;
    }
    if (cTrkOn) cTrkVal = clamp(cTrkVal, outLo, outHi);        // never past the controller's limits, as they are now
    if (cTrkOn && bad(cTrkVal)) cTrkOn = false;                // and never a NaN

    // ---- the proposal by the selected rule (normalised: Kp in % output per % of span, Ti and Td in s)
    cClamp = false;
    if (cValid && cKu > 0) {
      if (rule == 2) { cPKp = 0.45 * cKu; cPTi = cTu / 1.2; cPTd = 0; }
      else if (rule == 3) { cPKp = cKu / 2.2; cPTi = 2.2 * cTu; cPTd = cTu / 6.3; }
      else { cPKp = cKu / 3.2; cPTi = 2.2 * cTu; cPTd = 0; }
      if (cPKp < kpMin) { cPKp = kpMin; cClamp = true; } else if (cPKp > kpMax) { cPKp = kpMax; cClamp = true; }
      if (cPTi < tiMin) { cPTi = tiMin; cClamp = true; } else if (cPTi > tiMax) { cPTi = tiMax; cClamp = true; }
      if (!(cPKp > 0) || !(cPTi > 0) || bad(cPKp) || bad(cPTi) || bad(cPTd)) { cPKp = 0; cPTi = 0; cPTd = 0; }
    } else { cPKp = 0; cPTi = 0; cPTd = 0; }

    // ---- display
    cRunning = cStep >= 1 && cStep <= 3;
    if (!cRunning && cStep != 0 && cRefused == 17) cRefused = 0;   // "already runs" goes with the test it was about
    if (cStep == 2) cProgress = 20.0 * Math.min(1.0, cSetT / Math.max(tSet, 1.0));
    else if (cStep == 3) cProgress = 20.0 + 25.0 * cGood;     // cycles that agree: at most 70 % before the Result
    else if (cStep == 4) cProgress = 100.0;
    else cProgress = 0;
    if (cStep != zStepOld) { cStepT = 0; zStepOld = cStep; } else cStepT += ts;
  }
  // ---- end of TuneCore
