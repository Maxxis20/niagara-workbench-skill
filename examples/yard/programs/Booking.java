  // Booking: the weekly booking table of the sauna or the laundry, runtime-editable (the full prompt, SAUNA and LAUNDRY).
  // `text` (from the StringWritable Book/Sauna_Book or Book/Laundry_Book) is a list of entries "<day><hour>=<apt>"
  // separated by blanks, commas or semicolons, e.g. "mon18=A3 mon19=A3 tue18=B1"; day mon..sun, hour the slot's start
  // hour (sauna 17..21 Mon-Sat, laundry 7, 10, 13, 16, 19; the allowed slots are the property `ids`, "mon17,..."),
  // apt a letter and up to three letters or digits. An entry that does not parse, names a slot that does not exist or
  // a slot already booked is NOT booked and counted in nBad with a note naming it; the rest stands. Never an
  // exception: the whole parse is in a try / catch (anything thrown = no booking at all + a note).
  // Every tick from the clock (wday 0 Mon .. 6 Sun, hour 0..24 decimal) and slot length `slotMin`:
  //   live, apt, sid     a booked slot running now, its apartment and slot id ("" when none)
  //   minToEnd           minutes to the end of the live slot (0 when none)
  //   minToNext, nextApt minutes from now to the start of the next booked slot that is not running (within a week;
  //                      -1 = nothing booked), its apartment
  //   a_<id>             per slot the apartment or "" (the booking page)
  //   nBook, nBad, ok, note
  String[] ids; String[] book; int NS; String lastText = null; String note = ""; int nBad = 0, nBook = 0;
  static final String[] DAYS = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"};
  void init() {
    ids = getString("ids").split(","); NS = ids.length; book = new String[NS];
    for (int k = 0; k < NS; k++) book[k] = "";
  }
  int slotOf(String sid) { for (int k = 0; k < NS; k++) if (ids[k].equals(sid)) return k; return -1; }
  static boolean aptOk(String a) {
    if (a.length() < 1 || a.length() > 4 || !Character.isLetter(a.charAt(0))) return false;
    for (int i = 1; i < a.length(); i++) if (!Character.isLetterOrDigit(a.charAt(i))) return false;
    return true;
  }
  void parse(String t) {
    for (int k = 0; k < NS; k++) book[k] = "";
    nBad = 0; nBook = 0; note = "";
    String bad = "";
    try {
      String[] tok = t.trim().split("[\\s,;]+");
      for (int i = 0; i < tok.length; i++) {
        String e = tok[i].trim();
        if (e.length() == 0) continue;
        int q = e.indexOf('=');
        int k = -1; String apt = "";
        if (q >= 4) {
          String day = e.substring(0, 3).toLowerCase(), hs = e.substring(3, q);
          apt = e.substring(q + 1).trim().toUpperCase();
          boolean digits = hs.length() >= 1 && hs.length() <= 2;
          for (int j = 0; j < hs.length(); j++) if (!Character.isDigit(hs.charAt(j))) digits = false;
          if (digits && aptOk(apt)) {
            int h = Integer.parseInt(hs);
            k = slotOf(day + (h < 10 ? "0" : "") + h);
            if (k >= 0 && book[k].length() > 0) k = -2;          // the same slot twice: the first one stands
          }
        }
        if (k >= 0) { book[k] = apt; nBook++; }
        else { nBad++; if (bad.length() < 120) bad = bad + (bad.length() > 0 ? " " : "") + e; }
      }
      note = nBad == 0 ? (nBook + " booked") : (nBook + " booked, " + nBad + " not understood: " + bad);
    } catch (Exception x) {
      for (int k = 0; k < NS; k++) book[k] = "";
      nBook = 0; nBad = 1; note = "booking text not understood, nothing booked";
    }
  }
  int dayIx(String sid) { String d = sid.substring(0, 3); for (int i = 0; i < 7; i++) if (DAYS[i].equals(d)) return i; return 0; }
  void step(double dt) {
    String t = str("text");
    if (lastText == null || !t.equals(lastText)) { parse(t); lastText = t; }
    double wd = n("wday"), hr = n("hour"), len = p("slotMin");
    boolean clockOk = valid("wday") && valid("hour") && wd >= 0 && wd <= 6 && hr >= 0 && hr <= 24;
    double wm = Math.floor(wd) * 1440 + hr * 60;
    boolean live = false; String apt = "", sid = "", nextApt = ""; double toEnd = 0, toNext = -1;
    for (int k = 0; k < NS; k++) {
      if (book[k].length() == 0 || !clockOk) continue;
      double sm = dayIx(ids[k]) * 1440 + Integer.parseInt(ids[k].substring(3)) * 60;
      if (wm >= sm && wm < sm + len) { live = true; apt = book[k]; sid = ids[k]; toEnd = sm + len - wm; }
      double d = sm > wm ? sm - wm : sm + 10080 - wm;
      if (toNext < 0 || d < toNext) { toNext = d; nextApt = book[k]; }
    }
    outB("live", live); outS("apt", apt); outS("sid", sid);
    out("minToEnd", Math.round(toEnd * 10) / 10.0); out("minToNext", Math.round(toNext * 10) / 10.0); outS("nextApt", nextApt);
    out("nBook", nBook); out("nBad", nBad); outB("ok", nBad == 0); outS("note", note);
    for (int k = 0; k < NS; k++) outS("a_" + ids[k], book[k]);
  }
