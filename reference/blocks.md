# Blocks and recipes

What the wire sheet is made of, and how to get the things it has no block for. Niagara 4.15; marks as in
`findings.md`. Slots, types, defaults and actions of any block: `scripts/nia.sh web type kitControl:<Name>`.

## Points (module `control`)

| Type | Use |
|---|---|
| `control:NumericWritable`, `BooleanWritable`, `EnumWritable`, `StringWritable` | a value an operator or a link can set: 16 priority inputs `in1`..`in16` (lower number wins), `fallback`, actions `set` (writes `fallback`), `override`, `auto`, `emergencyOverride`, `emergencyAuto`. Link logic into `in10` (or `in16`), keep the low numbers for the operator. `out` shows value, status and the active level (`@ 10`, `@ def`). |
| `control:NumericPoint`, `BooleanPoint` | read-only point (with a proxy extension: a driver's input) |

Use a writable as the last block of every output (valve command, pump command, alarm relay): the operator can
override it, and a driver's output point can replace it later without touching the logic.

## kitControl

- **Math**: `Add`, `Subtract`, `Multiply`, `Divide`, `Average`, `Minimum`, `Maximum` (inputs `inA`..`inD`, unused
  ones are ignored), `AbsValue`, `Negative`, `Limiter` (`inMin`, `inMax`: plain numbers, not linkable),
  `Reset` (line through two points, `inputLowLimit`/`inputHighLimit` -> `outputLowLimit`/`outputHighLimit`, held at
  the ends: all five are linkable), `Line`, `Derivative`, `Power`, `SquareRoot`, trigonometry.
- **Logic**: `And`, `Or`, `Xor`, `Nand`, `Nor` (`inA`..`inD`), `Not` (`in`), `GreaterThan`, `GreaterThanEqual`,
  `LessThan`, `LessThanEqual`, `Equal`, `NotEqual` (`inA` against `inB`), `Hysteresis`.
- **Switches**: `NumericSwitch`, `BooleanSwitch`, `EnumSwitch` (`inSwitch` true -> `inTrue`, else `inFalse`),
  `NumericSelect`, `BooleanSelect` (one of several by a number).
- **Timer**: `BooleanDelay` (`onDelay`, `offDelay` in ms; outputs `out` and `outNot`), `OneShot` (a pulse of
  `time` ms on a rising `in`, or by its action `fire`: a page button on `slot:.../Reset_Pulse/fire` gives a one-press
  reset with nothing to clear afterwards; **proven** AHU01), `NumericDelay`
  (a rate limiter: `maxStepSize` per `updateTime`), `CurrentTime`, `TimeDifference`.
- **Latches**: `BooleanLatch`, `NumericLatch` (slots `in`, `clock`, action `latch`: sample and hold by the look of
  it, not set/reset; untested).
- **HVAC**: `LoopPoint` (PID), `Tstat`, `SequenceLinear`, `SequenceBinary`, `LeadLagRuntime`, `LeadLagCycles`,
  `RaiseLower`, `InterstartDelayMaster` / `Control`.
- **Math**: `Add`, `Subtract`, `Multiply`, `Divide`, `Power` (`inA` to the power `inB`), `Exponential` (e to the
  `inA`), `SquareRoot`, `AbsValue`, `Negative`, `Average`, `Minimum`, `Maximum`.
- **Util**: `Counter`, `Ramp`, `SineWave`, `Random`, `MinMaxAvg`, `MultiVibrator`, `StatusDemux`.
- **Constants** (`NumericConst`, `BooleanConst`), **Conversion** (`StatusNumericToDouble` and the like: between
  status values and plain numbers, needed to link into a plain property), **Energy**, **String**, and expression
  blocks (`kitControl:BqlExprComponent`: see "Java and expressions in a block" below).

Inputs are status values (`baja:StatusNumeric`, `StatusBoolean`): value plus status. An input nobody set is
`{null}` and is left out of the calculation. A constant on an input: write the value into the generated BOG
(`nbog.Block('Multiply', inB=3.66)`), or on a running station `nweb.py set <block>/inB 3.66` (sets value and status).
Times (`onDelay`, `executeTime`) are milliseconds (`nbog.reltime(seconds)`). Tuning values of a `LoopPoint` and the
limits of a `Limiter` are plain numbers on the block: set them, they cannot be linked without a conversion block.

## kitControl:LoopPoint (**proven**, measured)

`out = proportionalConstant x (error + integralConstant / 60 x integral of error dt)`, cut to
`minimumOutput`..`maximumOutput`.

- `loopAction` `reverse`: heating, the output rises when `controlledVariable` is below `setpoint`. `direct`: cooling.
- `integralConstant` is repeats per minute: integral time Ti seconds = `60 / Ti`. It is scaled by the gain: with
  gain 0 there is no output at all.
- A proportional band Xp (units of the value for 0..100 %) = gain `100 / Xp`.
- `loopEnable` false: output per `disableAction` (zero by default). Action `resetIntegral`. `executeTime` is the
  calculation interval. There is no dead band.
- **No integral wind-up**: the integral stays inside `minimumOutput`..`maximumOutput`. Gain 2, Ti 20 s, saturated
  at 100 % for 60 s, then error -10: the output fell at once to 80.
- `disableAction` (`zero` default, `hold`, `minValue`, `maxValue`) sets the output while disabled **and the
  integral it restarts from**: `hold` freezes both (re-enabled, only the P term moves it: bumpless); `minValue` /
  `maxValue` load the integral with that limit; `zero` starts from 0. A stage of a sequence: `hold` (it leaves at
  0 or 100 % and takes over from there). A fan pressure controller: `minValue` with `minimumOutput` = the minimum
  speed. A LoopPoint cannot be preloaded with another value: hold the output with a `NumericSwitch` behind it.
- `bias`, `rampTime`: plain numbers, not tried.

## Recipes (`scripts/nbog.py`, each adds its blocks to a folder and returns the result block)

| Call | What it builds |
|---|---|
| `nbog.pid(f, name, setpoint, value, enable=, pband=, ti=)` | a `LoopPoint` as PI controller with the conversions above |
| `nbog.lag(f, name, src, tau)` | first-order lag of `tau` seconds (filter, plant time constant): a `LoopPoint` that controls its own output to the input, gain 0.05, integral `1200 / tau`. Starts at 0 after a station start and after every `apply --replace`: a slow filter (900 s) then needs most of an hour, so for a test shorten it on the running station (`set <lag>/integralConstant 60` = 20 s), say so, and put it back. A whole model of lags starting at 0 trips protection logic at once (a return water of 0 degC sets a freeze latch): have the generator write every lag's path and tau to a file, and a settle step that sets each `integralConstant` to 120, waits 2 min, puts back `1200 / tau` and gives a reset. **proven**: 8 s, 30 s and 900 s lags settle on their input |
| `nbog.out_of_range(f, name, src, lo, hi)` | `src < lo or src > hi`; limits as numbers or points |
| `nbog.delay_on(f, name, src, seconds)` | true after `src` was true that long (`BooleanDelay`, off at once) |
| `nbog.latch(f, name, set, reset)` | reset-dominant latch from `Or`, `Not`, `And` with the output fed back (**proven**: link loops are allowed) |

A three-point curve: two `Reset` blocks (one per segment) and a `NumericSwitch` on "input above the middle point";
`Maximum` / `Minimum` with linked limits after it instead of a `Limiter`.

A plant model for a bench without I/O is the same material: `Add` / `Multiply` / `Divide` for the static part,
`nbog.lag` for each time constant, writables for what the operator of the model sets (outdoor temperature, load,
trips). Link the model's outputs into `in10` of the controller's input points.

## A template repeated per room or unit (**proven** 4.15: 8 conference rooms, 1600 components, 2029 links)

- One Python function makes the whole folder: `room(parent, name, bindings, params)`; a JSON file lists the copies
  (name, size, limits, plan position, bindings). Same block names in every copy, so pages, tests and history
  queries work on any copy. Sub-folders per job (`IO`, `Set`, `Ctrl`, `Alarms`, `SIM`) keep each sheet at 40 to 60
  blocks.
- **Bindings**: every input is a writable point whose `in10` is linked from its source: the model in the file, or a
  component already in the station by its slot path, `nbog.link_ext(pt, 'in10', '/Drivers/Net/Dev/points/T')`
  (a driver point, another plant's value; outputs the same way into another plant's writable). `nweb.py apply`
  resolves the path on the station (**proven**). A link goes when its source is removed: after an
  `apply --replace` of the source plant, apply the copies again.
- Histories: give each copy's history extension its own name (`NumericIntervalHistoryExt(.., history='CR103_T')`),
  or the copies' histories collide.
- Floor aggregates: `kitControl:MinMaxAvg` per quantity (inputs `inA`..`inJ`, `numberValues` = how many used;
  outputs `min`, `max`, `avg`, **no `out`**: link each into a NumericWritable to read or show it). A sum (occupied
  rooms, total airflow) = `avg x numberValues`.
- Words for a page: chained `StringSwitch` (`inSwitch`, `inTrue`, `inFalse`) gives occupied / standby /
  unoccupied. A sensor's status into logic: `StatusDemux` (`fault`, `down`, `stale`, `nullStatus`).

## A plant that feeds another: duct pressure reset (**proven** 4.15)

The most open VAV damper (`MinMaxAvg` max) into a `LoopPoint`, direct acting, set value 85 %; the controlled value
replaced by the set value while the damper is inside 70..90 % (a `NumericSwitch`: the PI holds); output limits =
the pressure limits (50..150 Pa), `disableAction` hold, enabled while the AHU runs; the output into the AHU's
writable for an external set value, used there only with its enable on and inside its own limits. Empty floor:
trimmed to 50 Pa; five crowded rooms (damper 94 %): raised to 69 Pa, damper back to 86 %.

## The wire sheet (**proven**, measured by a fresh agent)

- `.at(x, y, w)` is in wire sheet units: 1 unit = 12 pixels at 100 % zoom. A block is its width `w` wide (10 fits
  most names). Its height: two header lines (name, type), then one row per slot it shows. A NumericWritable or
  BooleanWritable always shows Out, In10 and In16 (6 units with its footer); a switch always shows its three
  inputs; compare and logic blocks always In A and In B; a `Reset` with linked limits five rows. Rows for other
  inputs appear only when they are linked: a constant written into `inC` of an `Add` works but is not on the
  sheet. A vertical pitch of 7 between writables and simple blocks and of 9 to 10 after a `Reset` or `LoopPoint`
  keeps them apart.
- Columns: a pitch of at least 12 for blocks 10 wide (14 is comfortable). With only 1 unit between columns a
  link between blocks at different heights is drawn as two stubs instead of a wire.
- With Workbench maximised on a 1400x1050 screen and the side bar shown, the sheet shows about 83 x 66 units
  (about 100 x 80 after `nia.sh zoom out 2`, about 120 x 95 after `zoom out 3`: plan for 100 x 80). The sheet's thumbnail covers its top right corner (about 13 x 11 units at
  100 %): keep that corner free, or the last column's top block hides under it. Lay a folder out in columns,
  inputs and set values left, outputs right, and split a controller into folders before a sheet gets wider.
- Get the layout right before testing: `apply --replace` restarts every lag and controller in what it replaces.
  To move one block on the running station instead: `nweb.py set <block>/wsAnnotation 30,12,10 --type
  baja:WsAnnotation` (only a block that came with a position: one added live with `nweb.py add` has no
  `wsAnnotation` slot, "Slot doesn't exist", and sits at the sheet's origin; re-apply the generated BOG).
- A folder of 150 blocks in 12 columns is too wide to read: split a controller into sub-folders of 40 to 60.
- The recipes place their blocks relative to `x, y`: `out_of_range` and `latch` put the result block one column
  to the right (`dx=14`: pass your column pitch). Any block can be moved afterwards with `.at()`.

## Seen on the bench

- `kitControl:Reset` with a falling output (58 at -20 down to 41 at 0) works, and holds the end values outside
  its input range.
- Changing `integralConstant` of an `nbog.lag` block on the running station is bumpless: the output stays.
- A constant written into the BOG (`Block('Multiply', inB=0.5)`) is `{ok}` after `nweb.py apply`.
- After `override` and `auto` on a writable, its `in8` keeps the override value with status null in config.bog:
  harmless, but a saved station then differs from its generator.

## Reading and testing

- `scripts/nia.sh points /Folder`: everything with an `out`, with status. Anything not `{ok}` is a finding
  (`{null}`: an input that was never wired or set; `{fault}`; `{down}`, `{stale}`: a driver).
- `scripts/nia.sh web watch /Folder A,B,C --seconds 60 --every 5`: a table over time.
- `scripts/nia.sh web wait /Folder/Point 57.5 58.5 --hold 10 --timeout 300`: until settled; exit 1 at the timeout.
  A boolean compares as `true` / `false`, not as its facet text (on/off) that the page shows. In a test script
  check the exit code of `wait` itself, not of a pipe after it (`wait ... | tail -1` always succeeds).
- `scripts/nia.sh web invoke /Folder/Point set 6` on the model's inputs is the test stimulus; `override` /
  `auto` on an output forces and releases it.
- `scripts/nia.sh web audit 20`: the station's own record of who changed or invoked what and when: proof that a
  click on a graphic's button arrived (an `Invoked ... set` at that time), and of changes that were not yours. A
  click and a command by the same user look the same in it; only the time tells them apart.
- A test that must wait out a long time set value (a 900 s filter, a 600 s alarm delay): shorten that one
  property on the running station, say so, test, put it back, read it back. A `BooleanDelay` keeps the delay it
  started with: after shortening, give the input a new edge.
- A lag with a physical floor as `minimumOutput` (room 10 degC, CO2 400 ppm) starts there after a load, not at 0.
- A clean trend after a load: `nweb.py box history deleteHistories` for the copy's histories; the extension starts a
  new one at once.

## Java and expressions in a block

### Program objects: `program:Program` (**proven** 4.15, without Workbench)

A Program is a component with Java inside: `code` (`program:ProgramCode`: `className`, `classFile` = the compiled
class as base64, `dependencies`, `checksum`, `source`) plus dynamic slots of your choice as inputs and outputs. The
station runs the class it is given; it never compiles. `scripts/nprog.py` compiles (a Java 8 javac against the
station's `baja.jar`, `nre.jar`, `program-rt.jar`, fetched once from the Workbench machine into
`~/.niagara/program-jars` or `NIA_PROGRAM_JARS`), and the Program goes in with the rest of a generated BOG:

```python
import nprog
SRC = """public void onStart() throws Exception { onExecute(); }
public void onExecute() throws Exception {
  BStatusNumeric a = getInA();
  setOut(new BStatusNumeric(a.getValue() * 2 + 1, a.getStatus()));
}
public void onStop() throws Exception { }"""
calc = f.add(nprog.program('Calc', SRC, [['inA', 'baja:StatusNumeric', 'xs', 0.0],
                                         ['out', 'baja:StatusNumeric', 'rs', 0.0]], at=(16, 2, 10)))
nbog.link(ina, 'out', calc, 'inA'); nbog.link(calc, 'out', result, 'in10')
```

```
scripts/nia.sh web program set /Logic/Calc calc.java     # new source into the running Program: reloads at once
scripts/nia.sh web program show /Logic/Calc              # its slots and code
```

- The source is what the Program editor shows: methods only; a getter and a setter per dynamic slot are made.
  Default imports: java.util, javax.baja.nre.util, javax.baja.sys, javax.baja.status, javax.baja.util,
  com.tridium.program; more with `imports=['module:package']`. One class only: no inner or anonymous classes, no
  lambdas.
- Slot flags: `x` (executeOnChange: a change runs `onExecute`), `s` (on the wire sheet), `r` (read-only for
  users). Action `execute` runs it by hand.
- Only setting the **whole** `code` reloads (onStop, new class, onStart): `program set` does that. Setting one slot
  inside `code` leaves the old class running.
- Unsigned code runs (console: "Program not signed") unless `system.properties` sets `program.requireSigning=true`.
- Workbench's Program editor (`nia.sh show <path> program:ProgramEditor`) shows a generated Program "up-to-date":
  the checksum is Workbench's (source and every dynamic property, links and wsAnnotation included). By hand in
  Workbench instead: put the source in with `nweb.py set <path>/code/source "<text>" --type baja:String`, open the
  editor, click into the text, F9 (Save & Compile; F4 hides the console it opens). Ctrl+A there is "Add Slot".
- Two Programs with the same compiled class run independently (a class loader each): copy them as BOG text.
- Use a Program for state machines, string work, lookups; keep plain control logic in kitControl blocks.

### Expression block: `kitControl:BqlExprComponent` (**proven** 4.15)

`expr` = one BQL expression over the block's own dynamic slots, ending in `as '<out slot>'`:

```python
e = f.add(nbog.comp('Scale', 'kitControl:BqlExprComponent')).at(16, 2, 12)
e.set('expr', "inA.value * 2 + 1 as 'out'")
for n, fl in (('inA', 'sx'), ('out', 'rs')):
    v = nbog.status_value('numeric', 0.0); v.name, v.flags = n, fl; e.add(v)
```

- StatusNumeric slots (`inA.value`) take plain links. The palette's ExprMath uses `baja:Double` slots (`inA`): those
  need a conversion link (`nweb.py link` on the running station), not `nbog.link`.
- `+ - * / %`, parentheses, comparisons (`>` gives 0 into a numeric out); no `? :`, no method calls. `expr` can be
  set live.
- A bad `expr`: block status fault, `faultCause` = the parser's message, `out` keeps its last value with status ok:
  read `faultCause` after every change. Without `as '<slot>'` it writes nothing and reports nothing.

### Traps

| Symptom | Cause |
|---|---|
| Program `out` frozen at its last value, status ok, inputs do nothing | the class did not load (wrong className, empty classFile, class for Java above 8): console `SEVERE [sys.program] Cannot load program code` (`station.sh watch <name> 30`) |
| new source set, old behaviour stays | only a slot inside `code` was set: use `program set` |
| editor says "out-of-date" | source or dynamic slots changed after the compile (a new link changes the checksum): harmless for the station |
| no run on an input change | the input lacks flag `x` |
| expression `out` stays, status ok | bad `expr`: read `faultCause` |

