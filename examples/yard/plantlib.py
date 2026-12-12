"""plantlib.py - the expression layer of the housing yard generators (make_program.py and the make_*.py parts).

Copied unchanged in its logic from examples/chillerplant/plantlib.py (proven there: 54 Programs in one apply); only
the units differ. Origin: examples/confroom/roomlib.py (one `Sheet` per station folder; every helper makes a kitControl block,
wires its inputs and places it on the wire sheet column by column), plus Program objects:

  sheet.prog(name, cls, ins, outs, props)   a program:Program running programs/<cls>.java (with
                                            programs/_common.java in front), compiled by the skill's scripts/nprog.py once
                                            per class and slot list; ins: {slot: source}, outs: [(slot, kind)].
Kinds: 'N' StatusNumeric, 'B' StatusBoolean, 'S' StatusString, 'D' a plain double property, 'T' a plain string.
Every Program gets the input `tf` (the model time factor), linked from the plant's TF point.

Inputs of a helper: a component (its `out`), a (component, slot) pair, or a constant (number / bool / str: written
as a status value into the block, so it is {ok}).
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public repo layout, or beside skill/
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
import nbog as nb  # noqa: E402
import nprog  # noqa: E402

UNITS = {'A': 'ampere', 'V': 'volt', '%': 'percent', 'kW': 'kilowatt', 'kWh': 'kilowatt hour',
         'Wh': 'watt hour;W-hr;(m2)(kg)(s-2);*3600.0;', 's': 'second', 'h': 'hour', 'min': 'minute',
         'C': 'celsius', 'K': 'kelvin;K;(K);;'}          # C, K: temperatures (sauna, slabs, outdoor)
PITCH, TOP, BOTTOM = 14, 2, 74
KIND = {'N': 'baja:StatusNumeric', 'B': 'baja:StatusBoolean', 'S': 'baja:StatusString', 'D': 'baja:Double',
        'T': 'baja:String'}
_cache = {}
TF = {'node': None}          # the time factor point; set by make_program before any Program is made
PROGRAMS = []                # (path later, class) of every Program made, for the README


def wire(dst, slot, src):
    if isinstance(src, nb.Node):
        nb.link(src, 'out', dst, slot)
    elif isinstance(src, tuple):
        nb.link(src[0], src[1], dst, slot)
    elif src is None:
        pass
    else:
        kind = 'boolean' if isinstance(src, bool) else 'string' if isinstance(src, str) else 'numeric'
        v = nb.status_value(kind, src)
        v.name = slot
        old = dst.get(slot)
        if old is not None:
            v.flags = old.flags
            dst.children[dst.children.index(old)] = v
            v.parent = dst
        else:
            dst.add(v)
    return dst


def in10(point, src):
    return wire(point, 'in10', src)


def java(cls):
    common = open(os.path.join(HERE, 'programs', '_common.java')).read()
    return common + '\n' + open(os.path.join(HERE, 'programs', cls + '.java')).read()


def program(name, cls, slots):
    """A program:Program node of class `cls` with slots [(name, kind, flags, default)]; compiled once per
    class and slot list (two Programs with the same compiled class run independently: proven)."""
    key = (cls, tuple((s[0], s[1]) for s in slots))
    if key not in _cache:
        props = [[s[0], KIND[s[1]], s[2], s[3]] for s in slots]
        _cache[key] = nprog.program(name, java(cls), props)
    n = copy.deepcopy(_cache[key])
    n.name = name
    return n


def start_value(src, kind):
    """The default of a Program input fed by a link: an apply starts the Program BEFORE its links arrive (seen 4.15:
    every limit read 0 and 24 overload latches tripped at start). A writable operator value with an ok fallback gives
    its fallback; anything else the kind's zero."""
    zero = {'B': False, 'S': ''}.get(kind, 0.0)
    if isinstance(src, nb.Node) and src.type in ('control:NumericWritable', 'control:BooleanWritable'):
        fb = src.get('fallback')
        if fb is not None and fb.get('status') is None and fb.get('value') is not None:
            v = fb.get('value').value
            if kind == 'B':
                return v == 'true'
            if kind == 'N':
                try:
                    return float(v)
                except ValueError:
                    return zero
    return zero


class Sheet:
    def __init__(self, parent, name, bottom=BOTTOM):
        self.f = parent.add(nb.Folder(name))
        self.name = name
        self.x, self.y = 2, TOP
        self.count = {}
        self.bottom = bottom

    def col(self):
        if self.y > TOP:
            self.x += PITCH
            self.y = TOP

    def place(self, node, h, w=10):
        if self.y + h > self.bottom:
            self.col()
        node.at(self.x, self.y, w)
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

    def sw(self, name, text=''):
        n = self.f.add(nb.comp(name, 'control:StringWritable'))
        v = nb.status_value('string', text)
        v.name = 'fallback'
        n.add(v)
        return self.place(n, 6)

    def sconst(self, name, text):
        n = self.f.add(nb.comp(name, 'kitControl:StringConst'))
        v = nb.status_value('string', text)
        v.name = 'out'
        n.add(v)
        return self.place(n, 4)

    def oneshot(self, name, seconds=2.0):
        b = self.f.add(nb.Block('OneShot', name))
        b.set('time', nb.reltime(seconds))
        return self.place(b, 5)

    # ---- generic block ----------------------------------------------------------------------------------------------
    def blk(self, typ, name, ins, u=None, prec=1, props=None, h=None):
        b = self.f.add(nb.Block(typ, name or self.auto(typ.split(':')[-1].lower()[:5])))
        for slot, src in ins:
            wire(b, slot, src)
        if u is not None or typ in ('Reset', 'NumericSwitch', 'Add', 'Subtract', 'Multiply', 'Divide',
                                    'Maximum', 'Minimum', 'Limiter', 'AbsValue'):
            b.set('facets', nb.facets(units=UNITS.get(u, u), precision=prec), 'baja:Facets')
        for k, v in (props or {}).items():
            b.set(k, v)
        return self.place(b, h or (4 + max(2, len(ins))))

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

    def limit(self, name, x, lo, hi, u=None, prec=1):
        return self.blk('Limiter', name, [('inA', x)], u, prec, props={'inMin': nb.jdouble(lo), 'inMax': nb.jdouble(hi)})

    def ramp(self, name, x, x1, x2, y1, y2, u=None, prec=1):
        """y1 at x <= x1, y2 at x >= x2, a line between (kitControl:Reset; constant limits only here)."""
        assert x2 > x1, (name, x1, x2)
        return self.blk('Reset', name, [('inA', x), ('inputLowLimit', x1), ('inputHighLimit', x2),
                                        ('outputLowLimit', y1), ('outputHighLimit', y2)], u, prec, h=9)

    def nsw(self, name, c, t, f, u=None, prec=1):
        return self.blk('NumericSwitch', name, [('inSwitch', c), ('inTrue', t), ('inFalse', f)], u, prec)

    def ssw(self, name, c, t, f):
        return self.blk('StringSwitch', name, [('inSwitch', c), ('inTrue', t), ('inFalse', f)])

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

    def ge(self, name, a, b):
        return self.cmp('GreaterThanEqual', name, a, b)

    def lt(self, name, a, b):
        return self.cmp('LessThan', name, a, b)

    def eq(self, name, a, b):
        return self.cmp('Equal', name, a, b)

    # ---- Program objects --------------------------------------------------------------------------------------------
    def prog(self, name, cls, ins, outs, props=None, show=True):
        """ins: {slot: source (node, (node, slot), constant)} -> StatusNumeric / StatusBoolean inputs (kind from the
        constant or from `kinds`); outs: [(slot, kind[, default])]; props: [(slot, 'D'|'T', value)] plain
        properties. Returns the Program node; link from it with (node, slot)."""
        slots = [('tf', 'N', 's' if show else '', 1.0)]
        for k, (kind, src) in ins.items():
            dflt = src if not isinstance(src, (nb.Node, tuple)) and src is not None else \
                start_value(src, kind)
            slots.append((k, kind, 's' if show else '', dflt))
        for o in outs:
            slots.append((o[0], o[1], 's' if show else '', o[2] if len(o) > 2 else ({'B': False, 'S': ''}.get(o[1], 0.0))))
        for k, kind, v in props or ():
            slots.append((k, kind, '', v))
        dup = sorted(set(s[0] for s in slots if [x[0] for x in slots].count(s[0]) > 1))
        assert not dup, '%s: slot names twice: %s' % (name, dup)
        p = self.f.add(program(name, cls, slots))
        nb.link(TF['node'], 'out', p, 'tf')
        # the compiled node is shared per class: every instance writes its own constants and properties
        for k, (kind, src) in ins.items():
            if src is not None:
                wire(p, k, src)
        for k, kind, v in props or ():
            node = p.get(k)
            node.value = (nb.jdouble(float(v)) if kind == 'D' else str(v))
        PROGRAMS.append((p, cls))
        nshow = len(slots) - len(props or ()) if show else 0
        return self.place(p, 3 + nshow, 12)


def count(doc):
    comps = sum(1 for n in doc.root.walk() if n.handle is not None and n.type not in ('baja:Link',))
    links = sum(1 for n in doc.root.walk() if n.type == 'baja:Link')
    return comps, links
