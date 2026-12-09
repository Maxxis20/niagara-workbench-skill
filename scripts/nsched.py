"""nsched.py - schedules on top of nbog.py (Niagara 4.15, module `schedule`), proven 2026-12-09.

A weekly schedule (BooleanSchedule, NumericSchedule, EnumSchedule, StringSchedule) is a tree, proven on 4.15
through BOX (the BOG element as JSON) on a running station:

  <Name> [schedule:BooleanSchedule]           defaultOutput, facets, in (override when not null), out, nextTime
    effective [schedule:DateRangeSchedule]    when the whole schedule is in force (default: always)
    schedule  [schedule:CompositeSchedule]    first effective child wins: special events before the week
      specialEvents [schedule:CompositeSchedule]
        <Event> [schedule:DailySchedule]      one special event; earlier child = higher priority
          day  [schedule:DaySchedule]         its time entries (TimeSchedule children)
          days [schedule:DateSchedule | DateRangeSchedule | WeekAndDaySchedule | CustomSchedule |
                ScheduleReference]            on which dates
      week [schedule:WeekSchedule]
        sunday .. saturday [schedule:DailySchedule]
          day  [schedule:DaySchedule]
            time [schedule:TimeSchedule]  start, finish (baja:Time 'HH:MM:SS.000'), effectiveValue (StatusXxx)
          days [schedule:WeekdaySchedule]     set = weekday ordinal (sunday 0 .. saturday 6), already there

Encodings: weekday 0 = Sunday; month 0 = January (11 = December); day of month 1..31; times in the station's
time zone; finish 00:00 = midnight (00:00-00:00 = the whole day). A day with no entry, a time outside every
entry, or an entry without effectiveValue falls through to the next layer (special event -> week ->
defaultOutput); an entry whose value has status null gives out {null}. `in` not null overrides everything.
Special events dated in the past are deleted at once (cleanupExpiredEvents, default true: cleanup=False keeps
them). A ScheduleReference to a slot that is not there is silently never in force.

  import nbog, nsched as ns
  f = nbog.Folder('Plant')
  occ = f.add(ns.boolean_schedule('Occ', week={'mon-fri': [('06:00', '18:00', True)]}, default=False))
  ns.special_event(occ, 'Xmas', ns.date(2026, 12, 25), [('00:00', '00:00', False)])
  sp = f.add(ns.numeric_schedule('SetT', week={'mon-sun': [('06:00', '22:00', 21.0)]}, default=17.0,
                                 units='celsius'))
"""

import nbog
from nbog import Node, comp, status_value

DAYS = ('sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday')
_ABBR = {d[:3]: i for i, d in enumerate(DAYS)}
MONTHS = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')

KIND = {'schedule:BooleanSchedule': 'boolean', 'schedule:NumericSchedule': 'numeric',
        'schedule:EnumSchedule': 'enum', 'schedule:StringSchedule': 'string'}


def days_of(spec):
    """'mon-fri' | 'sat,sun' | 'mon' | 'all' | ['mon', 'wed'] -> ['monday', ...] (Sunday-first order of the
    week is Niagara's; 'fri-mon' wraps)."""
    if isinstance(spec, (list, tuple)):
        out = []
        for s in spec:
            out += [d for d in days_of(s) if d not in out]
        return out
    spec = spec.strip().lower()
    if spec in ('all', '*', 'mon-sun', 'daily'):
        return list(DAYS)
    out = []
    for part in spec.split(','):
        part = part.strip()
        if '-' in part:
            a, b = (_ABBR[x.strip()[:3]] for x in part.split('-'))
            i = a
            while True:
                out.append(DAYS[i])
                if i == b:
                    break
                i = (i + 1) % 7
        else:
            out.append(DAYS[_ABBR[part[:3]]])
    return out


def btime(t):
    """'6:00' | '06:00:30' | (6, 0) -> baja:Time encoding '06:00:00.000'."""
    if isinstance(t, tuple):
        h, m, s = (list(t) + [0, 0])[:3]
    else:
        p = [int(x) for x in str(t).split(':')]
        h, m, s = (p + [0, 0])[:3]
    return '%02d:%02d:%02d.000' % (h, m, s)


def value_node(kind, v, name='effectiveValue'):
    """Status value of an entry or of defaultOutput. v None -> status null (the entry/default gives null)."""
    if v is None:
        n = status_value(kind, False if kind == 'boolean' else (0.0 if kind == 'numeric' else ''), nbog.status('null'))
    else:
        n = status_value(kind, v)
    n.name = name
    return n


def time_entry(start, finish, value, kind='boolean', name='time'):
    """One TimeSchedule: from start to finish (finish '00:00' = to midnight) the schedule gives value."""
    t = comp(name, 'schedule:TimeSchedule')
    t.set('start', btime(start))
    t.set('finish', btime(finish))
    t.add(value_node(kind, value))
    return t


def _day(node, entries, kind):
    """Fill a DaySchedule node with (start, finish, value) entries."""
    for i, (a, b, v) in enumerate(entries):
        node.add(time_entry(a, b, v, kind, 'time' if i == 0 else 'time%d' % i))
    return node


def _frozen(parent, name, type=None):
    """A frozen component slot, made on first use. No type written: the station then fills the instance the
    parent made (a weekday keeps its `days` = that weekday). With a type the station makes a FRESH instance of
    it instead (proven 4.15: `monday` typed schedule:DailySchedule got days = Date: *, i.e. every day). Only
    `schedule` of a weekly schedule needs its type: without it BOX refuses the add ("Unable to process
    request")."""
    n = parent.get(name)
    if n is None:
        n = parent.add(Node(name, type, handle=''))
    return n


def _weekly(name, type, week, default, facets_str=None, cleanup=True):
    kind = KIND[type]
    s = comp(name, type)
    if not cleanup:                      # keep special events whose dates are past (else deleted at once)
        s.set('cleanupExpiredEvents', 'false')
    if facets_str is not None:
        s.set('facets', facets_str, 'baja:Facets')
    s.add(value_node(kind, default, 'defaultOutput'))
    sch = _frozen(s, 'schedule', 'schedule:CompositeSchedule')
    sch.add(Node('specialEvents', 'schedule:CompositeSchedule', handle=''))
    wk = sch.add(Node('week', 'schedule:WeekSchedule', handle=''))
    for spec, entries in (week or {}).items():
        for d in days_of(spec):
            dn = _frozen(wk, d)
            _day(_frozen(dn, 'day'), entries, kind)
    s.sched_kind = kind
    return s


def boolean_schedule(name, week=None, default=False, trueText=None, falseText=None, cleanup=True):
    """week: {'mon-fri': [('06:00', '18:00', True)], 'sat': [...]}. default: value outside every entry."""
    f = None
    if trueText or falseText:
        f = nbog.facets(units=False, trueText=trueText or 'true', falseText=falseText or 'false')
    return _weekly(name, 'schedule:BooleanSchedule', week, default, f, cleanup)


def numeric_schedule(name, week=None, default=0.0, units=None, precision=1, cleanup=True):
    return _weekly(name, 'schedule:NumericSchedule', week, default,
                   nbog.facets(units=units, precision=precision), cleanup)


def enum_schedule(name, tags, week=None, default=0, cleanup=True):
    """tags: ['off', 'eco', 'comfort'] (ordinal = position) or {tag: ordinal}. Values in week/default: ordinals."""
    return _weekly(name, 'schedule:EnumSchedule', week, default, 'range=E:' + nbog.enum_range(tags), cleanup)


def string_schedule(name, week=None, default='', cleanup=True):
    return _weekly(name, 'schedule:StringSchedule', week, default, None, cleanup)


# ---- dates -----------------------------------------------------------------------------------------------

def _month(m):
    return MONTHS.index(m[:3].lower()) if isinstance(m, str) else int(m) - 1


def date(year=None, month=None, day=None, weekday=None, type='schedule:DateSchedule', name='days'):
    """A DateSchedule: any field None = every (year None: every year). month 1..12 or 'dec', day 1..31,
    weekday 'mon' or 0..6 (Sunday 0)."""
    d = comp(name, type)
    y = Node('yearSchedule', None, handle='')
    if year is not None:
        y.set('alwaysEffective', 'false')
        y.set('year', str(int(year)))
    else:
        y.set('alwaysEffective', 'true')
    d.add(y)
    for slot, v in (('monthSchedule', None if month is None else _month(month)),
                    ('daySchedule', day),
                    ('weekdaySchedule', None if weekday is None else
                     (_ABBR[weekday[:3].lower()] if isinstance(weekday, str) else int(weekday)))):
        n = Node(slot, None, handle='')
        n.set('singleSelection', 'true')
        if v is not None:
            n.set('set', str(int(v)), 'baja:EnumSet')
        d.add(n)
    return d


def _date_into(node, *a, **k):
    """date() written into an existing frozen DateSchedule slot (start / end of a range): no type."""
    src = date(*a, **k)
    for c in src.children:
        node.add(c)
    return node


def date_range(start, end, name='days'):
    """A DateRangeSchedule from start to end inclusive; start/end: (year, month, day) tuples (year may be None)."""
    r = comp(name, 'schedule:DateRangeSchedule')
    s = r.add(Node('start', None, handle=''))
    _date_into(s, *start)
    e = r.add(Node('end', None, handle=''))
    _date_into(e, *end)
    return r


def reference(ord_, name='days'):
    """A ScheduleReference: the dates of another schedule (a CalendarSchedule), ord e.g. 'slot:/Plant/Holidays'."""
    r = comp(name, 'schedule:ScheduleReference')
    r.set('ref', ord_, 'baja:Ord')
    return r


def special_event(sched, name, days, entries=(), first=False):
    """Add a special event to a weekly schedule node: on `days` (date(), date_range(), reference()) the
    entries [(start, finish, value)] replace the week. Entries cover only their times: an event with no entry
    changes nothing; a whole-day event is ('00:00', '00:00', value). Earlier events win over later ones."""
    kind = getattr(sched, 'sched_kind', None) or KIND[sched.type]
    se = sched.find('schedule/specialEvents')
    ev = Node(name, 'schedule:DailySchedule', handle='')
    days.name = 'days'
    ev.add(days)
    _day(_frozen(ev, 'day'), entries, kind)
    if first:
        ev.parent = se
        se.children.insert(0, ev)
    else:
        se.add(ev)
    return ev


def calendar(name, events):
    """A CalendarSchedule (holiday calendar): out true on its dates. events: {'Xmas': date(None, 12, 25),
    'Summer': date_range((2026, 7, 1), (2026, 7, 31))}."""
    c = comp(name, 'schedule:CalendarSchedule')
    for n, d in events.items():
        d.name = n
        c.add(d)
    return c
