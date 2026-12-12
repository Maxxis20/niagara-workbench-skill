  // Sensors: what the plant's sensors report (names in `sens`): the model value x_<name> plus a little noise
  // (noise_<name>, so a frozen sensor is a flat line) and its damping (first order, tau_<name> s: a transmitter's
  // damping, a sensor in a well), or a test fault by fm_<name>: 0 good, 1 out of range (-99), 2 bad status
  // (fault), 3 frozen (flat line at the last value), 4 forced to fv_<name>.
  String[] ss; double[] last, f; Random rnd = new Random(7);
  void init() {
    ss = getString("sens").split(","); last = new double[ss.length]; f = new double[ss.length];
    for (int k = 0; k < ss.length; k++) { last[k] = n("x_" + ss[k]); f[k] = last[k]; }
  }
  void step(double dt) {
    for (int k = 0; k < ss.length; k++) {
      String s = ss[k];
      int fm = (int) Math.round(n("fm_" + s));
      double tau = p("tau_" + s), x = n("x_" + s);
      f[k] = tau > 0.01 ? f[k] + (x - f[k]) * (1 - Math.exp(-dt / tau)) : x;
      double v = f[k] + (rnd.nextDouble() - 0.5) * 2 * p("noise_" + s);
      if (fm == 1) v = -99;
      else if (fm == 3) v = last[k];
      else if (fm == 4) v = n("fv_" + s);
      if (fm != 3) last[k] = v;
      v = Math.round(v * 1000) / 1000.0;
      if (fm == 2) set("y_" + s, new BStatusNumeric(v, BStatus.fault));
      else out("y_" + s, v);
    }
  }
