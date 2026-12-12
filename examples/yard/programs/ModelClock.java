  // ModelClock: the yard's calendar clock (from examples/energyev ModelClock, with a date). Local civil time of a
  // non-leap model year (2026: 1 Jan is a Thursday), wraps after 31 Dec. Model mode: runs at tf x real time and jumps
  // when `jumpTo` (hours since 1 Jan 00:00) changes to a value >= 0. Station mode (`station` true): the station's own
  // clock. Outputs: yearH (hours since 1 Jan), doy 1..365, wday 0 Mon .. 6 Sun, hour 0..24 (decimal), month 1..12,
  // mday, utc (time zone offset h incl. EU summer time: +3 from the last Sunday of March 03:00 to the last Sunday of
  // October 04:00 local, else +2; zone from `zone`), modelS (model seconds since start: the tests' time base), text.
  static final int[] ML = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
  double yh, lastJump, ms;
  void init() { yh = n("yearH"); if (!(yh >= 0 && yh < 8760)) yh = 0; lastJump = n("jumpTo"); ms = 0; }
  static int lastSunday(int month) {          // day of year of the last Sunday of a month (1-based month)
    int d0 = 0; for (int m = 0; m < month - 1; m++) d0 += ML[m];
    int last = d0 + ML[month - 1];            // doy of the month's last day
    int wd = (last - 1 + 3) % 7;              // 0 Mon .. 6 Sun (1 Jan = doy 1 = Thursday = 3)
    return last - ((wd + 1) % 7);
  }
  void step(double dt) {
    double j = n("jumpTo");
    if (j != lastJump) { lastJump = j; if (j >= 0 && j < 8760) yh = j; }
    if (b("station")) {
      BAbsTime t = BAbsTime.now();
      int d0 = 0;
      for (int m = 0; m < t.getMonth().getOrdinal(); m++) d0 += ML[m];
      d0 += t.getDay();
      yh = (d0 - 1) * 24 + t.getHour() + t.getMinute() / 60.0 + t.getSecond() / 3600.0;
    } else {
      yh += dt / 3600.0;
      while (yh >= 8760) yh -= 8760;
    }
    ms += dt;
    int doy = (int) Math.floor(yh / 24.0) + 1;
    double hr = yh - (doy - 1) * 24.0;
    int wd = (doy - 1 + 3) % 7;
    int month = 1, md = doy;
    while (month <= 12 && md > ML[month - 1]) { md -= ML[month - 1]; month++; }
    int ds = lastSunday(3), de = lastSunday(10);
    boolean dst = b("dst") && ((doy > ds || (doy == ds && hr >= 3)) && (doy < de || (doy == de && hr < 4)));
    out("yearH", Math.round(yh * 10000) / 10000.0);
    out("doy", doy);
    out("wday", wd);
    out("hour", Math.round(hr * 10000) / 10000.0);
    out("month", month);
    out("mday", md);
    out("utc", n("zone") + (dst ? 1 : 0));
    out("modelS", Math.floor(ms));
    String[] dn = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"};
    int hh = (int) Math.floor(hr), mm = (int) Math.floor((hr - hh) * 60), ss = (int) Math.floor(((hr - hh) * 60 - mm) * 60);
    outS("text", dn[wd] + " " + md + "." + month + ". " + (hh < 10 ? "0" : "") + hh + ":" + (mm < 10 ? "0" : "") + mm
         + ":" + (ss < 10 ? "0" : "") + ss);
  }
