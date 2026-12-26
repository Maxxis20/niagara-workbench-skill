#!/usr/bin/env python3
"""nbog.py - read and write Niagara 4 BOG files (Baja Object Graph) without Workbench.

Python 3 standard library only. One model (`Node`) for both directions:

  parse:  .bog (plain XML or zip with a single `file.xml`), .palette, template.bog from a .ntpl
  build:  Folder, NumericWritable, BooleanWritable, any kitControl block by type name, links,
          wiresheet positions, facets, history and alarm extensions, Px views
  write:  plain XML or zipped .bog / .palette
  splice: put a generated subtree into an existing station config.bog (handles renumbered)

Format (Tridium developer guide "Bog Files" plus real 4.15 files):
  <bajaObjectGraph version="4.0" reversibleEncodingKeySource="none">
    <p m="b=baja" t="b:UnrestrictedFolder">               root: no name
      <p n="Add" h="3" m="k=kitControl" t="k:Add">         n name, h handle (hex), m module symbol, t type
        <p n="inB" t="b:StatusNumeric"><p n="value" v="2.0"/></p>   v = BSimple string encoding
        <p n="wsAnnotation" t="b:WsAnnotation" v="20,10,8"/>          wiresheet x,y,width
        <p n="Link" t="b:Link"> sourceOrd h:<handle>, sourceSlotName, targetSlotName </p>
  Links live on the TARGET component. f = slot flags, x = slot facets. <a>/<t> = frozen action/topic
  flag overrides. `c` = category mask (seen on station services).

Commands:
  nbog.py --selftest
  nbog.py parse FILE [--tree] [--depth N]       summary / tree of a bog or palette
  nbog.py roundtrip FILE...                     parse, write, re-parse, compare structure
  nbog.py example NAME [-o OUT] [--zip]         NAME: add | and | pid | ext | all
  nbog.py splice CONFIG.bog GEN.bog SLOTPATH -o OUT.bog [--zip] [--replace]
                                                insert GEN's root children under SLOTPATH
                                                (e.g. /Config/Logic; '/' = station root)
"""

import io
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import quoteattr

# --------------------------------------------------------------------------------------------
# names and simple encodings

_IDENT = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')


def escape_name(name):
    """SlotPath.escape: chars outside [A-Za-z0-9_] -> $xx (hex), leading digit escaped too.
    'Pump 1' -> 'Pump$201', '2D' -> '$32D', 'a-b' -> 'a$2db', 'ntpl:x' -> 'ntpl$3ax'."""
    out = []
    for i, ch in enumerate(name):
        if ch.isascii() and (ch.isalpha() or ch == '_' or (ch.isdigit() and i > 0)):
            out.append(ch)
        else:
            code = ord(ch)
            out.append('$%02x' % code if code < 0x100 else '$u%04x' % code)
    return ''.join(out)


def unescape_name(name):
    def rep(m):
        s = m.group(0)
        return chr(int(s[2:], 16)) if s[1] == 'u' else chr(int(s[1:], 16))
    return re.sub(r'\$u[0-9a-fA-F]{4}|\$[0-9a-fA-F]{2}', rep, name)


def jdouble(x):
    """Java-like double text as Niagara writes it: 21.0, 0.1, 1.0E-6, +inf, -inf, nan."""
    x = float(x)
    if x != x:
        return 'nan'
    if x == float('inf'):
        return '+inf'
    if x == float('-inf'):
        return '-inf'
    if x == int(x) and abs(x) < 1e7:
        return '%d.0' % int(x)
    r = repr(x)
    if 'e' in r:
        m, e = r.split('e')
        if '.' not in m:
            m += '.0'
        return '%sE%d' % (m, int(e))
    return r


def reltime(seconds=0.0, ms=None):
    """BRelTime encodes as integer milliseconds."""
    return str(int(round(ms if ms is not None else seconds * 1000)))


# Unit facet values exactly as Niagara 4.15 writes them (u:name;symbol;dimension;scale/offset;)
UNITS = {
    None: 'null;;;;',
    'celsius': 'celsius;°C;(K);+273.15;',
    'fahrenheit': 'fahrenheit;°F;(K);*0.5555555555555556+255.37222222222223;',
    'percent': 'percent;%;;;',
    'percent relative humidity': 'percent relative humidity;%RH;;;',
    'second': 'second;s;(s);;',
    'millisecond': 'millisecond;ms;(s);*0.001;',
    'minute': 'minute;min;(s);*60.0;',
    'hour': 'hour;hr;(s);*3600.0;',
    'volt': 'volt;V;(m2)(kg)(s-3)(A-1);;',
    'millivolt': 'millivolt;mV;(m2)(kg)(s-3)(A-1);*0.001;',
    'ampere': 'ampere;A;(A);;',
    'ohm': 'ohm;Ω;(m2)(kg)(s-3)(A-2);;',
    'kilowatt': 'kilowatt;kW;(m2)(kg)(s-3);*1000.0;',
    'kilowatt hour': 'kilowatt hour;kW-hr;(m2)(kg)(s-2);*3600000.0;',
    'pascal': 'pascal;Pa;(m-1)(kg)(s-2);;',
    'kilopascal': 'kilopascal;kPa;(m-1)(kg)(s-2);*1000.0;',
    'bar': 'bar;bar;(m-1)(kg)(s-2);*100000.0;',
    'parts per million': 'parts per million;ppm;;*1.0E-6;',
    'liters per second': 'liters per second;L/s;(m3)(s-1);*0.001;',
    'cubic meters per hour': 'cubic meters per hour;m³/hr;(m3)(s-1);*2.777777777777778E-4;',
    'hertz': 'hertz;Hz;(s-1);;',
    'lux': 'lux;lx;(m-2)(cd);;',
}


def facets(units=None, precision=None, min=None, max=None, trueText=None, falseText=None,
           range=None, **extra):
    """BFacets string: key=t:value joined with '|'. Types: s string, b boolean, i int,
    d double, l long, u unit, E enum range ({tag=ordinal,...}).
    range: dict tag->ordinal or list of tags."""
    parts = []
    if units is not False and (units is not None or precision is not None or min is not None
                               or max is not None):
        u = UNITS.get(units, units) if units in UNITS or units is None else units
        if ';' not in u:
            raise ValueError('unit %r is not in nbog.UNITS: add it there as Niagara writes it '
                             '(name;symbol;dimension;scale;), or pass that whole string' % units)
        parts.append('units=u:' + u)
    if precision is not None:
        parts.append('precision=i:%d' % precision)
    if min is not None or max is not None or parts:
        if any(p.startswith('units=') for p in parts):
            parts.append('min=d:' + jdouble(float('-inf') if min is None else min))
            parts.append('max=d:' + jdouble(float('inf') if max is None else max))
    if trueText is not None:
        parts.append('trueText=s:' + trueText)
    if falseText is not None:
        parts.append('falseText=s:' + falseText)
    if range is not None:
        parts.append('range=E:' + enum_range(range))
    for k, v in extra.items():
        if isinstance(v, bool):
            parts.append('%s=b:%s' % (k, 'true' if v else 'false'))
        elif isinstance(v, int):
            parts.append('%s=i:%d' % (k, v))
        elif isinstance(v, float):
            parts.append('%s=d:%s' % (k, jdouble(v)))
        else:
            parts.append('%s=s:%s' % (k, v))
    return '|'.join(parts)


def enum_range(tags):
    if isinstance(tags, dict):
        items = tags.items()
    else:
        items = ((t, i) for i, t in enumerate(tags))
    return '{' + ','.join('%s=%d' % (escape_name(t), o) for t, o in items) + '}'


STATUS_BITS = {'disabled': 0x1, 'fault': 0x2, 'down': 0x4, 'alarm': 0x8, 'stale': 0x10,
               'overridden': 0x20, 'null': 0x40, 'unackedAlarm': 0x80}


def status(*names):
    """BStatus encodes as hex bit mask: status('null') -> '40'."""
    v = 0
    for n in names:
        v |= STATUS_BITS[n]
    return '%x' % v


# --------------------------------------------------------------------------------------------
# model

ATTR_ORDER = ('n', 'f', 'h', 'c', 'x', 'm', 't', 'v')


class Node:
    """One <p>, <a> or <t> element. `type` is resolved 'module:Type' (no symbols)."""

    def __init__(self, name=None, type=None, value=None, flags=None, facets=None, handle=None,
                 kind='p', cat=None, children=None):
        self.name = name          # unescaped slot name
        self.type = type          # 'kitControl:Add' or None (frozen slot of default type)
        self.value = value        # BSimple string or None
        self.flags = flags
        self.facets = facets      # slot facets (x=)
        self.handle = handle      # hex string without 'h:'
        self.kind = kind
        self.cat = cat
        self.children = list(children or [])
        self.parent = None
        for c in self.children:
            c.parent = self

    # tree helpers ---------------------------------------------------------------------------
    def add(self, child):
        if child.name is not None and self.get(child.name) is not None:
            raise ValueError('duplicate slot %r under %r' % (child.name, self.name))
        child.parent = self
        self.children.append(child)
        return child

    def get(self, name):
        for c in self.children:
            if c.name == name:
                return c
        return None

    def set(self, name, value=None, type=None, flags=None, facets=None):
        """Set or replace a property (simple value). Returns the node."""
        n = self.get(name)
        if n is None:
            n = self.add(Node(name, type, value, flags, facets))
        else:
            n.value, n.type = value, type or n.type
            n.flags, n.facets = flags or n.flags, facets or n.facets
        return n

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def path(self):
        parts = []
        n = self
        while n is not None and n.parent is not None:
            parts.append(escape_name(n.name))
            n = n.parent
        return '/' + '/'.join(reversed(parts))

    def find(self, slotpath):
        n = self
        for part in [p for p in slotpath.split('/') if p]:
            n = n.get(unescape_name(part))
            if n is None:
                return None
        return n

    def is_component(self):
        return self.handle is not None

    # builder conveniences -------------------------------------------------------------------
    def at(self, x, y, w=8):
        """Wiresheet position (wsAnnotation: x,y,width in wiresheet grid units)."""
        self.set('wsAnnotation', '%d,%d,%d' % (x, y, w), 'baja:WsAnnotation')
        return self

    def __repr__(self):
        return '<Node %s %s %s>' % (self.name, self.type, self.value)


def comp(name, type, **props):
    """A component (gets a handle at write time). props: simple values as strings, or Node."""
    n = Node(name, type, handle='')
    for k, v in props.items():
        if isinstance(v, Node):
            v.name = k
            n.add(v)
        else:
            n.set(k, v)
    return n


def status_value(kind, value, st=None):
    """StatusNumeric / StatusBoolean / StatusEnum / StatusString struct node."""
    t = {'numeric': 'baja:StatusNumeric', 'boolean': 'baja:StatusBoolean',
         'enum': 'baja:StatusEnum', 'string': 'baja:StatusString'}[kind]
    if kind == 'numeric':
        v = jdouble(value)
    elif kind == 'boolean':
        v = 'true' if value else 'false'
    else:
        v = str(value)
    n = Node(None, t)
    n.add(Node('value', value=v))
    if st:
        n.add(Node('status', value=st))
    return n


def Folder(name):
    return comp(name, 'baja:Folder')


def NumericWritable(name, fallback=0.0, units=None, precision=1, min=None, max=None):
    n = comp(name, 'control:NumericWritable')
    n.set('facets', facets(units=units, precision=precision, min=min, max=max), 'baja:Facets')
    fb = status_value('numeric', fallback)
    fb.name = 'fallback'
    n.add(fb)
    return n


def BooleanWritable(name, fallback=False, trueText=None, falseText=None):
    n = comp(name, 'control:BooleanWritable')
    if trueText or falseText:
        n.set('facets', facets(units=False, trueText=trueText or 'true',
                               falseText=falseText or 'false'), 'baja:Facets')
    fb = status_value('boolean', fallback)
    fb.name = 'fallback'
    n.add(fb)
    return n


def tick(folder, every_s=5.0, name='TICK', x=2, y=60):
    """A Ramp that moves every `every_s` seconds, linked to the hidden action `execute` of every control point
    under `folder` (not the LoopPoints: they run on their own timer, an execute is one more PI step). A kitControl
    block computes only when an input changes: a number written into its out slot (readonly, but the station takes
    an admin's write over BOX, NaN included; measured 4.15) stays there while its inputs hold still. With the tick
    each block computes again from its inputs within `every_s`. Not a BooleanDelay (delay_on): it is linked too, but
    its execute does not recompute a written out (nor restart a running delay); use delay_on_gated. Call it last,
    after every block is added.
    Returns (the Ramp, the number of links)."""
    t = folder.add(Block('Ramp', name, period=reltime(60), updateInterval=reltime(every_s), amplitude=0.5,
                         offset=0.5)).at(x, y, 10)
    n = 0
    for c in list(folder.walk()):
        ty = c.type or ''
        if c is t or not (ty.startswith('kitControl:') or ty.startswith('control:Numeric')
                          or ty.startswith('control:Boolean') or ty.startswith('control:String')
                          or ty.startswith('control:Enum')):
            continue
        if ty in ('kitControl:LoopPoint', 'kitControl:StatusDemux', 'kitControl:Ramp'):
            continue
        link(t, 'out', c, 'execute')
        n += 1
    return t, n


def null_fallback(point):
    """Give a writable point a NULL fallback: with nothing good on its inputs it reads `- {null} @ def` instead of
    a healthy-looking fallback value. For every point that is fed by a link (a sensor, a driver point, a value
    from logic or a Program): a writable skips an input with a bad status and falls to its fallback, so a fallback
    VALUE hides a dead sensor or a link that was never made (reference/blocks.md). Not for set values an operator
    owns. Returns the point."""
    kind = {'control:NumericWritable': 'numeric', 'control:BooleanWritable': 'boolean',
            'control:EnumWritable': 'enum', 'control:StringWritable': 'string'}[point.type]
    old = point.get('fallback')
    val = {'numeric': 0.0, 'boolean': False, 'enum': 0, 'string': ''}[kind]
    fb = status_value(kind, val, st=status('null'))
    fb.name = 'fallback'
    if old is not None:
        fb.flags = old.flags
        point.children[point.children.index(old)] = fb
        fb.parent = point
    else:
        point.add(fb)
    return point


def NumericPoint(name, units=None, precision=1):
    n = comp(name, 'control:NumericPoint')
    n.set('facets', facets(units=units, precision=precision), 'baja:Facets')
    return n


def Block(type, name=None, **inputs):
    """Any kitControl block: Block('Add', inB=2.0). Unqualified type -> kitControl.
    Numeric/bool keyword values become StatusNumeric/StatusBoolean input constants;
    strings are written as simple values (e.g. RelTime ms, enum tag)."""
    if ':' not in type:
        type = 'kitControl:' + type
    n = comp(name or type.split(':')[1], type)
    for k, v in inputs.items():
        if isinstance(v, Node):            # a ready value, e.g. status_value('numeric', 3.0)
            v.name = k
            n.add(v)
            continue
        if isinstance(v, bool):
            s = status_value('boolean', v)
        elif isinstance(v, (int, float)) and (k in _STATUS_INPUTS.get(type.split(':')[1], ())
                                              or _GENERIC_INPUT.match(k)):
            s = status_value('numeric', v)
        else:
            n.set(k, jdouble(v) if isinstance(v, float) else str(v))
            continue
        s.name = k
        n.add(s)
    return n


# StatusValue inputs of common kitControl blocks (bajadoc 4.15). Used by Block() to decide
# whether a number is a StatusNumeric input or a plain double property, and by check().
_STATUS_INPUTS = {
    'Add': ('inA', 'inB', 'inC', 'inD'), 'Multiply': ('inA', 'inB', 'inC', 'inD'),
    'Subtract': ('inA', 'inB'), 'Divide': ('inA', 'inB'), 'Average': ('inA', 'inB', 'inC', 'inD'),
    'Maximum': ('inA', 'inB', 'inC', 'inD'), 'Minimum': ('inA', 'inB', 'inC', 'inD'),
    'GreaterThan': ('inA', 'inB'), 'LessThan': ('inA', 'inB'), 'Equal': ('inA', 'inB'),
    'GreaterThanEqual': ('inA', 'inB'), 'LessThanEqual': ('inA', 'inB'), 'NotEqual': ('inA', 'inB'),
    'NumericSwitch': ('inSwitch', 'inTrue', 'inFalse'), 'Limiter': ('inA',),
    'Hysteresis': ('in',), 'NumericConst': ('out',),
    'LoopPoint': ('loopEnable', 'controlledVariable', 'setpoint'),
    'Tstat': ('cv', 'sp', 'diff'), 'Counter': ('presetValue',),
    'Reset': ('inA', 'inputLowLimit', 'inputHighLimit', 'outputLowLimit', 'outputHighLimit'),
    'NumericDelay': ('in',), 'AbsValue': ('inA',), 'Negative': ('inA',),
    'Power': ('inA', 'inB'), 'Exponential': ('inA',), 'SquareRoot': ('inA',),
}
# Input names that are StatusValue inputs on every kitControl block that has them (a type missing above, e.g. a
# math block, would otherwise get a number as a plain property, silently wrong; seen with Power.inB).
_GENERIC_INPUT = re.compile(r'^(in|in[A-D]|in\d{1,2}|inSwitch|inTrue|inFalse)$')

SLOTS = {  # out / in slot names for link checks (bajadoc 4.15, kitControl-rt and control-rt)
    'kitControl:Add': ('out', 'inA', 'inB', 'inC', 'inD'),
    'kitControl:AlarmCountToRelay': ('relayOut', 'alarmCount'),
    'kitControl:Subtract': ('out', 'inA', 'inB'),
    'kitControl:Multiply': ('out', 'inA', 'inB', 'inC', 'inD'),
    'kitControl:Divide': ('out', 'inA', 'inB'),
    'kitControl:And': ('out', 'inA', 'inB', 'inC', 'inD'),
    'kitControl:Or': ('out', 'inA', 'inB', 'inC', 'inD'),
    'kitControl:Xor': ('out', 'inA', 'inB', 'inC', 'inD'),
    'kitControl:Not': ('out', 'in'),
    'kitControl:GreaterThan': ('out', 'inA', 'inB'),
    'kitControl:LessThan': ('out', 'inA', 'inB'),
    'kitControl:NumericSwitch': ('out', 'inSwitch', 'inTrue', 'inFalse'),
    'kitControl:BooleanSwitch': ('out', 'inSwitch', 'inTrue', 'inFalse'),
    'kitControl:BooleanDelay': ('out', 'outNot', 'in'),
    'kitControl:OneShot': ('out', 'outNot', 'in'),
    'kitControl:Limiter': ('out', 'inA'),
    'kitControl:Hysteresis': ('out', 'in'),
    'kitControl:Tstat': ('out', 'cv', 'sp', 'diff'),
    'kitControl:LoopPoint': ('out', 'loopEnable', 'controlledVariable', 'setpoint'),
    'kitControl:SineWave': ('out',), 'kitControl:Ramp': ('out',),
    'kitControl:NumericConst': ('out',), 'kitControl:BooleanConst': ('out',),
    'control:NumericWritable': ('out', 'fallback') + tuple('in%d' % i for i in range(1, 17)),
    'control:BooleanWritable': ('out', 'fallback') + tuple('in%d' % i for i in range(1, 17)),
    'control:NumericPoint': ('out',), 'control:BooleanPoint': ('out',),
}


def link(src, src_slot, dst, dst_slot, name=None):
    """Add a link on the target `dst` from `src`.`src_slot`. Source gets a handle at write."""
    if src.handle is None:
        src.handle = ''
    if name is None:
        i = 0
        name = 'Link'
        while dst.get(name) is not None:
            i += 1
            name = 'Link%d' % i
    ln = Node(name, 'baja:Link')
    ln.ref = src                      # resolved to h:<handle> when written
    ln.add(Node('sourceOrd', value=None))
    ln.add(Node('relationTags', value=''))
    ln.add(Node('relationId', value='n:dataLink'))
    ln.add(Node('sourceSlotName', value=src_slot))
    ln.add(Node('targetSlotName', value=dst_slot))
    dst.add(ln)
    return ln


def link_ext(dst, dst_slot, src_path, src_slot='out', name=None):
    """Link from a component outside the generated file (a driver point, another plant's point), named by its
    station slot path ('/Drivers/Net/Dev/points/T'). nweb.py apply resolves it to the handle on the station, so a
    template's external bindings live in the BOG and come back with every apply --replace. Re-apply after the
    source was replaced: a link goes when its source goes. (A BOG with such links loaded by station.sh load: untested.)"""
    if name is None:
        i, name = 0, 'Link'
        while dst.get(name) is not None:
            i += 1
            name = 'Link%d' % i
    ln = Node(name, 'baja:Link')
    ln.add(Node('sourceOrd', value='slot:' + ('/' + src_path.lstrip('/'))))
    ln.add(Node('relationTags', value=''))
    ln.add(Node('relationId', value='n:dataLink'))
    ln.add(Node('sourceSlotName', value=src_slot))
    ln.add(Node('targetSlotName', value=dst_slot))
    dst.add(ln)
    return ln


# --------------------------------------------------------------------------------------------
# recipes: things kitControl has no single block for. Each adds its blocks to folder `f` and
# returns the block whose `out` is the result. x, y: wiresheet position of the first block.

def _in(dst, slot, src):
    """Wire `src` (a component: its out; a (component, slot) pair) or a constant into dst.slot."""
    if isinstance(src, Node):
        link(src, 'out', dst, slot)
    elif isinstance(src, tuple):
        link(src[0], src[1], dst, slot)
    else:
        v = status_value('boolean' if isinstance(src, bool) else 'numeric', src)
        v.name = slot
        dst.add(v)
    return dst


def pid(f, name, setpoint, value, enable=None, pband=None, ti=None, gain=None, reverse=True,
        out_min=0.0, out_max=100.0, execute_s=1.0, units='percent', x=2, y=2):
    """PI controller (kitControl:LoopPoint). pband: proportional band in units of the value for
    0..100 % (gain = 100 / pband), or gain directly; ti: integral time in seconds (LoopPoint
    wants repeats per minute = 60 / ti; 0 or None = P only). reverse=True: output rises when
    the value is below the setpoint (heating); False: direct (cooling). enable false -> output 0.
    Measured on 4.15: out = gain * (error + integralConstant/60 * integral of error)."""
    b = f.add(Block('LoopPoint', name)).at(x, y, 10)
    b.set('facets', facets(units=units, precision=1, min=out_min, max=out_max), 'baja:Facets')
    b.set('loopAction', 'reverse' if reverse else 'direct')
    b.set('proportionalConstant', jdouble(gain if gain is not None else 100.0 / pband))
    b.set('integralConstant', jdouble(60.0 / ti if ti else 0.0))
    b.set('minimumOutput', jdouble(out_min))
    b.set('maximumOutput', jdouble(out_max))
    b.set('executeTime', reltime(execute_s))
    _in(b, 'setpoint', setpoint)
    _in(b, 'controlledVariable', value)
    if enable is not None:
        _in(b, 'loopEnable', enable)
    return b


def lag(f, name, src, tau, units=None, lo=-1000.0, hi=1000.0, x=2, y=2):
    """First-order lag (low-pass filter, plant time constant) of `tau` seconds. kitControl has
    none: this is a LoopPoint that controls its own output to the input, integral 1/tau per
    second and a small gain (the output jumps 5 % of a step at once, then follows the lag).
    Starts at 0 after a station start. Change the time later: integralConstant = 1200 / tau."""
    kp = 0.05
    b = f.add(Block('LoopPoint', name)).at(x, y, 10)
    b.set('facets', facets(units=units, precision=1), 'baja:Facets')
    b.set('loopAction', 'reverse')
    b.set('proportionalConstant', jdouble(kp))
    b.set('integralConstant', jdouble(60.0 / (tau * kp)))
    b.set('minimumOutput', jdouble(lo))
    b.set('maximumOutput', jdouble(hi))
    b.set('executeTime', reltime(0.5))
    _in(b, 'setpoint', src)
    link(b, 'out', b, 'controlledVariable')
    return b


def out_of_range(f, name, src, lo, hi, x=2, y=2, dx=14):
    """true while src < lo or src > hi (lo, hi: numbers or components). Blocks name_Lo, name_Hi
    at (x, y) and (x, y + 7), the Or `name` one column to the right (dx = your column pitch)."""
    a = f.add(Block('LessThan', name + '_Lo')).at(x, y, 10)
    b = f.add(Block('GreaterThan', name + '_Hi')).at(x, y + 7, 10)
    _in(_in(a, 'inA', src), 'inB', lo)
    _in(_in(b, 'inA', src), 'inB', hi)
    o = f.add(Block('Or', name)).at(x + dx, y + 3, 10)
    link(a, 'out', o, 'inA')
    link(b, 'out', o, 'inB')
    return o


def latch(f, name, set_src, reset_src, x=2, y=2, dx=14):
    """Reset-dominant latch from logic blocks: out = (set or out) and not reset. Blocks
    name_Hold (Or) at (x, y), name_NoReset (Not) below it and the And `name` one column to the
    right (dx = your column pitch); the And's own output holds it."""
    hold = f.add(Block('Or', name + '_Hold')).at(x, y, 10)
    nr = f.add(Block('Not', name + '_NoReset')).at(x, y + 9, 10)
    out = f.add(Block('And', name)).at(x + dx, y + 2, 10)
    _in(hold, 'inA', set_src)
    link(out, 'out', hold, 'inB')
    _in(nr, 'in', reset_src)
    link(hold, 'out', out, 'inA')
    link(nr, 'out', out, 'inB')
    return out


def delay_on(f, name, src, seconds, x=2, y=2):
    """true after src has been true for `seconds` (kitControl:BooleanDelay, off at once). Not a
    control point: it has `out` (and `outNot`) but no status flags of its own."""
    b = f.add(Block('BooleanDelay', name, onDelay=reltime(seconds), offDelay=reltime(0))).at(x, y, 10)
    return _in(b, 'in', src)


def delay_on_gated(f, name, src, seconds, x=2, y=2, dx=14):
    """delay_on with its memory guarded: the BooleanDelay `name_DLY` at (x, y) and the And `name` (the timer and its
    own condition) one column to the right; read `name`. A BooleanDelay keeps a value a client writes into its out
    (an administrator's write over BOX is taken) until its input changes, and its execute action (tick) does not
    recompute it (measured 4.15): a true written while the condition is false would be a false alarm for good. The
    And drops it within one tick (an And is recomputed by tick); the delay itself still holds it, so the next time the
    condition comes `name` follows at once, without the delay (once). Not guarded: a false written while the
    condition holds keeps `name` false until the condition changes."""
    d = delay_on(f, name + '_DLY', src, seconds, x=x, y=y)
    g = f.add(Block('And', name)).at(x + dx, y, 10)
    _in(g, 'inA', d)
    return _in(g, 'inB', src)


# --------------------------------------------------------------------------------------------
# drivers: networks live under the station's Drivers container; a device under its network; the
# device's points under its frozen `points` slot, each a control point whose proxyExt is the
# driver's. Proven on 4.15 (reference/drivers.md).

MODBUS_TYPES = {'float': 'floatType', 'int': 'signedInteger', 'uint': 'integerType',
                'long': 'longType', 'ulong': 'unsignedLong', 'double': 'doubleType'}


def _points_of(dev):
    """The frozen `points` container of a device node (made on first use)."""
    pts = dev.get('points')
    if pts is None:
        pts = dev.add(Node('points', None, handle=''))
    return pts


def modbus_tcp_network(name='ModbusTcpNetwork', float_order=None, timeout_s=None):
    """A Modbus TCP client network (add it under /Drivers). float_order: 'order3210' (high word
    first, ABCD: the network's default), 'order1032' (low word first, CDAB), 'order0123'."""
    n = comp(name, 'modbusTcp:ModbusTcpNetwork')
    if float_order:
        n.set('floatByteOrder', float_order)
        n.set('longByteOrder', float_order)
    if timeout_s:
        n.set('responseTimeout', reltime(timeout_s))
    return n


def modbus_tcp_device(net, name, ip, port=502, unit=1):
    """A Modbus TCP server the station polls: its address, port and unit id. The driver pings
    holding register 0; `health`, `status` ({down}) and `socketStatus` tell whether it answers."""
    d = net.add(comp(name, 'modbusTcp:ModbusTcpDevice'))
    d.set('ipAddress', ip)
    d.set('port', str(int(port)), 'baja:Integer')
    d.set('deviceAddress', str(int(unit)), 'baja:Integer')
    return d


def modbus_point(dev, name, address, kind='float', reg='holding', units=None, precision=1,
                 poll=None):
    """A numeric point read from a register: address = 0-based wire offset (decimal); kind:
    float (2 registers) | int (signed 16) | uint | long | ulong | double; reg: holding (FC3) |
    input (FC4); poll: fast | normal | slow (rates on the network's pollScheduler)."""
    pt = _points_of(dev).add(comp(name, 'control:NumericPoint'))
    pt.set('facets', facets(units=units, precision=precision), 'baja:Facets')
    ext = pt.add(Node('proxyExt', 'modbusCore:ModbusClientNumericProxyExt', handle=''))
    a = ext.add(Node('dataAddress', 'modbusCore:FlexAddress'))
    a.add(Node('addressFormat', value='decimal'))
    a.add(Node('address', value=str(int(address))))
    ext.set('regType', reg)
    ext.set('dataType', MODBUS_TYPES[kind])
    if poll:
        ext.set('pollFrequency', poll)
    return pt


def _sub(node, path):
    """Frozen child components along a slot path below node (made where missing): no type, a handle."""
    for name in path.split('/'):
        nxt = node.get(name)
        if nxt is None:
            nxt = node.add(Node(name, None, handle=''))
        node = nxt
    return node


def bacnet_ip_mac(ip, port=47808):
    """The BACnet MAC address of a BACnet/IP node as Niagara writes it: 6 bytes hex with spaces
    ('192.0.2.10', 47808 -> 'c0 00 02 0a ba c0')."""
    b = [int(x) for x in ip.split('.')] + [port >> 8, port & 255]
    return ' '.join('%02x' % x for x in b)


def bacnet_network(name='BacnetNetwork', device_id=None, network_number=1, routers=()):
    """A BACnet network with its stack (add it under /Drivers). device_id: the station's own device
    instance: without one the local device is in fault ("Invalid Object ID") and nothing runs.
    The IP port (BACnet/IP on the station's first adapter, UDP 47808) is switched on. Index 0 can be the wrong
    adapter (Windows reorders them): check `read <net>/bacnetComm/network/ipPort/link` (ipAddress) after the load.
    routers: [(remote network number, router ip, router udp port)] as static router entries, for
    devices behind a router when its I-Am-Router broadcasts do not arrive (a host firewall)."""
    n = comp(name, 'bacnet:BacnetNetwork')
    if device_id is not None:
        _sub(n, 'localDevice').set('objectId', 'device:%d' % device_id)
    port = _sub(n, 'bacnetComm/network/ipPort')
    port.set('networkNumber', str(int(network_number)), 'baja:Integer')
    port.set('enabled', 'true')
    table = _sub(n, 'bacnetComm/network/routerTable')
    for dnet, ip, udp in routers:
        e = table.add(Node('dnet%d' % dnet, 'bacnet:BacnetRouterEntry'))
        e.add(Node('dnet', 'baja:Integer', str(int(dnet))))
        a = e.add(Node('routerAddress', 'bacnet:BacnetAddress'))
        a.add(Node('networkNumber', 'baja:Integer', str(int(network_number))))
        a.add(Node('macAddress', 'bacnet:BacnetOctetString', bacnet_ip_mac(ip, udp)))
    return n


def bacnet_device(net, name, instance, network=None, mac=None):
    """A BACnet device the station reads: its device instance, and its address when it is not
    found by itself: network = the BACnet network number it sits on, mac = its MAC there as hex
    bytes with spaces ('01' behind a router; bacnet_ip_mac(ip) on the station's own IP network)."""
    d = net.add(comp(name, 'bacnet:BacnetDevice'))
    _sub(d, 'config/deviceObject').set('objectId', 'device:%d' % instance)
    if network is not None and mac is not None:
        a = d.add(Node('address', 'bacnet:BacnetAddress'))
        a.add(Node('networkNumber', 'baja:Integer', str(int(network))))
        a.add(Node('macAddress', 'bacnet:BacnetOctetString', mac))
    return d


def bacnet_point(dev, name, object_id, units=None, precision=1, kind='numeric'):
    """A point read from a BACnet object's present value: object_id 'analogInput:0',
    'analogValue:3', 'binaryInput:1' ... ; kind numeric | boolean."""
    pt = _points_of(dev).add(comp(name, 'control:NumericPoint' if kind == 'numeric' else 'control:BooleanPoint'))
    if kind == 'numeric':
        pt.set('facets', facets(units=units, precision=precision), 'baja:Facets')
    ext = pt.add(Node('proxyExt', 'bacnet:BacnetNumericProxyExt' if kind == 'numeric'
                      else 'bacnet:BacnetBooleanProxyExt', handle=''))
    ext.set('objectId', object_id)
    return pt


def mqtt_network(name='MqttNetwork'):
    """An MQTT client network (add it under /Drivers); each broker is a device below it."""
    return comp(name, 'abstractMqttDriver:AbstractMqttDriverNetwork')


def mqtt_device(net, name, broker, port=1883, connection='Anonymous', tls=None):
    """An MQTT broker the station connects to as a client. connection: Anonymous |
    AnonymousOverSSL | UserLoginOverSSL (there is no login without TLS); tls: tlsv1_2 | tlsv1_3.
    A login (usernameAndPassword of the authenticator) is not written here: set it on the station.
    After a load the client does not connect by itself: invoke the device's `connect`."""
    d = net.add(comp(name, 'abstractMqttDriver:AbstractMqttDevice'))
    a = d.add(comp('authenticator', 'abstractMqttDriver:GenericMqttAuthenticator'))
    a.set('brokerEndpoint', broker)
    a.set('brokerPort', str(int(port)), 'baja:Integer')
    a.set('connectionType', connection)
    if tls:
        a.set('sslVersion', tls)
    return d


def mqtt_subscribe(dev, name, topic, kind='string', units=None, precision=1):
    """A point that takes the payload of a topic: kind string (the whole payload: JSON goes on
    to a jsonToolkit:JsonPath), numeric or boolean (the payload is the value itself)."""
    t = {'string': ('control:StringPoint', 'abstractMqttDriver:MqttStringObjectSubscribeExt'),
         'numeric': ('control:NumericPoint', 'abstractMqttDriver:MqttNumericObjectSubscribeExt'),
         'boolean': ('control:BooleanPoint', 'abstractMqttDriver:MqttBooleanObjectSubscribeExt')}[kind]
    pt = _points_of(dev).add(comp(name, t[0]))
    if kind == 'numeric':
        pt.set('facets', facets(units=units, precision=precision), 'baja:Facets')
    ext = pt.add(Node('proxyExt', t[1], handle=''))
    ext.set('topic', topic)
    return pt


# ---- MQTT publish, JSON payload, users and roles, tags (proven 4.15, study 2026-12-09) ----------------------------
# MQTT publish

PUB = {'numeric': ('control:NumericWritable', 'abstractMqttDriver:MqttNumericObjectPublishExt'),
       'boolean': ('control:BooleanWritable', 'abstractMqttDriver:MqttBooleanObjectPublishExt'),
       'enum': ('control:EnumWritable', 'abstractMqttDriver:MqttEnumObjectPublishExt'),
       'string': ('control:StringWritable', 'abstractMqttDriver:MqttStringObjectPublishExt')}
QOS = {0: 'FireAndForget', 1: 'AtLeastOnce', 2: 'ExactlyOnce'}


def mqtt_publish(dev, name, topic, kind='numeric', qos=None, retained=None, on_change=None,
                 policy=None, units=None, precision=1, local_point=None, local_slot='out'):
    """A writable point under the device whose value goes to `topic` as plain text.
    qos 0|1|2 (default 0), retained (type default: TRUE), on_change (default true: publish on every
    change of the point), policy = name of a tuning policy on the network (its maxWriteTime repeats
    the publish). Feed the point by a link into in10..in16, or local_point (an ord of another
    point whose out is published instead)."""
    pt_t, ext_t = PUB[kind]
    pt = _points_of(dev).add(comp(name, pt_t))
    if kind == 'numeric':
        pt.set('facets', facets(units=units, precision=precision), 'baja:Facets')
    ext = pt.add(Node('proxyExt', ext_t, handle=''))
    ext.set('topic', topic)
    if qos is not None:
        ext.set('qoS', QOS[qos])
    if retained is not None:
        ext.set('retained', 'true' if retained else 'false')
    if on_change is not None:
        ext.set('publishMessageOnChange', 'true' if on_change else 'false')
    if policy:
        ext.set('tuningPolicyName', policy)
    if local_point:                    # both are needed: the slot enum stays na without the second
        ext.set('localPoint', local_point, 'baja:Ord')
        ext.set('localPointSlot', '1@{na=0,%s=1}' % local_slot, 'baja:DynamicEnum')
    return pt


def mqtt_tuning_policy(net, name, max_write_s=None, min_write_s=None, write_on_start=None):
    """A driver:TuningPolicy in the network's tuningPolicies (frozen slot of the network)."""
    tp = _sub(net, 'tuningPolicies')
    p = tp.add(comp(name, 'driver:TuningPolicy'))
    if max_write_s is not None:
        p.set('maxWriteTime', reltime(max_write_s))
    if min_write_s is not None:
        p.set('minWriteTime', reltime(min_write_s))
    if write_on_start is not None:
        p.set('writeOnStart', 'true' if write_on_start else 'false')
    return p


# --------------------------------------------------------------------------------------------
# JSON payload (jsonToolkit)

def json_bound(json_name, ord_):
    """A JSON property bound to a component (its out value): name taken from the slot name."""
    n = comp(json_name, 'jsonToolkit:JsonSchemaBoundProperty')
    n.set('binding', ord_, 'baja:Ord')
    n.set('jsonNameSource', 'targetName')
    return n


def json_string(json_name, text):
    n = comp(json_name, 'jsonToolkit:JsonSchemaStringProperty')
    n.set('stringValue', text)
    return n


def json_unix_time(json_name):
    return comp(json_name, 'jsonToolkit:JsonSchemaUnixTimeProperty')


def json_schema(name, members, update='cov', precision=None, obj_name='message'):
    """jsonToolkit:JsonSchema: members directly below it form the top JSON object. Its `output`
    (a string) is linked on to a string publish point. update: cov | onDemandOnly.
    A schema takes no property directly ("Illegal child"): members go into a JsonSchemaObject."""
    s = comp(name, 'jsonToolkit:JsonSchema')
    cfg = _sub(s, 'config')
    if precision is not None:
        cfg.set('numericPrecision', str(int(precision)), 'baja:Integer')
    if update != 'cov':
        _sub(cfg, 'tuningPolicy').set('updateStrategy', update)
    obj = s.add(comp(obj_name, 'jsonToolkit:JsonSchemaObject'))
    for m in members:
        if isinstance(m, tuple):
            m = json_bound(*m)
        obj.add(m)
    return s


# --------------------------------------------------------------------------------------------
# users and roles

def category(name, index):
    """baja:Category for /Services/CategoryService; index 1 and 2 are User and Admin in a new station."""
    c = comp(name, 'baja:Category')
    c.set('index', str(int(index)))
    return c


def cat_mask(*indices):
    """Category mask text (the BOG's c="..." attribute): hex, category N in bit N-1.
    cat_mask(1) = '1' (User), cat_mask(2) = '2' (Admin), cat_mask(3) = '4', cat_mask(1, 3) = '5'."""
    v = 0
    for i in indices:
        v |= 1 << (i - 1)
    return '%x' % v


def role(name, perms):
    """baja:Role; perms = BPermissionsMap text: '<category index>=<rights>;...', rights from
    r w i (operator read, write, invoke) R W I (admin read, write, invoke), e.g. '3=ri'."""
    r = comp(name, 'baja:Role')
    r.set('permissions', perms, 'baja:PermissionsMap')
    return r


def user(name, roles, enabled=True, full_name=None):
    u = comp(name, 'baja:User')
    if full_name:
        u.set('fullName', full_name)
    u.set('enabled', 'true' if enabled else 'false')
    u.set('roles', roles)
    return u


# --------------------------------------------------------------------------------------------
# tags

def tag(node, name, value=None, vtype=None):
    """Direct tag = dynamic property named '<ns>:<name>' (escaped in the BOG as ns$3aname).
    Marker tag: baja:Marker without a value."""
    if value is None:                   # a Marker has no value: v="" is refused over BOX
        return node.set(name, None, 'baja:Marker')
    return node.set(name, str(value), vtype or 'baja:String')


# ---- alarms: classes, recipients, routing, extensions and algorithms (proven 4.15, study 2026-12-09) ---------
TRANSITIONS = {'toOffnormal': 0x1, 'toFault': 0x2, 'toNormal': 0x4, 'toAlert': 0x8}


def transition_bits(*names):
    """transition_bits('toOffnormal', 'toFault') -> '3'; no names -> '0'; 'all' -> 'f'."""
    if names == ('all',):
        return 'f'
    v = 0
    for n in names:
        v |= TRANSITIONS[n]
    return '%x' % v


def priorities(offnormal=255, fault=None, normal=None, alert=None):
    """AlarmPriorities: one number per transition (fault/normal/alert default to offnormal)."""
    fault = offnormal if fault is None else fault
    normal = offnormal if normal is None else normal
    alert = offnormal if alert is None else alert
    return 'toOffnormal=%d;toFault=%d;toNormal=%d;toAlert=%d;' % (offnormal, fault, normal, alert)


# --------------------------------------------------------------------------------------------
# alarm service side

def AlarmClass(name, priority=255, ack=('toOffnormal', 'toFault', 'toNormal'), escalation=None):
    """An alarm class (child of the AlarmService). priority: int or priorities(...) string.
    ack: transitions that need an acknowledgement (() = none). escalation: {1: seconds, ...}."""
    n = comp(name, 'alarm:AlarmClass')
    n.set('ackRequired', transition_bits(*ack), 'alarm:AlarmTransitionBits')
    n.set('priority', priority if isinstance(priority, str) else priorities(priority),
          'alarm:AlarmPriorities')
    for lvl, s in (escalation or {}).items():
        n.set('escalationLevel%dEnabled' % lvl, 'true')
        n.set('escalationLevel%dDelay' % lvl, reltime(s))
    return n


def ConsoleRecipient(name='ConsoleRecipient', transitions='f'):
    n = comp(name, 'alarm:ConsoleRecipient')
    if transitions != 'f':
        n.set('transitions', transitions, 'alarm:AlarmTransitionBits')
    return n


def StationRecipient(name, remote_station, transitions='f'):
    """Forwards alarms to another station (remoteStation = the name of a NiagaraStation under the
    NiagaraNetwork of this station). Not proven: needs a second station."""
    n = comp(name, 'alarm:StationRecipient')
    n.set('remoteStation', remote_station)
    if transitions != 'f':
        n.set('transitions', transitions, 'alarm:AlarmTransitionBits')
    return n


def route(alarm_class, recipient):
    """Alarm class topic `alarm` -> recipient action `routeAlarm` (the link sits on the recipient)."""
    return link(alarm_class, 'alarm', recipient, 'routeAlarm')


# --------------------------------------------------------------------------------------------
# alarm extensions: alarm:AlarmSourceExt + offnormal (and fault) algorithm

def alarm_ext(name, offnormal, fault=None, alarm_class=None, delay_s=None, delay_to_normal_s=None,
              inhibit=None, inhibit_time_s=None, enable=None, source_name=None,
              offnormal_text=None, normal_text=None, fault_text=None):
    """Any alarm extension. offnormal/fault: algorithm components (comp(..., 'alarm:...')).
    enable: transition_bits(...) string (default all). inhibit: bool (a constant; link a
    BooleanWritable's out into `alarmInhibit` for a live one). Texts are BFormat (%...% allowed)."""
    n = comp(name, 'alarm:AlarmSourceExt')
    if fault is not None:
        fault.name = 'faultAlgorithm'
        n.add(fault)
    offnormal.name = 'offnormalAlgorithm'
    n.add(offnormal)
    if alarm_class:
        n.set('alarmClass', alarm_class)
    if delay_s is not None:
        n.set('timeDelay', reltime(delay_s))
    if delay_to_normal_s is not None:
        n.set('timeDelayToNormal', reltime(delay_to_normal_s))
    if inhibit is not None:
        v = status_value('boolean', inhibit)
        v.name = 'alarmInhibit'
        n.add(v)
    if inhibit_time_s is not None:
        n.set('inhibitTime', reltime(inhibit_time_s))
    if enable is not None:
        n.set('alarmEnable', enable, 'alarm:AlarmTransitionBits')
    if source_name is not None:
        n.set('sourceName', source_name, 'baja:Format')
    for slot, txt in (('toOffnormalText', offnormal_text), ('toNormalText', normal_text),
                      ('toFaultText', fault_text)):
        if txt is not None:
            n.set(slot, txt, 'baja:Format')
    return n


def _limits(alg, low, high, deadband, low_text=None, high_text=None):
    if high is not None:
        alg.set('highLimit', jdouble(high))
    if low is not None:
        alg.set('lowLimit', jdouble(low))
    if deadband is not None:
        alg.set('deadband', jdouble(deadband))
    if low_text is not None:
        alg.set('lowLimitText', low_text, 'baja:Format')
    if high_text is not None:
        alg.set('highLimitText', high_text, 'baja:Format')
    le = alg.add(Node('limitEnable', 'alarm:LimitEnable'))
    le.add(Node('lowLimitEnable', value='true' if low is not None else 'false'))
    le.add(Node('highLimitEnable', value='true' if high is not None else 'false'))
    return alg


def out_of_range_alg(low=None, high=None, deadband=None, low_text=None, high_text=None):
    return _limits(comp('offnormalAlgorithm', 'alarm:OutOfRangeAlgorithm'), low, high, deadband,
                   low_text, high_text)


def out_of_range_fault(low=None, high=None, deadband=None):
    return _limits(comp('faultAlgorithm', 'alarm:OutOfRangeFaultAlgorithm'), low, high, deadband)


def boolean_cos(alarm_value=True):
    a = comp('offnormalAlgorithm', 'alarm:BooleanChangeOfStateAlgorithm')
    if not alarm_value:
        a.set('alarmValue', 'false')
    return a


def boolean_command_failure():
    """Offnormal when the point's out differs from feedbackValue (link the feedback into
    offnormalAlgorithm/feedbackValue). Goes on a BooleanWritable."""
    return comp('offnormalAlgorithm', 'alarm:BooleanCommandFailureAlgorithm')


def status_alarm(*bits):
    """StatusAlgorithm: offnormal while the parent's status has one of these bits
    (fault, down, alarm, overridden, null; disabled and stale are never evaluated)."""
    a = comp('offnormalAlgorithm', 'alarm:StatusAlgorithm')
    a.set('alarmValues', status(*bits))
    return a


def enum_cos(alarm_tags, range_tags):
    """EnumChangeOfStateAlgorithm: offnormal while the enum's tag is one of alarm_tags."""
    a = comp('offnormalAlgorithm', 'alarm:EnumChangeOfStateAlgorithm')
    rng = {t: i for i, t in enumerate(range_tags)}
    a.set('alarmValues', '{' + ','.join('%s=%d' % (escape_name(t), rng[t]) for t in alarm_tags)
          + '}')
    return a


def floating_limit(low_diff=None, high_diff=None, deadband=None):
    """FloatingLimitAlgorithm: limits relative to `setpoint` (link a setpoint into
    offnormalAlgorithm/setpoint)."""
    a = comp('offnormalAlgorithm', 'alarm:FloatingLimitAlgorithm')
    if low_diff is not None:
        a.set('lowDiffLimit', jdouble(low_diff))
    if high_diff is not None:
        a.set('highDiffLimit', jdouble(high_diff))
    if deadband is not None:
        a.set('deadband', jdouble(deadband))
    le = a.add(Node('limitEnable', 'alarm:LimitEnable'))
    le.add(Node('lowLimitEnable', value='true' if low_diff is not None else 'false'))
    le.add(Node('highLimitEnable', value='true' if high_diff is not None else 'false'))
    return a


# --------------------------------------------------------------------------------------------
# alarm counts into logic

def alarm_count_to_relay(name='AlarmRelay', count_type='anyCount', timer_s=None):
    """kitControl:AlarmCountToRelay: link an alarm class's `unackedAlarmCount` (or another count,
    a baja:Integer) into `alarmCount`; `relayOut` is a StatusBoolean."""
    n = comp(name, 'kitControl:AlarmCountToRelay')
    if count_type != 'anyCount':
        n.set('alarmCountType', count_type)
    if timer_s is not None:
        n.set('timer', reltime(timer_s))
    return n


def NumericIntervalHistoryExt(name='NumericInterval', interval_s=900, enabled=True, history=None, precision=None):
    """History extension on a numeric point. NOTE: `enabled` has the defaultOnClone flag:
    a Workbench paste/copy resets it to false; a config.bog load keeps it (to prove on VM).
    history: the history's name (default: the point's name). Set it in every copy of a template, or the copies'
    histories collide (each room has an IO/T): e.g. 'CR103_T'."""
    n = comp(name, 'history:NumericIntervalHistoryExt')
    if history:
        n.set('historyName', history, 'baja:Format')
    n.set('enabled', 'true' if enabled else 'false')
    n.set('interval', reltime(interval_s))
    if precision is not None:
        n.set('precision', str(precision))
    return n


def BooleanCovHistoryExt(name='BooleanCov', enabled=True, history=None):
    n = comp(name, 'history:BooleanCovHistoryExt')
    if history:
        n.set('historyName', history, 'baja:Format')
    n.set('enabled', 'true' if enabled else 'false')
    return n


def OutOfRangeAlarmExt(name='OutOfRangeAlarmExt', low=None, high=None, deadband=None,
                       alarm_class=None, delay_s=None):
    """There is no OutOfRangeAlarmExt type: it is alarm:AlarmSourceExt with an
    alarm:OutOfRangeAlgorithm as offnormalAlgorithm (palette alarm-rt, 4.15)."""
    n = comp(name, 'alarm:AlarmSourceExt')
    n.add(comp('faultAlgorithm', 'alarm:OutOfRangeFaultAlgorithm'))
    alg = n.add(comp('offnormalAlgorithm', 'alarm:OutOfRangeAlgorithm'))
    if high is not None:
        alg.set('highLimit', jdouble(high))
    if low is not None:
        alg.set('lowLimit', jdouble(low))
    if deadband is not None:
        alg.set('deadband', jdouble(deadband))
    le = alg.add(Node('limitEnable', 'alarm:LimitEnable'))
    le.add(Node('lowLimitEnable', value='true' if low is not None else 'false'))
    le.add(Node('highLimitEnable', value='true' if high is not None else 'false'))
    if alarm_class:
        n.set('alarmClass', alarm_class)
    if delay_s is not None:
        n.set('timeDelay', reltime(delay_s))
    return n


def BooleanChangeOfStateAlarmExt(name='BooleanChangeOfStateAlarmExt', alarm_class=None):
    n = comp(name, 'alarm:AlarmSourceExt')
    n.add(comp('offnormalAlgorithm', 'alarm:BooleanChangeOfStateAlgorithm'))
    if alarm_class:
        n.set('alarmClass', alarm_class)
    return n


def PxView(name, px_ord):
    """Dynamic Px view on a component: px_ord e.g. 'file:^px/AHU01.px'. Operator flag 'o'
    as Workbench writes it."""
    v = Node(name, 'baja:PxView', flags='o', handle='')
    v.add(Node('pxFile', 'baja:Ord', px_ord))
    return v


# --------------------------------------------------------------------------------------------
# reading

def read_bytes(path):
    with open(path, 'rb') as f:
        b = f.read()
    if b[:2] == b'PK':
        z = zipfile.ZipFile(io.BytesIO(b))
        names = z.namelist()
        if 'file.xml' in names:
            return z.read('file.xml'), True
        if 'template.bog' in names:            # .ntpl
            return z.read('template.bog'), True
        raise ValueError('%s: zip without file.xml / template.bog: %s' % (path, names))
    return b, False


class Doc:
    def __init__(self, root, header=None, zipped=False):
        self.root = root
        self.header = dict(header or {'version': '4.0', 'reversibleEncodingKeySource': 'none'})
        self.zipped = zipped


def parse_bytes(b):
    # some vendor palettes have a comment before the XML declaration
    i = b.find(b'<?xml')
    b = b[i:] if i > 0 else b.lstrip()
    r = ET.fromstring(b)
    if r.tag != 'bajaObjectGraph':
        raise ValueError('root element is %r, not bajaObjectGraph' % r.tag)
    symbols = {}

    def conv(e):
        a = e.attrib
        if 'm' in a:
            # m="b=baja" (one per attribute in practice); symbols are global from here on
            for decl in a['m'].split(','):
                sym, _, mod = decl.partition('=')
                symbols[sym] = mod
        t = a.get('t')
        if t is not None:
            sym, _, tn = t.partition(':')
            if sym not in symbols:
                raise ValueError('type %r uses undeclared module symbol' % t)
            t = symbols[sym] + ':' + tn
        n = Node(unescape_name(a['n']) if 'n' in a else None, t, a.get('v'), a.get('f'),
                 a.get('x'), a.get('h'), e.tag, a.get('c'))
        for c in e:
            if c.tag in ('p', 'a', 't'):
                n.add(conv(c))
        return n

    roots = [c for c in r if c.tag == 'p']
    if len(roots) != 1:
        raise ValueError('expected one root <p>, found %d' % len(roots))
    return Doc(conv(roots[0]), {k: v for k, v in r.attrib.items()})


def parse(path):
    b, z = read_bytes(path)
    d = parse_bytes(b)
    d.zipped = z
    return d


# --------------------------------------------------------------------------------------------
# writing

DEFAULT_SYMBOLS = {'baja': 'b', 'control': 'c', 'kitControl': 'kitControl', 'history': 'h',
                   'alarm': 'a', 'schedule': 's', 'driver': 'd', 'converters': 'conv',
                   'bajaui': 'ui', 'kitPx': 'kpx', 'modbusCore': 'mc', 'bacnet': 'bac',
                   'program': 'p', 'template': 'ntp', 'platform': 'plat'}


def _hexval(h):
    """Handles are opaque strings; Workbench writes lower-case hex, but hand-made files
    contain others (e.g. '7z'). Only hex ones count for allocation."""
    return int(h, 16) if re.fullmatch('[0-9a-f]+', h) else None


def assign_handles(root, start=1, taken=()):
    """Give every component that asked for one (handle == '') a unique hex handle.
    Existing handles are kept; collisions raise."""
    used = set(taken)
    seen = set()
    for n in root.walk():
        if n.handle:
            if n.handle in seen:
                raise ValueError('duplicate handle h:%s at %s' % (n.handle, n.path()))
            seen.add(n.handle)
            k = _hexval(n.handle)
            if k is not None:
                used.add(k)
    nxt = max([start - 1] + list(used)) + 1
    for n in root.walk():
        if n.handle == '':
            n.handle = '%x' % nxt
            used.add(nxt)
            nxt += 1
    return nxt


def _resolve_links(root):
    for n in root.walk():
        ref = getattr(n, 'ref', None)
        if ref is not None:
            n.get('sourceOrd').value = 'h:' + ref.handle


def to_xml(doc, comments=True):
    assign_handles(doc.root)
    _resolve_links(doc.root)
    declared = {}
    used_syms = {}
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n']
    hdr = ' '.join('%s=%s' % (k, quoteattr(v)) for k, v in doc.header.items())
    out.append('<bajaObjectGraph %s>\n' % hdr)

    def sym_for(mod):
        s = declared.get(mod)
        if s is None:
            s = DEFAULT_SYMBOLS.get(mod, mod)
            while s in used_syms and used_syms[s] != mod:
                s += '_'
            declared[mod] = s
            used_syms[s] = mod
            return s, True
        return s, False

    def esc(v):
        q = quoteattr(v)
        q = q.replace('&#10;', '&#xa;').replace('&#13;', '&#xd;').replace('&#9;', '&#x9;')
        # ASCII file like Workbench: non-ASCII as char refs
        return ''.join(ch if ord(ch) < 128 else '&#x%x;' % ord(ch) for ch in q)

    def emit(n, depth):
        ind = ' ' * depth
        attrs = {}
        if n.name is not None:
            attrs['n'] = escape_name(n.name)
        if n.flags:
            attrs['f'] = n.flags
        if n.handle:
            attrs['h'] = n.handle
        if n.cat:
            attrs['c'] = n.cat
        if n.facets:
            attrs['x'] = n.facets
        if n.type:
            mod, _, tn = n.type.partition(':')
            s, new = sym_for(mod)
            if new:
                attrs['m'] = '%s=%s' % (s, mod)
            attrs['t'] = '%s:%s' % (s, tn)
        if n.value is not None:
            attrs['v'] = n.value
        a = ''.join(' %s=%s' % (k, esc(attrs[k])) for k in ATTR_ORDER if k in attrs)
        if comments and n.handle and n.parent is not None:
            out.append('%s<!-- %s -->\n' % (ind, n.path().replace('--', '-$2d')))
        if n.children:
            out.append('%s<%s%s>\n' % (ind, n.kind, a))
            for c in n.children:
                emit(c, depth + 1)
            out.append('%s</%s>\n' % (ind, n.kind))
        else:
            out.append('%s<%s%s/>\n' % (ind, n.kind, a))

    emit(doc.root, 0)
    out.append('</bajaObjectGraph>\n')
    return ''.join(out)


def write(doc, path, zipped=None):
    x = to_xml(doc).encode('utf-8')
    if zipped is None:
        zipped = doc.zipped
    if zipped:
        bio = io.BytesIO()
        with zipfile.ZipFile(bio, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('file.xml', x)
        x = bio.getvalue()
    with open(path, 'wb') as f:
        f.write(x)


def new_doc(root_type='baja:UnrestrictedFolder'):
    return Doc(Node(None, root_type, handle=''))


# --------------------------------------------------------------------------------------------
# checks

def check(doc):
    """Return list of problems: duplicate names/handles, dangling link sources, unknown slots."""
    probs = []
    handles = {}
    for n in doc.root.walk():
        if n.handle:
            if n.handle in handles:
                probs.append('duplicate handle h:%s (%s, %s)' % (n.handle, handles[n.handle].path(),
                                                                 n.path()))
            handles[n.handle] = n
        names = [c.name for c in n.children if c.name is not None]
        if len(names) != len(set(names)):
            probs.append('duplicate slot names under %s' % n.path())
    for n in doc.root.walk():
        if n.type in ('baja:Link', 'baja:ConversionLink'):
            so = n.get('sourceOrd')
            tgt = n.parent
            ref = getattr(n, 'ref', None)
            src = ref
            if src is None and so is not None and so.value and so.value.startswith('h:'):
                src = handles.get(so.value[2:])
                if src is None:
                    probs.append('%s: source %s not in this file (ok only for station refs)'
                                 % (n.path(), so.value))
            ss = n.get('sourceSlotName')
            ts = n.get('targetSlotName')
            if src is not None and ss is not None and src.type in SLOTS \
                    and ss.value not in SLOTS[src.type] and src.get(ss.value) is None:
                probs.append('%s: source slot %r unknown on %s' % (n.path(), ss.value, src.type))
            if ts is not None and tgt.type in SLOTS and ts.value not in SLOTS[tgt.type] \
                    and tgt.get(ts.value) is None and not (ts.value == 'execute' and tgt.type.startswith(('control:', 'kitControl:'))):
                probs.append('%s: target slot %r unknown on %s' % (n.path(), ts.value, tgt.type))
    return probs


# --------------------------------------------------------------------------------------------
# splice into a station config.bog

def splice(station_doc, gen_doc, slotpath, replace=False):
    """Insert gen_doc.root's children under `slotpath` of station_doc. Generated handles are
    renumbered above the station's highest handle and h: references inside the generated
    subtree are rewritten. Missing folders on the path are created as baja:Folder.
    A child of the same name already there: an error, or with replace=True it is removed first
    (links into it from outside the generated part are then left dangling)."""
    target = station_doc.root
    for part in [p for p in slotpath.split('/') if p]:
        nm = unescape_name(part)
        nxt = target.get(nm)
        if nxt is None:
            nxt = target.add(Node(nm, 'baja:Folder', handle=''))
        target = nxt
    for c in gen_doc.root.children:
        old = target.get(c.name) if c.name else None
        if old is not None:
            if not replace:
                raise ValueError('%s already has a child named %r (splice --replace swaps it)'
                                 % (slotpath, c.name))
            target.children.remove(old)
    st_max = max([0] + [_hexval(n.handle) or 0 for n in station_doc.root.walk() if n.handle])
    base = st_max + 1
    remap = {}
    gen_nodes = [n for c in gen_doc.root.children for n in c.walk()]
    # resolve object refs first so renumbering keeps them
    assign_handles(gen_doc.root)
    _resolve_links(gen_doc.root)
    for n in gen_nodes:
        if hasattr(n, 'ref'):
            del n.ref
    for n in gen_nodes:
        if n.handle:
            remap[n.handle] = '%x' % base
            n.handle = remap[n.handle]
            base += 1
    for n in gen_nodes:
        if n.value and n.value.startswith('h:') and n.value[2:] in remap:
            n.value = 'h:' + remap[n.value[2:]]
    for c in list(gen_doc.root.children):
        target.add(c)
    # new folders on the path got '' handles
    assign_handles(station_doc.root, start=base)
    return target


# --------------------------------------------------------------------------------------------
# structure comparison (round-trip tests)

def signature(n):
    return (n.kind, n.name, n.type, n.value, n.flags or None, n.facets or None,
            n.handle or None, n.cat or None, tuple(signature(c) for c in n.children))


def diff(a, b, path='', out=None, limit=10):
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    sa = signature(a)[:8]
    sb = signature(b)[:8]
    if sa != sb:
        out.append('%s: %r != %r' % (path or '/', sa, sb))
    if len(a.children) != len(b.children):
        out.append('%s: %d vs %d children' % (path or '/', len(a.children), len(b.children)))
    for ca, cb in zip(a.children, b.children):
        diff(ca, cb, '%s/%s' % (path, ca.name), out, limit)
    return out


# --------------------------------------------------------------------------------------------
# examples

def ex_add():
    """Folder with two NumericWritables wired into kitControl:Add."""
    d = new_doc()
    f = d.root.add(Folder('AddDemo'))
    a = f.add(NumericWritable('InA', 1.5, units='celsius')).at(2, 2)
    b = f.add(NumericWritable('InB', 2.0, units='celsius')).at(2, 12)
    s = f.add(Block('Add', 'Sum')).at(20, 6)
    s.set('facets', facets(units='celsius', precision=1), 'baja:Facets')
    link(a, 'out', s, 'inA')
    link(b, 'out', s, 'inB')
    return d


def ex_and():
    """BooleanWritable driving kitControl:And (inB constant true)."""
    d = new_doc()
    f = d.root.add(Folder('AndDemo'))
    run = f.add(BooleanWritable('RunCmd', False, 'ON', 'OFF')).at(2, 2)
    ok = f.add(BooleanWritable('Permit', True)).at(2, 12)
    g = f.add(Block('And', 'RunPermit')).at(20, 6)
    link(run, 'out', g, 'inA')
    link(ok, 'out', g, 'inB')
    return d


def ex_pid():
    """kitControl:LoopPoint with a setpoint writable and a simulated process value."""
    d = new_doc()
    f = d.root.add(Folder('PidDemo'))
    sp = f.add(NumericWritable('Setpoint', 21.0, units='celsius')).at(2, 2)
    pv = f.add(NumericWritable('RoomTemp', 20.0, units='celsius')).at(2, 12)
    pid = f.add(Block('LoopPoint', 'HeatingPid')).at(22, 4, 12)
    pid.set('facets', facets(units='percent', precision=1, min=0, max=100), 'baja:Facets')
    pid.set('loopAction', 'reverse')            # heating: output up when PV below SP
    pid.set('proportionalConstant', jdouble(10.0))
    pid.set('integralConstant', jdouble(0.2))   # repeats per minute (kitControl doc)
    pid.set('maximumOutput', jdouble(100.0))
    pid.set('minimumOutput', jdouble(0.0))
    pid.set('executeTime', reltime(1))
    en = status_value('boolean', True)
    en.name = 'loopEnable'
    pid.add(en)
    link(sp, 'out', pid, 'setpoint')
    link(pv, 'out', pid, 'controlledVariable')
    out = f.add(NumericWritable('ValveCmd', 0.0, units='percent', min=0, max=100)).at(42, 6)
    link(pid, 'out', out, 'in10')
    return d


def ex_ext():
    """Points with history and alarm extensions and a Px view."""
    d = new_doc()
    f = d.root.add(Folder('ExtDemo'))
    t = f.add(NumericPoint('SupplyTemp', units='celsius')).at(2, 2)
    t.add(NumericIntervalHistoryExt(interval_s=300))
    t.add(OutOfRangeAlarmExt(low=5.0, high=35.0, deadband=0.5, delay_s=60))
    b = f.add(BooleanWritable('FanFault')).at(2, 12)
    b.add(BooleanCovHistoryExt())
    b.add(BooleanChangeOfStateAlarmExt())
    f.add(PxView('Overview', 'file:^px/ExtDemo.px'))
    return d


EXAMPLES = {'add': ex_add, 'and': ex_and, 'pid': ex_pid, 'ext': ex_ext}


def ex_all():
    d = new_doc()
    for fn in EXAMPLES.values():
        for c in fn().root.children:
            d.root.add(c)
    return d


# --------------------------------------------------------------------------------------------
# minimal Px writer (npx.py will grow from this)

def px_minimal(title, rows, size=(400, 40)):
    """rows: list of (label, ord). Px file text: CanvasPane with one Label + BoundLabel per row.
    ord: 'station:|slot:/AddDemo/Sum' (absolute) or 'slot:Sum' (relative to the view's
    component)."""
    h = 30 * len(rows) + 40
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<!-- Niagara Presentation XML -->',
             '<px version="1.0" media="workbench:WbPxMedia">',
             '<import>'] + ['  <module name="%s"/>' % m for m in
                            ('baja', 'bajaui', 'converters', 'gx', 'kitPx')] + [
             '</import>', '<content>', '<ScrollPane>',
             '  <CanvasPane name="content" viewSize="%s,%s">' % (jdouble(size[0]), jdouble(h)),
             '    <Label layout="10.0,5.0,380.0,25.0" text=%s font="bold 14.0pt Arial"/>'
             % quoteattr(title)]
    y = 40
    for label, ordv in rows:
        lines += ['    <Label layout="10.0,%s,150.0,22.0" text=%s halign="left"/>'
                  % (jdouble(y), quoteattr(label)),
                  '    <BoundLabel layout="170.0,%s,150.0,22.0">' % jdouble(y),
                  '      <BoundLabelBinding ord=%s>' % quoteattr(ordv),
                  '        <ObjectToString name="text"/>',
                  '      </BoundLabelBinding>',
                  '    </BoundLabel>']
        y += 30
    lines += ['  </CanvasPane>', '</ScrollPane>', '</content>', '</px>', '']
    return '\n'.join(lines)


# --------------------------------------------------------------------------------------------
# CLI

def summary(doc):
    from collections import Counter
    types = Counter(n.type for n in doc.root.walk() if n.type)
    comps = sum(1 for n in doc.root.walk() if n.handle)
    links = types.get('baja:Link', 0) + types.get('baja:ConversionLink', 0)
    print('header:', doc.header, 'zipped:', doc.zipped)
    print('root type:', doc.root.type, ' nodes:', sum(1 for _ in doc.root.walk()),
          ' with handle:', comps, ' links:', links)
    for t, c in types.most_common(15):
        print('  %6d %s' % (c, t))


def tree(n, depth=0, maxd=99):
    if depth > maxd:
        return
    if n.handle is not None or n.kind == 'p' and n.type and n.value is None:
        print('%s%s  [%s]%s' % ('  ' * depth, n.name or '(root)', n.type,
                                ' h:' + n.handle if n.handle else ''))
    elif n.value is not None:
        print('%s%s = %r' % ('  ' * depth, n.name, n.value[:60]))
    for c in n.children:
        tree(c, depth + 1, maxd)


def roundtrip(path, verbose=True):
    d1 = parse(path)
    x = to_xml(d1)
    d2 = parse_bytes(x.encode('utf-8'))
    dd = diff(d1.root, d2.root)
    if verbose:
        print('%s %s' % ('OK  ' if not dd else 'DIFF', path))
        for line in dd:
            print('     ', line)
    return not dd


def selftest():
    ok = 0
    fail = 0

    def t(cond, msg):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print('FAIL', msg)

    t(escape_name('Pump 1') == 'Pump$201', 'escape space')
    t(escape_name('2D') == '$32D', 'escape leading digit')
    t(escape_name('a-b') == 'a$2db', 'escape dash')
    t(unescape_name('ntpl$3atemplate') == 'ntpl:template', 'unescape colon')
    t(unescape_name(escape_name('Vent 2-B')) == 'Vent 2-B', 'escape roundtrip')
    t(jdouble(21) == '21.0' and jdouble(0.1) == '0.1' and jdouble(1e-6) == '1.0E-6', 'jdouble')
    t(jdouble(float('inf')) == '+inf' and jdouble(float('-inf')) == '-inf', 'jdouble inf')
    t(reltime(15) == '15000', 'reltime ms')
    t(status('null') == '40' and status('fault', 'down') == '6', 'status hex')
    t(facets(units='celsius', precision=1) ==
      'units=u:celsius;°C;(K);+273.15;|precision=i:1|min=d:-inf|max=d:+inf', 'facets units')
    t(facets(units=False, trueText='ON', falseText='OFF') == 'trueText=s:ON|falseText=s:OFF',
      'facets bool')
    t(enum_range(['Off', 'Auto mode']) == '{Off=0,Auto$20mode=1}', 'enum range')

    # documented example from the developer guide parses
    docx = b'''<?xml version="1.0" encoding="UTF-8"?>
<bajaObjectGraph version="4.0" reversibleEncodingKeySource="none">
  <p m="b=baja" t="b:UnrestrictedFolder">
    <p n="SineWave" h="1" m="kitControl=kitControl" t="kitControl:SineWave">
      <p n="amplitude" v="35"/>
    </p>
  <p n="Add" h="3" t="kitControl:Add">
  <p n="Link" t="b:Link">
    <p n="sourceOrd" v="h:1"/>
    <p n="sourceSlotName" v="out"/>
    <p n="targetSlotName" v="inA"/>
  </p>
  <p n="description" f="o" x="multiLine=b:true" t="b:String" v="hello"/>
  </p>
  </p>
</bajaObjectGraph>'''
    d = parse_bytes(docx)
    add = d.root.get('Add')
    t(add is not None and add.type == 'kitControl:Add', 'parse doc example type')
    t(add.get('description').flags == 'o' and add.get('description').facets == 'multiLine=b:true',
      'parse flags/facets')
    t(check(d) == [], 'doc example check clean: %s' % check(d))
    d2 = parse_bytes(to_xml(d).encode())
    t(diff(d.root, d2.root) == [], 'doc example roundtrip')

    # generated examples: write, parse back, check links resolve to the right components
    for name, fn in EXAMPLES.items():
        g = fn()
        x = to_xml(g)
        p = parse_bytes(x.encode())
        t(check(p) == [], '%s check: %s' % (name, check(p)))
        hs = {n.handle: n for n in p.root.walk() if n.handle}
        links = [n for n in p.root.walk() if n.type == 'baja:Link']
        for ln in links:
            src = hs.get(ln.get('sourceOrd').value[2:])
            t(src is not None and src.parent is ln.parent.parent, '%s link source sibling' % name)
        t(diff(p.root, parse_bytes(to_xml(p).encode()).root) == [], '%s re-roundtrip' % name)
        t('m="kitControl=kitControl"' in x or name == 'ext', '%s module decl' % name)
        t(x.count(' m="b=baja"') == 1, '%s baja declared once' % name)
    g = ex_add()
    x = to_xml(g)
    t('<p n="targetSlotName" v="inB"/>' in x and 'v="h:' in x, 'add example has link xml')
    t('&#xb0;C' in x, 'non-ASCII as char ref')

    # zipped write/read
    import tempfile
    import os
    with tempfile.TemporaryDirectory() as td:
        fp = os.path.join(td, 'z.bog')
        write(ex_pid(), fp, zipped=True)
        with open(fp, 'rb') as fh:
            t(fh.read(2) == b'PK', 'zipped header')
        zd = parse(fp)
        t(zd.zipped and zd.root.find('PidDemo/HeatingPid').type == 'kitControl:LoopPoint',
          'zipped parse')

    # splice into a fake station
    st = parse_bytes(b'''<?xml version="1.0" encoding="UTF-8"?>
<bajaObjectGraph version="4.0" reversibleEncodingKeySource="none">
<p h="1" m="b=baja" t="b:Station"><p n="Services" h="2" t="b:ServiceContainer"/>
<p n="Drivers" h="1f0" m="d=driver" t="d:DriverContainer"/></p></bajaObjectGraph>''')
    gen = ex_add()
    rd = new_doc()
    rf = rd.root.add(Folder('R'))
    rsp = rf.add(NumericWritable('Sp', 20.0))
    rpv = lag(rf, 'Pv', rsp, 8.0)
    ren = latch(rf, 'En', delay_on(rf, 'Dly', out_of_range(rf, 'Oor', rpv, -20.0, rsp), 5), False)
    rc = pid(rf, 'C', rsp, rpv, enable=ren, pband=40.0, ti=60.0)
    t(rc.get('proportionalConstant').value == '2.5' and rc.get('integralConstant').value == '1.0',
      'pid gain and repeats per minute')
    t(rpv.get('integralConstant').value == '150.0', 'lag integral 1200/tau')
    t(check(parse_bytes(to_xml(rd).encode())) == [], 'recipes check clean')
    splice(st, gen, '/Logic/Demo')
    try:
        splice(st, ex_add(), '/Logic/Demo')
        t(False, 'splice twice without replace must refuse')
    except ValueError:
        t(True, 'splice twice refused')
    splice(st, ex_add(), '/Logic/Demo', replace=True)
    t(len([c for c in st.root.find('Logic/Demo').children if c.name == 'AddDemo']) == 1,
      'splice replace keeps one copy')
    sx = to_xml(st)
    sp = parse_bytes(sx.encode())
    t(check(sp) == [], 'splice check: %s' % check(sp))
    hs = [_hexval(n.handle) for n in sp.root.walk() if n.handle]
    t(len(hs) == len(set(hs)) and min(h for h in hs if h > 2 and h != 0x1f0) > 0x1f0,
      'splice handles above station max')
    s = sp.root.find('Logic/Demo/AddDemo/Sum')
    src = s.get('Link').get('sourceOrd').value
    t(sp.root.find('Logic/Demo/AddDemo/InA').handle == src[2:], 'splice link remapped')

    # Px
    px = px_minimal('Demo', [('Sum', 'station:|slot:/AddDemo/Sum')])
    pr = ET.fromstring(px.encode())
    t(pr.tag == 'px' and pr.find('content/ScrollPane/CanvasPane/BoundLabel/BoundLabelBinding')
      .get('ord') == 'station:|slot:/AddDemo/Sum', 'px structure')

    print('selftest: %d ok, %d failed' % (ok, fail))
    return fail == 0


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--selftest', action='store_true')
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('parse')
    p.add_argument('file')
    p.add_argument('--tree', action='store_true')
    p.add_argument('--depth', type=int, default=99)
    p = sub.add_parser('roundtrip')
    p.add_argument('files', nargs='+')
    p = sub.add_parser('example')
    p.add_argument('name', choices=list(EXAMPLES) + ['all'])
    p.add_argument('-o', '--out')
    p.add_argument('--zip', action='store_true')
    p = sub.add_parser('check')
    p.add_argument('file')
    p = sub.add_parser('splice')
    p.add_argument('config')
    p.add_argument('gen')
    p.add_argument('slotpath')
    p.add_argument('-o', '--out', required=True)
    p.add_argument('--zip', action='store_true')
    p.add_argument('--replace', action='store_true',
                   help='swap children of the same name instead of refusing')
    p = sub.add_parser('px')
    p.add_argument('title')
    p.add_argument('rows', nargs='+', help='label=ord')
    p.add_argument('-o', '--out')
    a = ap.parse_args(argv)

    if a.selftest:
        return 0 if selftest() else 1
    if a.cmd == 'parse':
        d = parse(a.file)
        summary(d)
        if a.tree:
            tree(d.root, 0, a.depth)
        return 0
    if a.cmd == 'roundtrip':
        bad = 0
        for f in a.files:
            try:
                if not roundtrip(f):
                    bad += 1
            except Exception as e:      # report and continue over a corpus
                print('ERR ', f, e)
                bad += 1
        print('roundtrip: %d files, %d not identical' % (len(a.files), bad))
        return 1 if bad else 0
    if a.cmd == 'check':
        probs = check(parse(a.file))
        for pr in probs:
            print(pr)
        print('%d problem(s)' % len(probs))
        return 1 if probs else 0
    if a.cmd == 'example':
        d = ex_all() if a.name == 'all' else EXAMPLES[a.name]()
        if a.out:
            write(d, a.out, zipped=a.zip)
            print('wrote', a.out)
        else:
            sys.stdout.write(to_xml(d))
        return 0
    if a.cmd == 'splice':
        st = parse(a.config)
        gen = parse(a.gen)
        try:
            splice(st, gen, a.slotpath, replace=a.replace)
        except ValueError as e:
            print('nbog splice:', e, file=sys.stderr)
            return 1
        probs = check(st)
        for pr in probs:
            print('warn:', pr)
        write(st, a.out, zipped=a.zip or st.zipped)
        print('wrote', a.out)
        return 0
    if a.cmd == 'px':
        rows = [r.split('=', 1) for r in a.rows]
        txt = px_minimal(a.title, rows)
        if a.out:
            with open(a.out, 'w', encoding='utf-8') as f:
                f.write(txt)
        else:
            sys.stdout.write(txt)
        return 0
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
