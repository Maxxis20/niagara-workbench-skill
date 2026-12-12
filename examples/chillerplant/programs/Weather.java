  // Weather: the outdoor temperature of the model. ramp false: oat = oatSet. ramp true: oat moves from where it
  // is towards rampTo at rampKph K per hour (model time).
  double oat;
  void init() { oat = n("oatSet"); }
  void step(double dt) {
    if (b("ramp")) {
      double to = n("rampTo"), r = Math.abs(n("rampKph")) * dt / 3600.0;
      oat = oat < to ? Math.min(to, oat + r) : Math.max(to, oat - r);
    } else oat = n("oatSet");
    out("oat", Math.round(oat * 1000) / 1000.0);
  }
