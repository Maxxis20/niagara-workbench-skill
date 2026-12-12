  // Sky: the weather model of the bench (the full prompt, PLANT MODEL). Sun elevation h from the date and time (declination,
  // equation of time, hour angle; lat / lon from lights.json, utc from the clock), lux on the yard sensor
  // E = (400 x 10^(h/2.7) for h < 0, else 400 + 120000 sin h) x (1 - 0.75 cloud) (+ luxAdd); outdoor temperature,
  // precipitation and snowfall straight from the test inputs. luxFault: the sensor reads 2 lx (snow on it).
  void init() { }
  static double rad(double d) { return d * Math.PI / 180.0; }
  void step(double dt) {
    double N = n("doy"), hr = n("hour"), utc = n("utc"), lat = rad(p("lat")), lon = p("lon");
    double d = rad(-23.44 * Math.cos(rad(360.0 / 365.0 * (N + 10))));
    double B = rad(360.0 / 365.0 * (N - 81));
    double E = 9.87 * Math.sin(2 * B) - 7.53 * Math.cos(B) - 1.5 * Math.sin(B);       // min
    double solar = hr - utc + lon / 15.0 + E / 60.0;                                   // h, apparent solar time
    double w = rad(15.0 * (solar - 12.0));
    double sh = Math.sin(lat) * Math.sin(d) + Math.cos(lat) * Math.cos(d) * Math.cos(w);
    double h = Math.asin(clamp(sh, -1, 1)) * 180.0 / Math.PI;
    double cl = clamp(n("cloud"), 0, 1);
    double lux = (h < 0 ? 400.0 * Math.pow(10.0, h / 2.7) : 400.0 + 120000.0 * Math.sin(rad(h))) * (1 - 0.75 * cl);
    lux += Math.max(0, n("luxAdd"));
    if (b("luxFault")) lux = 2.0;
    out("sunEl", Math.round(h * 100) / 100.0);
    out("lux", Math.round(lux * 10) / 10.0);
    out("tout", n("toutSet"));
    int pr = (int) Math.round(n("precip"));
    double mmh = Math.max(0, n("snowMmh"));
    outB("snow", pr == 1 && mmh > 0);
    outB("rain", pr == 2);
    out("snowRate", pr == 1 ? mmh : 0);
    out("rainRate", pr == 2 ? mmh : 0);
  }
