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
- **Timer**: `BooleanDelay` (`onDelay`, `offDelay` in ms; outputs `out` and `outNot`), `OneShot`, `NumericDelay`
  (a rate limiter: `maxStepSize` per `updateTime`), `CurrentTime`, `TimeDifference`.
- **Latches**: `BooleanLatch`, `NumericLatch` (slots `in`, `clock`, action `latch`: sample and hold by the look of
  it, not set/reset; untested).
- **HVAC**: `LoopPoint` (PID), `Tstat`, `SequenceLinear`, `SequenceBinary`, `LeadLagRuntime`, `LeadLagCycles`,
  `RaiseLower`, `InterstartDelayMaster` / `Control`.
- **Util**: `Counter`, `Ramp`, `SineWave`, `Random`, `MinMaxAvg`, `MultiVibrator`, `StatusDemux`.
- **Constants** (`NumericConst`, `BooleanConst`), **Conversion** (`StatusNumericToDouble` and the like: between
  status values and plain numbers, needed to link into a plain property), **Energy**, **String**, and expression
  blocks (`kitControl:BqlExprComponent`: untested).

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

## Recipes (`scripts/nbog.py`, each adds its blocks to a folder and returns the result block)

| Call | What it builds |
|---|---|
| `nbog.pid(f, name, setpoint, value, enable=, pband=, ti=)` | a `LoopPoint` as PI controller with the conversions above |
| `nbog.lag(f, name, src, tau)` | first-order lag of `tau` seconds (filter, plant time constant): a `LoopPoint` that controls its own output to the input, gain 0.05, integral `1200 / tau`. Starts at 0 after a station start and after every `apply --replace`: a slow filter (900 s) then needs most of an hour, so for a test shorten it on the running station (`set <lag>/integralConstant 60` = 20 s), say so, and put it back. **proven**: 8 s, 30 s and 900 s lags settle on their input |
| `nbog.out_of_range(f, name, src, lo, hi)` | `src < lo or src > hi`; limits as numbers or points |
| `nbog.delay_on(f, name, src, seconds)` | true after `src` was true that long (`BooleanDelay`, off at once) |
| `nbog.latch(f, name, set, reset)` | reset-dominant latch from `Or`, `Not`, `And` with the output fed back (**proven**: link loops are allowed) |

A three-point curve: two `Reset` blocks (one per segment) and a `NumericSwitch` on "input above the middle point";
`Maximum` / `Minimum` with linked limits after it instead of a `Limiter`.

A plant model for a bench without I/O is the same material: `Add` / `Multiply` / `Divide` for the static part,
`nbog.lag` for each time constant, writables for what the operator of the model sets (outdoor temperature, load,
trips). Link the model's outputs into `in10` of the controller's input points.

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
  baja:WsAnnotation`.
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
- `scripts/nia.sh web invoke /Folder/Point set 6` on the model's inputs is the test stimulus; `override` /
  `auto` on an output forces and releases it.
- `scripts/nia.sh web audit 20`: the station's own record of who changed or invoked what and when: proof that a
  click on a graphic's button arrived (an `Invoked ... set` at that time), and of changes that were not yours. A
  click and a command by the same user look the same in it; only the time tells them apart.
- A test that must wait out a long time set value (a 900 s filter, a 600 s alarm delay): shorten that one
  property on the running station, say so, test, put it back, read it back.
