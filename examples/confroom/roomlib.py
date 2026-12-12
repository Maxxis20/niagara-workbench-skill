"""roomlib.py - the small expression layer of the conference room generators (make_program.py, make_sim.py).

One `Sheet` per station folder: every helper makes a kitControl block, wires its inputs and places it on the
wire sheet column by column. Beyond the basic blocks, what the room template needs:
string switches (mode and comfort words for the page), MinMaxAvg (floor aggregates), a first-order lag with a
lower clamp (the model starts at a physical value, not at 0) and a writer for the list of lags (test.sh settle).

Inputs of a helper: a component (its `out`), a (component, slot) pair, or a constant (number / bool / str: written
as a status value into the block, so it is {ok}).
"""
import os
import sys

for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public repo layout, or beside skill/
    if os.path.isdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), *_d)):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), *_d)); break
import nbog as nb  # noqa: E402

UNITS = {'C': 'celsius', '%': 'percent', 'K': 'kelvin;K;(K);;', 'ppm': 'parts per million',
         'RH': 'percent relative humidity', 'l/s': 'liters per second', 'W': 'watt;W;(m2)(kg)(s-3);;',
         's': 'second', 'Pa': 'pascal'}
PITCH, TOP, BOTTOM = 14, 2, 74       # column pitch, first row, last row of a column (sheet units)


def wire(dst, slot, src):
    if isinstance(src, nb.Node):
        nb.link(src, 'out', dst, slot)
    elif isinstance(src, tuple):
        nb.link(src[0], src[1], dst, slot)
    else:
        kind = 'boolean' if isinstance(src, bool) else 'string' if isinstance(src, str) else 'numeric'
        v = nb.status_value(kind, src)
        v.name = slot
        dst.add(v)
    return dst


def in10(point, src):
    """Logic (or the plant model, or a driver point) drives a writable point through its priority input 10."""
    return wire(point, 'in10', src)


class Sheet:
    def __init__(self, parent, name, bottom=BOTTOM):
        self.f = parent.add(nb.Folder(name))
        self.name = name
        self.x, self.y = 2, TOP
        self.count = {}
        self.bottom = bottom

    # ---- placement ------------------------------------------------------------------------------------------------
    def col(self):
        """Start a new column (a new group)."""
        if self.y > TOP:
            self.x += PITCH
            self.y = TOP

    def place(self, node, h):
        if self.y + h > self.bottom:
            self.col()
        node.at(self.x, self.y, 10)
        self.y += h + 1
        return node

    def auto(self, op):
        self.count[op] = self.count.get(op, 0) + 1
        return '%s%d' % (op, self.count[op])

    # ---- points ---------------------------------------------------------------------------------------------------
    def nw(self, name, value=0.0, u=None, prec=1, lo=None, hi=None):
        n = self.f.add(nb.NumericWritable(name, value, units=UNITS.get(u, u), precision=prec, min=lo, max=hi))
        return self.place(n, 6)

    def bw(self, name, value=False, t=None, fl=None):
        return self.place(self.f.add(nb.BooleanWritable(name, value, t, fl)), 6)

    def sconst(self, name, text):
        n = self.f.add(nb.comp(name, 'kitControl:StringConst'))
        v = nb.status_value('string', text)
        v.name = 'out'
        n.add(v)
        return self.place(n, 4)

    # ---- generic block ----------------------------------------------------------------------------------------------
    def blk(self, typ, name, ins, u=None, prec=1, props=None, h=None):
        b = self.f.add(nb.Block(typ, name or self.auto(typ.split(':')[-1].lower()[:5])))
        for slot, src in ins:
            wire(b, slot, src)
        if u is not None or typ in ('Reset', 'NumericSwitch', 'Add', 'Subtract', 'Multiply', 'Divide',
                                    'Maximum', 'Minimum', 'Limiter', 'LoopPoint', 'AbsValue'):
            b.set('facets', nb.facets(units=UNITS.get(u, u), precision=prec), 'baja:Facets')
        for k, v in (props or {}).items():
            b.set(k, v)
        return self.place(b, h or (4 + max(2, len(ins))))

    # ---- math -------------------------------------------------------------------------------------------------------
    def _quad(self, typ, name, xs, u=None, prec=1):
        assert 1 <= len(xs) <= 4, (typ, name, len(xs))
        return self.blk(typ, name, list(zip(('inA', 'inB', 'inC', 'inD'), xs)), u, prec)

    def add(self, name, *xs, u=None, prec=1):
        return self._quad('Add', name, xs, u, prec)

    def mul(self, name, *xs, u=None, prec=1):
        return self._quad('Multiply', name, xs, u, prec)

    def max(self, name, *xs, u=None, prec=1):
        return self._quad('Maximum', name, xs, u, prec)

    def min(self, name, *xs, u=None, prec=1):
        return self._quad('Minimum', name, xs, u, prec)

    def sub(self, name, a, b, u=None, prec=1):
        return self.blk('Subtract', name, [('inA', a), ('inB', b)], u, prec)

    def div(self, name, a, b, u=None, prec=2):
        return self.blk('Divide', name, [('inA', a), ('inB', b)], u, prec)

    def abs(self, name, a, u=None, prec=1):
        return self.blk('AbsValue', name, [('inA', a)], u, prec)

    def limit(self, name, x, lo, hi, u=None, prec=1):
        """LIMIT with constant limits: a Limiter (its limits are plain numbers)."""
        return self.blk('Limiter', name, [('inA', x)], u, prec, props={'inMin': nb.jdouble(lo), 'inMax': nb.jdouble(hi)})

    def ramp(self, name, x, x1, x2, y1, y2, u=None, prec=1):
        """y1 at x <= x1, y2 at x >= x2, a line between: a Reset block (all five inputs linkable)."""
        return self.blk('Reset', name, [('inA', x), ('inputLowLimit', x1), ('inputHighLimit', x2),
                                        ('outputLowLimit', y1), ('outputHighLimit', y2)], u, prec, h=9)

    def nsw(self, name, c, t, f, u=None, prec=1):
        return self.blk('NumericSwitch', name, [('inSwitch', c), ('inTrue', t), ('inFalse', f)], u, prec)

    def ssw(self, name, c, t, f):
        """A word chosen by a boolean (kitControl:StringSwitch): for the page."""
        return self.blk('StringSwitch', name, [('inSwitch', c), ('inTrue', t), ('inFalse', f)])

    def mma(self, name, xs, u=None, prec=1):
        """kitControl:MinMaxAvg over up to 10 inputs (inA..inJ): slots min, max, avg (no `out`)."""
        assert 1 <= len(xs) <= 10, (name, len(xs))
        b = self.blk('MinMaxAvg', name, list(zip('inA inB inC inD inE inF inG inH inI inJ'.split(), xs)), u, prec,
                     h=5 + len(xs))
        b.set('numberValues', str(len(xs)))
        b.set('facets', nb.facets(units=UNITS.get(u, u), precision=prec), 'baja:Facets')
        return b

    # ---- logic ------------------------------------------------------------------------------------------------------
    def _logic(self, typ, name, xs):
        if len(xs) <= 4:
            return self.blk(typ, name, list(zip(('inA', 'inB', 'inC', 'inD'), xs)))
        parts = [self._logic(typ, None, xs[i:i + 4]) for i in range(0, len(xs), 4)]
        return self._logic(typ, name, parts)

    def and_(self, name, *xs):
        return self._logic('And', name, list(xs))

    def or_(self, name, *xs):
        return self._logic('Or', name, list(xs))

    def not_(self, name, x):
        return self.blk('Not', name, [('in', x)])

    def cmp(self, typ, name, a, b):
        return self.blk(typ, name, [('inA', a), ('inB', b)])

    def gt(self, name, a, b):
        return self.cmp('GreaterThan', name, a, b)

    def lt(self, name, a, b):
        return self.cmp('LessThan', name, a, b)

    def eq(self, name, a, b):
        return self.cmp('Equal', name, a, b)

    # ---- time -------------------------------------------------------------------------------------------------------
    def delay(self, name, x, on_s=0.0, off_s=0.0):
        """on delay (on_s), off delay (off_s) or both: a BooleanDelay."""
        return self.blk('BooleanDelay', name, [('in', x)],
                        props={'onDelay': nb.reltime(on_s), 'offDelay': nb.reltime(off_s)}, h=5)

    def ton(self, name, x, s):
        return self.delay(name, x, s, 0.0)

    def tof(self, name, x, s):
        return self.delay(name, x, 0.0, s)

    # ---- control ----------------------------------------------------------------------------------------------------
    def pid(self, name, sp, mv, enable, gain, ti, reverse=True, lo=0.0, hi=100.0, disable='zero', execute_s=1.0):
        """kitControl:LoopPoint as a PI: reverse = heating (output rises when mv < sp), direct = cooling."""
        b = self.f.add(nb.Block('LoopPoint', name))
        b.set('facets', nb.facets(units='percent', precision=1, min=lo, max=hi), 'baja:Facets')
        b.set('loopAction', 'reverse' if reverse else 'direct')
        b.set('disableAction', disable)
        b.set('proportionalConstant', nb.jdouble(gain))
        b.set('integralConstant', nb.jdouble(60.0 / ti if ti else 0.0))
        b.set('minimumOutput', nb.jdouble(lo))
        b.set('maximumOutput', nb.jdouble(hi))
        b.set('executeTime', nb.reltime(execute_s))
        wire(b, 'setpoint', sp)
        wire(b, 'controlledVariable', mv)
        wire(b, 'loopEnable', enable)
        return self.place(b, 10)

    def lag(self, name, src, tau, u='C', prec=1, lo=-1000.0, hi=1000.0, lags=None):
        """First-order lag of tau seconds (nbog.lag: a LoopPoint following its input). It starts at 0 after a load,
        cut to lo..hi: give lo a physical floor (outdoor CO2, a cold room) and the model starts there. lags: a list
        that gets (slot path later, tau) for test.sh settle."""
        b = nb.lag(self.f, name, src, tau, units=UNITS.get(u, u), lo=lo, hi=hi)
        b.set('facets', nb.facets(units=UNITS.get(u, u), precision=prec), 'baja:Facets')
        if lags is not None:
            lags.append((b, tau))
        return self.place(b, 10)


def count(doc):
    comps = sum(1 for n in doc.root.walk() if n.handle is not None and n.type not in ('baja:Link',))
    links = sum(1 for n in doc.root.walk() if n.type == 'baja:Link')
    return comps, links


# ---- helpers for the requirements A1..C5 (all on proven blocks) ------------------------------------------------------------
def _sheet_latch(self, name, set_, reset):
    """SR latch, reset dominant: out = (set or out) and not reset (Or / Not / And with feedback; proven)."""
    hold = self.f.add(nb.Block('Or', name + '_S'))
    nr = self.f.add(nb.Block('Not', name + '_R'))
    out = self.f.add(nb.Block('And', name))
    wire(hold, 'inA', set_)
    nb.link(out, 'out', hold, 'inB')
    wire(nr, 'in', reset)
    nb.link(hold, 'out', out, 'inA')
    nb.link(nr, 'out', out, 'inB')
    self.place(hold, 6)
    self.place(nr, 5)
    return self.place(out, 6)


def _sheet_pulse(self, name, x=None, s=1.0):
    """OneShot: `s` seconds true on a rising edge of x, or when its action `fire` is invoked (proven)."""
    return self.blk('OneShot', name, [('in', x)] if x is not None else [], props={'time': nb.reltime(s)}, h=5)


def _sheet_integ(self, name, rate, per_s, lo, hi, enable, disable='hold', u=None, prec=1, kp=0.001):
    """A LoopPoint as a pure integrator: out changes by rate x per_s each second (measured: Kp 0.001, setpoint =
    rate, controlled variable 0, reverse: d out/dt = Kp x Ki / 60 x rate), clamped lo..hi without wind-up,
    `disable` while enable is false (hold freezes it). The LoopPoint's proportional part stays in the output:
    out = Kp x rate + the integral. For a counter of hours (rate 1) Kp 0.001 is 3.6 s ahead from the first
    second (measured: a 36 s time elapsed after 32 s): such a counter takes kp=1e-5 (0.04 s)."""
    b = self.f.add(nb.Block('LoopPoint', name))
    b.set('facets', nb.facets(units=UNITS.get(u, u), precision=prec, min=lo, max=hi), 'baja:Facets')
    b.set('loopAction', 'reverse')
    b.set('disableAction', disable)
    b.set('proportionalConstant', nb.jdouble(kp))
    b.set('integralConstant', nb.jdouble(60.0 * per_s / kp))
    b.set('minimumOutput', nb.jdouble(lo))
    b.set('maximumOutput', nb.jdouble(hi))
    b.set('executeTime', nb.reltime(1.0))
    wire(b, 'setpoint', rate)
    wire(b, 'controlledVariable', 0.0)
    wire(b, 'loopEnable', enable)
    return self.place(b, 10)


def _sheet_nulsw(self, name, bad, value, u=None, prec=1):
    """value, or a {null} status value while `bad`: kitControl (MinMaxAvg, measured) leaves a null input out."""
    sw = self.f.add(nb.Block('NumericSwitch', name))
    wire(sw, 'inSwitch', bad)
    nul = nb.status_value('numeric', 0.0, st=nb.status('null'))
    nul.name = 'inTrue'
    sw.add(nul)
    wire(sw, 'inFalse', value)
    sw.set('facets', nb.facets(units=UNITS.get(u, u), precision=prec), 'baja:Facets')
    return self.place(sw, 6)


def _sheet_sum(self, name, xs, u=None, prec=0):
    """Sum of any number of inputs: a tree of Add blocks (4 inputs each)."""
    xs = list(xs)
    if len(xs) <= 4:
        return self.add(name, *xs, u=u, prec=prec)
    parts = [self.add('%s_%d' % (name, i // 4 + 1), *xs[i:i + 4], u=u, prec=prec) for i in range(0, len(xs), 4)]
    return self.sum_(name, parts, u, prec)


def _sheet_ge(self, name, a, b):
    return self.cmp('GreaterThanEqual', name, a, b)


def _sheet_le(self, name, a, b):
    return self.cmp('LessThanEqual', name, a, b)


Sheet.latch, Sheet.pulse, Sheet.integ, Sheet.nulsw, Sheet.sum_ = _sheet_latch, _sheet_pulse, _sheet_integ, _sheet_nulsw, _sheet_sum
Sheet.ge, Sheet.le = _sheet_ge, _sheet_le
