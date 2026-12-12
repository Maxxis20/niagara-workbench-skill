  // LampModel: the bench model of one lighting group's supply (the full prompt, PLANT MODEL: lighting currents). I = level / 100
  // x nomW / 230 V (dimmable drivers taken as linear in the level; a real LED driver is not quite). lampFault (test):
  // half of the lamps dark, I halved.
  void init() { }
  void step(double dt) {
    double lv = clamp(n("level"), 0, 100);
    double i = lv / 100.0 * p("nomW") / 230.0 * (b("lampFault") ? 0.5 : 1.0);
    out("amps", r3(i));
  }
