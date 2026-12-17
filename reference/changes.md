# Changes on a running station, commissioning reports

Two verbs of `scripts/nweb.py` (also `scripts/nia.sh web ...`), each with its own options after the verb
(`nweb.py change --help`, `nweb.py commission --help`). Python standard library only. Marks as in `findings.md`;
everything here is **proven** on Niagara 4.15 (one soft station, numeric and boolean writable points) unless marked.

## Propose, apply, undo (`nweb.py change`)

A write to a station that runs a building goes through a list the person in charge has seen:

```
nia.sh web change propose invoke /Floor1/CR101/Set/C_Occ set 23.5 --why "too warm in the afternoon" --asked-by "<name>"
nia.sh web change propose --file changes.txt --asked-by "<name>"          # one change per line: OP | why [| level: reason]
nia.sh web change propose --bql /Floor1 "select slotPath from control:NumericWritable where name = 'C_Occ'" \
        invoke {} set 23.5 --why "..." --asked-by "<name>" --request "<the request in their words>"
nia.sh web change apply <proposal.json> --approved-by "<name>"          # only after their yes
nia.sh web change undo <run or entry id> --approved-by "<name>"
nia.sh web change log 20
```

- **propose** reads every target's current value first and writes nothing. It prints and saves (JSON, default
  `~/.niagara/proposals/`) one list: slot path, change, priority level it writes, old value, new value, unit, why.
  Flags under the list: OUT OF RANGE (outside the facets' min / max), UNIT (the value was given in another unit:
  `74F` for a point in °C; a value may carry a unit, it is checked and then sent as the number), IMPLAUSIBLE (a
  number that makes no sense for the unit: 74 °C, 140 %), large step (over a quarter of the range), no effect now
  (a higher priority level holds the point: the write lands, the output does not change), PRIORITY 1-7, no undo
  (an action that keeps no value), no min/max in the facets.
- **apply** writes exactly that list. It refuses, writing nothing, when the file was edited after it was made
  (sha256 digest over id, station, time made, asked by, request and every change: it catches an edit by accident
  or by the agent; it is NOT a signature, anyone who can run the script can make a new one), when it was made on
  another station, when a change writes level 1-7 or a level that cannot be told without a reason, or when any old
  value is no longer the current one (someone changed it meanwhile: propose again, or `--force`). Without
  `--approved-by` it prints the list and stops. Each change is read back; the table shows the target slot and the
  point's `out` after the write. A refused write stops the run; what was written before it stays logged.
- **change log**: `~/.niagara/changes.jsonl` (or `--log FILE` before or after the verb, `NIA_CHANGE_LOG`), one
  JSON line per write, only appended: entry and run id, proposal id and digest, `station` (the address the script
  logged in to; the proposal file holds it too, and nothing else about the machine is logged), who asked, who
  approved, the station user who wrote it, time,
  path, change, level, old, new, read-back, ok. The log is the skill's own, beside the station's audit history
  (`nweb.py audit`), which records the same writes under the station user.
- **undo** of a run (every change of one apply, last first) or of one entry: refuses when the value was changed
  again since the change (`--force` to undo anyway), when the entry is undone already (`--again` to write the old
  values once more; `--force` does not lift this), and when it would write level 1-7 again without
  `--level-reason` (the list says "writes EMERGENCY LEVEL n again"). An old value that is outside the point's
  facets by now is named in the list and refused by the station ("The value is too high ...": change the facets
  first, or write another value through a new proposal). Undo writes are logged too and
  can themselves be undone.

### Which priority level a write really uses (measured, 4.15)

On a `control:NumericWritable` (the actions of `BooleanWritable` and `EnumWritable` were listed with `nweb.py type`):

| Write | Slot | Level | Seen on `out` |
|---|---|---|---|
| action `set 24.5` | `fallback` | def (17, the lowest) | `24.5 {ok} @ def` |
| action `override 25.5` (boolean: `active` / `inactive`) | `in8` | 8 | `25.5 {overridden} @ 8` |
| action `auto` | `in8` -> null | | back to the next level |
| action `emergencyOverride 26.5` (boolean: `emergencyActive` / `emergencyInactive`) | `in1` | 1 | `26.5 {overridden} @ 1` |
| action `emergencyAuto` | `in1` -> null | | `25.5 {overridden} @ 8` (in8 still held) |
| property `set .../fallback 23` | `fallback` | def | range checked too (40 on a 10..32 point refused) |
| property `set .../in16 23` | `in16` | 16 | range checked too |

So "set the set value" writes the LOWEST level: any link into `in10` / `in16` and any operator override wins over
it, and the proposal flags that. The `set` action refuses a value outside the facets ("The value is too high: 40.0
°C > 32.0 °C"), and so does a property write of `fallback` or of an input `inN` (measured again on the bench: the
whole slot refused without a message, its `value` with "The value is too high"). A value arriving over a LINK is
not checked (earlier measurement, `blocks.md`). `override` with no duration is permanent.
Boolean `active` / `inactive` need their argument (a `BooleanOverride`, default permanent): without it the station
refuses the call with no message; `nchange.py` sends the default.

### The rule (in `SKILL.md`)

On a station that runs a real building: always `propose`, show the list to the user, wait for their yes, then
`apply --approved-by <their name>`. Never a direct `set` / `invoke`. Levels 1-7 (emergency, BACnet 1-7) only when
the user asked for that level and the proposal says why. On a bench station direct writes stay allowed.

## Bulk change demo: "all rooms: occupied cooling setpoint 23.5"

On the conference room example (`examples/confroom`, eight rooms). Before the request one room (CR107) already had
an operator override of 25 °C on its set value: the proposal must show that the bulk write will not reach it.
Real output; `<name>` stood for the person in the run.

One query finds the eight points:

```
$ nia.sh web bql /Floor1 "select slotPath, out from control:NumericWritable where name = 'C_Occ'"
Slot Path,Out
slot:/Floor1/CR101/Set/C_Occ,24.0 {ok} @ def
slot:/Floor1/CR102/Set/C_Occ,24.0 {ok} @ def
slot:/Floor1/CR103/Set/C_Occ,24.0 {ok} @ def
slot:/Floor1/CR104/Set/C_Occ,24.0 {ok} @ def
slot:/Floor1/CR105/Set/C_Occ,24.0 {ok} @ def
slot:/Floor1/CR106/Set/C_Occ,24.0 {ok} @ def
slot:/Floor1/CR107/Set/C_Occ,25.0 {overridden} @ 8
slot:/Floor1/CR108/Set/C_Occ,24.0 {ok} @ def
```

The proposal (nothing written):

```
$ nia.sh web change propose --bql /Floor1 "select slotPath from control:NumericWritable where name = 'C_Occ'" \
    invoke {} set 23.5 --why "occupied cooling setpoint 23.5 in all rooms" --asked-by "facility manager" \
    --request "all rooms: occupied cooling setpoint 23.5" --out bulk-proposal.json
proposal P20261217-090958   asked by facility manager   2026-12-17T09:09:58+0200
request: all rooms: occupied cooling setpoint 23.5
#  path                     change    level           old   new   unit  why
1  /Floor1/CR101/Set/C_Occ  set 23.5  fallback (def)  24.0  23.5  °C    occupied cooling setpoint 23.5 in all rooms
2  /Floor1/CR102/Set/C_Occ  set 23.5  fallback (def)  24.0  23.5  °C    occupied cooling setpoint 23.5 in all rooms
3  /Floor1/CR103/Set/C_Occ  set 23.5  fallback (def)  24.0  23.5  °C    occupied cooling setpoint 23.5 in all rooms
4  /Floor1/CR104/Set/C_Occ  set 23.5  fallback (def)  24.0  23.5  °C    occupied cooling setpoint 23.5 in all rooms
5  /Floor1/CR105/Set/C_Occ  set 23.5  fallback (def)  24.0  23.5  °C    occupied cooling setpoint 23.5 in all rooms
6  /Floor1/CR106/Set/C_Occ  set 23.5  fallback (def)  24.0  23.5  °C    occupied cooling setpoint 23.5 in all rooms
7  /Floor1/CR107/Set/C_Occ  set 23.5  fallback (def)  24.0  23.5  °C    occupied cooling setpoint 23.5 in all rooms
8  /Floor1/CR108/Set/C_Occ  set 23.5  fallback (def)  24.0  23.5  °C    occupied cooling setpoint 23.5 in all rooms
  ! #7 no effect now: the point is held at level 8, this writes level def
8 change(s), 1 flag(s); nothing written.  digest 1d2ac1c2b132
saved: bulk-proposal.json
next: show this list to the person who asked; on their yes: change apply bulk-proposal.json --approved-by <name>
```

After the yes, the apply with read-back (the list is printed again first; left out here):

```
$ nia.sh web change apply bulk-proposal.json --approved-by "facility manager"
entry                path                     change    before  read back  out now               result
R20261217-091004-01  /Floor1/CR101/Set/C_Occ  set 23.5  24.0    23.5       23.5 @def             ok
R20261217-091004-02  /Floor1/CR102/Set/C_Occ  set 23.5  24.0    23.5       23.5 @def             ok
R20261217-091004-03  /Floor1/CR103/Set/C_Occ  set 23.5  24.0    23.5       23.5 @def             ok
R20261217-091004-04  /Floor1/CR104/Set/C_Occ  set 23.5  24.0    23.5       23.5 @def             ok
R20261217-091004-05  /Floor1/CR105/Set/C_Occ  set 23.5  24.0    23.5       23.5 @def             ok
R20261217-091004-06  /Floor1/CR106/Set/C_Occ  set 23.5  24.0    23.5       23.5 @def             ok
R20261217-091004-07  /Floor1/CR107/Set/C_Occ  set 23.5  24.0    23.5       25.0 {overridden} @8  ok
R20261217-091004-08  /Floor1/CR108/Set/C_Occ  set 23.5  24.0    23.5       23.5 @def             ok
run R20261217-091004: 8 of 8 change(s) written; log changes.jsonl
undo: change undo R20261217-091004 --approved-by <name>
```

CR107's set value is 23.5 underneath; the room keeps 25 until its operator override is released. That is the
answer to give the person who asked, not a failure to hide.

Undo of the whole run, last change first, and the points read again:

```
$ nia.sh web change undo R20261217-091004 --approved-by "facility manager"
entry                path                     change        before  read back  out now               result
R20261217-091049-01  /Floor1/CR108/Set/C_Occ  set fallback  23.5    24.0       24.0 @def             ok
R20261217-091049-02  /Floor1/CR107/Set/C_Occ  set fallback  23.5    24.0       25.0 {overridden} @8  ok
R20261217-091049-03  /Floor1/CR106/Set/C_Occ  set fallback  23.5    24.0       24.0 @def             ok
R20261217-091049-04  /Floor1/CR105/Set/C_Occ  set fallback  23.5    24.0       24.0 @def             ok
R20261217-091049-05  /Floor1/CR104/Set/C_Occ  set fallback  23.5    24.0       24.0 @def             ok
R20261217-091049-06  /Floor1/CR103/Set/C_Occ  set fallback  23.5    24.0       24.0 @def             ok
R20261217-091049-07  /Floor1/CR102/Set/C_Occ  set fallback  23.5    24.0       24.0 @def             ok
R20261217-091049-08  /Floor1/CR101/Set/C_Occ  set fallback  23.5    24.0       24.0 @def             ok
run R20261217-091049: 8 of 8 change(s) written; log changes.jsonl
undo: change undo R20261217-091049 --approved-by <name>
$ nia.sh web bql /Floor1 "select slotPath, out from control:NumericWritable where name = 'C_Occ'"
Slot Path,Out
slot:/Floor1/CR101/Set/C_Occ,24.0 {ok} @ def
...                                    (CR102 to CR106 and CR108 the same)
slot:/Floor1/CR107/Set/C_Occ,25.0 {overridden} @ 8
```

The undo puts a set value back by writing the `fallback` property (the old value exactly; the station checks it
against the facets, so an old value outside a range changed since is refused and reported); an override back with
`override <old>` or `auto`, an emergency level with `emergencyOverride <old>` or `emergencyAuto`. An override that
had an end time comes back PERMANENT (the old value is put back, not its duration); the same holds for the
commission test's put-back below. One line of the log:

```
{"proposal": "P20261217-090958", "digest": "1d2ac1c2...", "asked_by": "facility manager",
 "approved_by": "facility manager", "request": "all rooms: occupied cooling setpoint 23.5",
 "id": "R20261217-091004-01", "run": "R20261217-091004", "kind": "apply", "station": "<station address>",
 "user": "admin", "when": "2026-12-17T09:10:04+0200", "path": "/Floor1/CR101/Set/C_Occ", "op": "invoke",
 "change": "set 23.5", "target": "fallback", "level": 17, "old": {"value": "24.0", "status": ["ok"], ...},
 "new": {"value": "23.5", "status": ["ok"]}, "why": "occupied cooling setpoint 23.5 in all rooms",
 "undoes": null, "readback": {"value": "23.5", "status": ["ok"], ...}, "ok": true}
```

Also proven on the same station: the edited-file refusal (one number changed in the JSON: "the proposal was
edited after it was made"), the drift refusal (two set values changed after the proposal: both listed, nothing
written), the refusal of an emergency write without a reason, a second undo of the same run refused, an emergency
override with a reason applied and undone (`emergencyAuto`, in1 back to null), a boolean override (`active`) applied
and undone (`auto`), an edited `asked_by` refused by the digest, a set inside `in1/value` refused at the proposal,
`set .../in1` flagged PRIORITY 1 and refused by apply without a reason, an action outside the measured list
(`execute`) flagged LEVEL UNKNOWN and refused without a reason, the undo of a level-1 write refused without
`--level-reason` and done with it, a second undo refused with the hint `--again`, an undo to an old value outside
facets narrowed since (31 on a point now 10..30): named in the list, refused by the station, nothing written.

## Commissioning report (`nweb.py commission`)

```
nia.sh web commission /Floor1/CR103 --out cr103 --by "<name>"                 # read only
nia.sh web commission /Floor1/CR103 --steps cr103-steps.txt --out cr103 --pdf auto
```

One equipment folder, read in one BOX load of the whole tree (a room of the example: 340 components with an
`out`, 727 links; the load itself 0.24 s, the whole report about 9 s over the LAN, most of it the alarm and
schedule reads and the handle look-ups):

- **points**: every component with an `out`: value, status, active level. Marked: fault, down, stale, null,
  disabled, alarm, overridden (level 8 or lower), EMERGENCY LEVEL 1-7.
- **links** in and out of each: DEAD (the other end does not resolve: a source ord naming a missing component),
  bad (the source's `out` has a bad status), alive. Removing a component removes the links into others with it
  (seen): a dead link comes from an ord, e.g. after an import.
- **alarms**: each alarm extension with class, algorithm and its settings, delays to alarm and to normal,
  enabled transitions, inhibit, state now, text. Where the alarm is a boolean fed by logic (the usual pattern of
  the examples), the block that feeds it is named with its `onDelay` / `offDelay`: the limit and the delay live
  there. Open alarms of the folder from the alarm database.
- **schedules** that drive the folder, found by following link sources back up to three links (a schedule
  outside the folder too): value now, where it comes from (`Week: Thursday`), next change and next value, the
  points it reaches.
- **functional test** (`--steps`): `override PATH VALUE`, `release PATH`, `wait S`, `expect PATH LOW HIGH [within
  S]`, `note TEXT`. Each override is put back to what `in8` held BEFORE the test, an operator's own override
  included (not a blind `auto`; a timed override comes back permanent), on success, on a failed expect, on an
  error, on Ctrl-C (SIGINT) and on SIGTERM; the report lists each put-back with its read-back. A failed expect
  ends the test (verdict FAIL, exit 1). Before anything is written every override is checked: a writable point,
  a number for a numeric point, a known word for a boolean (true / on / 1 / active / yes, false / off / 0 /
  inactive / no); a typo stops the run with nothing written.
- **What the put-back does NOT cover**: `kill -9`, a crash of the machine the script runs on, a network that stays
  lost. A release that fails is tried once more on a new log-in; if that fails too the run ends RELEASE FAILED and
  the overrides STAY IN THE STATION. The script then prints each point still overridden with what its `in8` must
  go back to: put each back by hand (`nia.sh web invoke <path> auto` where it held nothing, `override <value>`
  where it held a value) and read it again. After a kill or a crash nothing is printed: find the test's overrides
  with `bql / "select slotPath, out from control:ControlPoint"` (look for `@ 8`) and compare with the step file.
- **Writes without a proposal**: `commission --steps` overrides points with no `--approved-by` and no change-log
  entry; its report (steps.csv, report.html) is the record. That is on purpose: a test override is temporary and
  put back by the run itself. On a station that runs a real building start it only when the user asked for that
  test on that folder.

Output: `points.csv`, `links.csv`, `alarms.csv`, `schedules.csv`, `steps.csv` and `report.html`, one page that
prints (A4 print style, a browser's Print or Save as PDF). `--pdf` makes `report.pdf` with a Chromium-family
browser in headless mode: `local` (Chrome, Chromium or Edge where the script runs), `workbench` (Edge on the
Workbench machine through `vm.sh`), `auto` (local first). Chosen because the skill stays standard-library only and
both machines have such a browser; no PDF library.

![Commissioning report of one room after an interrupted functional test](../examples/confroom/commission-CR103.png)

The picture: a test overrode the heating valve and the presence sensor of CR103 and was stopped with Ctrl-C during
a wait. The heating valve had an operator override of 50 % before the test: it went back to 50 %, not to
automatic, and is still listed as overridden; the presence sensor went back to automatic.

What was proven: a passing test (presence override -> room mode occupied within 180 s, released), a failing expect
(both overrides put back, exit 1), Ctrl-C and SIGTERM during a 300 s wait (both put back), a test folder with a
dead link, two null points, an overridden point and a bad source (all marked), a 420 s wait kept alive (release
ok), a boolean typo (`ture`) refused before anything was written, the PDF made locally and by Edge on the
Workbench machine.

Measured on the way:

- **A refused value can still change the status** (seen, fixed in `nweb.py set`): writing a status value as value
  and status in one batch, the station refused the value (outside the facets) but set the status to ok, so `in16`
  of a set value became `0.0 {ok}` and the point ran at 0 °C at level 16. `nweb.py set` now sends the value first
  and the status only after the value was taken; a refused write leaves the slot as it was.
- **The station drops a quiet BOX session.** A test that waited 300 s without a call found its session gone ("Could
  not find Server Session"), and both releases failed: the overrides stayed in the station. Now a wait polls the
  session every 20 s (proven: a 420 s wait, then expect and release ok), and a release that still fails logs in
  again and tries once more on a new session (that retry path itself: **untested**).
- **Edge in headless mode wrote no PDF as SYSTEM** (the guest agent's user); in the logged-on user's session
  (`vm.sh ui`) with a profile folder of its own it did.
- A background job started from a non-interactive shell has SIGINT ignored; the test runner installs its own
  handler so Ctrl-C and `kill -INT` both release.

Not checked by the report: field wiring and sensors (values are what the station reads), whether a value is right
for the room, delays inside logic other than a delay block feeding an alarm, alarm routing to recipients.
**Untested**: a real fault, down or stale status from a driver (the marking reads the status words, seen only for
null and overridden), enum and string points, a folder on a JACE or under a Supervisor, the release retry on a new
log-in and the RELEASE FAILED list (no way found on the bench to make a release fail on purpose), `kill -9` or a
lost network during a test (not covered by design: see above).
