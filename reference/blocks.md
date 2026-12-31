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
- **A LoopPoint does not hold on a bad `controlledVariable`** (measured 4.15, `examples/pidtune` T10): a heating loop
  at set value 50 % with gain 2 went to its output limit (100 %) when its PV went bad, consistent with the PV taken
  as 0. Do NOT feed the sensor's fault flag straight into `loopEnable`: one bad sample then switches the loop off
  (with `disableAction zero` the output drops to 0 and the integral restarts: measured on `examples/dh-ex2`, the
  heating valve more than 1 % off for about 3 min after ONE out-of-range write), and with `hold` the loop holds the
  output it computed from the last, often wild, sample before the fault. Give the loop the last good value instead,
  at once and moved at most a small step per sample (a rate limiter whose input is its own output while the sensor
  is bad, as `examples/confroom` `T_Good`), and let the fault, its alarm and the safe state follow after a delay.
- No tracking input: a LoopPoint cannot follow an output someone else drove. For a hand-back without a bump, hold it
  (`disableAction hold`) while the other source drives, or hand back where the error is near 0.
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

**Two sources read at different instants** (a main meter and the currents of the loads behind it): their
difference jumps for one cycle when a load changes. A median over a few seconds removes the jump; a max over a
window makes the opposite error (seen offline, in an emulator of the generated folder).

**Hysteresis from compare blocks** (on below set - 5 K, off at set): `LessThan`, `GreaterThanEqual` and a
reset-dominant latch (`nbog.latch`), with a `StatusDemux` on the sensor so a dead sensor reads "off": 11 blocks.
`kitControl:Hysteresis` exists but its slots are not measured here (`nweb.py type kitControl:Hysteresis`).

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
- **Operator values over an `apply --replace`** (**proven** 4.15, a chiller plant: 107 values): the apply puts
  every set value back to the generated default and every Program counter to 0. A small script around the apply
  reads them before (one BQL per type: `select slotPath, fallback.value from control:NumericWritable`, the
  counters as Program slots), writes back what differs after (`set <point>/fallback`, `set <Program>/<slot>`),
  reads again and fails on a mismatch. It must stop BEFORE the apply when a value does not parse. Keep only what
  an operator owns (a `Set` folder, each unit's mode and limits, run hours and starts); never test inputs.
  Counters run on while you write: judge hours on "not less, at most a little more". A Program that keeps a
  counter in a Java field and reads its slot only in `onStart` overwrites the written value on its next tick
  (seen: free-cooling hours lost): each tick, take the slot when it differs from what the Program last wrote.
  Running energy totals count on between the write and the read back: never assert equality on them, judge
  "not less, at most what the plant can add in that time" (**proven** 4.15). The file of saved values belongs to ONE apply:
  never run the write-back later from an old one, it writes stale values (seen: alarm classes, energy totals,
  a peak period's energy). After an apply that timed out, write back the values saved before the first try, not
  values read from the half-applied plant.
- **Unit types** (pump, chiller, valve): the same function with the same block names per unit, a `PxView
  'Faceplate'` in every unit folder pointing at ONE Px file per type with relative ords: one faceplate serves
  every instance (**proven**: 5 pumps, 2 chillers; `px.md`, pop-ups). Put the interlock after the operator's
  point: `Cmd` (writable, an override goes there) AND the interlocks = `Cmd_Out` to the drive.
- **Per-unit parts in the unit's folder.** A unit's test inputs, monitor outputs and model parts go into the
  unit's own sub-folder (or one folder per unit), never into a shared `Test` or `Model` folder that grows with the
  unit list (seen offline: 3 units fine, 12 units gave shared folders of 193 and 70 blocks).
- Words for a page: chained `StringSwitch` (`inSwitch`, `inTrue`, `inFalse`) gives occupied / standby /
  unoccupied. A sensor's status into logic: `StatusDemux` (`fault`, `down`, `stale`, `nullStatus`).

## A plant that feeds another: duct pressure reset (**proven** 4.15)

The most open VAV damper (`MinMaxAvg` max) into a `LoopPoint`, direct acting, set value 85 %; the controlled value
replaced by the set value while the damper is inside 70..90 % (a `NumericSwitch`: the PI holds); output limits =
the pressure limits (50..150 Pa), `disableAction` hold, enabled while the AHU runs; the output into the AHU's
writable for an external set value, used there only with its enable on and inside its own limits. Empty floor:
trimmed to 50 Pa; five crowded rooms (damper 94 %): raised to 69 Pa, damper back to 86 %.

**Check a fixed output from the requirement against the model at part load.** A chiller plant's partial free
cooling "valve 100 %, fans 100 %" would have cooled the return 5 K below the chillers' set value at part load and
taken the exchanger's water under its frost limit on cold days (worked out from the model's formulas before the
first run). What holds (**proven** 4.15 by test): fans 100 %, the valve by a PI on the mixed water temperature at
the chillers' leaving set value (fully open whenever the exchanger cannot reach it, which is the requirement's
case), starting from 0 % without a jump; and a guard that keeps the valve shut while the free-cooling source is
not at least 0.5 K colder than the return (a mode with a minimum time can outlast the conditions that started it).

**A limit given as "x %/K below a temperature" is taken off the command, not put on it as a cap.** A cap (100 % at
the limit temperature, falling by x %/K) does nothing while the command is small, and a valve with a strong source
behind it works in its lowest few % (seen: glycol at -19 degC, 1 % of valve = 9 kW, frost trip with the valve at
3 % and the cap at 60 %). `Maximum(command + ramp - 100, 0)` with the same `Reset` ramp shuts a small opening
within a fraction of a K (**proven** 4.15 by test: an hour at -25 degC, no trip); the loop's PI must track the
real output, or it winds up against the cut. Work out the gain at the coldest case before the first run: kW per %
of valve against the smallest load.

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

## Measured block behaviour for safety logic (**proven** 4.15 unless marked)

- **Null inputs**: `MinMaxAvg` leaves a `{null}` input out (10, 20, null -> min 10, max 20, avg 15; `numberValues`
  unchanged). With every input null it gives min `nan`, max `-inf`, avg `nan` with status ok: switch the outputs to
  null yourself when no input is good. A `NumericSwitch` passes the status of the input it selects: a constant
  with status null on `inTrue` is how a faulted value is kept out of an aggregate.
- **A null input is left out of `And` / `Or`**: an And of a dead command and a permissive is the permissive alone,
  so `And(Cmd, Not(Shed))` switches a load ON when the link into `Cmd` is dead. For a final command use a switch
  that passes the command's status: `BooleanSwitch(inSwitch = Shed, inTrue = false, inFalse = Cmd)`, and the
  consumer reads null as off (the switch passing the null on is **untested**).
- **A writable point SKIPS an input with a bad status, it does not pass it on.** A NumericWritable with `in10` =
  `21.0 {fault}` reads its next level, in the end the fallback: `21.0 {ok} @ def`. A sensor input with a fallback
  VALUE turns a dead sensor, or a link that was never made, into a healthy-looking number (seen: a room at "21.0
  ok" with its sensor dead; a duct pressure at "80 Pa ok" with its link cut; a main meter with a fault status read
  "0 A ok" and would have given the car chargers the whole fuse). Give EVERY point that is fed by a link a null
  fallback, booleans and strings too: `nbog.null_fallback(point)`; it then reads `- {null} @ def`. Only the set
  values an operator owns keep a fallback value. Make it the generator's default for sensor points, not a thing to remember: a later
  plant was generated with value fallbacks again, and only its first bad-status test showed it (a pressure with a
  fault status read "0.00 ok @ def", the pump went to 100 % and no sensor alarm came). Test every sensor reaction
  once with a bad STATUS, not only with a value out of range: the out-of-range test passed on the same build. The stored number is still there under the null status (`watch` prints it), and kitControl
  math and logic leave a null input out instead of failing, so null alone protects nothing: per input a
  `StatusDemux` on the point's `out`, `Bad` = Or(`fault`, `down`, `stale`, `nullStatus`), a NumericSwitch(`Bad`,
  safe value, point) for the logic to read, and an alarm on `Bad`. Say for each input what the safe value is and
  why (no airflow reading: 0 with the deviation alarm held back; no duct pressure: 0, which inhibits what needs
  pressure). A boolean contact has no such status to lose: a dead link reads as its fallback; state that limit.
- **A kitControl block passes only the null flag of its inputs by default** (`propagateFlags` 40 hex): a
  NumericSwitch with `inTrue` = `21.0 {fault}` gives `21.0 {ok}`. To carry a status through math or a switch set
  `propagateFlags` (`nb.status('fault', 'down', 'stale', 'null')`); a plant model needs it to hand a bad status on.
- **Priority levels are no interlock**: a link into `in1` of a writable wins over `override` (in8), but the
  `emergencyOverride` action wins over that link. An interlock, a safe position or a limit that must hold against
  every operator action goes into a kitControl block after the writable (a `NumericSwitch` / `Minimum`): a block
  has no override. `StatusDemux.overridden` is true for an override and for a link at in1.
- **Facets check operator writes, not links**: a writable's `set` ACTION refuses a value outside its facets ("The
  value is too high: 5.0 K > 3.0 K", nothing written, `nweb.py invoke` exits 1), and so does a property write of
  its `fallback` or of an input `inN` over BOX (measured again on 4.15; an earlier version of this line said the
  property write was taken). A value arriving over a link into an input is not checked (seen earlier, not
  repeated). So: check the range of an enumerated set value in logic (invalid -> the default); a test of that
  logic feeds the bad value over a link (or widens the facets for the test), a test of the operator's path expects
  the refusal.
- **A pure integrator** (a slow reset with a rate limit): `LoopPoint` with `proportionalConstant` 0.001,
  `integralConstant` 500, `reverse`, `controlledVariable` 0, `setpoint` = the rate: d out / dt = Kp x Ki / 60 x
  setpoint (+4 -> 4 per 120 s), clamped at its output limits, frozen by `disableAction` hold.
- **Sample and hold**: a `NumericSwitch` whose `inFalse` is linked from its own `out` (true: follows `inTrue`;
  false: keeps the value). After a load its `out` is `{null}`, and a condition computed from it stays null for
  ever ("invalidInSwitch"): start it with `inSwitch = Or(condition, StatusDemux(out).nullStatus)`.
- **A hold switched by a flag computed from the same value can capture the bad value.** "Last good value" =
  NumericSwitch(inSwitch = bad, inTrue = its own out, inFalse = value): on a step of the value to -40 the switch
  ran on its `inFalse` before the `bad` flag (four blocks further along) had turned, put -40 out, and then held
  -40. Link events have no order across paths of different length. What holds: make the VALUE path slow and
  bounded. `Pre` = NumericSwitch(bad, `Dly`, value); `Dly` = `NumericDelay`(`Pre`) with a small step several times
  a second; the consumer reads `Dly`. While bad, `Dly` feeds itself and stands still; whichever of the value and
  the flag arrives first, one step can slip through and nothing more (measured: a 3 s spike of -40 moved the
  value by 0.05, one step).
- `NumericDelay` measured: `out` moves toward `in` by at most `maxStepSize` per `updateTime` (0.05 per 100 ms =
  0.5 per s). It starts at 0 after a load or a station start: let the consumer take the direct value until the
  limiter has caught up once (a latch set when |value - out| is below one step).
- A not-a-number can be written for a test (`invoke <point> override value=NaN`, the point reads `nan`); a
  GreaterThanEqual / LessThanEqual pair on it is false, so "not in range" catches it.
- **Bad numbers past the facets and into block memory** (measured 4.15, examples/dh-ex2 T8):
  - The facets of a writable refuse +-inf and values out of min / max on its `set` action, but a not-a-number
    passes them. Put each operator value through its own in-range test (GreaterThanEqual AND LessThanEqual) and a
    NumericSwitch to its default, with a flag into the alarm.
  - A LoopPoint property (`minimumOutput`, the constants) takes any number. `minimumOutput` 1e300 put 1e300 on
    the output. +inf in a lag's `minimumOutput` stays in its integral after the property is put back: the output
    reads +inf {fault} for good. A `loopEnable` false for one cycle clears it (the output reads 0 while disabled).
    So: range-test each LoopPoint output before a valve, and let a lag's own range test drive its `loopEnable`.
  - `out` of a control point is flagged readonly, yet the station took an admin's write over its web transport
    (BOX), NaN included. A LoopPoint writes `out` again on its next step. Every other kitControl block computes
    only when an input changes: NaN written into a NumericSwitch held the heating set value NaN for good while
    the outdoor value stood still. Each control point has a hidden action `execute`: a link from a `Ramp` that
    moves every few seconds to `execute` of every block (not the LoopPoints: one more PI step) brings each back
    from its inputs within one tick.
  - Not a `BooleanDelay` (measured 4.15, onDelay 20 s, a tick every 5 s): its `execute` neither restarts a running
    delay (the output still came after 20-21 s) nor recomputes its `out`. A value written into its `out` stays until
    its input changes, both ways: true written with the input false stayed over 6 min (a false alarm for good), false
    written with the input held true stayed 40 s and more (the alarm held off). Guard: read the delay only through an
    And with its own input (`nbog.delay_on_gated`): the written true is dropped within one tick, though the delay
    still holds it, so the next time the input comes the output comes at once (2 s instead of 20 s, once); the
    written false is not dropped. A latch built from And / Or / Not heals on the tick (its held reset wins at once).
- `StatusNumericToStatusString` pads and truncates to `integerDigits` ("000017.7"; with 1: 422 -> "2"): not
  usable for a display text (seen). `StringConcat`, `StringSwitch` exist. `SineWave` (`amplitude`, `offset`,
  `period`) works as sensor noise in a model.
- A `LoopPoint` has no tracking input: a loop that must follow a blocked output (interlock, manual, a guard) and
  restart without a jump is a small Program PI with a track input (below), or a PI from blocks:
  - `E`, `P` = Kp x E, an integrator `I` (the LoopPoint integrator above), `U` = P + I, command = Limiter(U, 0, 100);
  - the integrator's rate is a NumericSwitch: normally Kp / Ti x E, 0 while U is at a limit and E pushes further
    (conditional integration);
  - blocked = NAMED holds only (`examples/confroom` `pi_loop`: the sensor's fault position and its blend, a valve
    in manual, the yield to the other loop, the change-over permission, the condensation guard), never "the applied
    value differs from the command"; while blocked WITH demand, track down only, rate = (min(applied, max(U, 0)) -
    U) / Tt (Tt 3 s) (tracking both ways leaves the integrator wound up after a forced-open valve: measured on
    an earlier build, 186 % after 30 s at 100 %, the valve then open for minutes against the room); while there is no demand (the measurement past its set value) the integral wears off at the
    plain rate Kp / Ti x E and only while U > 0, it is not taken to 0;
  - a loop held by the interlock (the other valve open, or the change-over wait) that has demand AND was in use
    when the interlock came (a latch: set while its own valve is open with no interlock, reset when its own loop
    shut it) keeps its integral (rate 0) and comes back with P + the kept integral, as a plain PI would;
  - the integrator starts at its `minimumOutput` after a load: with a range below 0, pull U up to 0 while there is
    demand. About 41 blocks per loop.
  Measured on the earlier form (blocked = "applied differs from command", I to 0 without demand; 28 blocks per
  loop, the published confroom build): a wrong temperature inside the sensor range for 2 s cost the loop 51 to
  70 % of its integral (up to 84 % held 5 or 10 s), hand to auto and the interlock restarted the valve from 0. Prices of the form above
  (confroom README, measured 4.15): after an interlock release the kept integral steps the valve to P + I at the
  end of the wait (heating to 100 %, the room up to 1.27 K above its twin); a loop held by the wait whose valve was
  shut starts from zero output when the wait ends (P is swallowed: it opens late, at the integral's pace; by the law, the record shows the valve shut for 300 s); no block
  state survives a station restart.
- **A block that starts at its lower limit after a load must be safe there.** A lag or integrator (LoopPoint)
  starts at `minimumOutput`. A blend weight built as "lag of the fault flag" with the fault at the lower limit
  put every copy at its fault position for a minute after each apply. Turn the signal round so the start value
  is the normal state, and let the apply script read one such value back in every copy before it reports success.
- **Back from a safe position, ramp only the way that adds demand.** A valve returning from a fault position by a
  blend both ways stays open for the blend time in a room that asks for nothing. `min(command, blend)`: a command
  below the safe position is taken at once, only the way towards open is ramped.
- **A status word is derived from its cause, not from a command, and each word has its own place.** A PI that
  tracks its applied value takes its command to 0 within seconds of being blocked, so "both loops ask" is false
  again and an INTERLOCK word went out while the valve was still held. Derive "held" as: the loop WANTS (the
  measurement within a band of the set value or past it) AND has no permission. Different causes get different
  signals and words (interlock, guard, manual = `StatusDemux.overridden` of the command point, sensor-fault
  position), each shown in its own widget: one chained text hides every cause but the first.
- **An elapsed timer must stay elapsed when its time is raised.** "age >= time" compared continuously un-elapses
  when an operator raises the time above the count (an expired override forced the room again). Latch the expiry
  (SR latch, reset by a new start edge). A `BooleanDelay` that has elapsed does not start again when its delay is
  raised (measured).
- **A plant model that is wrong in one direction shows up as a control fault.** Room RH modelled without the room
  temperature made a warm room read a high dew point: the condensation guard shut the cooling valve and could
  never go off. Read the moisture at the room's temperature (saturation pressure ratio).
- `LogNatural` and `Exponential` (unary math, input `inA`) compute ln and e^x: a dew point by the Magnus formula
  is 9 blocks, exact. No need for a polynomial fit.
- Operator values over an `apply --replace`: `bql <base> "select slotPath, fallback.value, in8.value, in8.status
  from control:ControlPoint"` lists every writable's set value and active override; read before, write back
  after, read again (seen working: 171 values checked).

- **A `BooleanDelay` on a constant TRUE never fires** (measured 4.15, 2026-12-27, on a bench build of `examples/confroom`; record not published): `in` set to
  true as a constant (no link) gives no change event, so `out` stayed false 26 min after the load (onDelay 15 s and
  120 s). A "seconds since the start" signal: a LoopPoint as integrator, rate 1/s, floor 0 (`Sheet.integ(name, 1.0,
  1.0, 0.0, 600.0, True, 'hold', 's', 0, kp=1e-5)` in `examples/confroom/roomlib.py`), compared with the time
  wanted; a LoopPoint executes on its own clock. Checked on the station: 397.7 s after a load the clock read 397.73
  and the compare had switched. It starts again at 0 after every station start and after a load that replaces it.
- **Order at a station start** (measured 4.15, 2026-12-27): the station keeps the values of saved slots, inputs and
  outputs alike, but no block's internal state (LoopPoint integral, delays, the room models' lags). At the start the
  links push the blocks' first outputs into the inputs they feed before any logic has run on the new values, so a
  value kept in a linked property is overwritten: an integrator kept in the fallback of a NumericWritable fed from
  the integrator through a switch was saved (the config read after the stop held 24.78 %), and came back 0.07 after
  the start, with either switch polarity. kitControl offers no order to prevent this; keeping a value over a restart
  needs a Program object (its own properties, `rt_*`) or a store outside the links.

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
  started with: after shortening, give the input a new edge (measured 2026-12-31, 4.15: input true, onDelay written
  from 120 s to 20 s ten seconds later, output true 120 s after the input rose; a test that wrote its short delay
  after its own staging had raised the input failed twice on this, `examples/confroom` `results-3fa-rogue.txt`).
- A lag with a physical floor as `minimumOutput` (room 10 degC, CO2 400 ppm) starts there after a load, not at 0.
- **BQL prints numbers its own way**: `out.value` always with 2 decimals whatever the facets (a counter in hours
  steps by 36 s), a negative number with a leading space (` -2.00`), a slot the component does not have as
  `NULL`. A script that parses BQL strips, lower-cases and refuses what is neither a number nor true / false
  (seen: a negative set value read as an empty string, a missing slot read as the word null).
- **The whole plant in one read**: `bql /Plant "select slotPath, out.value from baja:Component where out != null"`
  costs the same as one folder (about 0.45 s for 770 values) and is one consistent snapshot: a test keeps its
  stimulus and its effects in the same read.
- **Nothing forced, as one query**: `select slotPath, in1.status, in8.status from control:ControlPoint`: a
  writable shows `{null}` for a free level and `{ok}` for an active one (kitControl blocks show `NULL`: filter
  on the braces). Run it in `base` and at the end of every verb.
- A boolean writable is forced from a script with `emergencyActive` / `emergencyInactive` / `emergencyAuto`
  (level 1, no argument). `invoke <BooleanWritable> active` fails: the override argument needs slots nweb does
  not fill (**proven** 4.15). A numeric `override value=100` / `auto` works.
- A value made by a Program arrives one tick after its cause (0.5 s): put it into the wait condition rather
  than reading it in the read that first saw the cause.
- **A delay measured from outside has two bounds** (one web call is about 0.4 s, and nobody knows where in it the
  station acted): `lo` = return of the write to start of the read that saw the effect, `hi` = start of the write
  to return of that read. Judge an upper limit on `hi`, a lower limit on `lo`; for a tight limit start reads
  0.2 s apart in threads. Limits of a second or two need the station to themselves: with two other test streams
  running, a 2 s check read 2.1 s; alone, 1.6 s (**seen** 4.15).
- **A counter against 1 %** when BQL prints 2 decimals (hours step by 36 s): read at the moment the printed value
  steps, with the model clock in the same read, before and after. Times of day to the minute from a text point,
  not from an hour value.
- `apply --replace` leaves the alarm records of the removed sources open for ever: count new records by source
  and time, never "open alarms".
- A clean trend after a load: `nweb.py box history deleteHistories` for the copy's histories; the extension starts a
  new one at once.

## A test set for a generated plant (what a three-hour set of 37 tests taught; **proven** 4.15)

One script, one verb per requirement, one result file per verb, `PASSED` or `SOME CHECKS FAILED` as its last line;
every check is one `wait` with a lower bound, an upper bound, a hold time and a timeout, and prints what it read.

- **Every verb makes its own stage and puts it back.** `base` sets the inputs, the schedule and every operator
  value, ends hidden states, and `restore` writes every shortened property back and READS it back. Hidden states
  found the hard way: a 15 min occupancy hold left by the test before (end it: hold time 1 s, one edge, time
  back); a counter that had counted a few seconds during `base` (step the frozen value once so it is zero); a
  slow process value `base` cannot set (CO2 still high from the test before: the verb waits for it); a valve
  still moving (wait until two readings 20 s apart agree before testing "unchanged"); a duty pump or lead chiller
  taken out of Auto hands its role to the standby and does not take it back (select it, wait for the role, then
  the selection back to automatic).
- **Hold what another plant delivers.** A room test whose resting point depends on the air handling unit's supply
  air passed for days and failed when the unit ran 3 K warmer. Override that input at a stated value for the
  verb (the input is a writable: `override`, then `auto`), and print it as a stage line.
- **The stage waits for a settled plant, by condition.** A fixed hold after "running" is not settled: a fault
  test gave its fault 2 min after start-up, while the supply was still falling and the reset still frozen, and
  failed "back within 1 K in 20 min" on the start-up, not on the fault. Put the settled state into the stage's
  wait (past the start-up freeze, deviation within a band for 10 min, the loop within 5 % of its set value).
  Band only the side the check judges, and work out where the plant rests first: a chiller whose primary flow
  exceeds the secondary flow delivers its leaving set value, 0.5 K below the supply set value, and a stage that
  asked for +-0.7 K while the reset moved the set value never held 10 min (timed out after 23 min of bench).
- **Tests written offline get one independent read before their first run.** Give a reader the requirement, the
  test and the plant and model sources (not your opinion of them) and ask: does every path exist, is the stage
  reachable, will each check fail for the test's own reason or pass on nothing; with the arithmetic from the
  model's formulas where it decides. On four never-run verbs of 10 to 45 min each this found two certain
  failures and a control fault (a mode with fixed outputs that overcools at part load) before any bench time.
- **Stand-in consumers must differ.** Ten stand-in valves with the same load share open together and request
  together: a trim-and-respond reset then jumps between full trim and full respond (a 1 K sawtooth on the set
  value) and every supply limit fails on the model. Give each consumer its own weight in the load split (rooms
  0.8 to 1.2 of the mean): the reset then sees one or two requests, as on a real floor.
- **Run the set once in reverse order.** It finds the verbs that only passed because of their place.
- **Put the evidence into the result file.** A history of 500 records at 10 s is 83 minutes: when a check of an
  unattended run is read hours later the trend is gone. A stage that can fail for an outside reason records its
  own table (`watch` of the room value, the outside value, both outputs) beside the check.
- **Several delays, one watch.** Start ONE `watch` of the condition and its effects in the background for a fixed
  time, give the stimulus after 3 s, `wait` for the watch, then read each delay out of the file (time from one
  column turning to the next). A watch through a wrapper delivers its lines only when it ends: a fixed length,
  no kill. The watch must outlast the slowest effect (an airflow deviation after a fan start came 166 s later).
  A delay test has to show the delay exists and roughly fits: not there clearly before, there clearly after.
- **Latch the evidence in the station** (**proven** 4.15, housing yard: 16 tests over a remote link at TF up to 120):
  the Program records the time of its own edges (hour of day, model s; cleared by a clock jump) and the model
  records when it applied a stimulus; a check is effect minus cause, +-2 ticks within one Program, 3 ticks between
  two (an edge in one Program against the edge it caused in another: lux -> lighting group came 3 s at TF 10, 30 s
  at TF 120; a bound of 2 ticks failed a correct station, and at TF 120 a lux fault -> group off pair came 30 s in
  one run and 43 s in the next: give a cross-Program check at a high TF half a second of real time, **seen**). Then a
  3 h model run at TF 60 is judged to the minute although one read takes 2-8 s (2-8 model minutes). Read a latched
  value only after it exists (wait for it): it arrives one tick after the edge.
- **A check must move a value**: a roll-over check of "last month = this month before, this month restarts at 0"
  passed with 0 kWh before and after (nothing had heated in that month). Give the stimulus something to carry (one
  heated morning before the roll-over) and require it in the check (> 0) (**seen** 4.15).
- **The offline dry run models the link** (the emulator of "An offline run before the station" below): an emulated
  station that takes 2-8 s per call (seeded), and ONE emulator run for the tests in the station's order (state
  carries from test to test). Bounds sized to a 1 s gap passed offline, and 17 of them would have failed on the
  station (**seen**).
- **A test set split over parts**: each part's test module adds its base values at import; apply the build before
  running a set whose base grew (base stops at once on a writable the station lacks: good, nothing half-done).
- **A delay bound is no tighter than one read gap.** Over a slow link the gap between two reads reached 8 s wall
  (45 model s at tf 5), and a bound tighter than that failed a correct station. Judge "the delay exists and
  roughly fits": `lo` clearly above zero, `hi` within the limit plus one read gap. An event already true at the
  first read after the write passes an "at once" check (**proven** 4.15).
- **An offline run before the station**: the Programs' own Java compiled against small stub status classes, plus
  a reader of the BOG that runs the writables, the common blocks (semantics from this page) and every link in
  0.5 s steps, found three logic faults in an afternoon that would each have cost a station run (seen offline).
  It is not the station: a writable whose every level is null must read null, status included, or a null
  fallback looks healthy in it.
- **A check that writes must look at the write's exit code.** A value outside the facets is refused by the `set`
  action AND as a property write; with the answer thrown away the check "passes" on the old value.
- **A status word is tested for as long as its cause lasts** (minutes), not for its appearing only.
- **Many moving values in one query are not one instant**: an aggregate compared with its parts can miss by a hair
  while they move. Take a second snapshot, and let the table say "passed on its second try".
- **A failing check is reported, never reworded.** Find out whether the control or the stage is wrong; fix the
  stage and say so, keep the failed file beside the new one. After a fix rerun that verb and what the fix
  touches, not the whole set; the test set's README says per verb which load it ran on.
- **After an apply read a generated value back before anything else** (an apply that timed out once left the
  components without links and not started; `findings.md`). A test that pipes an apply into grep loses its exit
  code.
- Script hygiene on macOS: bash 3.2 has no `declare -A` (with `set -u` a failed declare ended a verb in the middle
  and left its stage behind) and `"${arr[@]}"` of an empty array is "unbound variable" (`${arr[@]+"${arr[@]}"}`);
  a `$(...)` inside a check's label is evaluated when the check is CALLED, not when it passes; if your shell is
  zsh, a command kept in a variable is not split: station work goes into bash script files. A running
  script is read as it goes: run a copy, edit the original.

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
- **Read a StatusString slot through its status value**: `((BStatusString) get("x")).getValue()`. `getString("x")`
  is for a plain `baja:String` property; on a StatusString slot it throws (seen 4.15, `examples/pidtune`). The
  exception ends that execute silently: outputs written later in the same execute keep their last values with
  status ok, so the only sign is values that stop moving. Write outputs that tests read early, or read them back.
- **A Program bound to another component by its slot path** (**proven** 4.15): `BOrd.make(ordString).get(getComponent())`
  gives the component (import `javax.baja.naming`); read and write its properties and invoke its actions from the
  Program. A unit you copy beside any loop and bind with a few ord strings, without a link into the loop: the PID
  auto-tuner (`examples/pidtune`, LoopPoint units, hand-back without tracking, the shared pop-up).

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

### A Program with its own clock: state machines, timers, models (**proven** 4.15: 54 Programs in one apply)

```java
Clock.Ticket tk; long last;
public void onStart() throws Exception {
  last = Clock.ticks();
  tk = Clock.schedulePeriodically(getComponent(), BRelTime.make(500L), BProgram.execute, null);
}
public void onStop() throws Exception { if (tk != null) tk.cancel(); }
public void onExecute() throws Exception {
  long now = Clock.ticks(); double dt = (now - last) / 1000.0; last = now;    // real seconds since the last tick
  ...
}
```

- The ticket invokes the Program's own `execute`. Fields and helper methods are allowed in the source; defining an
  inner class is not (one class only). Cancel the ticket in `onStop`: every `apply --replace` and `program set`
  stops the old class and starts the new one.
- **A Program that drives another component** (writes a priority level, holds a loop) must let go in `onStop` and
  when `execute` throws: the ticket keeps running after an exception, so the next good tick would drive again
  (**proven** 4.15, auto-tuner example: a `halt()` called from `onStop` and from a catch that rethrows, ending the
  running sequence for good). Act on a command point on a change of its value, not while it stays: a point held
  above the Program's own fallback (an override, a link) would otherwise repeat the command every tick.
- **NaN passes every `<` check** in Program Java (`Math.min` with NaN is NaN, `Math.round(NaN)` is 0): check limits,
  times and gains with `Double.isNaN` / order before they reach an output.
- **One Program that runs others like a PLC scan** (**proven** 4.15 on a bench pump-station model; record not published):
  call `((BProgram) c).doExecute()` on each, in order: it runs at once in the caller's thread, and a link set by one
  reaches the next before it runs (synchronous). The action `execute` (`c.invoke(c.getAction("execute"), null)`) is
  posted instead: under load the calls are merged, at x600 only 471 of 62 400 steps ran. 22 Programs at a 0.5 s step
  kept x3600 on the bench station.
- Where kitControl is weak (step sequences, staging, trim and respond, a PI with a tracking input, timers a test
  must speed up, a plant model with layers), use small single-purpose Programs with their inputs and outputs as
  slots linked on the sheet; PI loops, points and alarms that need none of that stay kitControl.
- **A model clock with a date** (**proven** 4.15, housing yard: a small clock Program): hours since 1 Jan of a
  non-leap year, day of year, weekday, month, day of month, EU summer time, a text; a test jumps by writing hours
  since 1 Jan to `Jump_To` (the clock jumps on a CHANGE: write -1 first). Departures, astronomical clocks, bookings
  and month roll-overs run on it, and a test of a month jumps from morning to morning.
- **A model time factor**: every Program has an input `tf` linked from one point; `dt_model = dt x tf`, every
  timer and integrator uses it, and a test of hours writes `tf` alone (nothing shortened and restored). Let the
  tick period follow it (`0.5 s / tf`, at least 0.1 s) so a loop sees the same model step. A fast loop through
  several Programs needs some lag in the model (a 2 s transmitter damping), or it swings from tick to tick
  (seen: +-30 %); plan tests with fast loops at tf 5 to 10 at most. At tf 60 one 0.1 s tick is 6 model seconds:
  a 1 s loop becomes a 6 s loop, and whatever a test judges in model seconds has a resolution of one step. Run
  what is judged in seconds at tf 10 to 20, only the slow parts (a day of energy) at 60 to 120.
- **Programs that tick separately see each other's steps out of phase** (a plant model and a plausibility check on
  its meters): at a time factor one interval of the checker can hold two model steps, and a change of `tf` leaves
  one big step behind. A plausibility limit on a delta needs a margin of two of the largest recent steps (a
  decaying max of dt) plus 1 s, or a correct meter is judged implausible (**proven** 4.15).
- Many Programs from a generator: compile once per class and slot list, copy the node per instance, **then write
  each instance's constants again** (a copy carries the first one's). One common source part (tick, time factor,
  helpers) in front of each small source. Read slots by name (`get("v_" + name)`) for a slot list made from data.
  Check offline that every slot name the Java reads exists: a typo is a NullPointerException on the station.
  Name a data-driven slot as prefix + one variable per list (`"sh_" + stage`, `"p" + hour`) and give the Program
  the list as a string property: the offline check then expands every prefix by that list (seen offline: a check
  that knew only one list missed the others; one typo per list in a scratch copy is the negative test).
- A slot name used twice (an input and an output `speed`): nprog refuses it (javac would say "getSpeed() is
  already defined"): inputs and outputs share one namespace. Avoid slot names that clash with a component's own
  getters (`name` -> `getName()`): use `cid` or the like (**untested** what the station does with it). Write an
  output only when it changed. Status null out: `new BStatusNumeric(v,
  BStatus.nullStatus)`.
- An apply adds the components first and the links some seconds later: Programs start at once on their default
  inputs, so give every input a safe default. Its outputs read their default with status ok until its first
  tick. Logic that latches a first value (a meter's base, a last good value) takes that default or the 0 of an
  input not yet linked (seen 4.15: a meter base of 0 after a slow apply, every later reading "implausible", nothing
  booked): treat 0 as "not started", and give it a start grace (60 s) in which a new value replaces the latched
  one silently.
- **A linked input reads its slot DEFAULT until the link arrives** (**seen** 4.15: after an apply all 24 outlets of
  the housing yard stood in OVERLOAD, because their limits `ovlA`, `ovlS` read 0 for the first ticks). Give a linked
  input the source's value as its default in the generator (the generator copies the operator writable's fallback
  into the linked input's default), and give every latch and supervision a start grace (10 s) plus a check that its
  limits are sane (> 0). The offline emulator ("An offline run before the station") cannot show this: it delivers
  every link from the first step.
- **A chain of Programs costs one tick per hop** (**seen** 4.15): request -> grant (another Program) -> And block ->
  contactor point -> feedback came 36 model s after the requested minute at TF 60 (6 model s per tick). Budget it,
  or keep a decision and its latch in one Program.
- **A Program that latches a session or a window ends it when the model clock jumps** (**proven** 4.15: a test
  jumped back a day; the next departure was the same one, so a heating session stayed on 21 h early). Detect the
  jump as "the clock moved by more than this tick" and plan from the new time.
- Text into a Program: a `baja:StatusString` input slot linked from a StringWritable (a JSON message from an MQTT
  string point), parsed by hand in the one class (no libraries). Malformed text is a state, never an exception:
  wrap the parse in try / catch (**untested** on a station).
- With null fallbacks every linked input reads null for those seconds, so "data lost" logic is true after every
  apply and station start. Keep the logic honest (lost = the safe budget, at once) and give only the ALARM a start
  grace inside the Program: `alarm = lost && (wasGoodOnce || secondsSinceStart >= 60)` (**proven** 4.15: no alarm
  record per apply, a real loss later alarms without the grace).
- `watch` / `wait` see only components with an `out`: link what a test waits on into a writable. Program slots
  read by BQL: `select slotPath, runHours from program:Program`.
- **A PI Program with tracking: hold through the gap of a changeover.** The loop tracked "the speed that really
  goes out"; between a duty pump's fault and the standby's command no pump is commanded for a tick, the tracked
  speed is 0 and the standby started from the minimum (dp 50 % low a minute later). Track the loop's OWN output
  while a pump is wanted and none is commanded (`trackVal` through a NumericSwitch), enable it by "wanted OR
  commanded": the standby starts at the speed the duty pump had (**proven**: dp back within 10 % in 60 s).
- A timer that starts "long ago" so that a minimum time does not block the first change (`t = 1e9`) shows 2778 h
  on a page: give the page `min(time in state, time since start)`.
- Size: the class file is in every instance (1.3 MB BOG for 956 components, 54 Programs; applied in 20 s).

### Traps

| Symptom | Cause |
|---|---|
| Program `out` frozen at its last value, status ok, inputs do nothing | the class did not load (wrong className, empty classFile, class for Java above 8): console `SEVERE [sys.program] Cannot load program code` (`station.sh watch <name> 30`) |
| new source set, old behaviour stays | only a slot inside `code` was set: use `program set` |
| editor says "out-of-date" | source or dynamic slots changed after the compile (a new link changes the checksum): harmless for the station |
| no run on an input change | the input lacks flag `x` |
| expression `out` stays, status ok | bad `expr`: read `faultCause` |

