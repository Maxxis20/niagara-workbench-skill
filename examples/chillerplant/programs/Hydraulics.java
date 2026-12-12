  // Hydraulics: secondary circuit. Pump H = 180 s^2 - 0.96 q^2 kPa, pipes 0.5 q^2, consumers K = sum(q_des,i v_i)
  // / sqrt(40 kPa): index dp = 180 s^2 / (1.46 K^2 + 1), q = K sqrt(dp) (l/s). s = speed of the running pump(s).
  // Each consumer gets q_i = q x q_des,i v_i / sum; served Q_i = min(Q_i, q_i x 4.19 x (13 - TT01)); return =
  // supply + served / (q x 4.19). flowFault (test): no flow at all (a closed main valve, a broken coupling).
  String[] cs; double tRet;
  void init() { cs = getString("cons").split(","); tRet = n("tRet"); if (tRet < 1) tRet = 12; }
  void step(double dt) {
    double s1 = n("s11") / 100.0, s2 = n("s12") / 100.0, s = Math.max(s1, s2);
    double kq = 0;
    for (int k = 0; k < cs.length; k++) kq += p("qdes_" + cs[k]) * clamp(n("v_" + cs[k]) / 100.0, 0, 1);
    double K = kq / Math.sqrt(40.0);
    double dp = s > 0.01 ? 180 * s * s / (1.46 * K * K + 1) : 0;
    double q = K * Math.sqrt(dp);
    if (b("flowFault")) { q = 0; dp = s > 0.01 ? 180 * s * s : 0; }
    double ts = n("tSup"), srv = 0, dem = 0;
    for (int k = 0; k < cs.length; k++) {
      String c = cs[k];
      double qi = kq > 0 ? q * p("qdes_" + c) * clamp(n("v_" + c) / 100.0, 0, 1) / kq : 0;
      double d = n("qd_" + c);
      double sv = Math.min(d, qi * 4.19 * Math.max(13 - ts, 0));
      srv += sv; dem += d;
    }
    if (q > 0.05) tRet = ts + srv / (q * 4.19);
    double q1 = s1 + s2 > 0 ? q * s1 / (s1 + s2) : 0, q2 = q - q1;
    out("q", Math.round(q * 1000) / 1000.0); out("dp", Math.round(dp * 100) / 100.0);
    out("q11", Math.round(q1 * 1000) / 1000.0); out("q12", Math.round(q2 * 1000) / 1000.0);
    out("tRet", Math.round(tRet * 1000) / 1000.0);
    out("served", Math.round(srv * 100) / 100.0); out("unserved", Math.round((dem - srv) * 100) / 100.0);
  }
