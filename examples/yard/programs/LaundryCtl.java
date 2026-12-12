  // LaundryCtl: the laundry and the drying room (the full prompt, SAUNA and LAUNDRY). Machines from the property `ids`
  // ("W1,W2,D1,C1"): per machine the current i_<id> (A) and the sub-meter register e_<id> (kWh) in, the enable
  // contactor en_<id> and run_<id> (current above runA) out.
  //   booking  from the Booking Program: live, apt. A new booking (live rises or the apartment changes) clears the
  //            authorisation. The door tag reader `tag` (an apartment id, "" = no tag) authorises the slot when it
  //            shows the slot's apartment while the slot is live; another tag sets the note wrongTag and enables
  //            nothing.
  //   enable   every machine while the slot is live and authorised. At the slot's end a machine that runs (current
  //            above runA within the last stopS) stays enabled until it has been below runA for stopS, at most
  //            finishMin after the end (fin_<id>); the others are disabled at once. The same at an apartment change
  //            between two contiguous slots: the new apartment's tag is needed for the machines that are free.
  //   energy   per booking: the sum of the machines' register deltas from the authorisation until every machine is
  //            disabled after the end -> lastApt, lastKWh and the log "<apt>:<kWh>@<model s>" (newest last, 600
  //            characters kept). The drying room's own energy is common, not booked. Limit: when another
  //            apartment's slot follows at once while a machine of the previous one still finishes, the previous
  //            booking is closed at the change and that machine's tail is booked to nobody.
  //   drying   window = the slot live, or less than dryMaxH after its end. Fan and heater while RH > rhOn, off below
  //            rhOff, inside the window; fan run-on runOnMin after each slot's end. Price 2 (expensive) holds the
  //            heater back (fan only) for at most priceMaxMin per drying demand. RH not valid: fan in the window,
  //            heater off. heatDem goes to the sheet, which puts the budget's Dry_Ok after it; dryDem (the RH demand,
  //            with or without the price hold) goes to the site budget.
  //   tag      "" or "-" = no tag. Only a CHANGE of the reader's value seen while the slot is live counts as a
  //            showing (a value left on the point from before the slot authorises nothing).
  //   latched  (clock `hour`): rhOnAt / rhOffAt the RH at the last humid-on edge / at the last off edge caused by
  //            the RH (-1 = none yet); fanOffH the hour of day of the last fan off edge; offH_<id> the hour of the
  //            last enable off edge of each machine.
  String[] ids; int N; double[] e0, low, finT; boolean[] fin; boolean live0, auth, wrongTag, bookOpen, humid;
  String apt0 = "", tag0 = "", lastApt = "", log = ""; double sinceEnd, priceS, lastKWh;
  double rhOnAt = -1, rhOffAt = -1, fanOffH = -1; double[] offH; boolean[] en0; boolean fan0, first = true;
  void init() {
    ids = getString("ids").split(","); N = ids.length; e0 = new double[N]; low = new double[N]; finT = new double[N];
    fin = new boolean[N];
    for (int k = 0; k < N; k++) low[k] = 1e9;
    offH = new double[N]; en0 = new boolean[N]; for (int k = 0; k < N; k++) offH[k] = -1; fan0 = false;
    live0 = false; auth = false; wrongTag = false; bookOpen = false; humid = false;
    sinceEnd = 1e9; priceS = 0; lastKWh = 0;
  }
  double reg(int k) { String id = ids[k]; return valid("e_" + id) && !bad(n("e_" + id)) ? n("e_" + id) : 0; }
  double booked() { double s = 0; for (int k = 0; k < N; k++) s += Math.max(0, reg(k) - e0[k]); return s; }
  void close() {
    if (!bookOpen) return;
    lastKWh = Math.round(booked() * 1000) / 1000.0;
    log = log + (log.length() > 0 ? " " : "") + lastApt + ":" + lastKWh + "@" + Math.round(n("modelS"));
    if (log.length() > 600) log = log.substring(log.length() - 600);
    bookOpen = false;
  }
  void endSlot() {                                               // the running booking ends (time or apartment)
    sinceEnd = 0; wrongTag = false;
    for (int k = 0; k < N; k++) {
      boolean was = (live0 && auth) || fin[k];
      fin[k] = was && low[k] < n("stopS");
      finT[k] = fin[k] && !(live0 && auth) ? finT[k] : 0;
    }
    auth = false;
  }
  void step(double dt) {
    boolean live = valid("live") && b("live");
    String apt = live ? str("apt") : "";
    String tag = str("tag").trim().toUpperCase();
    if (tag.equals("-")) tag = "";
    if (first) { tag0 = tag; first = false; }                    // a tag already on the point at a start is no showing
    double hr = n("hour");
    if (live0 && (!live || !apt.equals(apt0))) endSlot();
    if (live && (!live0 || !apt.equals(apt0))) { close(); auth = false; wrongTag = false; }
    sinceEnd += dt;
    live0 = live; apt0 = apt;
    if (live && tag.length() > 0 && !tag.equals(tag0)) {
      if (tag.equals(apt)) {
        if (!auth) { close(); auth = true; bookOpen = true; lastApt = apt; for (int k = 0; k < N; k++) e0[k] = reg(k); }
        wrongTag = false;
      } else if (!auth) wrongTag = true;
    }
    tag0 = tag;
    boolean anyEn = false, anyFin = false;
    for (int k = 0; k < N; k++) {
      String id = ids[k];
      boolean run = valid("i_" + id) && n("i_" + id) > n("runA");
      if (run) low[k] = 0; else low[k] += dt;
      if (fin[k]) { finT[k] += dt; if (low[k] >= n("stopS") || finT[k] >= n("finishMin") * 60) fin[k] = false; }
      boolean en = (live && auth) || fin[k];
      anyEn |= en; anyFin |= fin[k];
      if (!en && en0[k]) offH[k] = hr;
      en0[k] = en;
      out("offH_" + id, r3(offH[k]));
      outB("en_" + id, en); outB("run_" + id, run); outB("fin_" + id, fin[k]);
    }
    if (!(live && auth) && !anyFin) close();
    // ---- drying room
    boolean win = live || sinceEnd < n("dryMaxH") * 3600;
    boolean rhOk = valid("rh") && !bad(n("rh"));
    double rh = n("rh");
    if (!win || !rhOk) humid = false;
    else if (rh > n("rhOn")) { if (!humid) rhOnAt = rh; humid = true; }
    else if (rh < n("rhOff")) { if (humid) rhOffAt = rh; humid = false; }
    boolean runOn = sinceEnd < n("runOnMin") * 60;
    boolean fan = (win && humid) || runOn || (win && !rhOk);
    boolean raw = win && humid;
    boolean expensive = valid("price") && n("price") == 2;
    if (raw && expensive) priceS += dt; else if (!raw) priceS = 0;
    boolean hold = raw && expensive && priceS < n("priceMaxMin") * 60;
    if (!fan && fan0) fanOffH = hr;
    fan0 = fan;
    out("rhOnAt", rhOnAt); out("rhOffAt", rhOffAt); out("fanOffH", r3(fanOffH)); outB("dryDem", raw);
    outB("fan", fan); outB("heatDem", raw && !hold); outB("priceHold", hold); outB("dryWin", win);
    outB("auth", auth); outB("wrongTag", wrongTag); outB("bookOpen", bookOpen);
    out("bookKWh", bookOpen ? Math.round(booked() * 1000) / 1000.0 : 0);
    out("lastKWh", lastKWh); outS("lastApt", lastApt); outS("log", log);
    out("sinceEndMin", sinceEnd < 6e5 ? Math.round(sinceEnd / 6.0) / 10.0 : -1);
    int st = live && !auth ? 1 : live ? 2 : anyEn ? 3 : 0;
    String[] tx = {"no booking running", "booked: waiting for the tag", "in use", "finishing after the slot"};
    out("state", st); outS("stateText", tx[st] + (live ? " (" + apt + ")" : ""));
  }
