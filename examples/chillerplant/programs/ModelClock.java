  // ModelClock: the plant's time of week. Model mode: runs at tf x real time, jumps when `jumpTo` (hours since
  // Monday 00:00) is written. Station mode (`station` true): the station's own clock. Events for the time-of-day
  // rules as windows of at least 60 s model time: evRot (daily rotation), evChg (weekly pump changeover), evExe
  // (weekly exercise). modelS counts model seconds since the Program started.
  double wh, lastJump, ms;
  void init() { wh = n("weekHour"); if (!(wh >= 0 && wh < 168)) wh = 0; lastJump = n("jumpTo"); ms = 0; }
  boolean win(int day, double hr, double d, double h, double w) {
    return (d < 0 || day == (int) d) && hr >= h && hr < h + w;
  }
  void step(double dt) {
    double j = n("jumpTo");
    if (j != lastJump) { lastJump = j; if (j >= 0 && j < 168) wh = j; }
    if (b("station")) {
      BAbsTime t = BAbsTime.now();
      int d = (t.getWeekday().getOrdinal() + 6) % 7;
      wh = d * 24 + t.getHour() + t.getMinute() / 60.0 + t.getSecond() / 3600.0;
    } else {
      wh += dt / 3600.0;
      while (wh >= 168) wh -= 168;
    }
    ms += dt;
    int day = (int) Math.floor(wh / 24.0);
    double hr = wh - day * 24.0;
    double w = Math.max(60.0, 3 * dt) / 3600.0;
    out("weekHour", Math.round(wh * 10000) / 10000.0);
    out("day", day);
    out("hour", Math.round(hr * 1000) / 1000.0);
    out("modelS", Math.floor(ms));
    outB("evRot", win(day, hr, -1, n("rotHour"), w));
    outB("evChg", win(day, hr, n("chgDay"), n("chgHour"), w));
    outB("evExe", win(day, hr, n("exeDay"), n("exeHour"), w));
    String[] dn = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"};
    int hh = (int) Math.floor(hr), mm = (int) Math.floor((hr - hh) * 60);
    outS("text", dn[day] + " " + (hh < 10 ? "0" : "") + hh + ":" + (mm < 10 ? "0" : "") + mm);
  }
