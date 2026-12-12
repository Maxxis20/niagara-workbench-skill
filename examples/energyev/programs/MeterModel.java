  // MeterModel: the main meter on the bench (the full prompt, "Bench": building load per phase as a test input, the EV
  // currents of every charger in `chs` from their models). Building per phase = (bld + step) x (1 + skew %) on L1,
  // x 1 on L2, x (1 - skew %) on L3; main = building + EV (import positive). The meter publishes a new reading
  // every second (cnt + 1) with +-noise A of white noise. Test faults: freeze (no new reading: values and counter
  // stand still), badSt (status fault), range (L1 reads 999 A). truth1..3: the physical main current, always.
  // Stage B: with useX true (SiteModel, Test/Bldg_Mode 1 or 2) the building part per phase is x1..x3 from SiteModel
  // (building - PV, signed) instead of bld / step / skew.
  String[] cs; double t, cnt, seed;
  void init() { cs = getString("chs").split(","); t = 0; cnt = 0; seed = 12345; }
  double rnd() { seed = (seed * 16807.0) % 2147483647.0; return seed / 2147483647.0; }
  void step(double dt) {
    double base = n("bld") + n("step"), sk = n("skew") / 100.0;
    double[] bl = {base * (1 + sk), base, base * (1 - sk)};
    if (b("useX")) { bl[0] = n("x1"); bl[1] = n("x2"); bl[2] = n("x3"); }
    double[] ev = new double[3];
    for (int k = 0; k < cs.length; k++) {
      ev[0] += n("gl1_" + cs[k]); ev[1] += n("gl2_" + cs[k]); ev[2] += n("gl3_" + cs[k]);
    }
    double[] tr = new double[3];
    for (int p = 0; p < 3; p++) tr[p] = bl[p] + ev[p];
    out("truth1", r3(tr[0])); out("truth2", r3(tr[1])); out("truth3", r3(tr[2]));
    out("bldg1", r3(bl[0])); out("bldg2", r3(bl[1])); out("bldg3", r3(bl[2]));
    out("ev1", r3(ev[0])); out("ev2", r3(ev[1])); out("ev3", r3(ev[2]));
    t += dt;
    if (t < 1.0 || b("freeze")) return;
    t = 0;
    cnt = (cnt + 1) % 100000;
    double nz = n("noise");
    double[] m = new double[3];
    for (int p = 0; p < 3; p++) m[p] = Math.round((tr[p] + (rnd() * 2 - 1) * nz) * 100) / 100.0;
    if (b("range")) m[0] = 999;
    if (b("badSt")) { outFault("m1", m[0]); outFault("m2", m[1]); outFault("m3", m[2]); }
    else { out("m1", m[0]); out("m2", m[1]); out("m3", m[2]); }
    out("cnt", cnt);
  }
