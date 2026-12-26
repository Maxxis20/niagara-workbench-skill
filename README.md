# niagara-workbench: a Claude skill for Tridium Niagara

Lets an AI coding agent (Claude Code) build, change and check a Tridium Niagara 4 station without hand clicking.
Logic (kitControl blocks and links, or Java Program objects), operator pages (Px), trends and driver networks are written as text by small
Python generators, loaded into the running station, and tested by setting values and reading them back over the
station's own web interface. Niagara Workbench stays on the screen to show what happens; it is clicked only for the
few things without another way in (making the first station, accepting a certificate).

Proven on Niagara 4.15 (Windows, a station under the platform daemon of the Workbench machine):

- Station start, stop, file load and backup from the command line (`plat` through stdin, no password on a command line).
- Generated components and links into a **running** station, no restart: the JSON transport of the station's own
  browser pages (BOX) spoken from Python after the station's SCRAM login. Single changes too: set, invoke, add,
  link, remove, rename, save.
- Reading and testing: every point with status, BQL as CSV, values over time, waiting until a loop has settled,
  the station's audit history.
- Control logic from kitControl blocks, with recipes for what has no block (PI controller with the block's real
  scaling measured, first-order lag, latch, range check, curve) and a plant model for a bench without I/O.
- Operator pages (Px) from text: cards, pipes with crossings cut, pumps and valves that follow their points,
  alarm lamps, buttons that set and step points, trend charts of recorded histories, pop-up windows, an overlap
  check. Shown in Workbench and clicked from the agent.
- Program objects (Java inside the station): compiled outside it by `scripts/nprog.py`, carried in the generated
  BOG and applied live, many instances from one class, ticking on their own with a model time factor and a model
  clock with a date.
- Weekly and calendar schedules with special events, alarm classes with routing, generated and applied live.
- Driver networks: Modbus TCP, BACnet/IP and MQTT clients (subscribe and publish).
- Changes to a running station as a list first (`nweb.py change`): `propose` reads every current value and prints
  path, priority level written, old, new and why, with flags (outside the point's min / max, a unit that does not
  match, an implausible number, a higher level holding the point, an emergency level 1-7); `apply` writes only
  that list after a named yes, reads every value back and keeps a change log; `undo` puts the old values back. A
  bulk change ("all rooms: occupied cooling setpoint 23.5") goes from one BQL query to eight proposed writes.
- Commissioning report of an equipment folder (`nweb.py commission`): every point with its status, every link in
  and out (dead, bad source, alive), the alarm set-up, the schedules that drive it with their next change, and an
  optional functional test whose overrides are put back to what they were on success, a failed check, an error,
  Ctrl-C and SIGTERM (not on kill -9, a crash or a lost network: then the report names what to put back by hand);
  CSV plus a report page that prints, and a PDF through a headless browser.

Benchmark: a fresh agent given only this skill and a task (a district heating substation with two control loops,
pump faults, a plant model, an operator page with trends, four response tests) delivered it complete in 44 to 72
minutes on a real station. The latest run (model Opus 5.5) took 43 min 47 s and 102 tool calls: the controller
built in one load, block by block on the open wire sheet (101 components, 117 links), the operator page with two
trend pop-ups, and the room temperature read over Modbus TCP, BACnet/IP and MQTT.

## What is in it

- `SKILL.md`: what the agent reads first: setup, the loop, the rules.
- `reference/findings.md`: every fact, marked proven, seen or untested, per Niagara version.
- `reference/blocks.md`, `reference/px.md`, `reference/drivers.md`, `reference/schedules.md`,
  `reference/alarms.md`, `reference/security.md`, `reference/changes.md`: blocks, Program objects and recipes,
  operator pages, drivers, schedules, alarms, security, changes on a running station and commissioning reports.
- `scripts/nbog.py` (BOG generator), `scripts/nprog.py` (Program objects), `scripts/nsched.py` (schedules),
  `scripts/npx.py` (Px generator), `scripts/nweb.py` (the running station over https), `scripts/nchange.py`
  (propose, apply, undo), `scripts/ncommission.py` (commissioning report), `scripts/station.sh` (platform), `scripts/nia.sh` (verbs), `scripts/vm.sh` + `scripts/win/` (the Windows
  machine: PowerShell, files, screenshots, mouse and keys; locally, over ssh, or through a Proxmox guest agent).

Sister skills: [Siemens TIA Portal](https://github.com/Maxxis20/tia-portal-skill),
[Schneider EcoStruxure Building Operation](https://github.com/Maxxis20/ebo-workstation-skill),
[Phoenix Contact PLCnext](https://github.com/Maxxis20/plcnext-engineer-skill).

## Examples

Each example is a finished build with the prompt that asked for it (`PROMPT.md`), its generators, its tests and the
result files of its last test runs, and the station files its generators wrote (`station/`: BOG, Px pages, charts,
GIFs), ready to load in Workbench without running anything; its README says how, and how to check them against a
fresh generation.

| Folder | What |
|---|---|
| `examples/dh-ex2` | A district heating substation: hot water and heating loops with exchanger, valve and pump, outdoor temperature with sensor supervision and a slow filter, heating curve with summer stop, sensor, temperature and pump alarms into a common alarm, a plant model of kitControl blocks; an operator page with both loops drawn and a trend pop-up per loop; kitControl blocks only (no Program objects); scripted tests offline and on a station |
| `examples/confroom` | A floor of eight conference rooms from one room template: sensors, VAV box, heating and cooling valves, modes, PI sequence with tracking, condensation guard, alarms with inhibits, weekly schedule with holidays, aggregates, duct pressure reset for the air handling unit, a floor plan and one shared room pop-up; 38 scripted tests |
| `examples/chillerplant` | A chiller plant with free cooling: two chillers on a buffer tank, duty / standby secondary pumps on differential pressure, a dry cooler with a plate exchanger; one pump type and one chiller type instantiated from `plant.json`; staging with rotation, trim and respond reset, free-cooling modes, frost protection, alarms in three classes, KPIs; the step logic, timers, PI loops and the plant model as Program objects (Java); scripted tests |
| `examples/energyev` | Energy management and EV charging for an office building: twelve chargers from one charger type in `chargers.json`, dynamic load management per phase on the main fuse, an hourly peak limit with a shedding ladder, charging in the cheapest spot-price hours (prices over MQTT), PV surplus charging, metering with roll-over and meter swap, KPIs; Program objects with an offline emulator; scripted tests |
| `examples/yard` | A housing company's yard and common areas: 24 car heating outlets from one outlet type with departure times and a feeder limit, snow melting zones, lighting with an astronomical clock and a lux sensor, garage ventilation on CO / NO2, a bookable sauna and laundry, a site power budget with shedding and a price signal; Program objects on a model clock with a date; scripted tests |
| `examples/pidtune` | A relay PID auto-tuner as one reusable Program object, copied beside any `kitControl:LoopPoint` and bound to it by slot paths (no change inside the loop): relay test, calm / fast PI and PID rules, guards and abort reasons, Apply and Undo, LoopPoint unit conversion, one shared Px pop-up with the test trend; tested on model loops and on a copy of a district heating substation; scripted tests offline and on a station |

Pictures from the published examples, as their tests left the station:

![Floor plan of eight conference rooms](examples/confroom/page-plan.png)
The conference floor in use: each room with its temperature, CO2, mode and valves, faults and guards marked,
the floor's aggregates on the right ([examples/confroom](examples/confroom)).

![Tuning pop-up with a result](examples/pidtune/img/popup-result.png)
The auto-tuner's pop-up after a relay test: the measured Ku and Tu, the proposal against the present tuning, and
the test's trend ([examples/pidtune](examples/pidtune)).

![Chiller plant operator settings](examples/chillerplant/pictures/page-operator.png)
The chiller plant's operator settings: limits, timers and modes, each set by a button on the page
([examples/chillerplant](examples/chillerplant)).

## What you need

- A Windows machine with Niagara Workbench 4.15 and a licence for Workbench and a station. No Tridium software is
  part of this repository.
- Python 3 (standard library only) where the agent runs: on the Workbench machine (Git Bash), or on another machine
  that reaches it over ssh or through the guest agent of a Proxmox VM (`scripts/config.sh`).

## Install

```bash
git clone https://github.com/Maxxis20/niagara-workbench-skill ~/.claude/skills/niagara-workbench
```

## Limits, plainly

- Proven on one soft station on a Windows machine. A JACE, a Supervisor with many stations, Niagara 5, the browser
  side of the pages, driver servers and serial drivers are not.
- Program objects are proven as described above. Not yet: a station restart with a generated Program, signed
  Programs, inner classes, Program actions, Robots, and text (a JSON message) into a Program through a string input.
- A bench station is not a controller on site. Check what the agent built before it goes anywhere near a live
  building; the skill tells the agent never to write to a live station unless the user named it and asked for it,
  and on a station that runs a real building always to propose first and wait for a yes.
- The change tools and the commissioning report are proven on numeric and boolean writable points of that one
  station. Enum and string points, a status of fault, down or stale from a real driver, and points on a JACE or a
  Supervisor are not.

## Not affiliated

An independent project, not made, endorsed or supported by Tridium or Honeywell. Niagara Framework, Niagara 4,
JACE and Workbench are trademarks of Tridium, Inc. No Tridium software or files are included.

MIT licence.
