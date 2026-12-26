// Bench: an OFFLINE dry run of the tuner, no station. Per loop: the plant model (programs/Fopdt.java), a stand-in of
// kitControl:LoopPoint (semantics measured on 4.15, skill reference/blocks.md: out = Kp (e + Ki/60 int e dt), the
// integral kept inside the output limits, disableAction hold / zero, executeTime 0.5 s), the actuator point with its
// 16 priority levels (the first non-null wins, else the fallback), the tuner (programs/PidTune.java with TuneCore and
// io_offline) and the recorder (programs/Rec.java). Steps of 0.5 s, in this order: plant, LoopPoint, actuator,
// tuner, actuator again, recorder. Driven over stdin, one command per line (tests.py, bench "offline"):
//   loop TAG k=v ...      a loop (K tau L uref load seed reverse sp kp ti td outLo outHi hold group span)
//   set TAG.name v        test inputs: noise gainF dist bad (plant), en sp lvl8 lvl3 (actuator in8 / in3, nan clears)
//                         cmd, arm, and any tuner property (d h tSet band tMax guard ...) or LoopPoint property
//   run SECONDS           simulate
//   get TAG.name ...      values (tuner slots, rec.<slot>, act, lpOut, pv, sp, kp, ki, lvl8 ...), one line of JSON
//   restart TAG           a new tuner object on the same slots (the station's restart: slots come back from config)
//   restartp TAG plant|rec  the same for the plant model or the recorder (G17)
//   raw TAG.prog.slot v   a client's write into any slot of a Program (prog tun | rec | plant), past its pins: v a
//                         number, nan, inf, -inf, true, false; a Boolean slot stays Boolean (G17)
//   reset TAG             the loop built again from its first arguments (a fresh plant, LoopPoint, tuner, recorder)
// Results from it are "seen offline", never a pass on the station.
import java.io.*;
import java.util.*;
public class Bench {
  double t = 0, dt = 0.5;
  Map<String, Loop> loops = new LinkedHashMap<String, Loop>();
  Map<String, String[]> groups = new HashMap<String, String[]>();

  public class Loop {
    Bench bench = Bench.this;
    String tag;
    Map<String, String> args;
    Set<String> keep = new HashSet<String>();      // raw writes into linked inputs: kept for one tick (G17)
    void in(Prog p, String prog, String k, Object v) { if (!keep.remove(prog + "." + k)) p.s.put(k, v); }
    double pv, sp, lpOut, act, cmd, I;
    boolean pvOk = true, reverse = true, hold = true, en = true, unbound = false, pvgate = false, cmdHeld = false, nodrv = false, fail = false, pvnan = false;
    double[] lvl = new double[17];
    Map<String, Double> lp = new HashMap<String, Double>();
    String[] grp;
    OffFopdt plant = new OffFopdt();
    OffTuner tun = new OffTuner();
    OffRec rec = new OffRec();
    double lpD(String s) { return lp.get(s); }
    void lpSetD(String s, double v) { lp.put(s, v); }
  }

  void mkLoop(String tag, Map<String, String> a) {
    Loop l = new Loop();
    l.tag = tag; l.args = a;
    Arrays.fill(l.lvl, Double.NaN);
    double span = d(a, "span", 100);
    l.plant.s.put("K", d(a, "K", 1)); l.plant.s.put("tau", d(a, "tau", 60)); l.plant.s.put("L", d(a, "L", 10));
    l.plant.s.put("uref", d(a, "uref", 50)); l.plant.s.put("load", d(a, "load", 0)); l.plant.s.put("seed", d(a, "seed", 1));
    l.plant.s.put("u", d(a, "uref", 50)); l.plant.s.put("gainF", 1.0); l.plant.s.put("noise", 0.0); l.plant.s.put("dist", 0.0);
    l.plant.s.put("bad", false);
    l.reverse = !"0".equals(a.get("reverse")) && !"false".equals(a.get("reverse"));
    l.hold = !"0".equals(a.get("hold"));
    l.pvgate = "1".equals(a.get("pvgate"));
    l.sp = d(a, "sp", 50);
    double kpN = d(a, "kp", 2), ti = d(a, "ti", 120);
    l.lp.put("proportionalConstant", kpN * 100 / span); l.lp.put("integralConstant", ti > 0 ? 60 / ti : 0);
    l.lp.put("derivativeConstant", 0.0); l.lp.put("minimumOutput", d(a, "outLo", 0)); l.lp.put("maximumOutput", d(a, "outHi", 100));
    l.I = d(a, "uref", 50); l.act = l.I; l.lpOut = l.I;
    String g = a.containsKey("group") ? a.get("group") : tag;
    if (!groups.containsKey(g)) groups.put(g, new String[] {""});
    l.grp = groups.get(g);
    Prog tn = l.tun;
    String[][] props = {{"d", "10"}, {"h", "0.5"}, {"tSet", "30"}, {"band", "2"}, {"tMax", "1800"}, {"guard", "10"},
        {"kpMin", "0.1"}, {"kpMax", "20"}, {"tiMin", "5"}, {"tiMax", "3600"}, {"pvLo", "0"}, {"pvHi", "" + span},
        {"tdUnitS", "60"}, {"rule", "1"}};
    for (String[] pr : props) tn.s.put(pr[0], a.containsKey(pr[0]) ? Double.parseDouble(a.get(pr[0])) : Double.parseDouble(pr[1]));
    tn.s.put("grpOrd", "station:|slot:/PidTune/Groups/" + g);
    tn.s.put("tag", tag); tn.s.put("en", true); tn.s.put("pvBad", false); tn.s.put("actOrd", "Model_" + tag + "/Out");
    for (String k : new String[] {"ku", "tu", "amp", "hz", "dz", "rDz", "out0", "oldKp", "oldTi", "oldTd", "rLo", "rHi"}) tn.s.put(k, 0.0);
    tn.s.put("valid", false); tn.s.put("rRev", false); tn.s.put("hasOld", false);
    l.tun.L = l;
    l.rec.s.put("span", span); l.rec.s.put("guard", tn.s.get("guard")); l.rec.s.put("band", 0.5); l.rec.s.put("arm", false); l.rec.s.put("div", 1.0); l.rec.s.put("jbAfter", 0.45);
    l.tun.init();
    loops.put(tag, l);
  }

  static double d(Map<String, String> a, String k, double def) { return a.containsKey(k) ? Double.parseDouble(a.get(k)) : def; }

  void tick() {
    t += dt;
    for (Loop l : loops.values()) {
      l.in(l.plant, "plant", "u", l.act);
      l.plant.step(dt);
      l.pv = l.pvnan ? Double.NaN : (Double) l.plant.s.get("y");   // pvnan: a NaN with status ok (test)
      l.pvOk = !"fault".equals(l.plant.st.get("y"));
      // LoopPoint: enabled = en AND tuner.free (AND NOT bad, pvgate: the loop's bad-PV action through its
      // enable); disableAction hold (hold) or zero. As gen.py / tunelib.model_loop on the station.
      boolean free = !l.tun.s.containsKey("free") || (Boolean) l.tun.s.get("free");
      boolean enabled = l.en && free && (!l.pvgate || !(Boolean) l.plant.s.get("bad"));
      double kp = l.lp.get("proportionalConstant"), ki = l.lp.get("integralConstant");
      double lo = l.lp.get("minimumOutput"), hi = l.lp.get("maximumOutput");
      if (enabled) {
        {                                               // a bad PV is computed as 0, as the station's LoopPoint did (T10)
          double pvL = l.pvOk ? l.pv : 0.0;
          double e = l.reverse ? l.sp - pvL : pvL - l.sp;
          l.I = Prog.clamp(l.I + kp * ki / 60.0 * e * dt, lo, hi);
          l.lpOut = Prog.clamp(kp * e + l.I, lo, hi);
        }
      } else if (!l.hold) { l.I = 0; l.lpOut = 0; }
      act(l);
      l.in(l.tun, "tun", "en", l.en);
      try { l.tun.step(dt); } catch (RuntimeException ex) { l.tun.halt(); }   // as _common.java's onExecute
      act(l);
      l.in(l.rec, "rec", "pv", l.pv); l.in(l.rec, "rec", "sp", l.sp); l.in(l.rec, "rec", "act", l.act);
      l.in(l.rec, "rec", "drv", l.tun.s.get("drv")); l.rec.st.put("drv", l.tun.st.get("drv"));
      l.in(l.rec, "rec", "tstep", l.tun.s.get("step")); l.in(l.rec, "rec", "out0", l.tun.s.get("out0"));
      l.rec.step(dt);
    }
  }

  void act(Loop l) {
    double v = Double.NaN;
    boolean drv = "ok".equals(l.tun.st.get("drv")) && !l.nodrv;      // nodrv: the link drv -> in9 missing (test)
    for (int i = 1; i <= 16 && Double.isNaN(v); i++) {
      if (i == 9 && drv) v = (Double) l.tun.s.get("drv");
      else if (i == 10) v = l.lpOut;
      else if (!Double.isNaN(l.lvl[i])) v = l.lvl[i];
    }
    l.act = v;
  }

  void set(String key, String val) {
    String[] k = key.split("\\.", 2);
    Loop l = loops.get(k[0]);
    String n = k[1];
    double v = val.equals("true") ? 1 : val.equals("false") ? 0 : val.equals("nan") ? Double.NaN : Double.parseDouble(val);
    if (n.equals("noise") || n.equals("gainF") || n.equals("dist")) l.plant.s.put(n, v);
    else if (n.equals("bad")) l.plant.s.put(n, v != 0);
    else if (n.equals("en")) l.en = v != 0;
    else if (n.equals("sp")) l.sp = v;
    else if (n.equals("cmd")) l.cmd = v;
    else if (n.startsWith("lvl")) l.lvl[Integer.parseInt(n.substring(3))] = v;
    else if (n.equals("arm")) l.rec.s.put("arm", v != 0);
    else if (n.equals("unbind")) l.unbound = v != 0;
    else if (n.equals("cmdHeld")) l.cmdHeld = v != 0;
    else if (n.equals("nodrv")) l.nodrv = v != 0;
    else if (n.equals("fail")) l.fail = v != 0;
    else if (n.equals("pvnan")) l.pvnan = v != 0;
    else if (n.equals("grp")) l.grp[0] = v == 0 ? "" : "OTHER";
    else if (n.equals("grpLive")) l.grp[0] = "OTHER@" + Math.round(t);   // a lock with the time of now (test)
    else if (n.equals("I")) l.I = v;
    else if (n.equals("reverse")) l.reverse = v != 0;            // the LoopPoint's loopAction: 1 reverse, 0 direct (G13)
    else if (l.lp.containsKey(n)) l.lp.put(n, v);
    else if (l.tun.s.containsKey(n)) { l.tun.s.put(n, v); if (n.equals("guard")) l.rec.s.put("guard", v); }
    else throw new RuntimeException("unknown " + key);
  }

  Object get(String key) {
    String[] k = key.split("\\.", 2);
    Loop l = loops.get(k[0]);
    String n = k[1];
    if (n.equals("act")) return l.act;
    if (n.equals("lpOut")) return l.lpOut;
    if (n.equals("pv")) return l.pv;
    if (n.equals("spv")) return l.sp;
    if (n.equals("enabled")) return l.en;
    if (n.equals("reverse")) return l.reverse;
    if (n.startsWith("lvl")) return l.lvl[Integer.parseInt(n.substring(3))];
    if (n.startsWith("rec.")) return l.rec.s.get(n.substring(4));
    if (n.startsWith("plant.")) return l.plant.s.get(n.substring(6));
    if (n.startsWith("tun.")) return l.tun.s.get(n.substring(4));
    if (n.startsWith("lp.")) return l.lp.get(n.substring(3));
    if (n.equals("drvOk")) return "ok".equals(l.tun.st.get("drv"));
    return l.tun.s.get(n);
  }

  static String js(Object o) {
    if (o == null) return "null";
    if (o instanceof Double) { double x = (Double) o; return Double.isNaN(x) || Double.isInfinite(x) ? "null" : "" + x; }
    if (o instanceof Boolean) return o.toString();
    return "\"" + o.toString().replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
  }

  public static void main(String[] args) throws Exception {
    Bench b = new Bench();
    BufferedReader in = new BufferedReader(new InputStreamReader(System.in));
    String line;
    while ((line = in.readLine()) != null) {
      String[] w = line.trim().split("\\s+");
      try {
        if (w[0].equals("loop")) {
          Map<String, String> a = new HashMap<String, String>();
          for (int i = 2; i < w.length; i++) { String[] kv = w[i].split("=", 2); a.put(kv[0], kv[1]); }
          b.mkLoop(w[1], a); System.out.println("ok");
        } else if (w[0].equals("set")) { b.set(w[1], w[2]); System.out.println("ok"); }
        else if (w[0].equals("run")) { int n = (int) Math.round(Double.parseDouble(w[1]) / b.dt); for (int i = 0; i < n; i++) b.tick(); System.out.println("ok"); }
        else if (w[0].equals("get")) {
          StringBuilder sb = new StringBuilder("{");
          for (int i = 1; i < w.length; i++) sb.append(i > 1 ? "," : "").append(js(w[i])).append(":").append(js(b.get(w[i])));
          sb.append(",\"_t\":").append(b.t).append("}");
          System.out.println(sb);
        } else if (w[0].equals("raw")) {
          String[] k = w[1].split("\\.", 3);
          Loop l = b.loops.get(k[0]);
          Prog pr = k[1].equals("tun") ? l.tun : k[1].equals("rec") ? l.rec : l.plant;
          String v = w[2];
          Object old = pr.s.get(k[2]);
          Object nv;
          if (old instanceof Boolean || v.equals("true") || v.equals("false")) nv = v.equals("true") || v.equals("1") || v.equals("1.0");
          else nv = v.equals("nan") ? Double.NaN : v.equals("inf") ? Double.POSITIVE_INFINITY : v.equals("-inf") ? Double.NEGATIVE_INFINITY : Double.parseDouble(v);
          if (old instanceof String) throw new RuntimeException("a String slot: " + w[1]);
          pr.s.put(k[2], nv);
          l.keep.add(k[1] + "." + k[2]);                // a linked input keeps the client's value until the next tick
          System.out.println("ok");
        } else if (w[0].equals("reset")) {
          Loop l = b.loops.get(w[1]);
          l.grp[0] = "";
          b.mkLoop(w[1], l.args);
          System.out.println("ok");
        } else if (w[0].equals("restartp")) {
          Loop l = b.loops.get(w[1]);
          if (w[2].equals("plant")) { OffFopdt np = new OffFopdt(); np.s = l.plant.s; np.st = l.plant.st; np.init(); l.plant = np; }
          else { OffRec nr = new OffRec(); nr.s = l.rec.s; nr.st = l.rec.st; nr.init(); l.rec = nr; }
          System.out.println("ok");
        } else if (w[0].equals("restart")) {
          Loop l = b.loops.get(w[1]);
          l.tun.halt();                                         // onStop of the old instance
          OffTuner nt = new OffTuner(); nt.s = l.tun.s; nt.st = l.tun.st; nt.L = l; nt.init(); l.tun = nt;
          System.out.println("ok");
        } else System.out.println("error unknown command");
      } catch (Exception ex) { System.out.println("error " + ex); }
      System.out.flush();
    }
  }
}
