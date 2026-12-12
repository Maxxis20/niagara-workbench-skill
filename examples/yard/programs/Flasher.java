  // Flasher: a 1 Hz blink for the garage entrance alarm lamp, in real time (dt / tf): a lamp, not a timer a test
  // judges.
  double ph;
  void init() { ph = 0; }
  void step(double dt) {
    double tf = n("tf"); if (!(tf >= 0.1)) tf = 1; if (tf > 120) tf = 120;
    ph += dt / tf; ph -= Math.floor(ph);
    outB("blink", ph < 0.5);
  }
