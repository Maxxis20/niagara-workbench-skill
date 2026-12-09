# Alarms (Niagara 4.15)

Proven on a bench station 2026-12-09 unless marked. An alarm needs an **alarm extension** on a point
(`alarm:AlarmSourceExt` with an offnormal algorithm), an **alarm class** under `/Services/AlarmService` (named in
the extension's `alarmClass`), and, for a console, a **recipient** linked to the class. The alarm database records
every alarm, routed or not.

## Classes, recipients, routing

```python
d = nbog.new_doc()                                   # apply under /Services/AlarmService
high = d.root.add(nbog.AlarmClass('High', priority=nbog.priorities(10, normal=200)))  # 1 = highest
info = d.root.add(nbog.AlarmClass('Info', priority=200, ack=()))                     # no ack needed
con = d.root.add(nbog.ConsoleRecipient('ConsoleRecipient'))
nbog.route(high, con); nbog.route(info, con)        # link: class topic alarm -> recipient routeAlarm
```

`scripts/nia.sh web apply classes.bog /Services/AlarmService --replace`

- `ackRequired` / `alarmEnable` / `transitions` are hex bits: toOffnormal 1, toFault 2, toNormal 4, toAlert 8
  (`ackRequired` default 7, `alarmEnable` f). `priority`: `toOffnormal=10;toFault=10;toNormal=200;toAlert=10;`; a
  record carries the priority of its current transition.
- A new station has only `defaultAlarmClass` and **no recipient**: alarms are in the database but in no console.
- `alarmClass` on an extension is the plain class name, also for a class inside an `alarm:AlarmClassFolder`. **A
  misspelled name silently uses `defaultAlarmClass`** (priority 255), no error anywhere.
- Escalation: `escalationLevelNEnabled` + `escalationLevelNDelay` (1 min at least): unacked records get
  `alarmData.escalated=levelN`. Routing of `escalatedAlarmN`: untested.
- Recipients without mail: the console recipient. `email:EmailRecipient` needs an EmailService and an account,
  `alarm:StationRecipient` a second station: both untested.

## Extensions

```python
ext = t.add(nbog.alarm_ext('TempAlarm', nbog.out_of_range_alg(low=10, high=30, deadband=1),
            alarm_class='High', delay_s=60, delay_to_normal_s=30, source_name='AHU1 %parent.name%',
            offnormal_text='Supply temp out of range', normal_text='Supply temp normal'))
nbog.link(fan_off, 'out', ext, 'alarmInhibit')
fan.add(nbog.alarm_ext('FanAlarm', nbog.boolean_cos(alarm_value=False), alarm_class='Info'))
alg = nbog.boolean_command_failure()
cmd.add(nbog.alarm_ext('CmdAlarm', alg, alarm_class='High', delay_s=30))
nbog.link(feedback, 'out', alg, 'feedbackValue')       # alarm when command and feedback differ
sp.add(nbog.alarm_ext('OvrAlarm', nbog.status_alarm('overridden'), alarm_class='High'))
```

Algorithms (helpers): `out_of_range_alg`, `out_of_range_fault`, `floating_limit`, `boolean_cos`,
`boolean_command_failure`, `enum_cos`, `status_alarm`. Also in the station, no helper: EnumCommandFailure,
NumericChangeOfState, StringChangeOfState; kitControl LoopAlarm, ChangeOfStateCount, ElapsedActiveTime.

- `timeDelay` / `timeDelayToNormal` measured exact; the deadband holds the alarm (high 30, deadband 1: 29.5 still
  in alarm). While a delay or inhibit is pending the point's `out` carries the facet `alarmInhibit`.
- `alarmInhibit` with `inhibitTime` 0: an active alarm goes to normal at once, new ones are blocked; after release
  the alarm comes `timeDelay` later. With `inhibitTime` > 0: inhibit does **not** clear an active alarm, a return
  to normal while inhibited is immediate, and after release the alarm comes `inhibitTime` + `timeDelay` later.
- Texts: `high/lowLimitText` win over the offnormal text; at normal `msgText` becomes the normal text (empty if
  unset). `sourceName` is formatted when the record is made; `%...%` in the texts is stored unformatted (whether
  the console formats it on display: untested).

## Reading and acknowledging (`nweb.py alarms`)

A slot path to `ack` is the **alarm extension's** (`/Floor1/CR103/Alarms/Alm_CO2/AlarmExt`): the point's path
answers without acknowledging anything (seen).

```
scripts/nia.sh web alarms counts                          # every class: total, open, in alarm, unacked
scripts/nia.sh web --open alarms list                     # records as CSV; --unacked --active --class C --source GLOB --since ISO
scripts/nia.sh web alarms ack <uuid>|<source ord or slot path> ...
scripts/nia.sh web alarms note "text" <uuid> ...
scripts/nia.sh web alarms clear <uuid> ...                # force clear
scripts/nia.sh web alarms delete <uuid> ...               # remove records; or a filter: --source '*Plant*' alarms delete
```

- Reading is BQL on the alarm database: `/ord?station:|alarm:|bql:select ... where ...|view:file:ITableToCsv`.
  Columns: timestamp uuid sourceState ackState ackRequired source alarmClass priority normalTime ackTime user
  alarmData alarmTransition lastUpdate, and `alarmData.<key>` (msgText toState sourceName presentValue notes
  escalated). `where`: `=`, `like 'x*'`, `timestamp > '<ISO>'` (station time). Without `bql:` the view answers 400.
- Class counts: `bql /Services "select slotPath, totalAlarmCount, openAlarmCount, inAlarmCount, unackedAlarmCount
  from alarm:AlarmClass"`; per point: `alarmState, toOffnormalTimes.alarmTime, ... from alarm:AlarmSourceExt`.
- Writing goes over the BOX channel `alarm`: `ackAlarms {ids|srcs}` (answer `[]` = done; ackTime and user = the
  web user), `addNoteToAlarms`, `forceClear`, `clearRecords {u, a:false}`, `getAlarmFields {}`.
- One record per offnormal event; the return to normal and the acks update that record (same uuid).

## The flow (ackRequired 7)

After `timeDelay`: record Offnormal / Unacked, point `{alarm,unackedAlarm}`. Ack: Acked, point `{alarm}`. Back in
range for `timeDelayToNormal`: the same record becomes Normal / **Unacked again**, point `{unackedAlarm}`. Second
ack: `{ok}`, open count 0. Not wanted: `AlarmClass(..., ack=('toOffnormal', 'toFault'))`. A class with
`ack=()`: the point shows `{alarm}` without unackedAlarm, the record stays "Unacked" with `ackRequired` false.

## Counts into logic

`kitControl:AlarmCountToRelay`: `nia.sh web link /Services/AlarmService/High/unackedAlarmCount /Plant/Horn/alarmCount`
(helper `alarm_count_to_relay`). `relayOut` goes true when the count rises; with `timer` 0 it stays true while the
count is above 0 (timing with a timer: not pinned down); action `relayOutStop`.

## Traps

| Symptom | Cause |
|---|---|
| alarm in the database, in no console | class not linked to a recipient (a new station has none) |
| alarm in `defaultAlarmClass` at priority 255 | typo in `alarmClass` |
| acked, the unacked count rises again later | the toNormal transition needs its own ack |
| inhibit does not clear an active alarm | `inhibitTime` > 0 |
| no alarm for a while after inhibit is released | it waits `inhibitTime` + `timeDelay` |
| back under the limit, still in alarm | deadband and `timeDelayToNormal` |
| class counts 0 but the point shows `{alarm}` | somebody force-cleared it; the real return to normal reopens the record |
| records of deleted points stay open and keep the counts up | removing a point leaves its records: `alarms delete` |
| `msgText` with `%...%` in a read | texts are stored as format strings |
| `--since` misses the newest records | station time, which can be seconds off yours |
| `defaultAlarmClass` full of driver ping alarms | drivers alarm there by default; filter by source or use own classes |
