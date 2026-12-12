  // PumpModel: a pump and its drive. Runs while commanded and not tripped; the speed follows the command at
  // 20 %/s (full flow in 5 s); a fixed-speed pump runs at 100 %. flow = design x speed (the secondary pumps' real
  // flow comes from the hydraulics). Test inputs: trip (drive fault), noFb (run feedback lost, motor still runs).
  double s;
  void init() { s = 0; }
  void step(double dt) {
    boolean run = b("cmd") && !b("trip");
    double tgt = run ? (b("fixed") ? 1.0 : clamp(n("speed") / 100.0, 0, 1)) : 0;
    double r = 0.2 * dt;
    s = s < tgt ? Math.min(tgt, s + r) : Math.max(tgt, s - r);
    outB("runFb", run && !b("noFb"));
    outB("fault", b("trip"));
    out("sAct", Math.round(s * 1000) / 10.0);
    out("flow", Math.round(n("design") * s * 1000) / 1000.0);
  }
