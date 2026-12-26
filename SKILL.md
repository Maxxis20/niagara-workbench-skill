---
name: niagara-workbench
description: Drive Tridium Niagara 4 (4.15) and later Niagara 5 without hand clicking - build, change and check a Niagara station (Supervisor, soft station or JACE) - components, wiresheet logic and links, kitControl blocks (PID, logic, math), histories, alarms, schedules, Px graphics, drivers (MQTT, Modbus TCP, BACnet) - from generated BOG and Px files, and read live values back through oBIX, Fox or the station's web interface; changes to a running building as a proposal (old / new / why, range flags) applied only after a yes, with read-back, change log and undo; commissioning reports (points, links, alarms, schedules, functional tests); Niagara Workbench on a Windows machine, the station in Tridium's container on a Linux host or as a soft station. Use when the task is to build, inspect or test a Niagara station or Workbench project, or when the user mentions Tridium, Niagara 4, Niagara 5, N4, Niagara Workbench, a station, Supervisor, JACE, niagarad, platform daemon, BOG or .bog files, Px or .px files, the wiresheet, kitControl, ORD, oBIX, BajaScript or Fox. Early: station start/stop, loading generated components and reading points are proven on 4.15; the rest untested.
---

# Niagara Workbench, scripted

**State: early.** Proven on Niagara 4.15 (Windows, station on the Workbench machine): start and stop a station from
the command line, put generated components and links into it (with a restart, or live), read every point back and
change a running station over https: set, invoke, add, link, remove; operator pages (Px) generated from text and
shown in Workbench. Drivers: Modbus TCP, BACnet/IP and MQTT clients (MQTT subscribe and publish). Schedules and calendars. Alarms (classes, routing, ack). Users, roles, tags. Changes as a proposal, applied after a yes, logged and undone; commissioning reports of an equipment folder. Java Program objects and expression blocks without Workbench. Not yet: the browser side, a JACE, the container,
Niagara 5. Every step marked *untested* is
a plan, not a recipe: prove it before relying on it and record what you find in `reference/findings.md`.

The `nia.sh web ...` and `nia.sh points` lines below need the station user's password with every call: one line
on stdin, or `--password-env <variable name>` right after `web` (see Setup). `station.sh` verbs that talk to the
platform need the platform password the same way.

The idea: a Niagara station is a tree of components saved as XML (`config.bog`); graphics are XML too (`.px`).
The skill writes those files from text, loads them into a station, and reads the result back through the station's
own web server, so that Workbench, a Java Swing program, is clicked only for the few things without a file or
interface path. Workbench stays on the screen and shows what happens.

`reference/findings.md` holds every fact, marked **proven**, **seen** or **untested**, per Niagara version.
Target: **Niagara 4.15** first (the last N4 release); **Niagara 5** later, every finding proven again there.

## Setup

Two things to reach, each its own way (`scripts/config.sh`):

- **Workbench machine**: Windows with Niagara Workbench 4.15. The scripts run on it (Git Bash; nothing to set), or
  on another machine that reaches it over ssh or through the guest agent of a Proxmox VM.
- **Station**: `NIA_STATION_TRANSPORT=workbench` for a station on the Workbench machine under its platform daemon
  (proven), `NIA_STATION_HOST` its address, `NIA_WEB_PORT` its https port (a Supervisor template: 443).
  `NIA_STATION_TRANSPORT=docker` for Tridium's container on a Linux host: *untested*.

Settings come from the environment or `~/.niagara/config` (plain `NAME=value` lines). No password goes there. Two
passwords exist, both reach the scripts on stdin or through an environment variable whose *name* you pass, from
wherever the user keeps them:

- the **platform** password (on Windows: a Windows user of that machine) for `scripts/station.sh`:
  one line on stdin, or `NIA_PLATFORM_PW_ENV=<variable name>`;
- the **station** user's password for `scripts/nweb.py`: one line on stdin, or `--password-env <variable name>`.

`NIA_HTTP_TIMEOUT` (seconds per web request, default 30): raise it over a slow link (600 worked). A large `apply`
that runs into the time-out leaves the plant half-applied (whole folders missing, components without links).
Recovery: apply again with `--replace` (with the longer time-out), then write back the operator values saved
BEFORE the first try, never values read from the half-applied plant (`reference/blocks.md`, "Operator values over
an apply --replace").

Once, by hand (`scripts/nia.sh shot` to look, `scripts/vm.sh gui` to click):

1. Niagara Workbench installed and licensed. Licence decisions and any licence agreement are the user's, never the
   agent's. `plat details` (through `scripts/station.sh plat details`) lists the licences and their expiry.
2. A user logged on at the console; the screen is needed for the steps that have no interface.
3. A station: Workbench, Tools > New Station: name, template, Set Password (click into the dialog, then
   `scripts/vm.sh secret 2` types the password into both fields from stdin), final action "copy it to the local
   platform with Station Copier"; accept the platform's certificate, log on to the platform (`vm.sh secret` again
   for its password), keep "start after install" and "auto-start". After that no more clicks are needed.
4. For Program objects only: a Java 8 JDK where the scripts run (or a newer one with `--release 8`), and the
   station's `bin/ext/baja.jar`, `bin/ext/nre.jar` and `modules/program-rt.jar` fetched once from the Workbench
   machine (`scripts/vm.sh get`) into `~/.niagara/program-jars` (or `NIA_PROGRAM_JARS`). They are Tridium's: keep
   them out of any repository.

## The loop

```
scripts/nia.sh check                          # Workbench machine reachable? installs, processes, station ports
scripts/nia.sh web type kitControl:LoopPoint  # what a block has: properties with types and defaults, actions
scripts/nbog.py example all -o gen.bog        # or your own generator on top of nbog.py: components + links as a BOG
scripts/nia.sh web apply gen.bog /Logic --replace   # into the RUNNING station: folders, components, then links
scripts/nia.sh web --pace 0.5 --show apply gen.bog /   # the same, one block at a time on the open wire sheet (a build to watch)
scripts/nia.sh points /Logic                  # every control point: slot path, value {status}, type
scripts/nia.sh web tree /Logic --depth 3      # components with type and handle
scripts/nia.sh web read /Logic/PidDemo/HeatingPid   # one component: every slot, links in and out, actions
scripts/nia.sh web save                       # write config.bog now
scripts/nia.sh show /Logic/PidDemo            # its wire sheet with live values on the screen, in Workbench
scripts/nia.sh zoom out 2                     # a sheet wider than the screen: smaller (it opens at 100 % each time)
```

Graphics, an operator page (proven in Workbench's Px Viewer: shapes, live values, pumps and valves that follow
their points, alarm flags, buttons that set and step points):

```
python3 make_hmi.py                                              # your page on top of scripts/npx.py -> Plant.px
scripts/station.sh put Plant.px px/Plant.px                      # into the station's file space (file:^px/Plant.px)
scripts/nia.sh web pxview /Plant Overview file:^px/Plant.px      # the folder /Plant gets the view "Overview"
scripts/nia.sh show /Plant Overview                              # on the screen; scripts/nia.sh shot to look
```

`scripts/npx.py` (read its head): `Page(w, h, title)`, `card`, `pipe` (with `cut=` where pipes cross), `line`,
`rect`, `ellipse`, `polygon`, `label`, `value` (live number with unit), `state` (a word by a boolean), `lamp`,
`flag`, `pump` and `valve` (drawn), `picture` and `symbol` (library pictures), `bar`, `chart` and `chart_file`
(trends of points with a history extension), `button` (invokes an action with an argument), `step` (a numeric
point up or down), `link` (opens another view), `overlaps()` (texts on texts or pipes, and everything cut off: a text too long for its box, an element over the canvas or a card edge; `write()` prints them), `popup` (another view in a window over the page, e.g. a
loop's trend during a test; `Page(fit=True)` for the pop-up page), `positions()` (where each button is on
the screen), `el` (any other Px element). What makes a page read well, the symbol libraries and where their pipes
connect: `reference/px.md`. Ords in a page are relative to the component the view sits on (`slot:TC1/TE1`): keep
the page a view of the plant's top folder. The view slot can also be part of the generated program
(`folder.add(nbog.PxView('Overview', 'file:^px/Plant.px'))`): then `apply` brings it along; prefer that. A view
is a slot among the component's children: its name must differ from every child's name (a view named like a
child folder replaced the folder and all its links; `pxview` now refuses that). A changed Px file:
`station.sh put` again, then `nia.sh show` again (the viewer reloads it). Clicking a button of the page from a
script: `scripts/vm.sh gui 'click x y'` with the position from `positions()`, checked against a fresh screenshot.

Single changes on the running station (each one call, effective at once):

```
scripts/nia.sh web add /Logic Mul kitControl:Multiply inB=3
scripts/nia.sh web link /Logic/Sum/out /Logic/Mul/inA          # unlink /Logic/Mul/inA takes it away
scripts/nia.sh web set /Logic/Pid/proportionalConstant 8       # a property; /Logic/Sp/fallback 20 for a status value
scripts/nia.sh web invoke /Logic/Sp set 21.5                   # an action; override value=50 ; auto
scripts/nia.sh web rename /Logic/Mul Times ; scripts/nia.sh web remove /Logic/Times
scripts/nia.sh web bql / "select slotPath, out from kitControl:LoopPoint"     # any BQL, as CSV
scripts/nia.sh web watch /Logic Temp,Valve,Alarm --seconds 60 --every 5     # values over time
scripts/nia.sh web wait /Logic/Temp 57.5 58.5 --hold 10 --timeout 300       # until settled (exit 1: not)
scripts/nia.sh web audit 20                                                 # who changed or invoked what, when
```

A station that runs a real building is changed through a list first (`reference/changes.md`):

```
scripts/nia.sh web change propose invoke /Floor1/CR101/Set/C_Occ set 23.5 --why "..." --asked-by "<name>"
scripts/nia.sh web change propose --bql /Floor1 "select slotPath from control:NumericWritable where name = 'C_Occ'" invoke {} set 23.5 --why "..."
scripts/nia.sh web change apply <proposal.json> --approved-by "<name>"   # only after their yes; read-back, change log
scripts/nia.sh web change undo <run id> --approved-by "<name>"           # the old values back
scripts/nia.sh web commission /Floor1/CR103 --steps steps.txt --pdf auto   # commissioning report: CSV + printable page
```

The action `set` on a writable point writes `fallback`, the LOWEST level (def): a link or an override wins over it.
`override` writes in8, `emergencyOverride` in1 (measured; table in `reference/changes.md`).

The other way in, through the file (a restart of about half a minute; for a station that is not running, or when
the web server is not reachable): `scripts/station.sh load gen.bog /Logic` stops the station, splices under /Logic
(same names replaced), keeps a backup, starts; `station.sh watch <name> 15` shows the console while it starts,
`station.sh restore` puts the config.bog from before the last load back. `station.sh` also has `list`, `start`,
`stop`, `console`, `config-get` and `plat '<any platform command>'`.

Test a program the way an operator would: set the inputs (`invoke ... set`), wait, read the outputs (`points`),
compare with what the text says should happen. A value that reads `{null}` or `{fault}` is a finding, not noise.
A plant with more than a handful of requirements gets a test script, one verb per requirement with its own stage
(`reference/blocks.md`, "A test set for a generated plant"): each verb sets and restores its stage, holds what
other plants deliver, records its own evidence; a failing check is reported, never reworded; after a fix rerun
that verb and what the fix touches, not the whole set. Give every analogue input a null fallback and a status
check (same page, "Measured block behaviour for safety logic"): a fallback value hides a dead sensor or link.

Which blocks exist, how the PID block counts, and recipes for what has no block (first-order lag, latch, range
check, curve, a plant model for a bench without I/O): `reference/blocks.md`. Write the program as a small Python
file on top of `scripts/nbog.py` (`Folder`, `NumericWritable`, `BooleanWritable`, `Block`, `link`, `pid`, `lag`,
`out_of_range`, `delay_on`, `latch`, `.at(x, y)` for the place on the wire sheet), not as XML by hand.

What a generated BOG looks like, the element grammar, handles and links: the head of `scripts/nbog.py`
(`nbog.py --selftest`, `nbog.py parse <file> --tree`). A station's own `config.bog` (`station.sh config-get`) is the
best example of how a thing made in Workbench is written: make it once by hand, read it, then generate it.

Planned, in this order (each becomes a verb once it is proven):

1. **Logic** (partly proven: Add, And, LoopPoint, history and alarm extension): the rest of kitControl, schedules.
2. **Graphics**: pictures, tabs, the browser side (*untested*, except buttons: an action argument written as text does nothing on a click in a browser, typed it works; `scripts/npxclick.py` clicks every button of a page in a browser: `reference/px.md`, Buttons in a browser).
3. **Drivers**: Modbus TCP, BACnet/IP and MQTT clients proven (`reference/drivers.md`); servers, export,
   publish and serial drivers untested.

## By hand

Things without an interface, done with `scripts/nia.sh shot` (look) and `scripts/vm.sh gui 'click x y' ...`
(positions from the screenshot just taken; say what you click). Proven this way: the New Station wizard, the
Station Copier, the platform's certificate question and log-on. Passwords: `scripts/vm.sh secret`, never `gui text`.
Take a screenshot before any screen work: a Windows Update "restart at hh.mm" dialog can sit over Workbench (seen
twice in one long test); put it off with its "Another time" button and say so.

Workbench is Java Swing: Windows UI Automation (`scripts/win/uia.ps1`) likely sees little of it without the Java
Access Bridge. Measure before building on it.

## Rules

- Change the generated files and the scripts and run them again; do not edit the station by hand in Workbench. The
  text is the program.
- Say what was tested on what, and on which Niagara version. A station in a container is not a JACE on site: say so
  in the report and list what was not tested.
- Never accept a licence agreement, buy, request or install a licence on the user's behalf.
- Never connect to or write to a live site's station or controller unless the user named it and asked for it.
- On a station that runs a real building, every write goes through `change propose`: show the user the list (old
  value, new value, level, flags, why), wait for their yes, then `change apply --approved-by <their name>`; no
  direct `set` / `invoke` / `add` / `remove` there. Priority levels 1-7 (emergency, BACnet 1-7) only when the user
  asked for that level and the proposal says why. A functional test there runs only through `commission --steps`
  and only when the user asked for that test on that folder: it overrides points without `--approved-by` and
  without a change-log entry (its report is the record). Its overrides are put back on success, a failed check, an
  error, Ctrl-C and SIGTERM; NOT on `kill -9`, a crash or a lost network. On RELEASE FAILED the overrides are
  still in the station: tell the user at once and put back each listed point (`reference/changes.md`). On a bench
  station direct writes stay allowed.
- Passwords on stdin or in an environment variable named to the script, never on a command line, in a file of the
  skill or in the output.
- A load stops and starts the station: say so before doing it to a station somebody else uses.

## Where things are

| | |
|---|---|
| `scripts/nia.sh` | the verbs: `check`, `shot`, `show`, `zoom`, `web`, `points`, `load` |
| `scripts/nbog.py` | read and write BOG files (components, links, recipes): `parse`, `example`, `splice`, `check`, `--selftest` |
| `scripts/nsched.py` | weekly schedules, special events, calendars on top of nbog (`reference/schedules.md`) |
| `scripts/nprog.py` | Program objects: compile Java for a `program:Program` without Workbench (`reference/blocks.md`) |
| `scripts/npx.py` | write Px graphics (operator pages): the `Page` builder, `example`, `--selftest` |
| `scripts/npxclick.py`, `scripts/nclick.mjs` | click every button of a page in headless Chrome and check each on the station's audit (`reference/px.md`, Buttons in a browser) |
| `scripts/nweb.py` | the running station over https. Read: `login`, `get`, `ord`, `bql`, `points`, `tree`, `read`, `type`. Write: `invoke`, `set`, `add`, `link`, `unlink`, `remove`, `rename`, `apply`, `pxview`, `save`, `box`, `alarms`, `program`. Checked writes: `change`; reports: `commission` |
| `scripts/nchange.py` | `nweb.py change`: `propose` (current values, flags, nothing written), `apply` (after a yes; read-back, change log), `undo`, `log` |
| `scripts/ncommission.py` | `nweb.py commission`: commissioning report of a folder (points, links, alarms, schedules, test steps whose overrides are put back on success, failure, error, SIGINT and SIGTERM, not on kill -9); CSV, HTML that prints, PDF through a headless browser |
| `scripts/vm.sh` | the Workbench machine: `ps`, `ui`, `stopui`, `pipe`, `secret`, `put`, `get`, `shot`, `gui`, `key`; every remote answer checked against a per-call marker (exit 3), one call never starts its command twice (exit 126; exit 123 = it may have started, look before sending it again), `ps` and `ui` write the caller's script to a file of their own per call (one that cannot be written runs nothing, exit 125), `ui` checks BUSY under a lock before it writes anything, `put` checked by SHA-256, `get` by size (a missing file fails); nothing a caller or the config sets reaches the Proxmox host's root shell unchecked: `key` takes key names only (a-z 0-9 _ -, first a letter or digit), `ps` / `ui` / `pipe` a time in whole seconds, the VM id a number, node and address a name; scripts and paths go as encoded PowerShell only; anything else refused, exit 2 (`test_vm_key.sh`, `test_vm_faults.py`, a stub ssh); a Windows user with a domain (`DOMAIN\user`) is kept. Over ssh only: an ssh failure comes back as exit 255, not told apart from "may have run"; `shot` is a ui call there and answers BUSY (exit 125) while a ui script runs |
| `scripts/station.sh` | the station: `list`, `start`, `stop`, `load`, `restore`, `put`, `watch`, `console`, `config-get`, `plat`; container host (untested): `sh`, `docker`, `exec`, `state`, `logs` |
| `scripts/config.sh` | settings, transports |
| `scripts/win/` | PowerShell on the Windows side: `gui.ps1` (mouse, keys), `shot.ps1`, `wins.ps1` (windows), `uia.ps1` (UI Automation), `maximize.ps1`, `timer.ps1` (on-screen stopwatch for videos) |
| `reference/findings.md` | facts with their marks and versions |
| `reference/drivers.md` | Modbus TCP, BACnet/IP, MQTT clients: generator helpers, slots, how trouble shows |
| `reference/px.md` | operator pages: layout, pipes and crossings, drawn symbols, the symbol libraries and their connection points |
| `reference/schedules.md` | weekly schedules, special events, holiday calendars (`scripts/nsched.py`) |
| `reference/alarms.md` | alarm classes, recipients, extensions, reading and acknowledging alarms (`nweb.py alarms`) |
| `reference/security.md` | users, roles, categories, tags and NEQL queries |
| `reference/changes.md` | changes on a running station (propose, apply, undo, the levels a write really uses, a bulk change with real output) and the commissioning report |
| `reference/blocks.md` | points, kitControl blocks, the PID block measured, recipes (lag, latch, curve, plant model), measured behaviour for safety logic (inputs without fallback, status words, safe positions), a test set for a generated plant |
| `reference/README.md` | index of the reference pages |
| `examples/dh-ex2` | a district heating substation from kitControl blocks: two PI loops, heating curve, summer stop, sensor supervision on status and value, alarms, plant model, operator page with trend pop-ups; offline and station tests |
| `examples/pidtune` | a reusable Program unit bound to any LoopPoint by slot paths: a relay PID auto-tuner with a shared Px pop-up, offline and station tests |
