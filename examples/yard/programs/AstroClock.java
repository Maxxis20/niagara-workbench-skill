  // AstroClock: the astronomical clock of the lighting, in the controller (the full prompt, LIGHTGROUP). From the clock's day of
  // year N, local hour and zone offset Z (utc, with summer time) and lat / lon (east +, properties from lights.json):
  // declination d = -23.44 cos(360/365 (N + 10)); B = 360/365 (N - 81); equation of time E = 9.87 sin 2B
  // - 7.53 cos B - 1.5 sin B (min); noon = 12 + Z - lon/15 - E/60 h; cos w0 = (sin(-0.833) - sin phi sin d) /
  // (cos phi cos d), clamped to -1..1 (polar day / night); sunrise / sunset = noon -/+ w0/15 h. Check: 60.17 N,
  // 24.94 E, UTC+2, 21 Dec -> 09:24 / 15:13. clockDark: hour >= sunset + onOff min OR hour < sunrise - offOff min
  // (polar night: always, polar day: never). sunEl: the sun's elevation now (the lux sensor fault needs it).
  void init() { }
  static double rad(double x) { return x * Math.PI / 180.0; }
  static String hm(double h) {
    h = h - 24.0 * Math.floor(h / 24.0);
    int m = (int) Math.round(h * 60.0); if (m >= 1440) m -= 1440;
    int hh = m / 60, mm = m % 60;
    return (hh < 10 ? "0" : "") + hh + ":" + (mm < 10 ? "0" : "") + mm;
  }
  void step(double dt) {
    double N = n("doy"), hr = n("hour"), Z = n("utc"), phi = rad(p("lat")), lon = p("lon");
    double d = rad(-23.44 * Math.cos(rad(360.0 / 365.0 * (N + 10))));
    double B = rad(360.0 / 365.0 * (N - 81));
    double E = 9.87 * Math.sin(2 * B) - 7.53 * Math.cos(B) - 1.5 * Math.sin(B);
    double noon = 12.0 + Z - lon / 15.0 - E / 60.0;
    double c = (Math.sin(rad(-0.833)) - Math.sin(phi) * Math.sin(d)) / (Math.cos(phi) * Math.cos(d));
    int polar = c > 1 ? 2 : c < -1 ? 1 : 0;                 // 2 polar night (no sunrise), 1 polar day
    double w0 = Math.acos(clamp(c, -1, 1)) * 180.0 / Math.PI;
    double rise = noon - w0 / 15.0, set = noon + w0 / 15.0;
    boolean dark = polar == 2 || (polar == 0 && (hr >= set + n("onOff") / 60.0 || hr < rise - n("offOff") / 60.0));
    double w = rad(15.0 * (hr - noon));
    double sh = Math.sin(phi) * Math.sin(d) + Math.cos(phi) * Math.cos(d) * Math.cos(w);
    double el = Math.asin(clamp(sh, -1, 1)) * 180.0 / Math.PI;
    out("sunrise", r3(rise));
    out("sunset", r3(set));
    out("noon", r3(noon));
    out("sunEl", Math.round(el * 100) / 100.0);
    out("polar", polar);
    outB("clockDark", dark);
    outS("riseText", polar == 0 ? hm(rise) : "--:--");
    outS("setText", polar == 0 ? hm(set) : "--:--");
    outS("onText", polar == 0 ? hm(set + n("onOff") / 60.0) : polar == 2 ? "always" : "never");
    outS("offText", polar == 0 ? hm(rise - n("offOff") / 60.0) : polar == 2 ? "never" : "always");
  }
