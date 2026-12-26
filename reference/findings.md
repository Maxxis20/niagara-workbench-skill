# Findings

Marks: **proven** (done and checked), **seen** (observed once, or read in vendor documentation and not yet tried:
then "seen in docs"), **untested** (a plan or a documented recipe, never run).
Each fact names its Niagara version. First proving session: 2026-12-08, Niagara 4.15u5 (update 5 build 22, an OEM-branded
Workbench) on Windows 11, station on the same machine under the platform daemon.

## Versions

- **seen in docs** Niagara 4.15 is the last Niagara 4 release. **proven** on 4.15u5 (update 5, build 22).
- **untested** Niagara 5: general availability announced for the end of 2026, not confirmed shipped. Reported
  changes: Java 25, signed modules, Px graphics may need layout fixes, the migration tool needs a 4.15 station.
- **untested** Workbench 4.15 and Workbench 5 can be installed side by side; only one platform daemon runs at a time.

## Licences

- **untested** No free mode that runs a station without a licence is known.
- **proven** (4.15) Licence files sit in `<niagara home>\security\licenses\*.license`: XML, one `<feature name=...>`
  per licensed part with its limits and `expiration`, bound to the `hostId`. `nre -hostid` prints the host id,
  `plat details` lists licences with their expiry. Read the features before promising a driver: `station`,
  `workbench`, `web`, `box` (BajaScript), `obixDriver`, `mqtt`, `modbusTcp`, `bacnet`, `jsonToolkit`, `http`,
  `developer` (own modules) are separate features. An engineering licence has an expiry date: put it in the report.
- **untested** Tridium's container image needs a subscription or a 90-day trial licence, and checks in with the
  licence server about every two weeks.
- **untested** The HTTP client driver and the JSON toolkit need a valid software maintenance agreement.

## Station in a container

- **untested** Ports: 5011 platform (TLS), 4911 Fox (TLS), 8443 https and 8080 http for the web interface, 502 for a
  Modbus TCP server in the station.
- **seen in docs** (a community container recipe, not Tridium's) The daemon runs as `niagarad /console`, as an
  unprivileged user; it expects `/etc/mtab` (a link to `/proc/mounts`) at start. Volumes for modules, licences,
  certificates, stations, the daemon's properties and the station passphrase. Layout reference only: its image
  carries Niagara binaries of unclear licence, do not use it.

## Platform and station without Workbench

- **proven** (4.15, Windows) `<niagara home>\bin\plat.exe` is a command line for the platform daemon:
  `liststations`, `startstation`, `stopstation`, `tellstation`, `watchstation`, `details`, `fget`, `flist`,
  `moduleinstall`, `distinstall`. Host as an ord: `-h:ip:localhost` (plain `localhost`: "Missing scheme name").
- **proven** (4.15) `plat <command>` asks for the password on a console; without a console (a service, a guest
  agent) the prompt ends in a `NullPointerException` at `promptPassword`. `plat script` reads commands from stdin
  and takes `option -h:... -usr:... -pwd:... -noinput` as its first line, valid for all commands after it, `quit`
  as the last: the password is on stdin only. `scripts/station.sh` does this.
- **proven** (4.15) A station that will not stop (state "stopping" for 10 min after `stopstation`; it had hung
  inside a large remove + add over the web interface, cause not found) ends with
  `station.sh plat 'stopstation -kill <name>'` (state "failed"), then `station.sh start <name>` (25 s). The stop
  had saved config.bog before it hung; the station folder also keeps hourly `config_backup_<yymmdd>_<hhmm>.bog`.
- **seen** A web-interface apply whose request ran into the client's 30 s time-out left the new components in
  the station without their links and not started (`out` 0 beside a fallback of 800). After any timed-out apply
  read one generated value back before going on; do not send the next apply on top.
- **proven** (4.15) Over a slow link a large `apply` batch ran into the 30 s time-out and left the plant
  half-applied: whole folders missing, the rest running. `NIA_HTTP_TIMEOUT` (seconds per request, default 30) in
  `nweb.py`: 600 s worked. Recovery: `apply --replace` again, then write back the operator values saved before the
  first try (the half-applied plant holds generated defaults, not the operator's values).
- **proven** (4.15, Windows) The daemon listens on 5011 (TLS, all addresses) and on 3011 without TLS on the loopback
  address only. Over TLS (`-secure`) `plat` stops for ever on a fresh install: it waits for the "Identity
  Verification" question about the daemon's self-signed certificate, which has no place to show without a desktop.
  From the machine itself the loopback port works without it. Platform users on Windows are Windows users.
- **proven** (4.15) `nre <module:class>` runs any Java class inside the Niagara runtime (`nre -hostid`,
  `-licenses`, `-version`); the install carries `jre\bin\javac.exe` and `lib\tools.jar`. A way to use the Java
  API from the command line: **untested**.
- **proven** (4.15) A new station: Workbench, Tools > New Station (name, a template from
  `defaults\workbench\newStations\*.ntpl`, the admin password, "copy it to the local platform with Station
  Copier", start after install + auto-start). The template's `admin` user has no password; the wizard sets it,
  and 4.15 stores it as `[pbkdf2-aes-256.1]=...` (hashed, then encrypted with the key ring of the user home): a
  password cannot be written into a config.bog by hand. One-time by-hand step; `scripts/vm.sh secret 2` types the
  password without showing it. No command-line way to make a station found yet.
- **proven** (4.15, Windows) The running station lives in `C:\ProgramData\Niagara4.15\<brand>\stations\<name>\`
  (daemon home); Workbench makes new stations in `C:\Users\<user>\Niagara4.15\<brand>\stations\` (user home)
  and the Station Copier moves them. `config.bog` there is a **zip** with one `file.xml`, root `b:Station`,
  `reversibleEncodingKeySource="keyring"`. A stop saves the station to config.bog first (`Saved ... config.bog` in
  the console) and writes `console.txt` (the output of that run); `config_backup_<date>.bog` is the copy from before.
- **proven** (4.15) The Supervisor template listens on Fox over TLS 4911 and https 443 (not 8443); plain Fox and
  http are off.

## Load path: generated components into a station

- **proven** (4.15) Stop the station, splice generated components into its config.bog (`nbog.py splice`, new
  handles numbered above the station's highest; users, services and key source are kept as they were), write it back zipped, start: the components run. Checked with `kitControl:Add` (two
  NumericWritables linked in: 1.5 + 2.0 = 3.5), `kitControl:And`, `kitControl:LoopPoint` (linked setpoint and
  process value, output linked on to a writable at priority 10 and moving), a NumericPoint with history and
  out-of-range alarm extension (went into alarm). No complaint in the station console. `scripts/station.sh load
  <gen.bog> <slot path>` does the round in about half a minute and keeps a backup; a second load of the same
  names replaces them.
- **proven** (4.15) Components can sit directly under the station root (`/AddDemo`); folders on the slot path are
  made as `baja:Folder`.
- **untested** The same on a JACE (config.bog through `plat fget` / file transfer), Px files next to the station,
  schedules, drivers.

## Interfaces for reading and writing

- **proven** (4.15) The station's web login is SCRAM-SHA-256 over plain HTTP posts, the same as its login page
  does in JavaScript: `GET /prelogin`, `POST /login` (`j_username`), then twice `POST /j_security_check/` with
  `Content-Type: application/x-niagara-login-support` (`action=sendClientFirstMessage&clientFirstMessage=n,,n=<user>,r=<nonce>`
  -> `r=,s=,i=`; `action=sendClientFinalMessage&clientFinalMessage=c=biws,r=<nonce>,p=<proof>` -> `v=`), then
  `GET /j_security_check/`; the session is in cookies. `scripts/nweb.py` does it with the Python standard library.
  HTTP Basic is not offered by a new station (it needs its own authentication scheme added).
- **proven** (4.15) After the login, `/ord?<ord>` serves any ord. BQL as CSV:
  `/ord?station:|slot:/|bql:select slotPath, out, type from control:ControlPoint|view:file:ITableToCsv`
  (`scripts/nweb.py bql`, `points`): every point with value and status in one request.
- **seen** (4.15, in the login script) The same SCRAM exchange also exists as an `Authorization` header variant
  (`headerAuthenticate`), meant for clients without cookies. **untested**.
- **proven** (4.15) **BOX**, the JSON transport of the station's browser pages (BajaScript), works from a script
  over plain https after the login above: `POST /box/`, `Content-Type: application/json`, no further token. A frame
  is `{p:"box", v:"2.3", n:<frame no>, id:<server session>, m:[{r:<no>, t:"rt", c:<channel>, k:<key>, b:<body>}]}`;
  the answer has the same messages with `t:"rp"` and the result in `b`, or `t:"e"` and `b.m` the error text.
  The protocol is described in the station's own module: `bajaScript-ux.jar`, `rc/env/bajaScriptCommunications.md`,
  and the unminified sources next to it (`rc/comm.js`, `rc/baja/boxcs/*.js`, `rc/bson.js`).
- **proven** (4.15) The sequence: `ssession/make` -> a server session id (goes into every later frame as `id`);
  `ssession/makessc` `{scid:"station", scts:"box:ComponentSpaceSessionHandler", scarg:"station:"}`;
  `ssession/callssc` `{scid:"station", sck:<method>, scarg:<argument>}` for everything on the component space;
  `ssession/pollchgs` collects events; `ssession/del` ends it. Methods proven: `loadRoot` (root handle),
  `loadSlotPath` (`{spi:[{o:"slot:/", sn:"A"},{o:"slot:/A", sn:"B"}], bo:"local:|station:|slot:/"}` -> handle and
  type of each step), `loadSlots` (`{o:"station:|slot:/A", d:<depth>}`, the slots arrive in the next `pollchgs` as
  an `l` op), `invokeAction` (`{h, a, b}`), `getActionParameterDefault` (`{h, a}` -> the argument's type and
  default), `syncTo` (`{nm:"sync", ver:1.0, ops:[...]}`).
- **proven** (4.15) Sync ops, all on a component handle `h`: add `{nm:"a", h, n:<name>, b:<value>}` (a name ending
  in `?` is made unique, the answer carries the name used), set `{nm:"s", h, n:"slot/sub", b}`, remove
  `{nm:"v", h, n}`, rename `{nm:"r", h, o:<old>, n:<new>}`. Values are "BSON": the BOG element as JSON,
  `{nm:"p", n, t:"module:Type", v:<simple encoding>, s:[child slots], f:<flags>, x:<facets>}`. The top value of a
  set needs its type `t` (without it: an error with no text); slots inside a struct do not.
- **proven** (4.15) A link is a `baja:Link` added to the **target** component: `{nm:"a", h:<target>, n:"Link?",
  b:{nm:"p", t:"baja:Link", s:[sourceOrd "h:<source handle>", sourceSlotName, targetSlotName]}}`; it works at once.
  (`makeLink` only returns such a value, it adds nothing.)
- **proven** (4.15) An input that is a status value (`inB` of a math block) is `null` by default: setting only its
  `value` changes nothing, the `status` must be set to ok (`0`) too. `nweb.py set` does both.
- **proven** (4.15) The station sends only the slots of a component that differ from the type's defaults; the
  full list (properties, actions, topics, flags, defaults, the parent type) comes from the registry:
  `reg/loadTypes` `{t:[types], ec:true}`. `nweb.py type <Type>` prints it: the way to learn what a block has
  without opening a palette. An unknown type answers `{isErr:true}`.
- **proven** (4.15) `out` of a control point has the flags `rtso`: read-only and transient (not in config.bog).
- **proven** (4.15) The audit history over the same door: `/ord?station:|history:^AuditHistory|bql:select
  timestamp, operation, target, slotName, value, userName|view:file:ITableToCsv` (`nweb.py audit`): every change,
  action and added slot with its time and user, also those made by a click on a graphic.
- **proven** (4.15) A `baja:PxView` slot inside a generated BOG (`nbog.PxView('Overview', 'file:^px/Plant.px')`
  added to the folder) goes in with `nweb.py apply`: no separate `pxview` call needed.
- **proven** (4.15) Station root action `save` writes config.bog (`nweb.py save`); live changes are otherwise
  written at the next stop.
- **proven** (4.15) A whole generated BOG goes into the running station this way without a restart: components
  first, with their Link slots left out, then the links with the live handles (`nweb.py apply`, a second or two).
- **proven** (4.15; bench run 5: 101 components, 117 links, 6 folders shown, about 6 min) The same one component
  at a time, for a build someone watches: `apply --pace 0.5 --show`
  adds each folder, puts its wire sheet on the screen (`nia.sh show`, zoom out 2) and adds its blocks one by one,
  then its links; an open wire sheet shows each block and link as it arrives (BOX events, no reload). Costs
  about `pace` s per block, half that per link, and about 20 s per folder shown (show + zoom through the GUI):
  about 6 minutes for 100 blocks, 120 links and 6 folders. Run it with a tool timeout of 10 minutes and do not pipe
  it (`| tail` keeps only the end of its log when the harness moves it to the background); the steps stream as
  they happen. A sheet of about 100 x 85 units needs `--zoom 3`; blocks in the top right corner then still hide
  under the wire sheet's thumbnail (about 13 x 16 units at zoom 3): keep that corner free. Re-applies after a fix: without `--pace`.
- **untested** oBIX at `/obix/`: only after an oBIX network (`obix:ObixNetwork`) is added to the station's drivers,
  and it wants HTTP Basic; reads, writes to existing points and action invokes, no component creation.
- **untested** A station REST interface under `/api/v1`: the only `/api/v1` found in vendor material belongs to
  the vendor's cloud, not to a station.
- **untested** A module of one's own with a servlet (licence feature `developer`); third parties sell or publish
  such modules as "REST API for Niagara".

## Blocks and control behaviour

- **proven** (4.15) The kitControl palette (`module.palette` inside `kitControl-rt.jar`, a BOG: `nbog.py parse`):
  Math (Add, Subtract, Multiply, Divide, Average, Minimum, Maximum, AbsValue, Limiter, Line, Reset, Derivative,
  Negative, Power, SquareRoot ...), Logic (And, Or, Xor, Not, Nand, Nor, Equal, NotEqual, GreaterThan(Equal),
  LessThan(Equal), Hysteresis), Selects and switches (NumericSelect, BooleanSelect, NumericSwitch, BooleanSwitch),
  Timer (BooleanDelay, NumericDelay, OneShot, CurrentTime, TimeDifference), Latches (BooleanLatch, NumericLatch),
  HVAC (LoopPoint = PID, Tstat, SequenceLinear, SequenceBinary, LeadLagRuntime, LeadLagCycles, RaiseLower,
  InterstartDelay), Util (Counter, Ramp, SineWave, Random, MinMaxAvg, MultiVibrator, StatusDemux), Constants,
  Conversion, Energy, String, and expression blocks (`kitControl:BqlExprComponent`: ExprMath, ExprLogic, Expr).
  Slots of any of them: `nweb.py type kitControl:<Name>`.
- **proven** (4.15) `kitControl:LoopPoint`: `loopAction` `reverse` = heating (output rises when the controlled
  variable is below the setpoint), `direct` = cooling. Output = `proportionalConstant` x (error +
  `integralConstant`/60 x integral of error): the integral constant is repeats per minute and is scaled by the
  gain (measured: gain 10, integral 0.2, error 1 -> +0.033 per second). Gain 0 gives no output at all, integral
  alone does nothing. Output is cut to `minimumOutput`..`maximumOutput`; `loopEnable` false -> `disableAction`
  (zero by default); action `resetIntegral`.
- **proven** (4.15) Links may form a loop (a block's output back into its own input, directly or through others):
  the latch and the first-order lag of `reference/blocks.md` rest on it.
- **proven** (4.15) BQL over everything with an output, control point or not (a `BooleanDelay` is none):
  `select slotPath, out, type from baja:Component where out != null`. The base component itself is not in the
  result, only what is below it.
- **seen** (4.15) Niagara has no IEC 61131-3 languages. Logic is components and links (the wire sheet), or Java in
  a Program object (below).
- **proven** (4.15) A Program object (`program:Program`, frozen `code` = `program:ProgramCode` with className
  `Prog_<32 hex>`, classFile = one class as a base64 Blob, dependencies `program-rt;nre;baja`, checksum, source;
  inputs and outputs as dynamic slots; the class extends `com.tridium.program.ProgramBase`) is made and changed
  without Workbench: compiled outside (Java 8 javac against baja.jar, nre.jar, program-rt.jar, `nprog.py`), it
  runs as soon as `apply` adds it; setting the whole `code` over BOX reloads it at once, one slot inside `code`
  does not. The station never compiles. Unsigned code runs (log "Program not signed"; `program.requireSigning`
  in system.properties, default false). Workbench's up-to-date check is the checksum (`source.hashCode()` XOR
  name and type name hashes of every dynamic property), matched on 13 palette programs.
- **proven** (4.15) The Program editor by keyboard: `nia.sh show <path> program:ProgramEditor`, F9 Save & Compile
  (javac `-profile compact3` of the Niagara JRE), Ctrl+F9 Compile, Ctrl+A Add Slot; the running Program takes the
  new code at once. Two Programs with the same class run independently (a class loader each).
- **proven** (4.15) `kitControl:BqlExprComponent` computes `expr` (`inA.value * 2 + 1 as 'out'`) over its dynamic
  slots, settable live; a bad expr: fault with the parser message in `faultCause`, `out` keeps its last value.
- **proven** (4.15, AHU01) LoopPoint: no integral wind-up; `disableAction` hold freezes output and integral
  (bumpless re-enable), minValue / maxValue load the integral with the limit. `OneShot` action `fire` gives a pulse.
  `Power`, `Exponential` work; `nbog.Block` now takes numbers on `in*` inputs of any type as status values (before:
  a plain property, silently wrong).
- **seen** (4.15) A block added live (`nweb.py add`) has no `wsAnnotation` slot: it cannot be placed afterwards.
- **proven** (4.15, conference floor) A template generated 8 times with its own bindings; `nbog.link_ext` links
  from a driver point and from another plant, resolved by `apply`; one shared pop-up page with relative ords per
  copy; a duct pressure reset from the most open damper into the AHU; one building schedule driving the AHU and
  the rooms (AHU stops within a second when it closes).
- **seen** (4.15) A link goes when its source is removed (apply --replace of the source plant); `MinMaxAvg` has no
  `out`; a `BooleanDelay` running keeps its old delay; history names collide across copies.
- **proven** (4.15) `nweb.py invoke <writable> override value=X`: the station sends only slots that differ from
  the default, so the override argument came back without its `value` slot; `patch()` adds it.
- **proven** (4.15) Safety-logic measurements (null inputs, in1 against emergencyOverride, facets checking operator writes but not links, a
  LoopPoint as integrator, sample and hold with a start value): blocks.md "Measured block behaviour".
- **proven** (4.15) A hold switched by a flag from the same value captures the bad value (link events have no
  order across paths); a rate limiter that feeds itself while bad holds. `NumericDelay` measured as a rate
  limiter, starting at 0. The `set` action refuses a value outside the facets; so does a property write of the fallback (measured again
  2026-12-10: "The value is too high", nothing written; an earlier version of this page said the property write was taken): look
  at the exit code, a test that throws the output away proves nothing. A PI
  from blocks with one-way tracking. blocks.md "Measured block behaviour".
- **proven** (4.15) **A writable point skips an input with a bad status.** `in10` = `21.0 {fault}` (or down, stale)
  is not valid: the point takes its next level and in the end its fallback, and reads `21.0 {ok} @ def`. A
  StatusDemux on its `out` never sees the fault: with a fallback VALUE a dead sensor looks healthy. Give a sensor
  input (and a display point whose input can be null) a null fallback: it then reads `- {null}`, and `nullStatus`
  tells. In nbog: `Node('status', value=nb.status('null'))` added to the `fallback` node.
- **proven** (4.15) **kitControl blocks pass only the null flag of their inputs** (`propagateFlags` = 40 hex): a
  NumericSwitch with `inTrue` `{fault}` gives `{ok}`. Set `propagateFlags` (baja:Status, hex mask,
  `nb.status('fault', 'down', 'stale', 'null')`) where a status must travel through a block.
- **proven** (4.15) kitControl's BooleanDelay does not start again when its delay is raised after it has elapsed. A
  hand-made timer ("count >= settable time") does: latch the elapsed state, reset it on a new start edge.
- **proven** (4.15) Programs that tick by themselves (`Clock.schedulePeriodically`), a model time factor, 54
  Programs generated and applied at once: blocks.md.
- **proven** (4.15) Two Programs that tick separately (a plant model and a plausibility check on its meters) see
  each other's steps out of phase: at a time factor one interval of the checker can hold two model steps, and a
  change of the time factor leaves one big step behind. A limit on deltas needs a margin of two of the largest
  recent steps plus 1 s: blocks.md, "A model time factor".
- **seen** (4.15) A Program that latched "the first good reading" as a meter base took the 0 its input read before
  the links arrived (after a slow apply) and judged every later reading implausible: blocks.md, "A Program with its own clock".
- **proven** (4.15) Test timing over a slow link: the gap between two reads reached 8 s wall (45 model s at time
  factor 5); a delay bound tighter than one read gap fails a correct station. blocks.md, "A test set".
- **proven** (4.15) Operator values written back after an apply: running energy totals count on between the write
  and the read back (no equality check on them); a write-back run later from an old file of saved values wrote stale values
  (classes, totals, a peak period's energy). blocks.md, "Operator values over an apply --replace".
- **seen** (4.15, `examples/pidtune`) `getString("x")` on a Program's own StatusString output threw; the execute
  ended there, and every output written after that line kept its last value with status ok (the tuner's PV and
  mode stood still, a test recorder fed from them saw no set value step). Read a StatusString slot as
  `((BStatusString) get("x")).getValue()`: blocks.md, "Program objects".
- **untested** A Program taking text through a `baja:StatusString` input slot linked from a StringWritable (a JSON
  message from an MQTT string point), parsed by hand in the one class.
- **untested** A station restart with a generated Program (config.bog holds it complete after a save), signed
  Programs, inner classes, ProgramAction slots, Robots.

- **proven** (4.15, PID auto-tuner, `examples/pidtune`) A Program resolves an ord to ANOTHER component and reads and
  writes it: `(BComponent) BOrd.make("station:|slot:/DHT/TC1_DHW/TC1").get(getComponent())` (import
  `javax.baja.naming`), `c.get("proportionalConstant")` as `BDouble`, `c.set(name, BDouble.make(v))`, an enum's
  `getTag()`, `c.invoke(c.getAction("set"), BDouble.make(0))` on a writable. 22 tuner Programs bound this way, no
  link into the bound loop. Resolve again when `!c.isRunning()` (an apply replaced it) and when the ord string
  changes: a component kept from before goes on being used after the ord is set elsewhere (seen in T12).
- **proven** (4.15) Driving a loop's output from outside: a link into the actuator point's `in9` (the LoopPoint keeps
  `in10`); a null `in9` hands back in the same tick; an override (`in8`) wins over it. A LoopPoint has no tracking:
  released while the error is large its P term moves the output by Kp x e at once (`examples/pidtune`, hand-back).
- **proven** (4.15) A LoopPoint does not hold on a null / faulted `controlledVariable`: its output went to its limit
  (heating), consistent with the PV taken as 0 (`examples/pidtune` T10). Gate `loopEnable` with the PV's status
  (`reference/blocks.md`).
- **proven** (4.15) A writable fed by a link skips an input of status fault and falls to its fallback: a model or
  sensor fault then reads as a healthy value unless the point has a null fallback (`nbog.null_fallback`); found
  again in `examples/pidtune` (the PV-bad test saw no bad PV until the fallback was made null).
- **seen** (4.15) A BOX session of `nweb.Box` expires when unused for some minutes ("Could not find Server
  Session"): a long test logs in again and opens a new Box (`examples/pidtune/bench.py`).

## Graphics (Px)

- **proven** (4.15) The station's file space `file:^` is the folder `shared` inside the station folder, not the
  station folder itself: `file:^px/Plant.px` = `...\stations\<name>\shared\px\Plant.px`. A file copied
  there is seen at once (`scripts/station.sh put`). A `PUT` to `/file/px/...` over the web answered 403 (also
  with the page's CSRF token as `x-niagara-csrfToken`): no web upload path found yet.
- **proven** (4.15) A Px view = a dynamic slot of type `baja:PxView` with `pxFile` = the file ord, on any
  component (`nweb.py pxview /Plant Overview file:^px/Plant.px`); its ord is `station:|slot:/Plant|view:Overview`.
  Relative ords in the Px (`slot:Setpoint`) resolve against that component.
- **proven** (4.15) A view is a slot among the component's children: a view named like a child folder REPLACES
  that folder (seen: `pxview /Site Peak ...` removed the folder `/Site/Peak` with its Programs and every link into
  it; the plant ran on without it and tests failed later with "no writable Peak/..."). `nweb.py pxview` now refuses
  to replace anything that is not a view. Name views apart from folders (`PeakPage`), or better put them in the
  generated program (`nbog.PxView`), so the apply brings them and a name clash shows in the BOG.
- **proven** (4.15) A generated Px renders in Workbench's Px Viewer with live values and working buttons
  (`scripts/npx.py`; everything that module writes was seen on screen and clicked).
- **proven** (4.15) Px shapes: `<Rect|Ellipse geom="x,y,w,h">`, `<Line geom="x1,y1 x2,y2">`,
  `<Polygon geom="x,y x,y ">`, `<Path geom="M.. L..">`, each with `fill`, `stroke`, `pen="6.0 capRound"`.
  Document order is drawing order.
- **proven** (4.15) `ObjectToString format="%out.value%"` on a point gives the number with the point's unit and
  precision ("58.0 °C"); no format gives the long form ("58.0 °C {ok} @ 10").
- **proven** (4.15) Any widget property follows a boolean through a binding child holding
  `<IBooleanToSimple name="<property>">` with `trueValue` / `falseValue` (`Brush`, `String`): `ValueBinding` on a
  shape (`fill`), `BoundLabelBinding` on a BoundLabel (`background`, `text`). Bind to `.../out`: that works for
  blocks that are not points too (a `BooleanDelay`).
- **proven** (4.15) `<ImageButton><ActionBinding ord="slot:Pt/set" widgetEvent="actionPerformed" actionArg="true"/>`
  invokes at once, without a dialog; `actionArg="6"` sets a NumericWritable.
  `<IncrementSetPointBinding ord="slot:Pt" increment="-1.0" widgetEvent="actionPerformed"/>` steps it.
- **proven** (4.15) `kitPx:Bargraph` (`min`, `max`, `orientation="horizontal"`, `valueVisible` /
  `scaleVisible="false"`) with a `ValueBinding` holding `<INumericToNumber name="value"/>`.
- **proven** (4.15) The canvas is centred in the viewer: with Workbench maximised on a 1400x1050 screen a
  1000x830 canvas starts at screen (376,140), a 1000x800 one at (376,156); a click on a button = canvas
  coordinate + that origin.
- **seen** (4.15) Real Px samples: `kitControl-rt.jar`, `rc/examples/px/*.px`. Slot lists of widgets and bindings:
  `nweb.py type kitPx:ActionBinding bajaui:Label ...`.
- **proven** (4.15) A library picture is `<BoundLabel image="module://<module>/<path>"/>` (natural size) or
  `<Picture image=".." scale="fitRatio"/>` (scaled; `none|fit|fitRatio|fitWidth|fitHeight`). SVG scales cleanly,
  bitmaps hold at 2x. `npx.py picture(..., scale=)`.
- **proven** (4.15) A two-state symbol (pump running / stopped): the same widget with a `ValueBinding` holding
  `<IBooleanToSimple name="image">` with two `Image` values. `npx.py symbol(...)`.
- **proven** (4.15) Animated GIFs play in the Px Viewer, at natural size and scaled: kitPxHvac
  `equipment/pump<Hot|Warm|Cold|Cool><Left|Right>True.gif` (the wheel turns; the `False` picture stands still),
  kitPxGraphics `Pumps/.../*_On.gif`.
- **proven** (4.15) The symbol libraries are folders of pictures inside modules; names and natural sizes are in the
  module's palette (`module.palette` in its `-wb.jar`, a BOG): kitPxHvac (GIF, animated pumps and fans, valves,
  exchangers, coils, ducts, pipe pieces), kitPxGraphics (larger PNG / animated GIF), kitPxN4svg (SVG, no animation
  seen). Pipes are drawn to the symbols' connection points. Measured, as fractions of the symbol's box: kitPxHvac
  pump 41x25: stubs at 0.31 (left) and 0.69 (right) of the height; `valves/globeValve2Way` 25x50: pipe axis at
  0.615; `equipment/heatExchangerPF` 60x80: top nozzles at x 0.223 / 0.622 standing up, bottom nozzles on the
  axis 0.854 pointing sideways. kitPxN4svg: `valve_2way_elec_top` pipe axis 0.615, `HeatExchanger_Plate` ports
  0.263 / 0.626, `pumps_inline_right` pipe axis 0.866.
- **proven** (4.15) Pipes that cross: `npx.py pipe(..., cut=<colour behind>)` on the pipe that stays whole leaves a
  gap in the pipes drawn before it; seen on screen.
- **proven** (4.15) Histories: a `history:NumericIntervalHistoryExt` child of a point, generated with `enabled`
  true and an `interval`, records as soon as it is in the station (`apply`): `active` true, `lastRecord` moving.
  The history takes the point's name; read it with `/ord?station:|history:^<name>|bql:select timestamp, value,
  status|view:file:ITableToCsv`.
- **proven** (4.15) Delete histories: BOX `history/deleteHistories` with `["history:/<station>/<name>", ...]` answers
  true; their records are gone (`nweb.py box history deleteHistories '[...]'`). A history stays when its point is removed.
- **proven** (4.15) A trend chart in a Px: `<WebWidget layout=".." js="view:webChart:ChartWidget">` with a
  `<WbViewBinding ord="slot:Point"/>` (a point with a history extension) or `ord="file:^charts/X.chart"`: a JSON
  file `{version, type:"webChart", settings:{}, model:{series:[{ord, chartType, color, enabled}]}}` with absolute
  ords, several series in one chart. Imports `bajaux` and `workbench` besides the usual. Renders in Workbench's
  Px Viewer with its tool bar. `npx.py chart`, `chart_file`.
- **proven** (4.15) A pop-up window: `<ImageButton><PopupBinding ord="station:|slot:/Plant|view:Trend"
  title=".." position="x,y" size="w,h"/></ImageButton>` (`npx.py popup`); the view opens in a window of its own
  over the page, both live. A page `<content><CanvasPane viewSize=".." scale="fitRatio">` without a ScrollPane
  scales into that window and shows no scroll bars (`Page(fit=True)`).
- **proven** (4.15) A button that opens another view: `<ImageButton text=".."><ValueBinding ord="slot:"
  hyperlink="station:|slot:/Plant|view:Trends"/></ImageButton>` (`npx.py link`); clicked, it works.
- **proven** (4.15, AHU01) Own animated GIFs from `file:^px/<plant>/` swapped by a boolean play in the Px Viewer
  (fans, air and water marks, blinking lamps; details in px.md). A 2-frame 500 ms GIF did not blink; 10 frames of
  100 ms did. PIL merges identical frames.
- **untested** Tabs and includes, the browser side (Hx / HTML5). A browser on the Workbench machine reached the
  station's login page but showed its content area blank.

- **proven** (4.15 Px Viewer) Px bindings reach a Program's dynamic slots: a `BoundLabelBinding` on `slot:Tuner` with
  format `%kp.value%` (or `%ltext%` for a plain String property); an `IBooleanToSimple` on a boolean slot
  (`slot:Tuner/marker`); a `Bargraph` on `slot:Tuner/progress`. A faceplate needs no mirror points.
  A literal `%` in such a format breaks it (the label shows `ERROR %...`): let the Program write the text.

## Drivers (details: `reference/drivers.md`)

- **proven** (4.15) Modbus TCP client, BACnet/IP client (static binding through a router entry) and MQTT client
  (anonymous broker, JSON through `jsonToolkit:JsonPath`) generated as BOG and applied live under `/Drivers`; one
  sensor read three ways agreed (22.8 degC, 27 %, 3678 mV).
- **proven** (4.15) BOX `makeLink` returns the link object Workbench would add, with a converter when the slot
  types differ (`baja:ConversionLink`); `nweb.py link` adds that. A plain `baja:Link` between different types is
  accepted but its target action fails ("Action failed: route(..)").
- **seen** (4.15) Who-Is from the station on the Workbench VM found no device: broadcast replies did not pass the
  Windows firewall of the VM; static binding works.

- **proven** (4.15) MQTT publish: `abstractMqttDriver:Mqtt*ObjectPublishExt` on writables, generated and applied
  live (numeric, boolean, string as plain text; enum untested); `retained` defaults to true; periodic resend only
  with `publishMessageOnChange` true; at connect every point sends what it holds. Details: `drivers.md`.
- **proven** (4.15) BOX `reg/getConcreteTypes "<type spec>"` lists every installed subtype with its slots (how to
  find a module's types); with `baja:Component` or `baja:Complex` as the base: "Security Exception".

## Schedules (details: `reference/schedules.md`)

- **proven** (4.15) Weekly Boolean/Numeric/Enum/String schedules, a CalendarSchedule and special events by date,
  date range and calendar reference, generated (`nsched.py`) and applied live; `out` linked into writables
  (`in16`) and logic flipped on time. A schedule added over BOX with only its type gets its whole tree from the
  station. Schedules need no service.
- **proven** (4.15) Precedence `in` > first special event in force > week > `defaultOutput`; an empty day or an
  entry without `effectiveValue` falls through; a null entry gives `out` {null}. `set <schedule>/in null` releases
  an override (status 40).
- **proven** (4.15) BOX refuses a schedule whose `schedule` slot comes without a type ("Unable to process
  request"); a weekday sent with a type runs its times on every day. Past-dated events are deleted on arrival
  (`cleanupExpiredEvents`); an unresolved calendar reference is silently never in force. **Removing or replacing a CalendarSchedule clears
  every ScheduleReference pointing to it** (`ref` null, "Reference: null"): add / remove entries inside the
  calendar instead, and read `ref` back after an apply. `nextTime` only looks `scanLimit` ahead (90 days): set
  `scanLimit` (baja:RelTime, ms) to ask a schedule for a change further away; with it a special event on 27 March
  / 30 October 2027 answered 07:00 +02:00 / +03:00 (local time with daylight saving).
- **proven** (4.15) Live changes act at once; schedules run on the station's clock and zone (`SystemService`).
- **untested** `station.sh load` with schedules, the Scheduler view, WeekAndDay/Custom dates, TriggerSchedule.

## Alarms (details: `reference/alarms.md`)

- **proven** (4.15) Alarm classes, a console recipient and their routing links go in live as one BOG applied under
  `/Services/AlarmService`; a route is a link from the class topic `alarm` to the recipient's `routeAlarm`. A new
  station has no recipient; every alarm is written to the database whether routed or not.
- **proven** (4.15) An unknown `alarmClass` name silently uses `defaultAlarmClass`.
- **proven** (4.15) The alarm database reads as CSV over `/ord?station:|alarm:|bql:...|view:file:ITableToCsv`
  (with `where`, `alarmData.<key>` columns); class counts by BQL `from alarm:AlarmClass`.
- **proven** (4.15) Ack, note, force clear and delete over the BOX channel `alarm` (`nweb.py alarms`); the return
  to normal reopens an acked record (needs a second ack with ackRequired 7).
- **proven** (4.15) `timeDelay`, `timeDelayToNormal`, deadband, inhibit with and without `inhibitTime`,
  escalation, BooleanChangeOfState, BooleanCommandFailure (feedback into `offnormalAlgorithm/feedbackValue`),
  StatusAlgorithm: measured, see `alarms.md`.
- **proven** (4.15) Removing a point leaves its alarm records open and counted; `clearRecords` removes them.
- **untested** Email and station recipients, routing of escalated alarms, formatting of `%...%` texts on display.

## Users, roles, tags (details: `reference/security.md`)

- **proven** (4.15) Category, role and user generated as BOGs and applied live; the station adds a user's web
  profile slots and a role's `hierarchy_RoleHierarchies` by itself. The category mask (`c`, hex, bit N-1) goes in
  with `apply` and is inherited by children; a role without `1=r` logs in to nothing (landing page 404).
- **proven** (4.15) Passwords: a generated user has none and cannot log in; set over BOX once a day at most.
- **proven** (4.15) Direct tags as dynamic `ns:name` slots; NEQL over `/ord?...|neql:...|view:file:ITableToCsv`.

## Changes and commissioning (details: `reference/changes.md`)

- **proven** (4.15) Which slot a write on a `control:NumericWritable` uses: action `set` -> `fallback` (level def,
  the lowest), `override` -> `in8`, `auto` -> `in8` null, `emergencyOverride` -> `in1`, `emergencyAuto` -> `in1` null
  (in8 still held then). `BooleanWritable` has `active` / `inactive` / `auto` and `emergencyActive` /
  `emergencyInactive` / `emergencyAuto`; `active` was measured to land in `in8`.
- **proven** (4.15) `active` / `inactive` over BOX without their `BooleanOverride` argument: refused with no
  message. With the default argument (`getActionParameterDefault`, permanent) they work.
- **proven** (4.15) `nweb.py change`: propose (flags: range, unit, implausible, large step, a higher level holding
  the point, level 1-7), apply with digest, station and drift checks, read-back and change log, undo of a run and
  of an entry, double undo refused; on set values, a boolean override and an emergency override of the conference
  room station; a bulk change of eight set values from one BQL query.
- **proven** (4.15) BQL `where name = 'C_Occ'` selects components by slot name; a BQL with the point itself as base
  returns no row (query its parent).
- **proven** (4.15) One BOX `loadSlots` of a folder with depth 3 to 8 returns the whole tree with every link in
  (Link slots) and out (`nk`): a room of 340 points and 727 links in 0.24 s.
- **proven** (4.15) Removing a component removes the links into other components with it; a link whose source ord
  names a missing slot path (`station:|slot:/Nowhere/X`) can be added and stays: that is how a dead link shows.
- **proven** (4.15) The station drops a BOX session that makes no call for some minutes (a 300 s wait: "Could not
  find Server Session"). A long-running script calls the session at least every 20 s, or logs in again (whether
  the web login itself had expired too: not measured).
- **proven** (Windows 11) Edge in headless mode prints a page to PDF in the logged-on user's session with its own
  `--user-data-dir`; started as SYSTEM through the guest agent it wrote nothing.
- **proven** (4.15) A property write of `fallback` or of an input `inN` is range checked like the `set` action
  (whole slot: refused without a message; its `value`: "The value is too high"). A batch with the value and the
  status of a status value: the value refused, the status set to ok anyway (in16 became `0.0 {ok}` and won over
  the fallback). `nweb.py set` sends the two apart now, the status only after the value was taken.
- **proven** (4.15) An undo to an old value outside facets narrowed since is refused by the station; `change undo`
  names it in its list first.
- **untested** The release retry on a new session after a failed release and the RELEASE FAILED list; the commissioning marks for fault, down
  and stale (read from the status words, seen only for null and overridden); enum and string points; a JACE.

## Workbench

- **seen** A program started from `vm.sh ui` with a plain `Start-Process` gets a hidden window;
  `-WindowStyle Maximized` shows it.
- **seen** (Windows) Windows Update's "restart at hh.mm" dialog came up over Workbench twice during one long test
  on the bench machine; "Another time" puts it off. Look at a screenshot before clicking on positions.

- **proven** (4.15) Any view opens from the keyboard: Ctrl+L is "open ord"; type the ord, Enter. A station on the
  same machine: `local:|foxs:|station:|slot:/Path|view:wiresheet:WireSheet` (wire sheet with live values),
  `|view:<name of a Px view slot>`, `|view:workbench:PropertySheet`. Ctrl+L does nothing while a text field has
  the focus (after a log-on the search box top right has it): click the empty part of the locator bar first.
  `scripts/nia.sh show <slot path> [view]` does all of it.
- **proven** (4.15) The first station connection asks to accept the station's certificate, then for the user,
  then the password with "Remember these credentials": ticked, later connections ask nothing.
- **proven** (4.15) When the station session of Workbench has expired, the view shows "Cannot display page /
  Session expired due to inactivity" and a log-on dialog with the remembered credentials filled in: one click on
  its OK button reconnects (no password to type). `nia.sh show` types into whatever is there: look at its
  screenshot, and if that dialog is up, click OK and show again.
- **proven** (4.15) A station user is logged off after 15 minutes without activity (user's `autoLogoffSettings`,
  default period of the UserService 900000 ms): Workbench then shows "logged out due to inactivity" and the next
  `nia.sh show` lands in that dialog. For a bench or a recording switch it off for the engineering user:
  `nweb.py set /Services/UserService/<user>/autoLogoffSettings/autoLogoffEnabled false`, then `nweb.py save`.
  Whether Workbench reconnects by itself on the next ord with remembered credentials: **untested**.
- **proven** (4.15) The wire sheet's toolbar has zoom in / zoom out / reset (`nia.sh zoom out 2`); a sheet opens
  at 100 % each time. Hiding the side bar gives more room: Window > Side Bars > Show Side Bar, by hand (the
  sub-menu opens only when the pointer comes onto "Side Bars" from another item of the menu).
- **proven** (4.15) Blocks generated with `wsAnnotation` (x, y, width in grid units) sit on the wire sheet where
  the generator put them; links are routed by Workbench.

- **untested** Workbench is a Java Swing program: Windows UI Automation probably sees little without the Java
  Access Bridge. **proven** (4.15): clicks on positions from screenshots work (`scripts/vm.sh gui`), menus and
  wizards answer to them.
- **proven** (4.15, Windows) Processes: `wb_w` (Workbench), `niagarad` (platform daemon, a Windows service
  "Niagara"), `station` (one per running station). `wb.exe`, `plat.exe`, `station.exe`, `nre.exe` are console
  programs in `<niagara home>\bin`.
- **proven** (4.15) The first platform connection from Workbench asks to accept the daemon's self-signed
  certificate (Identity Verification), then for the platform user and password.

## Transport (carried over from other skills built on this transport)

- **proven** (Proxmox transport) `vm.sh: guest exec failed: ... qga command 'guest-exec-status' failed - got
  timeout` (exit 1) means the answer was lost, not that the command did not run: a `gui` call's clicks and keys
  had been sent. Take a screenshot before repeating a `gui` call; a `get` or a read can simply be repeated.

- **proven** (in other skills built on this transport, not yet on a Niagara machine) The guest agent of a Proxmox VM
  drops large outputs: `vm.sh get` reads in 240 kB pieces, `put` writes in 700 kB pieces.
- **seen** (in another skill built on this transport) After a guest command ran out of time, a later call could
  receive that command's late output. `vm.sh` therefore prints a marker of its own at the start of every remote call
  and drops any answer without it (exit 3); timed-out guest pids are kept and their results collected and thrown away
  on the next call. The marker check is tested against a simulated transport only.
- **seen** (in another skill built on this transport, under load) Two faults of the guest-agent transport, fixed in
  `vm.sh`:
  1. *A command ran more than once.* When the guest agent answers "not running", `vm.sh` waits and sends the request
     again; normally the agent never got it. Under load it can also go quiet *after* it has started the command, and
     then the repeat starts it a second time (one setup was started three times). An earlier guard here refused to
     repeat only when the refusal came after more than 20 s, which misses a quick one. Now `ps`, `ui` and `pipe` carry
     a start token of their own: the first request creates a file named after it on the Windows machine, a repeat of
     the same request finds the file and stops with exit 126 ("ALREADY STARTED ... not run twice"). The command's
     output is then lost: look at the machine before asking again. Reads and file pieces carry no token: repeating
     them is harmless.
     The same fault one level up: when the agent stays quiet through all six tries (a minute), the first request may
     have started the command, or the VM is off, starting or hung; `vm.sh` cannot tell which. It ends with
     `MAY HAVE STARTED`, exit 123: look at the machine before sending the command again, because a new call carries a
     new start token and would run it a second time. (Before, this read "the machine does not answer", exit 1, which
     sounded like "nothing ran".) Tested offline only.
  2. *A call returned the output of an earlier one, with exit code 0.* Probable cause: a command that ran out of time
     leaves its result in the guest agent, and the agent can hand it to a later request. The per-call marker above
     already refused such answers; one form of the timed-out answer (`"exited": 0` with a pid) was not recognised as
     a timeout and ended as a silent exit 1. It now counts as a timeout (exit 124, pid kept and drained).
  Before the fix, a command that ran out of time in that form ended with exit code 1 and no output; exit code 0
  came only with the stale answer of another command.
  `put` wrote its pieces in append mode, so a piece sent twice was written twice. Each piece now goes to its own
  offset in a file opened without truncating it (a late repeat of the first piece must not cut the file short), the
  file is cut to the full size at the end. `put` stops at the first piece that fails and then compares a SHA-256 of
  the whole file there with the local one (the size alone would hide a missing piece: zeros fill it); `get` compares
  the size. Exit 1 on a mismatch.
  A byte-order mark in front of the marker line is ignored, so it does not drop a good answer.
- Exit codes of the transport: 3 (answer dropped), 123 (no answer for a minute: may have started, look first), 124
  (out of time, still runs), 125 (start token or script file could not be
  written, or the script did not start, nothing ran; also `ui` BUSY: the previous desktop script still runs, nothing
  was started; end a hung one with `vm.sh stopui`: it ends the PowerShell process that runs `run\ui-<id>.ps1`, and the task
  then ends by itself. Stopping only the scheduled task is not enough: ui is free again, but the script goes on and
  can still click. Programs the script started stay), 126 (repeat refused). A script of your own can exit with the
  same numbers: go by the message, not the code alone. The transport's own messages start with `vm.sh:` on stderr;
  `ALREADY STARTED` (126), `BUSY` and the token-write failure (125) come from the Windows side, on stdout.
  Proxmox transport only: a `pipe` script that does not parse (or starts with `using` or
  `#requires`) prints nothing, not even the marker: `NOT STARTED`, exit 125, with PowerShell's parse error; it never
  ran (not when the guest agent reports the output as truncated: then it may have run). Before, this was a bare exit
  1 without a word (seen on the VM). Over ssh such a script still ends with PowerShell's exit code. `ps` and `ui` run
  the script from a file after the marker, so their parse errors come back as an ordinary answer. Errors PowerShell
  writes as CLIXML now reach stderr as plain text; before, they were dropped.
- **proven** (4.15 Workbench VM, Proxmox transport, 2026-12-25) The fixes above, live: a command whose first request
  was started and then reported as "guest agent is not running" was refused on the repeat (126) and ran once (the
  quiet agent was simulated by a wrapper around ssh that let the first request run to its end; a repeat while the
  first is still starting is covered by the atomic file creation of the token, not tested live); after
  a call that ran out of time (124), the next call got its own output, also with the timed-out pid forgotten so that
  only the marker stood between; `put` and `get` of 1.5 MB (three pieces), a shorter file over it and an empty file
  came back byte for byte; a hung `ui` script: BUSY for the elevated `ui`, `stopui` ended it, `ui` was free again.
  Once the guest agent answered a 700 kB `put` piece with `guest-exec failed - got timeout`: `put` stopped with
  "not complete" (exit 1), and the same `put` repeated went through. The offline tests (a stand-in for the Proxmox
  host) fail 11 of 16 against the script before these fixes.
