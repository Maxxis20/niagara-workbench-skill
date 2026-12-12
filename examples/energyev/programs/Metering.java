  // Metering: energy registers of the meters in `mtr` (the full prompt, "Metering, KPIs": roll-over, implausible
  // deltas, meter replacement). Property `mdat` = "id:kind:register maximum Wh:maximum kW;..." with kind imp (the
  // main meter's import), exp (its export), pv, sub (a sub-meter). Per meter M: rg_M the register (Wh, a reading
  // with a bad status is skipped), ra_M the replacement's apply pulse (OneShot), ro_M / rn_M the old meter's final
  // and the new meter's start reading (operator). Clock: weekHour (the hour), day, month (from KPI).
  //   Booked in whole Wh (long): a new reading r against the last booked one L, t s since L was taken:
  //   - 0 <= r - L <= 1.2 x max kW x t / 3.6 + 2 Wh: booked;
  //   - r < L with L >= 90 % of the register maximum and r + max - L inside that limit: a roll-over, booked;
  //   - a replacement entered before the swap (apply while nothing is held: armed): the first reading that does
  //     not fit L but fits the new start: booked (old final - L, not below 0: what the old meter counted after the
  //     entry is booked already) + (r - new start);
  //   - anything else: NOT booked, the hour flagged, `held` and its alarm until a reading fits L again or the
  //     replacement is applied (then (old final - L) + (r - new start) is booked; rejected if either is negative).
  //     "Fits L again" only when the register is back BELOW the highest reading seen while held: a register that
  //     goes on counting from the implausible value is a new track (a swap, a jump) and stays held however much
  //     time passes (seen offline: a +30 kWh jump booked as plausible after 80 min, the limit grows with time).
  //   The first good reading after a start is the base (nothing booked); for the first `graceS` s after a start a
  //   reading that does not fit is taken as the new base, silently (an apply links the inputs some seconds after
  //   the Programs run, and a source's own outputs read 0 until its first tick: seen offline as every meter
  //   "implausible" at the start). A base of exactly 0 never booked from is replaced the same way after the grace
  //   (seen on the station: an apply over a slow link brought the links after the grace).
  //   Hours, days, month: hr_ / ph_ (this and the previous clock hour), dy_ / pd_ (today, the previous day), mo_
  //   (this month, kWh). tot_ = everything booked (Wh; written from outside, e.g. keep.py after an apply, it is
  //   taken over). fl_ / fp_ flagged this / the previous hour. Site sums: consumption = imp - exp + pv, unmetered =
  //   consumption - the sub-meters: ch / cp / cd / cpd (this hour, previous hour, today, previous day), uh / up /
  //   ud / upd the same for unmetered (Wh).
  String[] ms, kind; int NM; long[] mx, last, tot, hr, ph, dy, pd, mo, tw; double[] mkw, lastT; boolean[] has, held, armed, fl, fp, raP, booked;
  double[] oldF, newS, hR; double t, dtM; int lastHour, lastDay, lastMonth; String log;
  void init() {
    ms = getString("mtr").split(","); NM = ms.length;
    kind = new String[NM]; mx = new long[NM]; mkw = new double[NM];
    String[] md = getString("mdat").split(";");
    for (int i = 0; i < NM; i++) { String[] f = md[i].split(":"); kind[i] = f[1]; mx[i] = (long) Double.parseDouble(f[2]); mkw[i] = Double.parseDouble(f[3]); }
    last = new long[NM]; tot = new long[NM]; hr = new long[NM]; ph = new long[NM]; dy = new long[NM]; pd = new long[NM];
    mo = new long[NM]; tw = new long[NM]; lastT = new double[NM]; has = new boolean[NM]; held = new boolean[NM];
    booked = new boolean[NM]; armed = new boolean[NM]; fl = new boolean[NM]; fp = new boolean[NM]; raP = new boolean[NM]; oldF = new double[NM]; newS = new double[NM]; hR = new double[NM];
    for (int i = 0; i < NM; i++) { tot[i] = Math.round(n("tot_" + ms[i])); tw[i] = tot[i]; raP[i] = b("ra_" + ms[i]); }
    t = 0; dtM = 0; lastHour = (int) Math.floor(n("weekHour")); lastDay = (int) Math.round(n("day")); lastMonth = (int) Math.round(n("month"));
    log = "";
  }
  void note(String s) { log = log + (log.length() > 0 ? " | " : "") + s + "@" + Math.round(n("modelS")); if (log.length() > 600) log = log.substring(log.length() - 600); }
  void book(int i, long d) { tot[i] += d; hr[i] += d; dy[i] += d; mo[i] += d; if (d != 0) booked[i] = true; }
  long sumKind(long[] a, String k) { long s = 0; for (int i = 0; i < NM; i++) if (kind[i].equals(k)) s += a[i]; return s; }
  long cons(long[] a) { return sumKind(a, "imp") - sumKind(a, "exp") + sumKind(a, "pv"); }
  void step(double dt) {
    t += dt; dtM = Math.max(dt, dtM * 0.98);       // the largest recent step: a TF change leaves one big model step behind
    int hNow = (int) Math.floor(n("weekHour")), dNow = (int) Math.round(n("day")), mNow = (int) Math.round(n("month"));
    if (hNow != lastHour) {
      for (int i = 0; i < NM; i++) { ph[i] = hr[i]; hr[i] = 0; fp[i] = fl[i]; fl[i] = held[i]; }
      lastHour = hNow;
    }
    if (dNow != lastDay) { for (int i = 0; i < NM; i++) { pd[i] = dy[i]; dy[i] = 0; } lastDay = dNow; }
    if (mNow != lastMonth) { for (int i = 0; i < NM; i++) mo[i] = 0; lastMonth = mNow; }
    for (int i = 0; i < NM; i++) {
      String m = ms[i];
      double sl = n("tot_" + m);                       // written from outside (keep.py): take it
      if (Math.round(sl) != tw[i]) tot[i] = Math.round(sl);
      boolean ok = valid("rg_" + m) && !bad(n("rg_" + m));
      long r = ok ? Math.round(n("rg_" + m)) : 0;
      boolean ra = b("ra_" + m);
      if (ra && !raP[i]) {                             // the replacement's apply
        double o = n("ro_" + m), nw = n("rn_" + m);
        if (held[i]) {
          if (ok && has[i] && o >= last[i] && r >= nw) {
            long a1 = Math.round(o) - last[i], a2 = r - Math.round(nw);
            book(i, a1); book(i, a2); last[i] = r; lastT[i] = t; held[i] = false;
            note(m + " replacement booked " + a1 + " + " + a2 + " Wh");
          } else note(m + " replacement rejected");
        } else { armed[i] = true; oldF[i] = o; newS[i] = nw; note(m + " replacement armed"); }
      }
      raP[i] = ra;
      if (ok) {
        if (!has[i]) { has[i] = true; last[i] = r; lastT[i] = t; }
        else {
          long d = r - last[i];
          // + two ticks + 1 s: the model and this Program tick apart (seen at TF 5: one interval here held two model
          // steps, a PV delta of 42 Wh was 'implausible'); a swap or jump of kWh still shows
          double lim = 1.2 * mkw[i] * 1000.0 * (t - lastT[i] + 2 * dtM + 1) / 3600.0 + 2;
          boolean track = held[i] && r >= hR[i];     // still counting on from the implausible reading
          if (track) hR[i] = r;
          if (!track && d >= 0 && d <= lim) { book(i, d); last[i] = r; lastT[i] = t; if (held[i]) note(m + " fits again"); held[i] = false; }
          else if (d < 0 && last[i] >= 0.9 * mx[i] && r + mx[i] - last[i] <= lim) {
            book(i, r + mx[i] - last[i]); last[i] = r; lastT[i] = t; held[i] = false; note(m + " roll-over");
          } else if (armed[i] && r >= newS[i] && r - newS[i] <= lim) {
            book(i, Math.max(0, Math.round(oldF[i]) - last[i])); book(i, r - Math.round(newS[i])); last[i] = r; lastT[i] = t;
            armed[i] = false; held[i] = false; note(m + " new meter (armed replacement)");
          } else if ((t < n("graceS") || last[i] == 0) && !booked[i]) {
            last[i] = r; lastT[i] = t;                 // still starting (or the base was a 0 read before the link came): a new base
          } else {
            if (!held[i]) { note(m + " implausible " + d + " Wh: not booked"); hR[i] = r; }
            held[i] = true; fl[i] = true;
          }
        }
      }
      out("tot_" + m, tot[i]); tw[i] = tot[i];
      out("hr_" + m, hr[i]); out("ph_" + m, ph[i]); out("dy_" + m, dy[i]); out("pd_" + m, pd[i]);
      out("mo_" + m, Math.round(mo[i] / 100.0) / 10.0); out("lr_" + m, last[i]);
      outB("fl_" + m, fl[i]); outB("fp_" + m, fp[i]); outB("al_" + m, held[i]); outB("ar_" + m, armed[i]);
    }
    long subH = sumKind(hr, "sub"), subP = sumKind(ph, "sub"), subD = sumKind(dy, "sub"), subPD = sumKind(pd, "sub");
    out("ch", cons(hr)); out("cp", cons(ph)); out("cd", cons(dy)); out("cpd", cons(pd));
    out("uh", cons(hr) - subH); out("up", cons(ph) - subP); out("ud", cons(dy) - subD); out("upd", cons(pd) - subPD);
    outS("log", log);
  }
