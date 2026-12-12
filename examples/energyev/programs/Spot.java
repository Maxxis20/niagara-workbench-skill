  // Spot: the spot price path (the full prompt, "Spot price", with the message format). The station never fetches
  // anything: an external bridge publishes retained MQTT messages, linked here as three strings: jT (spot/<AREA>/
  // today), jM (/tomorrow: {"area","date","ok","h":[24 numbers c/kWh without VAT],...}) and jN (/now: "valid",
  // "beat", ...). src 0 = the bridge, 1 = the built-in test profile (properties profT / profM from site.json;
  // tomorrow present while tomOk is true; `reload` edge or a change to src 1 loads today's profile again).
  //   The JSON is parsed by hand (flat objects, one level): malformed text, a wrong area, ok <> 1, not 24 numbers,
  //   a number outside lo..hi (c/kWh) = that array is not there. Never an exception.
  //   The arrays count as the MODEL clock's today and tomorrow. At the model's midnight (day + 1) tomorrow becomes
  //   today and tomorrow is missing until a new one arrives (bridge: a tomorrow whose date differs from the one
  //   just shifted; profile: tomOk). Any other day change (a clock jump) reloads the profile (bridge: keeps).
  //   valid = today present AND (profile, or the bridge's now.valid = 1 with its beat moving within beatS REAL s)
  //   AND NOT `invalid` (test input). planOk = valid AND NOT (hour >= missH AND tomorrow missing).
  //   Signal from the rank of the running hour in the rolling next 24 h (known hours only): enter cheap at rank <=
  //   cIn, leave above cOut; enter expensive at rank >= eIn, leave below eOut (with fewer than 24 known hours the
  //   expensive ranks move down by the hours missing); price <= 0 always cheap; spread (max - min) below
  //   spreadMin: normal; not planOk: normal. sig 0 normal, 1 cheap, 2 expensive.
  //   hwSet = hwN / hwC (cheap) / hwE (expensive: heater blocked while above it); coolOff = 0 / coolC / coolE.
  //   cNow = spot + margin + fee + tax (c/kWh). Per hour of the 48: p00..p47 spot (null when missing), k00..k47
  //   class by the rank in its own day (1..6 cheap 1, 19..24 expensive 2, else 0; <= 0 cheap; -1 missing).
  //   csv: the 48 spot prices for the scheduler ("" where missing). Alarms after the start grace of 60 s (as
  //   MeterCheck): almInv (not valid), almMiss (tomorrow missing at missH).
  double[] td = new double[24], tm = new double[24], pr = new double[48];
  boolean hT, hM, wasValid, lastReload; String dayT, dT, dM, lastJT, lastJM, lastJN, shifted;
  double beatAge, lastBeat, upS; int lastDay, lastSrc, sig;
  void init() {
    hT = false; hM = false; wasValid = false; lastReload = b("reload"); dT = ""; dayT = ""; dM = ""; lastJT = null; lastJM = null;
    lastJN = null; shifted = ""; beatAge = 1e9; lastBeat = Double.NaN; upS = 0; lastDay = (int) Math.round(n("day"));
    lastSrc = -1; sig = 0;
  }
  String two(int k) { return (k < 10 ? "0" : "") + k; }
  String hh(int k) { return two(k); }
  // the text of the value after "key" in a flat JSON object; null when the key is not there
  String jval(String j, String key) {
    if (j == null) return null;
    int k = j.indexOf("\"" + key + "\"");
    if (k < 0) return null;
    int c = j.indexOf(':', k + key.length() + 2);
    if (c < 0) return null;
    int i = c + 1;
    while (i < j.length() && " \t\r\n".indexOf(j.charAt(i)) >= 0) i++;
    if (i >= j.length()) return null;
    char ch = j.charAt(i);
    if (ch == '"') { int e = j.indexOf('"', i + 1); return e < 0 ? null : j.substring(i + 1, e); }
    if (ch == '[') { int e = j.indexOf(']', i); return e < 0 ? null : j.substring(i, e + 1); }
    int e = i;
    while (e < j.length() && ",}] \t\r\n".indexOf(j.charAt(e)) < 0) e++;
    return j.substring(i, e);
  }
  double jnum(String j, String key) {
    String v = jval(j, key);
    if (v == null) return Double.NaN;
    try { return Double.parseDouble(v.trim()); } catch (Exception e) { return Double.NaN; }
  }
  boolean list24(String v, double[] a) {          // "[n, n, ...]" with 24 numbers inside lo..hi into a
    if (v == null || !v.startsWith("[") || !v.endsWith("]")) return false;
    String[] f = v.substring(1, v.length() - 1).split(",");
    if (f.length != 24) return false;
    double[] t = new double[24];
    for (int k = 0; k < 24; k++) {
      double x;
      try { x = Double.parseDouble(f[k].trim()); } catch (Exception e) { return false; }
      if (bad(x) || x < n("lo") || x > n("hi")) return false;
      t[k] = x;
    }
    for (int k = 0; k < 24; k++) a[k] = t[k];
    return true;
  }
  boolean areaOk(String j) { String a = jval(j, "area"); return a != null && a.equals(getString("area")); }
  boolean dayMsg(String j, double[] a) {          // a today / tomorrow message: area, ok = 1, 24 good numbers
    try { return areaOk(j) && jnum(j, "ok") == 1 && list24(jval(j, "h"), a); } catch (Exception e) { return false; }
  }
  void loadProfile() {
    hT = list24("[" + getString("profT") + "]", td); dT = "profile";
    hM = b("tomOk") && list24("[" + getString("profM") + "]", tm); dM = hM ? "profile" : "";
  }
  void step(double dt) {
    double tfv = n("tf"); if (!(tfv >= 0.1)) tfv = 1;
    double realS = dt / tfv;
    upS += dt;
    int src = (int) Math.round(n("src"));
    boolean prof = src == 1;
    double hr = n("hour");
    int day = (int) Math.round(n("day"));
    // ---- the day: midnight shift, or a jump
    if (day != lastDay) {
      if (day == (lastDay + 1) % 7 && hr < 1.0) {
        String oldT = dayT;                 // what was today when the day that ends now began
        if (hM) { for (int k = 0; k < 24; k++) td[k] = tm[k]; hT = true; dT = dM; } else { hT = false; dT = ""; }
        hM = false; shifted = dT; dM = "";
        if (!prof) {                    // the bridge's midnight may have come first: its retained today / tomorrow
          double[] a = new double[24];  // are newer than what was shifted, and will not be sent again as a change
          String jT = str("jT"), jM = str("jM"), d = jval(jT, "date");
          if (d != null && !d.equals(oldT) && !d.equals(dT) && dayMsg(jT, a)) {   // newer than that day's today
            for (int k = 0; k < 24; k++) td[k] = a[k]; hT = true; dT = d; shifted = d;
          }
          d = jval(jM, "date");
          if (d != null && !d.equals(shifted) && !d.equals(dT) && !d.equals(oldT) && dayMsg(jM, a)) {
            for (int k = 0; k < 24; k++) tm[k] = a[k]; hM = true; dM = d;
          }
        }
        dayT = hT ? dT : "";
      } else if (prof) loadProfile();
      lastDay = day;
    }
    // ---- the sources
    boolean rl = b("reload");
    if (prof) {
      if (src != lastSrc || (rl && !lastReload)) loadProfile();
      if (b("tomOk")) { if (!hM) { hM = list24("[" + getString("profM") + "]", tm); dM = "profile"; } }
      else { hM = false; dM = ""; }
    } else {
      if (src != lastSrc) { lastJT = null; lastJM = null; lastJN = null; }
      String jT = str("jT"), jM = str("jM"), jN = str("jN");
      if (lastJT == null || !jT.equals(lastJT)) {
        lastJT = jT;
        double[] a = new double[24];
        if (dayMsg(jT, a)) { for (int k = 0; k < 24; k++) td[k] = a[k]; hT = true; String d = jval(jT, "date"); dT = d == null ? "?" : d; if (dayT.length() == 0) dayT = dT; }
        else { hT = false; dT = ""; }
      }
      if (lastJM == null || !jM.equals(lastJM)) {
        lastJM = jM;
        double[] a = new double[24];
        String d = jval(jM, "date");
        if (dayMsg(jM, a) && d != null && !d.equals(shifted) && !d.equals(dT)) {
          for (int k = 0; k < 24; k++) tm[k] = a[k]; hM = true; dM = d;
        } else if (!(jnum(jM, "ok") == 1)) { hM = false; dM = ""; }
      }
      double bt = jnum(jN, "beat");
      if (!bad(bt) && (bad(lastBeat) || bt != lastBeat)) { lastBeat = bt; beatAge = 0; } else beatAge += realS;
      lastJN = jN;
    }
    lastSrc = src; lastReload = rl;
    boolean nowOk = prof || (jnum(lastJN, "valid") == 1 && beatAge < n("beatS") && areaOk(lastJN));
    boolean valid = hT && nowOk && !b("invalid");
    boolean miss = hr >= n("missH") && !hM;
    boolean planOk = valid && !miss;
    if (valid) wasValid = true;
    // ---- the 48 hours
    for (int k = 0; k < 48; k++) pr[k] = Double.NaN;
    if (valid) { for (int k = 0; k < 24; k++) pr[k] = td[k]; if (hM) for (int k = 0; k < 24; k++) pr[24 + k] = tm[k]; }
    int h0 = (int) clamp(Math.floor(hr), 0, 23);
    double pNow = valid ? td[h0] : Double.NaN;
    // ---- rank in the rolling next 24 h
    int known = 0, rank = 0; double mn = 1e9, mx = -1e9;
    for (int k = h0; k < h0 + 24 && k < 48; k++) {
      if (bad(pr[k])) continue;
      known++; mn = Math.min(mn, pr[k]); mx = Math.max(mx, pr[k]);
      if (pr[k] < pNow) rank++;
    }
    rank += 1;
    double spread = known > 0 ? mx - mn : 0;
    int miss24 = 24 - known;
    int eIn = (int) Math.round(n("eIn")) - miss24, eOut = (int) Math.round(n("eOut")) - miss24;
    if (!planOk) sig = 0;
    else if (pNow <= 0) sig = 1;
    else if (spread < n("spreadMin")) sig = 0;
    else {
      if (sig == 1 && rank > n("cOut")) sig = 0;
      if (sig == 2 && rank < eOut) sig = 0;
      if (sig == 0) { if (rank <= n("cIn")) sig = 1; else if (rank >= eIn && eIn > n("cIn")) sig = 2; }
    }
    // ---- outputs
    outB("valid", valid); outB("planOk", planOk); outB("okT", hT); outB("okM", hM);
    outB("almInv", !valid && (wasValid || upS >= 60)); outB("almMiss", valid && miss && (wasValid || upS >= 60));
    if (valid) { out("pNow", r3(pNow)); out("cNow", r3(pNow + n("margin") + n("fee") + n("tax"))); out("eNow", r3(pNow - n("expFee"))); }
    else { outNull("pNow"); outNull("cNow"); outNull("eNow"); }
    out("rank", valid ? rank : 0); out("known", valid ? known : 0); out("spread", r3(valid ? spread : 0));
    out("sig", sig);
    out("hwSet", sig == 1 ? n("hwC") : sig == 2 ? n("hwE") : n("hwN"));
    out("coolOff", sig == 1 ? n("coolC") : sig == 2 ? n("coolE") : 0);
    out("beatAge", prof ? 0 : Math.round(Math.min(beatAge, 99999)));
    StringBuilder cs = new StringBuilder();
    for (int k = 0; k < 48; k++) {
      if (k > 0) cs.append(',');
      if (!bad(pr[k])) cs.append(r3(pr[k]));
    }
    outS("csv", cs.toString());
    for (int d = 0; d < 2; d++) {
      for (int k = 0; k < 24; k++) {
        int i = d * 24 + k;
        if (bad(pr[i])) { outNull("p" + hh(i)); out("k" + hh(i), -1); continue; }
        int rk = 1;
        for (int j = 0; j < 24; j++) if (pr[d * 24 + j] < pr[i]) rk++;
        out("p" + hh(i), r3(pr[i]));
        out("k" + hh(i), pr[i] <= 0 || rk <= 6 ? 1 : rk >= 19 ? 2 : 0);
      }
    }
    // ---- HMI outputs (the price page only; nothing in this Program reads them back for its logic): per hour of
    //      the 48, the class just written as three booleans: kc cheap, kn normal, kx expensive (all false: no price)
    for (int i = 0; i < 48; i++) {
      double kk = bad(pr[i]) ? -1 : n("k" + hh(i));
      outB("kc" + hh(i), kk == 1); outB("kn" + hh(i), kk == 0); outB("kx" + hh(i), kk == 2);
    }
    // ---- end of the HMI outputs
    outS("text", (prof ? "profile" : "bridge") + (valid ? " valid" : " NOT VALID") + ", today " + (hT ? dT : "missing")
        + ", tomorrow " + (hM ? dM : "missing") + (prof ? "" : ", beat age " + Math.round(Math.min(beatAge, 99999)) + " s")
        + (b("invalid") ? ", test: invalid" : ""));
  }
