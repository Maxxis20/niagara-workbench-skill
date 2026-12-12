  // SensorCheck: one measurement. bad = status not valid, NaN / infinite, outside lo..hi, or no change of more than
  // flatEps for flatTime s (flat line; flatTime 0 = off). badD = bad for debounce s (off at once when good again).
  // val = the measurement while good, the last good value while bad and during its debounce: loops never see a
  // bad value.
  double tB, tFlat, ref, good;
  void init() { tB = 0; tFlat = 0; ref = n("raw"); good = n("val"); }
  void step(double dt) {
    double x = n("raw");
    boolean flat = false;
    double ft = n("flatTime");
    if (ft > 0) {
      if (Math.abs(x - ref) > n("flatEps") || bad(x)) { ref = x; tFlat = 0; } else tFlat += dt;
      flat = tFlat >= ft;
    }
    boolean bd = !valid("raw") || bad(x) || x < n("lo") || x > n("hi") || flat;
    if (bd) tB += dt; else tB = 0;
    boolean bdD = bd && tB >= n("debounce");
    if (!bd) good = x;
    outB("bad", bd); outB("badD", bdD); outB("flat", flat);
    out("val", Math.round(good * 1000) / 1000.0);
  }
