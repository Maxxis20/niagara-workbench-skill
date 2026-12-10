# Schedules

Weekly schedules, special events and holiday calendars (module `schedule`), generated with `scripts/nsched.py` on
top of nbog and applied with `nweb.py apply`. Niagara 4.15, proven on a bench station 2026-12-09. Schedules need no
service. Slots: `nweb.py type schedule:BooleanSchedule`.

## What a weekly schedule is

```
Occ [schedule:BooleanSchedule]        defaultOutput, facets, in, out, nextTime, nextValue, outSource
  effective [DateRangeSchedule]       the dates the schedule is in force at all (default: always)
  schedule [CompositeSchedule]        first child in force wins
    specialEvents [CompositeSchedule]
      Xmas [DailySchedule]            an earlier event wins over a later one
        days [DateSchedule | DateRangeSchedule | ScheduleReference | WeekAndDaySchedule | CustomSchedule]
        day  [DaySchedule]            its time entries
    week [WeekSchedule]
      sunday .. saturday [DailySchedule]
        days [WeekdaySchedule]        made by the station, leave alone
        day  [DaySchedule]
          time [TimeSchedule]         start, finish ('HH:MM:SS.000'), effectiveValue (StatusBoolean ...)
```

`out` = `in` (when not null) > the first special event in force > the week > `defaultOutput`. `outSource` names
which ("Input", "Special Event: Xmas", "Week: Wednesday", "Default Output"); `nextTime` / `nextValue` = the next
change (they ignore `in`). Also `BooleanSchedule`'s siblings `NumericSchedule`, `EnumSchedule`, `StringSchedule`,
and `CalendarSchedule` (a holiday calendar: `out` true on its dates).

## Generate and load

```python
import nbog, nsched as ns
f = nbog.Folder('Plant')
occ = f.add(ns.boolean_schedule('Occ', week={'mon-fri': [('06:00', '18:00', True)]}, default=False,
                                trueText='occupied', falseText='unoccupied')).at(2, 2, 12)
sp = f.add(ns.numeric_schedule('SetT', week={'all': [('06:00', '22:00', 21.0)]}, default=17.0, units='celsius'))
mode = f.add(ns.enum_schedule('Mode', ['off', 'eco', 'comfort'],
                              week={'mon-fri': [('06:00', '08:00', 2), ('08:00', '17:00', 1)]}))
f.add(ns.calendar('Holidays', {'NewYear': ns.date(None, 1, 1), 'Xmas': ns.date_range((None, 12, 24), (None, 12, 26))}))
ns.special_event(occ, 'Holidays', ns.reference('slot:/Plant/Holidays'), [('00:00', '00:00', False)])
ns.special_event(occ, 'Summer', ns.date_range((2027, 7, 1), (2027, 7, 31)), [('08:00', '12:00', True)])
fan = f.add(nbog.BooleanWritable('FanCmd')).at(20, 2, 10)
nbog.link(occ, 'out', fan, 'in16')    # a plain link; the operator still overrides the writable
```

`scripts/nia.sh web apply plant.bog / --replace`, then `points /Plant`, `read /Plant/Occ`.

- Week keys: `'mon-fri'`, `'sat,sun'`, `'all'`, `'wed'`; entries `(start, finish, value)`; finish `'00:00'` =
  midnight, `('00:00', '00:00', v)` = the whole day. Enum values are ordinals (tags from the facets).
- `ns.date(year, month 1..12, day 1..31)`, year None = every year; `date_range` is inclusive; `reference(ord)` = a
  calendar (the ord must resolve: an absolute `slot:` path).
- `cleanup=False` keeps special events dated in the past (by default the station deletes them as they arrive).

## Change it on the running station

```
scripts/nia.sh web set /Plant/Occ/schedule/week/monday/day/time/finish 17:30:00.000
scripts/nia.sh web set /Plant/Holidays/Xmas/end/daySchedule/set 27
scripts/nia.sh web set /Plant/Occ/in true          # force the output
scripts/nia.sh web set /Plant/Occ/in null          # release it
scripts/nia.sh web set /Plant/Occ/defaultOutput false
scripts/nia.sh web remove /Plant/Occ/schedule/specialEvents/Summer
```

- Changes act at once (`out`, `nextTime`, `lastModified`); a schedule follows a change of its calendar within a
  second.
- `nweb.py add` of a single TimeSchedule cannot give it its dynamic `effectiveValue`: such an entry does nothing.
  Add entries with their values (generate the day, apply it with `--replace`).
- Times in full: `07:51:00.000` (`7:51` is refused).

## Time

The station's clock and zone: `nia.sh web read /Services/PlatformServices/SystemService` (`systemTime`,
`timeZone`). `kitControl:CurrentTime` shows the time on a wire sheet. To see an output flip in a test, put an
entry 2-3 minutes ahead of the station's time and `watch` with `--every 10`.

## Traps

| Symptom | Cause, fix |
|---|---|
| apply: "Unable to process request" | the `schedule` slot without its type: `schedule:CompositeSchedule` (the helpers do it) |
| one weekday's times on every day, `outSource` names the wrong day | a weekday written with a type becomes a fresh DailySchedule for every date: weekdays and `day` untyped (the helpers do it) |
| a past-dated event gone after the apply | `cleanupExpiredEvents`: `cleanup=False` |
| holiday calendar has no effect, no fault anywhere | the reference ord does not resolve, or reads null: the station clears a ScheduleReference when the calendar it points to is removed or REPLACED. Change a calendar by its entries (`apply event.bog <calendar>`, `remove <calendar>/<entry>`); read `.../specialEvents/<event>/days` `ref` back after an apply |
| `out` {null} | an entry or `defaultOutput` with status null |
| a new entry does nothing | no `effectiveValue` |
| `nextTime` 90 days ahead, same value | no change within `scanLimit`; to ask for a change further away (a daylight-saving date next year) set it: `s.set('scanLimit', '34560000000', 'baja:RelTime')` (400 days) |
| `watch` prints true/false, `points` the facet texts | both right: `points` formats |

**Untested**: loading through `station.sh load`, the Workbench Scheduler view, WeekAndDay / Custom dates,
TriggerSchedule, reordering events live.
