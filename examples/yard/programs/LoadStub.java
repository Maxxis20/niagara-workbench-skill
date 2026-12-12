  // LoadStub: a stand-in flexible load for an offline run of the site part without the part that owns the load
  // (make_site.py makes one only when nobody registered that load): p = min(dem, cap) x pct / 100, dem = a test
  // input (kW), cap = the site's kW cap (outlets: Outlet_kW_Max), pct = the site's % cap (snow melting: Snow_Cap_Pct).
  void init() { }
  void step(double dt) {
    double d = valid("dem") ? Math.max(0, n("dem")) : 0;
    double c = valid("cap") ? Math.max(0, n("cap")) : d;
    double q = valid("pct") ? clamp(n("pct"), 0, 100) : 100;
    out("p", Math.round(Math.min(d, c) * q) / 100.0);
  }
