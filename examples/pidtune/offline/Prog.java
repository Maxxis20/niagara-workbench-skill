// Prog: offline stand-in for com.tridium.program.ProgramBase plus the common helpers (programs/_common.java). The
// slots are a map; a status is "ok", "null" or "fault". NOT Tridium's classes: only enough for the bench.
import java.util.*;
public class Prog {
  public Map<String, Object> s = new HashMap<String, Object>();
  public Map<String, String> st = new HashMap<String, String>();
  public double n(String k) { Object v = s.get(k); if (v == null) throw new RuntimeException("no slot " + k); return ((Double) v).doubleValue(); }
  public double p(String k) { return n(k); }
  public boolean b(String k) { Object v = s.get(k); if (v == null) throw new RuntimeException("no slot " + k); return ((Boolean) v).booleanValue(); }
  public boolean valid(String k) { if (!s.containsKey(k)) throw new RuntimeException("no slot " + k); String x = st.get(k); return x == null || x.equals("ok"); }
  // as on the station: getString reads a String property; a StatusString output (written by outS) is read with str()
  public Set<String> sOut = new HashSet<String>();
  public String getString(String k) { Object v = s.get(k); if (v == null) throw new RuntimeException("no slot " + k);
    if (sOut.contains(k)) throw new ClassCastException("getString on the StatusString output " + k + ": use str()"); return (String) v; }
  public String str(String k) { Object v = s.get(k); if (v == null) throw new RuntimeException("no slot " + k); return (String) v; }
  public void out(String k, double v) { s.put(k, v); st.put(k, "ok"); }
  public void outFault(String k, double v) { s.put(k, v); st.put(k, "fault"); }
  public void outNull(String k) { Object o = s.get(k); double v = o instanceof Double ? (Double) o : 0.0;
    if (!s.containsKey(k) || bad(v) || Math.abs(v) > 1e9) s.put(k, 0.0); st.put(k, "null"); }   // as _common.java (G17)
  public void outB(String k, boolean v) { s.put(k, v); st.put(k, "ok"); }
  public void outS(String k, String v) { s.put(k, v); st.put(k, "ok"); sOut.add(k); }
  static double clamp(double x, double lo, double hi) { return x < lo ? lo : x > hi ? hi : x; }
  static boolean bad(double x) { return Double.isNaN(x) || Double.isInfinite(x); }
  static double r3(double x) { return Math.round(x * 1000) / 1000.0; }
  void init() { }
  void halt() { }
  void step(double dt) { }
}
