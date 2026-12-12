#!/usr/bin/env python3
"""emu.py - an OFFLINE dry run of the generated site: no station, no Niagara runtime. NOT a test of the station.

It reads Yard.bog (EMU_BOG to change) and programs.txt and runs, on this machine, a small emulation:
  - every Program with its own Java source (programs/_common.java + programs/<class>.java), compiled with javac
    against stub classes (BStatusNumeric ... are stand-ins written below, not Tridium's);
  - the writable points (out = in1, in8, in10 or the fallback: the first that is not null), the kitControl blocks
    the site uses (Minimum, Subtract, GreaterThan(Equal), Equal, And, Or, Not, Numeric/StringSwitch, StringConst)
    and every link of the BOG;
  - one step every 0.5 s of model time: links and blocks settle (3 passes), then every Program's step(0.5).
  Also: Multiply, BooleanSwitch, StatusDemux, OneShot (the `fire` command: out true for two steps), a writable
  whose every input is null reads null (as the station does: `- {null} @ def`), `sets <path> <text with spaces>`
  for a StringWritable, BAbsTime month / day in the stubs.
It finds logic faults in the Java and in the wiring before station time. What it cannot show: the station's
scheduling, the BOX timing, alarm extensions, apply behaviour, Niagara's real block semantics (the stand-ins
follow reference/blocks.md). Results from it are "seen offline in the emulator", never a pass.

  python3 offline/emu.py build                 generate offline/build/*.java + net.txt and compile
  python3 offline/scen_outlet.py [t1 ..]       dry runs of the tests through this emulator (also scen_s3.py,
                                               scen_s45.py)
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.dirname(HERE)
BUILD = os.path.join(HERE, 'build')
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public repo layout, or beside skill/
    if os.path.isdir(os.path.join(EX, *_d)):
        sys.path.insert(0, os.path.join(EX, *_d)); break
import nbog as nb  # noqa: E402

KIND = {'baja:StatusNumeric': 'N', 'baja:StatusBoolean': 'B', 'baja:StatusString': 'S', 'baja:Double': 'D',
        'baja:String': 'T'}
BLOCKS = {'kitControl:Minimum', 'kitControl:Maximum', 'kitControl:Subtract', 'kitControl:Add', 'kitControl:GreaterThan',
          'kitControl:GreaterThanEqual', 'kitControl:LessThan', 'kitControl:Equal', 'kitControl:And', 'kitControl:Or',
          'kitControl:Not', 'kitControl:NumericSwitch', 'kitControl:StringSwitch', 'kitControl:StringConst',
          'kitControl:BooleanSwitch', 'control:NumericWritable', 'control:BooleanWritable', 'control:StringWritable',
          'kitControl:Multiply', 'kitControl:StatusDemux', 'kitControl:OneShot'}

STUBS = r'''
import java.util.*;
class BStatus {
  int bits; BStatus(int b) { bits = b; }
  static final BStatus ok = new BStatus(0), fault = new BStatus(2), nullStatus = new BStatus(64);
  boolean isOk() { return bits == 0; } boolean isFault() { return (bits & 2) != 0; }
  boolean isNull() { return (bits & 64) != 0; } boolean isValid() { return bits == 0; }
}
abstract class BStatusValue { BStatus st = BStatus.ok; BStatus getStatus() { return st; } }
class BStatusNumeric extends BStatusValue {
  double v; BStatusNumeric(double v) { this.v = v; } BStatusNumeric(double v, BStatus s) { this.v = v; st = s; }
  double getValue() { return v; } public String toString() { return Double.toString(v); }
}
class BStatusBoolean extends BStatusValue {
  boolean v; BStatusBoolean(boolean v) { this.v = v; } BStatusBoolean(boolean v, BStatus s) { this.v = v; st = s; }
  boolean getValue() { return v; } public String toString() { return v ? "true" : "false"; }
}
class BStatusString extends BStatusValue {
  String v; BStatusString(String v) { this.v = v; } BStatusString(String v, BStatus s) { this.v = v; st = s; }
  String getValue() { return v; } public String toString() { return v; }
}
class BRelTime { static Object make(long ms) { return null; } }
class BProgram { static Object execute = null; }
class Clock {
  interface Ticket { void cancel(); }
  static long ticks() { return 0; }
  static Ticket schedulePeriodically(Object c, Object t, Object a, Object v) { return null; }
}
class BWeekday { int getOrdinal() { return 1; } }
class BMonth { int getOrdinal() { return 0; } }
class BAbsTime {
  static BAbsTime now() { return new BAbsTime(); }
  BWeekday getWeekday() { return new BWeekday(); } int getHour() { return 0; } int getMinute() { return 0; }
  int getSecond() { return 0; } BMonth getMonth() { return new BMonth(); } int getDay() { return 1; }
}
class Comp {
  String path, type; HashMap<String, Object> s = new HashMap<String, Object>();
}
class ProgBase extends Comp {
  Object get(String k) { Object o = s.get(k); if (o == null) throw new RuntimeException(path + ": no slot " + k); return o; }
  void set(String k, Object v) { if (!s.containsKey(k)) throw new RuntimeException(path + ": set of missing slot " + k); s.put(k, v); }
  double getDouble(String k) { return (Double) get(k); }
  String getString(String k) { return (String) get(k); }
  Object getComponent() { return this; }
  void init() { } void step(double dt) { }
}
'''

RUNTIME = r'''
import java.util.*;
import java.io.*;
public class Emu {
  static ArrayList<Comp> comps = new ArrayList<Comp>();
  static HashMap<String, Comp> byPath = new HashMap<String, Comp>();
  static ArrayList<Object[]> links = new ArrayList<Object[]>();
  static ArrayList<ProgBase> progs = new ArrayList<ProgBase>();
  static double t = 0;
  static Object val(String kind, String v, String st) {
    BStatus s = st.equals("null") ? BStatus.nullStatus : st.equals("fault") ? BStatus.fault : BStatus.ok;
    if (kind.equals("N")) return new BStatusNumeric(Double.parseDouble(v), s);
    if (kind.equals("B")) return new BStatusBoolean(v.equals("true"), s);
    if (kind.equals("S")) return new BStatusString(v.equals("-") ? "" : v.replace("\\s", " "), s);
    if (kind.equals("D")) return Double.valueOf(Double.parseDouble(v));
    return v.equals("-") ? "" : v.replace("\\s", " ");
  }
  static Object copy(Object o) {
    if (o instanceof BStatusNumeric) { BStatusNumeric x = (BStatusNumeric) o; return new BStatusNumeric(x.v, x.st); }
    if (o instanceof BStatusBoolean) { BStatusBoolean x = (BStatusBoolean) o; return new BStatusBoolean(x.v, x.st); }
    if (o instanceof BStatusString) { BStatusString x = (BStatusString) o; return new BStatusString(x.v, x.st); }
    return o;
  }
  static boolean nul(Object o) { return o == null || (o instanceof BStatusValue && ((BStatusValue) o).st.isNull()); }
  static double nv(Comp c, String k) { Object o = c.s.get(k); return o == null ? 0 : ((BStatusNumeric) o).v; }
  static boolean bv(Comp c, String k) { Object o = c.s.get(k); return o != null && ((BStatusBoolean) o).v; }
  static void eval(Comp c) {
    String ty = c.type;
    String[] q = {"inA", "inB", "inC", "inD"};
    if (ty.endsWith("Writable")) {
      Object o = null;
      for (String lv : new String[] {"in1", "in8", "in10", "fallback"}) if (!nul(c.s.get(lv))) { o = c.s.get(lv); break; }
      boolean allNull = o == null;
      if (o == null) o = c.s.get("fallback");
      Object v = copy(o); if (v instanceof BStatusValue) ((BStatusValue) v).st = BStatus.ok;
      if (o instanceof BStatusValue && ((BStatusValue) o).st.isFault()) ((BStatusValue) v).st = BStatus.fault;
      if (allNull && nul(o) && v instanceof BStatusValue) ((BStatusValue) v).st = BStatus.nullStatus;
      c.s.put("out", v); return;
    }
    if (ty.equals("kitControl:Multiply")) {
      double r = 1; boolean any = false;
      for (String k : q) { Object o = c.s.get(k); if (nul(o)) continue; r *= ((BStatusNumeric) o).v; any = true; }
      c.s.put("out", any ? new BStatusNumeric(r) : new BStatusNumeric(0, BStatus.nullStatus)); return;
    }
    if (ty.equals("kitControl:StatusDemux")) {
      Object o = c.s.get("in"); BStatus s = o instanceof BStatusValue ? ((BStatusValue) o).st : BStatus.nullStatus;
      c.s.put("nullStatus", new BStatusBoolean(o == null || s.isNull())); c.s.put("fault", new BStatusBoolean(s.isFault()));
      c.s.put("down", new BStatusBoolean(false)); c.s.put("stale", new BStatusBoolean(false)); return;
    }
    if (ty.equals("kitControl:OneShot")) { if (!c.s.containsKey("out")) c.s.put("out", new BStatusBoolean(false)); return; }
    if (ty.equals("kitControl:Minimum") || ty.equals("kitControl:Maximum") || ty.equals("kitControl:Add")) {
      double r = Double.NaN; boolean any = false;
      for (String k : q) { Object o = c.s.get(k); if (nul(o)) continue; double x = ((BStatusNumeric) o).v;
        if (!any) r = x; else if (ty.endsWith("Minimum")) r = Math.min(r, x); else if (ty.endsWith("Maximum")) r = Math.max(r, x); else r += x; any = true; }
      c.s.put("out", any ? new BStatusNumeric(r) : new BStatusNumeric(0, BStatus.nullStatus)); return;
    }
    if (ty.equals("kitControl:Subtract")) { c.s.put("out", new BStatusNumeric(nv(c, "inA") - nv(c, "inB"))); return; }
    if (ty.equals("kitControl:GreaterThan")) { c.s.put("out", new BStatusBoolean(nv(c, "inA") > nv(c, "inB"))); return; }
    if (ty.equals("kitControl:GreaterThanEqual")) { c.s.put("out", new BStatusBoolean(nv(c, "inA") >= nv(c, "inB"))); return; }
    if (ty.equals("kitControl:LessThan")) { c.s.put("out", new BStatusBoolean(nv(c, "inA") < nv(c, "inB"))); return; }
    if (ty.equals("kitControl:Equal")) { c.s.put("out", new BStatusBoolean(nv(c, "inA") == nv(c, "inB"))); return; }
    if (ty.equals("kitControl:And") || ty.equals("kitControl:Or")) {
      boolean and = ty.endsWith("And"), r = and;
      for (String k : q) { Object o = c.s.get(k); if (nul(o)) continue; boolean x = ((BStatusBoolean) o).v; r = and ? (r && x) : (r || x); }
      c.s.put("out", new BStatusBoolean(r)); return;
    }
    if (ty.equals("kitControl:Not")) { c.s.put("out", new BStatusBoolean(!bv(c, "in"))); return; }
    if (ty.endsWith("Switch")) { Object o = c.s.get(bv(c, "inSwitch") ? "inTrue" : "inFalse"); if (o != null) c.s.put("out", copy(o)); return; }
  }
  static void settle() {
    for (int pass = 0; pass < 4; pass++) {
      for (Object[] l : links) { Comp a = (Comp) l[0], b = (Comp) l[2]; Object v = a.s.get((String) l[1]); if (v != null) b.s.put((String) l[3], copy(v)); }
      for (Comp c : comps) if (!(c instanceof ProgBase)) eval(c);
    }
  }
  static void run(double sec) {
    double end = t + sec - 1e-9;
    while (t < end) {
      double h = Math.max(0.5, 0.1 * tf()); settle(); for (ProgBase p : progs) p.step(h); settle(); t += h;
      for (Map.Entry<Comp, Integer> e : pulse.entrySet()) if (e.getValue() > 0) {
        e.setValue(e.getValue() - 1); if (e.getValue() == 0) e.getKey().s.put("out", new BStatusBoolean(false));
      }
    }
  }
  static HashMap<Comp, Integer> pulse = new HashMap<Comp, Integer>();
  static double tf() { Comp c = byPath.get(site + "/Clock/TF"); double v = ((BStatusNumeric) c.s.get("out")).v; return v < 1 ? 1 : v; }
  static String site = "";
  static String show(Object o) { return o == null ? "?" : o.toString() + ((o instanceof BStatusValue && !((BStatusValue) o).st.isOk()) ? " {" + (((BStatusValue) o).st.isFault() ? "fault" : "null") + "}" : ""); }
  public static void main(String[] a) throws Exception {
    BufferedReader r = new BufferedReader(new FileReader(a[0]));
    String line; Comp cur = null;
    while ((line = r.readLine()) != null) {
      String[] f = line.split(" ", -1);
      if (f[0].equals("C")) {
        Comp c = f.length > 3 ? (Comp) Class.forName("P_" + f[3]).newInstance() : new Comp();
        c.path = f[1]; c.type = f[2]; comps.add(c); byPath.put(c.path, c); cur = c;
        if (c instanceof ProgBase) progs.add((ProgBase) c);
        if (site.length() == 0) site = "/" + c.path.split("/")[1];
      } else if (f[0].equals("V")) {
        byPath.get(f[1]).s.put(f[2], val(f[3], f[4], f[5]));
      } else if (f[0].equals("L")) {
        Comp s = byPath.get(f[1]), d = byPath.get(f[3]);
        if (s == null || d == null) throw new RuntimeException("link " + line);
        links.add(new Object[] {s, f[2], d, f[4]});
      }
    }
    settle();
    for (ProgBase p : progs) p.init();
    settle();
    BufferedReader in = new BufferedReader(new InputStreamReader(System.in));
    PrintStream o = System.out;
    while ((line = in.readLine()) != null) {
      String[] f = line.trim().split(" ");
      try {
        if (f[0].equals("run")) run(Double.parseDouble(f[1]));
        else if (f[0].equals("set")) {              // set <path> <value>: a writable's fallback
          Comp c = byPath.get(site + "/" + f[1]); Object old = c.s.get("fallback");
          c.s.put("fallback", old instanceof BStatusNumeric ? new BStatusNumeric(Double.parseDouble(f[2])) :
              old instanceof BStatusBoolean ? new BStatusBoolean(f[2].equals("true")) : (Object) new BStatusString(f[2]));
          settle();
        } else if (f[0].equals("sets")) {           // sets <path> <text, spaces allowed>: a StringWritable's fallback
          Comp c = byPath.get(site + "/" + f[1]); String rest = line.trim().substring(5 + f[1].length()).trim();
          c.s.put("fallback", new BStatusString(rest)); settle();
        } else if (f[0].equals("fire")) {           // fire <path>: a OneShot's pulse
          Comp c = byPath.get(site + "/" + f[1]); c.s.put("out", new BStatusBoolean(true)); pulse.put(c, 2); settle();
        } else if (f[0].equals("emerg")) {          // emerg <path> true|false|auto: the in1 level
          Comp c = byPath.get(site + "/" + f[1]); Object old = c.s.get("fallback");
          if (f[2].equals("auto")) c.s.put("in1", old instanceof BStatusNumeric ? new BStatusNumeric(0, BStatus.nullStatus) : (Object) new BStatusBoolean(false, BStatus.nullStatus));
          else c.s.put("in1", old instanceof BStatusNumeric ? new BStatusNumeric(Double.parseDouble(f[2])) : (Object) new BStatusBoolean(f[2].equals("true")));
          settle();
        } else if (f[0].equals("slot")) {           // slot <path> <slot> <value>
          Comp c = byPath.get(site + "/" + f[1]); Object old = c.s.get(f[2]);
          c.s.put(f[2], old instanceof BStatusNumeric ? new BStatusNumeric(Double.parseDouble(f[3])) : old instanceof Double ? (Object) Double.valueOf(f[3]) : (Object) new BStatusBoolean(f[3].equals("true")));
        } else if (f[0].equals("get")) {
          Comp c = byPath.get(site + "/" + f[1]);
          o.println(f[1] + "=" + show(c.s.get(f.length > 2 ? f[2] : "out")));
        } else if (f[0].equals("snap")) {
          for (Comp c : comps) if (c.s.containsKey("out") && c.path.startsWith(site + "/")) o.println(c.path.substring(site.length() + 1) + "=" + show(c.s.get("out")));
          for (ProgBase p : progs) for (Map.Entry<String, Object> e : p.s.entrySet()) if (!e.getKey().equals("code")) o.println(p.path.substring(site.length() + 1) + "." + e.getKey() + "=" + show(e.getValue()));
          o.println("t=" + t);
        } else if (f[0].equals("time")) o.println("t=" + t);
        o.println("OK"); o.flush();
      } catch (Exception e) { e.printStackTrace(); o.println("ERR " + e); o.println("OK"); o.flush(); }
    }
  }
}
'''


def esc(v):
    v = '' if v is None else str(v)
    return v.replace(' ', '\\s') if v else '-'


def net(doc, classes):
    lines, handles = [], {}
    for n in doc.root.walk():
        if n.handle:
            handles[n.handle] = n
    for n in doc.root.walk():
        if not n.handle or (n.type not in BLOCKS and n.type != 'program:Program'):
            continue
        path = n.path()
        if n.type == 'program:Program':
            lines.append('C %s %s %s' % (path, n.type, classes[path]))
        else:
            lines.append('C %s %s' % (path, n.type))
        for c in n.children:
            k = KIND.get(c.type)
            if k is None:
                continue
            if k in 'NBS':
                v = c.get('value').value if c.get('value') is not None else ('0.0' if k == 'N' else 'false' if k == 'B' else '')
                st = c.get('status').value if c.get('status') is not None else 'ok'
                st = 'null' if st not in (None, '', '0', 'ok') and ('null' in str(st) or st == '40') else 'ok'
                lines.append('V %s %s %s %s %s' % (path, c.name, k, esc(v), st))
            else:
                lines.append('V %s %s %s %s ok' % (path, c.name, k, esc(c.value)))
        if n.type.endswith('Writable') and n.get('in10') is None:
            kk = {'control:NumericWritable': 'N', 'control:BooleanWritable': 'B', 'control:StringWritable': 'S'}[n.type]
            dv = {'N': '0.0', 'B': 'false', 'S': '-'}[kk]
            for lv in ('in1', 'in8', 'in10'):
                lines.append('V %s %s %s %s null' % (path, lv, kk, dv))
    for n in doc.root.walk():
        if n.type != 'baja:Link':
            continue
        so = n.get('sourceOrd').value
        src = handles.get(so[2:]) if so.startswith('h:') else None
        if src is None:
            continue
        lines.append('L %s %s %s %s' % (src.path(), n.get('sourceSlotName').value, n.parent.path(),
                                        n.get('targetSlotName').value))
    return lines


def build():
    os.makedirs(BUILD, exist_ok=True)
    doc = nb.parse(os.path.join(EX, os.environ.get('EMU_BOG', 'Yard.bog')))
    classes = {}
    for line in open(os.path.join(EX, 'programs.txt')):
        if line.strip() and not line.startswith('#'):
            p, c = line.split()
            classes[p] = c
    with open(os.path.join(BUILD, 'net.txt'), 'w') as f:
        f.write('\n'.join(net(doc, classes)) + '\n')
    common = open(os.path.join(EX, 'programs', '_common.java')).read()
    src = [STUBS]
    for cls in sorted(set(classes.values())):
        body = open(os.path.join(EX, 'programs', cls + '.java')).read()
        src.append('class P_%s extends ProgBase {\n%s\n%s\n}\n' % (cls, common, body))
    with open(os.path.join(BUILD, 'Programs.java'), 'w') as f:
        f.write('\n'.join(src))
    with open(os.path.join(BUILD, 'Emu.java'), 'w') as f:
        f.write(RUNTIME)
    r = subprocess.run(['javac', '-nowarn', '-d', BUILD, os.path.join(BUILD, 'Programs.java'), os.path.join(BUILD, 'Emu.java')],
                       capture_output=True, text=True)
    if r.returncode:
        print(r.stdout + r.stderr)
        raise SystemExit('emu: javac failed')
    print('emu: built %s (%d Program classes)' % (BUILD, len(set(classes.values()))))


class Emu:
    """A running emulator: e.set('OutletSim/Plug_P01', True); e.run(10); e.snap()['Outlets/P01/State']."""

    def __init__(self):
        self.p = subprocess.Popen(['java', '-cp', BUILD, 'Emu', os.path.join(BUILD, 'net.txt')], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, bufsize=1)

    def cmd(self, line):
        self.p.stdin.write(line + '\n')
        self.p.stdin.flush()
        out = []
        while True:
            x = self.p.stdout.readline()
            if not x:
                raise RuntimeError('emulator ended')
            x = x.rstrip('\n')
            if x == 'OK':
                break
            if x.startswith('ERR'):
                raise RuntimeError(x)
            out.append(x)
        return out

    def set(self, path, v):
        self.cmd('set %s %s' % (path, ('true' if v else 'false') if isinstance(v, bool) else repr(float(v))))

    def sets(self, path, text):
        self.cmd('sets %s %s' % (path, text))

    def fire(self, path):
        self.cmd('fire %s' % path)

    def emerg(self, path, v):
        self.cmd('emerg %s %s' % (path, v if isinstance(v, str) else ('true' if v else 'false') if isinstance(v, bool) else repr(float(v))))

    def run(self, seconds):
        self.cmd('run %s' % seconds)

    def snap(self):
        d = {}
        for x in self.cmd('snap'):
            k, _, v = x.partition('=')
            d[k] = v
        return d

    def close(self):
        self.p.stdin.close()
        self.p.wait()


if __name__ == '__main__':
    if sys.argv[1:] == ['build']:
        build()
    else:
        print(__doc__)
