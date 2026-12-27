# Chiller plant with free cooling: two unit types, one plant from plant.json

An office cooling plant on the Niagara 4.15 bench station: two packaged chillers (CH01 60 kW, CH02 120 kW) with
their own primary pumps on a buffer tank, duty / standby secondary pumps on differential pressure, a roof dry
cooler with a glycol loop and a plate exchanger for free cooling, and the consumers of one office building. Every
pump comes from the **same pump function** and both chillers from the **same chiller function** in
`make_program.py`, instantiated from their entries in `plant.json`. The plant adds start-up and shut-down,
staging with rotation, a trim and respond reset, free-cooling modes, frost protection, alarms in three classes,
sensor-fault reactions, pump exercise and KPIs, and runs against a plant model in the same station. Generated as
text and loaded into the running station; scripted tests with a real pass / fail, one pump and one chiller
first, then the plant. The prompt a stranger would give for this result: [`PROMPT.md`](PROMPT.md).

**What was built** (as `make_program.py` prints it): **1000 components, 1293 links, 55 Program objects in 23
classes** under `/ChillerPlant`, plus three alarm classes and their console recipient under the alarm service.
The step logic, every timer, the PI controllers and the plant model are Program objects (`programs/*.java`, each
small and single-purpose); kitControl blocks carry the selections, interlocks, split range, alarms and status
points, so the wire sheets still read.

**Known properties of the PI Programs** (`programs/PI.java`: secondary dp, free cooling, fans, partial free
cooling). (1) They track while the applied value and their output differ by more than 0.5 % (dp: and a pump is on),
and in every tracking call set the integral to the tracked value minus Kp x error of that call. Measured on the dp
loop at TF 1 (2026-12-27), with `PI.java` as it will be in the next version (see the known fault at the end), PDT01
20 kPa too high for one write, 2 s and 10 s, beside an undisturbed window: the pump speed was more than 1 % off its
value before in 2, 7 and 17 reads, and 60 s later within 0.7 % of it (undisturbed: 0.84 % at most). The loops that
track on the gap alone (fans, free cooling, partial) are not measured: in the two plant states tried (outdoor 30 and
14 degC, load 100 kW) the fan loop settled at 0 %. (2) A start without a bump reads one sample: the error of the
last tracking call (end of a hold, hand to auto, a sensor back after a fault) is where the loop starts; on another
build of the same form (offline), one sample 10 K wrong in that call left the output more than 5 % off for 40 to 62
min; not measured here. (3) While a pump is wanted and none is commanded (a change of duty pump), the dp loop holds
its own last output, the one computed from the last sample. **Known fault of this version: one bad sample pulls the
integral.** The published `PI.java` bounds its integral from the P part of the same call (`i = clamp(i, lo - |P|, hi
+ |P|)`), so ONE wrong sample of the measurement pulls the integral: offline, side by side with the plain law, the
output stayed 17.75 % off for the time of Ti. The next version drops that bound (the limit test alone keeps it from
winding up). A repair for all builds (the median of the last three good samples in the release call, and for a held
output) is chosen and follows as its own version. **Known weak point (by reading, not tested on a station): a client
can clear a lockout.** The Programs keep their fault latches in output slots they read back (ChillerCore
`failStart`, `faultLatched`, `noFlow`; PumpCore `failStart`, `tripped`; DutyPumps `coFault`, `chgFailed`), and
those slots are not read-only: a client that writes false clears the lockout without the operator's reset, so the
unit or pump may start again; a fault that is still present latches again in the next pass. In the same way the
interlock inputs `Evap_OK`, `Gly_OK`, `Fault` and the pump `Trip` are writable points fed at priority 10: an
override above it satisfies the interlock (the plant model still stops a chiller without flow; a real unit then
relies on its own flow switch). Until a version keeps them away from clients: give no client user write access to
those slots and points, or set the latch slots read-only.

## Files and commands

| File | What |
|---|---|
| `plant.json` | the plant: pumps (design flow, proof flow, nominal power, fixed or variable speed), chillers (size, own pump, own leaving set value), consumers (design load, weight, binding), design values, fans |
| `make_program.py` | `pump()` and `chiller()`: the two unit types; `plant()`: clock, operator set values, sensors, consumers, sequencing, staging, reset, secondary pumps, free cooling and frost, alarms, KPIs, status. Writes `ChillerPlant.bog`, `AlarmClasses.bog`, `programs.txt` |
| `make_sim.py` | the plant model (folder `Model`) and the test inputs (folder `Test`) |
| `plantlib.py` | one `Sheet` per folder: helpers that make, wire and place blocks; `prog()` compiles a Program class once and writes each instance's constants |
| `programs/*.java` | the Program sources; `_common.java` (tick, time factor, read / write helpers) is put in front of each |
| `check_programs.py` | offline: every slot name a Program's Java reads exists on every instance of that class, every link into or out of a Program names a slot it has |
| `apply.sh` | generate, check, load into the running station (`apply --replace`), carry operator values over (`keep.py`) |
| `keep.py` | reads the operator's set values and the unit counters before an apply, writes back what differs after it, reads again and fails on a mismatch |
| `tests.py`, `tests_c.py`, `test.sh` | one verb per test, `base`, `restore`, `state` (`tests_c.py`: free cooling, frost, sensors, KPIs) |
| `make_hmi.py` | writes the operator pages into `px/`: plant schematic, operator page, the two faceplates, the trend page and its two chart files |
| `results-T*.txt` | one file per test run: stage, stimulus, pass condition, limit, values seen, OVERALL PASS / FAIL |

Generated, not shipped: `ChillerPlant.bog`, `AlarmClasses.bog` and `programs.txt` (`make_program.py`), `px/` (`make_hmi.py`);
`keep.txt` is written by `apply.sh` (the operator's values of your station). The pictures are in `pictures/`.

```bash
cd examples/chillerplant
python3 make_program.py && python3 check_programs.py   # generate offline: BOG files, 0 findings expected
./apply.sh --classes                                    # generate, check, alarm classes, load /ChillerPlant live
./test.sh t1                                            # one test; results-T1.txt; exit 0 = every check passed
```

`apply.sh`, `keep.py` and `test.sh` reach the station through the skill's `nweb.py`. Default: the skill's
`../../scripts/nia.sh web --password-env NIA_STATION_PW`, with the station user's password in the environment
variable `NIA_STATION_PW`; or set `W` to your own command (`W="<nweb command>" ./apply.sh`). `--no-keep` takes the generated defaults instead of
the operator's values. `./test.sh state` prints the plant's state (time factor, plant Auto, anything forced);
`./test.sh base` puts every test input, mode and role back. One test at a time on the station.

After an apply every Program starts from its initial state (tank 12 degC, glycol at the outdoor temperature),
and the links arrive about 20 s after the components. Give the plant a few minutes, or a test's own stage,
before judging values.

## Load it without the generator

`station/` holds what the generators wrote, as it was loaded for the tests:

| File | What | Goes to |
|---|---|---|
| `station/ChillerPlant.bog` | the whole plant (`make_program.py`): units, sequencing, free cooling, alarms, the 55 Program objects with their compiled classes, the model, the views | the station's root: `/ChillerPlant` |
| `station/AlarmClasses.bog` | the alarm classes `ChillerPlant_A`, `_B`, `_C` and their console recipient | `/Services/AlarmService` |
| `station/px/chillerplant/` | `Plant.px`, `Operator.px`, `Pump.px`, `Chiller.px`, `Trend.px` (`make_hmi.py`) | the station's file space, `px/chillerplant/` |
| `station/charts/chillerplant/` | `Temps.chart`, `Stage.chart`, the trend page's two charts | the station's file space, `charts/chillerplant/` |

- **Workbench**: open `station/ChillerPlant.bog` (File > Open), copy its `ChillerPlant` folder and paste it into the
  station's Config; the same for the children of `AlarmClasses.bog` under `Services/AlarmService`. Copy the folders
  `station/px` and `station/charts` into the station's file space (its Files node): the views and the trend page
  name the files there. The Program objects carry their compiled classes: nothing is compiled on the station.
  The plant has no links to points outside it (its consumers are stand-in valves, see Bindings).
- **With the skill**: `../../scripts/nia.sh web apply station/ChillerPlant.bog / --replace` and
  `.../apply station/AlarmClasses.bog /Services/AlarmService --replace`; each page and chart with
  `../../scripts/station.sh put station/px/chillerplant/<file> px/chillerplant/<file>` (charts to
  `charts/chillerplant/`). That is what `apply.sh` and the page step above do after generating.
- **Check that they are the generators' output**: `python3 make_program.py && python3 make_hmi.py`, then compare with
  `station/`. The pages, charts and `AlarmClasses.bog` are byte for byte the same. `ChillerPlant.bog` differs in
  one thing only: every Program class gets a new random name at each generation (`Prog_<32 hex digits>`, so that
  two generations can live in one station), and its compiled class carries that name. Compare with those two
  replaced: `sed -E 's/Prog_[0-9a-f]{32}/Prog_X/g; s/(n="classFile"[^>]*v=")[^"]*/\1X/'` on both files, then `cmp`
  (checked when they were published).

## The plant (`/ChillerPlant`)

| Folder | What |
|---|---|
| `Clock` | time factor `TF` (linked into every Program), `ModelClock`, the station schedules `Rot_Sched`, `Chg_Sched`, `Exe_Sched`, the switch `Clock_Station` between model and station clock |
| `Set` | the operator's values: plant Auto / Off, free cooling enable, fault reset, reset limits and T&R steps, mode thresholds and delays, lead and duty selection, rotation threshold, changeover and exercise times, demand and staging timers, PI tuning (kept over an apply) |
| `IO` | the sensors TT01, TT02, TT03, TT11, TT12, TT21, FT01, PDT01 (writable points: the model or a driver in `in10`), the outputs `V01` and `Fans` |
| `Sens` | one `SensorCheck` per sensor: last good value, bad now, bad for 5 s |
| `Cons` | one valve point and check per consumer, `AHU01_SA_Dev` (AHU01 supply air minus its set value) |
| `Seq` | `Demand`, `Sequencer`, `Staging`, `TrimRespond` and the set values in force |
| `Sec` | `DutyPumps`, the dp PI, `Exercise` |
| `FC` | `FCMode`, the full-free PI, the fan PI, split range, V01 permit and frost limit, frost trip latch |
| `Alarms`, `KPI`, `Status` | plant alarms; KPI Program and its points; the plant's state as points (pages and tests read these) |
| `P01`, `P02`, `P11`, `P12`, `P21` | the pump type, five times |
| `CH01`, `CH02` | the chiller type, twice |
| `Model`, `Test` | the plant model; the test inputs and the test monitor |

**The pump type** (`pump()`): Auto / Hand / Off (`HOA` 2 / 1 / 0) with `Hand_Speed`; `Cmd` is a writable point
(an operator override goes there) and `Cmd_Out` = `Cmd` AND not locked out goes to the drive, so the
interlock holds against any override. Speed limited to 30..100 %. `Core` (PumpCore): no run feedback 10 s after
the command = fail-to-start, latched (also when the feedback is lost while running); drive trip latched; flow
proven = flow above `Proof_Flow` for 10 s; run hours, starts, idle hours. Alarms: fault (B), service hours
(C, 8000 h).

**The chiller type** (`chiller()`): Auto / Hand / Off, operator `Lockout`, own leaving set value `LWT_Own`.
`Core` (ChillerCore) is a state machine: 0 off, 1 waiting for flow (own primary pump requested), 2 starting,
3 running, 4 stopping (pump run-on), 5 locked out. It starts only on proven evaporator flow (its own primary
pump) and proven glycol flow (P21); running expected within 120 s of the enable, else fail-to-start; min run
15 min and min off 10 min kept for every source of a request; primary pump run-on 120 s; flow lost for 5 s at a
running chiller = no-flow latch. `Enable_Out` = `Enable` AND evaporator flow AND glycol flow AND not locked out:
a hard interlock after the operator level. Available = Auto, not locked out by the operator, no latched fault.
`Wait_Text` says what a start waits on (no evaporator flow, no glycol flow, min off time, reset needed).
`Viol_MinRun` / `Viol_MinOff` latch any run shorter than min run (other than a protective stop) and any start
inside min off: the tests read them. Alarms: fault and fail-to-start (B), no flow at a running chiller (A),
service hours (C, 4000 h).

## Control description

Written from what the code does. Where it differs from the full prompt ([`PROMPT.md`](PROMPT.md)), see Deviations.

- **Demand** (`Demand`): on when any good valve signal is >= 10 % for 2 min; off when every good valve is < 5 %
  for 20 min. A faulted valve signal gives neither demand nor requests.
- **Start-up** (`Sequencer`, steps shown as `Status/Step_Text`): 1 secondary duty pump on dp control, wait for
  its flow proven; 2 glycol pump P21, wait for its flow proven; 3 V01 by mode; 4 running, chillers by staging
  (each: its primary pump, flow proven, enable). Steps 1 and 2 raise the step timeout alarm (B) after 60 s and
  keep waiting.
- **Shut-down** at no demand: step 5 removes the chillers' requests (each keeps its min run) and waits until none
  runs; the primary pumps run on 120 s (chiller type); step 6: V01 to 0 %, P21 and the fans allowed for 180 s,
  the secondary pump for 300 s after the last chiller stopped, then step 0. Demand back during 5 or 6 goes back
  to 4. The fan run-on is a permission: in mechanical mode the fan PI may already hold 0 %.
- **Trim and respond** (`TrimRespond`): one reset variable R 0..100 %. R 0..50 % moves the dp set value 25 -> 60
  kPa with chilled water at 14 degC; R 50..100 % moves the chilled water set value 14 -> 7 degC with dp at 60 kPa.
  R starts at 50 % and holds for 10 min after start-up; then every 5 min: ignore 1 request; requests <= 1 trim
  -2 %; else +3 % per request above 1, at most +7 %. A consumer requests above 95 % valve and releases below
  85 %; AHU01 counts double while `Cons/AHU01_SA_Dev` > 1.5 K for 5 min. Chiller leaving set value = supply set
  value - 0.5 K (tank mixing). All valve signals faulted: 8 degC and 45 kPa fixed. Limits are guarded (no zero
  or negative span).
- **Secondary pumps** (`DutyPumps`, `DP_PI`): PI on PDT01, Kp 0.8 %/kPa, Ti 60 s, 30..100 %, tracking the speed
  that really goes out (hand, the 80 % fallback, exercise, the 30 % floor), so every return is bumpless.
  Changeover on a duty fault (lockout, or speed > 50 % with dp < 30 % of set value for 30 s): standby at once,
  "pump fault, standby running" latched (B) until `Set/Fault_Reset`. Weekly changeover Monday 10:00 while the
  plant runs: the standby starts, the duty stops 15 s after the standby runs; standby not running within 30 s:
  changeover failed (C), the duty stays. Plant off at that time: the duty swaps directly. `Set/Duty_Sel` 1 / 2
  fixes the duty while that pump is available.
- **Staging** (`Staging`): stage sets as masks (1 CH01, 2 CH02, 3 both). Lead CH01: CH01 -> CH02 alone (CH01
  stops once CH02 runs) -> both; lead CH02: CH02 -> both. Up when supply > set value + 1.0 K for 10 min, or
  summed chiller load >= 90 % of the stage capacity for 10 min; fast up at + 3 K for 3 min. Down when chiller load
  < 80 % of the next lower stage's capacity for 15 min and supply <= set value + 0.5 K. At least 10 min between
  normal changes; the timers run only while the stage's chillers all run. A chiller that becomes unavailable
  leaves at once: the smallest stage without it with the same capacity or more is taken (else the largest); its
  own min off still holds in the chiller type. Every change is logged with its model time
  (`Status/Stage_Log`). Supply sensor bad: the stage holds.
- **Rotation**: daily 06:00, at stage 0 or the lead's single stage, with `Set/Lead_Sel` on auto: the lead swaps if
  it has >= 100 h more run hours than the other and the other is available. `Lead_Sel` 1 / 2 fixes the lead while
  that chiller is available.
- **Free cooling modes** (`FCMode`, min 30 min in a mode, safety excepted, transitions logged in
  `Status/Mode_Log`):
  - mechanical -> partial when outdoor <= return - 8 K for 15 min; back when outdoor >= return - 5 K for 15 min.
    Partial: fans 100 %, the chillers stage as usual, V01 by a PI (`FC/Part_PI`, Kp 1 %/K, Ti 30 s, tracking)
    that keeps HX01's leaving water (TT03) at the chillers' leaving set value: 100 % while the exchanger cannot
    reach that, less when it could cool the return further, closed while the glycol (TT11) is not at least 0.5 K
    colder than the return (TT02) (Deviations).
  - partial -> full free when outdoor <= chilled water set value - 8 K for 15 min; back to partial when supply >
    set value + 1.0 K for 10 min with V01 and fans at 100 %; then no full free for 60 min unless the outdoor fell
    2 K more.
  - full free: staging off (chillers off); one PI on the supply (Kp 8 %/K, Ti 180 s, tracking), split range:
    output 0..50 % = V01 0..100 % with fans off, 50..100 % = V01 100 % and fans 15..100 %. Both PIs follow the
    valve's real position while they are not in control, so a mode change, the frost limit, the flow permit or an
    operator override never makes the valve jump.
  - mechanical: V01 0 %; fans hold TT11 at clamp(outdoor + 5 K, 18, 35) degC (PI Kp 5 %/K, Ti 120 s); while a
    chiller runs the fan speed is capped by TT12 (100 % at 12 degC down to 0 % at 10 degC).
  - safety (free cooling disabled, TT21, TT02, TT03 or TT11 faulted, frost trip): mechanical at once. Supply
    sensor faulted in full free: partial at once.
  - `Status/Banner`: FROST TRIP / OFF / FREE COOLING / PARTIAL / MECHANICAL, `Reason_Text`, `Mode_Time`.
- **Frost protection of HX01**: V01 opens only with secondary flow proven (the pumps' own flow proven), no frost
  trip and TT03 and TT11 valid; below 4 degC at TT03 V01 is limited by 20 %/K (0 % at -1 degC). TT03 < 2 degC for
  5 s -> frost trip: V01 0 %, fans off, the secondary pump keeps running, latched alarm (A), reset by
  `Set/Fault_Reset`. TT11 < -16 degC -> glycol alarm (B).
- **Alarms** (classes `ChillerPlant_A` priority 20, `_B` 80, `_C` 150, routed to `ChillerPlantConsole`):
  - A: no chiller available with the plant in step 4 outside full free (30 s); no flow at a running chiller
    (5 s); frost trip; supply > set value + 3 K for 20 min, suppressed for 30 min after start-up.
  - B: chiller fault, chiller fail-to-start, pump fault (each pump), secondary pump fault with standby running,
    sensor fault (each sensor), consumer valve signal fault, start-up step timeout, glycol below -16 degC.
  - C: weekly changeover failed, pump exercise failed, service hours due (each unit).
- **Sensor faults** (`SensorCheck`): bad status, not-a-number, outside the range (temperatures -40..60 degC, FT01
  -0.5..20 l/s, PDT01 -5..200 kPa), or a flat line (no change of 0.005 K / 0.002 l/s / 0.02 kPa for 30 min). The
  check holds the last good value; reactions and the alarm come after 5 s. Reactions: TT21 or TT02 -> mechanical
  only; TT01 -> stage held, chillers on their own set value; TT03 or TT11 -> V01 0 %, no free cooling; PDT01 ->
  secondary pump fixed 80 %; FT01 -> KPIs show no value, no stage-up on load; a valve -> no demand or request
  from it; all valves -> 8 degC, 45 kPa.
- **Pump exercise** (`Exercise`): Wednesday 10:00, every pump idle for 168 h or more runs 120 s. While the plant
  is off, V01 strokes 0 -> 100 -> 0 % in the same 120 s with the duty secondary pump running. An exercised pump
  not running after 15 s: exercise failed (C).
- **KPIs** (`KPI`, points in `/ChillerPlant/KPI`): cooling Q = FT01 x 4.19 x (TT02 - TT01) kW; per chiller from
  its primary flow and dT (`CH0x/Q`); electric (model): chiller Q / COP(TT12), pumps P_nom x speed^3, fans
  4 x 1.0 kW x speed^3; plant COP now (mean of the last full minute) and today (kWh / kWh); free-cooling hours
  (partial + full) total and today; free-cooling kWh = HX01 heat; saved = HX01 kWh / COP(outdoor + 8 K) - P21
  and fan energy while free cooling; share of free cooling today. FT01 faulted: cooling, COPs and share have
  status null and nothing is counted.

## Plant model (`make_sim.py`, folder `Model`)

All in model seconds, step at most 1 s. Water 4.19 kJ/kgK, glycol 3.7 kJ/kgK and 1040 kg/m3.

- **Load**: daily profile Mon-Fri 00-07 10 kW, 09 90, 12 140, 15 165, 18 80, 22 10 kW, linear between; weekend
  10 kW; a scale input; or a fixed kW (`Test/Load_Mode` 1, `Load_kW`). Split over the consumers by weight.
- **Stand-in valves**: v = clamp(Q_i / Q_des,i x 6 / max(13 - TT01, 1), 0, 1); above 13 degC supply nothing is
  served.
- **Hydraulics**: pump H = 180 s^2 - 0.96 q^2 kPa, pipes 0.5 q^2, consumers K = sum(q_des,i x v_i) / sqrt(40 kPa);
  index dp = 180 s^2 / (1.46 K^2 + 1), q = K sqrt(dp); served Q_i = min(Q_i, q_i x 4.19 x (13 - TT01)); return =
  supply + served / (q x 4.19).
- **Pumps**: speed follows the command at 20 %/s (full flow in 5 s); flow = design x speed (secondary: from the
  hydraulics).
- **Chillers**: Q -> min(m cp (T_in - SP), Q_nom), first order 120 s after a 60 s start delay; COP = 4.0 + 0.08 x
  (32 - TT12) within 2.5..6.5; condenser heat Q x (1 + 1 / COP).
- **Tank**: 4 layers of 375 l, plug flow (chillers to the bottom and from the top, supply from the bottom, return
  after HX01 into the top).
- **Glycol**: HX01 effectiveness 0.75 on the smaller capacity flow (glycol 10 l/s x V01); dry cooler T_out = OAT +
  (T_in - OAT) x exp(-UA / C), UA = 2 + 28 x fan speed kW/K, C = 38.5 kW/K at 10 l/s; 0.5 m3 lumped.
- **Sensors**: the model value with damping (5 s temperatures, 2 s flow and dp) and a little noise (so a frozen
  sensor is a flat line); test faults per sensor `Test/F_<sensor>`: 1 out of range, 2 bad status, 3 frozen,
  4 forced to `FV_<sensor>`.
- **Test inputs** (`Test`): outdoor temperature and a ramp, load mode, kW and scale, tank and glycol presets, a
  trip per pump and chiller, a lost run feedback per pump, a secondary flow fault, and `Monitor`: while
  `Test/Arm` is true it keeps the largest and smallest supply deviation, the lowest TT03 and the largest dp error
  in the station, every tick.

## Bindings

Each consumer in `plant.json` has a `binding`: `standin` = the model's stand-in valve, or a slot path = the real
valve point (linked into `Cons/V_<name>` from outside the plant at apply time). **Now every consumer is a stand-in
valve**:

| Consumer | Design load | Binding |
|---|---|---|
| CR101 .. CR108 (room cooling) | 3 kW each | stand-in |
| AHU01 cooling coil | 40 kW | stand-in; counts double on `Cons/AHU01_SA_Dev` |
| REST (rest of the building, one lumped valve) | 117 kW | stand-in |

**Binding to the real floor valves and AHU01 is not done.** The paths of the office floor's cooling valves and
AHU01's cooling valve are written in `plant.json` (`floor_valve`) but not used. `Cons/AHU01_SA_Dev` is a test
point, not linked to AHU01. The rooms' condensation guards do not yet get the plant's supply temperature as their
chilled water temperature. Sensors and outputs are bound to the model; a site binds the `IO` points to its driver
points instead.

**Adding a consumer**: one entry in `consumers` of `plant.json` (name, label, `q_des`, `weight`, `binding`), then
`./apply.sh`. The generator adds its valve point, its sensor check, its inputs on `Demand` and its share of the
load and hydraulics. The whole plant is replaced; `keep.py` carries the operator's set values (everything under
`Set`, each unit's HOA, hand speed, lockout, own set value, timers, service interval) and the Program counters
(run hours, starts, idle hours, free-cooling hours) over, and fails the apply if a value does not read back. Not
kept: test inputs, the time factor, the model's state.

## Time factor and model clock

- `Clock/TF` (default 1) is linked into every Program. Each Program integrates real time x TF, and its tick is
  0.5 s / TF (at least 0.1 s), so a loop sees the same model step up to about TF 5. Every timer of the plant is in
  a Program, so a test speeds the plant up by writing TF alone: nothing is shortened and restored. Tests with
  limits of seconds run at TF 1; staging and rotation at 5; long waits at 10.
- `Clock/ModelClock` runs the week at TF; `Clock/Jump_To` (hours since Monday 00:00) jumps it, so a test reaches
  06:00 or Monday 10:00 in minutes. The load profile follows the model clock. With `Clock/Clock_Station` true the
  daily rotation, the weekly changeover and the exercise come from the station's own schedules instead (the
  production source; edit their times in the scheduler).
- Delays are read in model seconds from `Clock/Model_S` in the same read as the value; an upper limit is judged
  on the late bound of the read, a lower limit on the early one. A delay test shows the delay is there and
  roughly fits; timing precision is not the point.

## Pages

![Plant page, mechanical mode](pictures/page-mechanical.png)
Plant page in mechanical mode: both chillers running, stage 3, 160 kW.

![Plant page, partial free cooling](pictures/page-partial.png)
Plant page in partial free cooling at 0 degC outdoor, 60 kW: fans 100 %, glycol 4.6 degC, V01 at 7.5 % by its PI, HX01 carries 15.7 kW, CH02 runs at 42 % for the rest.

![Plant page, full free cooling](pictures/page-full-free.png)
Plant page in full free cooling at -6 degC outdoor, 60 kW: both chillers off, V01 at 31 %, fans off, HX01 carries 32 kW, electric power 2.8 kW.

![Operator page](pictures/page-operator.png)
Operator page: reset limits, T&R steps, demand, free-cooling modes, timers, lead, duty pump, requests.

![Chiller faceplate, CH01](pictures/faceplate-chiller.png)
Chiller faceplate, here CH01 running at 83 % load.

![Pump faceplate, P11](pictures/faceplate-pump.png)
Pump faceplate, here P11 on Auto at 62 %, flow proven.

![Trend page](pictures/page-trend.png)
Trend pop-up (button "Trends"): supply, set value and outdoor; stage and mode; load. Here the hours after an apply, the 100 kW step of T16 and the step to 0 degC outdoor for the partial picture.

Generated by `make_hmi.py` on top of the skill's `npx.py`: `px/Plant.px` (plant schematic, mode banner, KPI card),
`px/Pump.px` (one faceplate for all five pumps), `px/Chiller.px` (one faceplate for both chillers), `px/Operator.px`
(operator values), `px/Trend.px` with two chart files (supply, set value, outdoor; stage and mode; load). The view slots are part of the generated plant, so the apply brings them: `/ChillerPlant` has
the views `Plant`, `Operator` and `Trend` (`file:^px/chillerplant/Plant.px` ...), every unit folder a view `Faceplate` (`Pump.px` or
`Chiller.px`), with ords relative to the folder the view sits on. The files go into the station's file space
with the skill's `station.sh`, then the view is shown:

```bash
../../scripts/station.sh put px/Plant.px px/chillerplant/Plant.px     # the same for Pump, Chiller, Operator, Trend and the two .chart files
../../scripts/nia.sh show /ChillerPlant Plant
```

## Tests

Run with `./test.sh <verb>` on Niagara 4.15, the bench station (a soft station), over the station's web
interface. Each verb sets its own stage (`base`, then its load, outdoor temperature and stage, waited for and
held), restores every value it changed at the end and reads the restore back. Pass / fail comes from the exit
codes of `nweb.py wait` and from values latched in the station (Staging and FCMode logs, the violation flags of
the chiller type, `Test/Monitor`). Each verb writes `results-T<n>.txt`, whose first lines say OVERALL PASS or FAIL
and when it ran.

Builds: **A** = the first complete apply (2026-12-09). **B** = the apply of 2026-12-10 22:34 with two fixes found
by reading the code before the stage B tests: the chiller type keeps state 3 while the flow is missing, so the
no-flow latch and its A alarm can come (before, the interlock stop moved it to "stopping" within a tick and the
5 s count never ended); and a lead fixed by the operator holds only while that chiller is available (before, lead
CH02 with CH02 faulted left the plant with no chiller). **C** = 2026-12-10 22:53: the dp loop holds its output
through a pump changeover (T12's first run on B failed "dp within +-10 % after 60 s": the standby started from
30 %), plus the points the pages need. **D** = 2026-12-10 23:27: the consumers get different load weights (with
equal ones all ten stand-in valves requested together and the reset hunted; `results-T8-run1-equal-loads.txt`).
**E** = 2026-12-11 03:57: partial free cooling modulates V01 (Deviations), found by reading the model's formulas
against the free-cooling tests before their first run; and the full-free PI's tracking counts the fan half of its
split range only with V01 fully open, so an operator override of the fans alone does not open the valve.
**F** = 2026-12-11 05:55: in partial V01 opens only while the glycol from the dry cooler is at least 0.5 K colder
than the return (seen in T10); the KPI Program takes its free-cooling hours from the slot again when `keep.py`
writes them back after an apply (the first apply with hours to keep lost them; seen kept in the build G apply).
**G** = 2026-12-11 08:55: the frost limit of V01 is taken off the command (Deviations), after T13's first run
tripped on frost at -25 degC (`results-T13-run1-build-F.txt`).
**H** = 2026-12-11 09:25: every sensor point and consumer valve point has a null fallback, after T15's first run
(`results-T15-run1-build-G.txt`): a sensor with a fault status read "0.0 ok" (a writable point skips an input with
a bad status and shows its fallback), so PDT01 and TT21 with a bad status raised no alarm and no reaction.

| Test | What is checked | Result | File | Build |
|---|---|---|---|---|
| T1 pump | P11: start -> running within 10 s; run feedback lost -> fault alarm within 12 s, command dropped; Hand 50 % holds; 1 h model time counts 1.00 h +-1 % | PASS, 12 of 12 (2026-12-09 23:43) | `results-T1.txt` | A |
| T2 chiller interlock | CH01 enabled with P01 stopped: no start, "no evaporator flow" shown; P01 on -> running within 130 s; leaving water at its set value +-0.5 K within 10 min at 40 kW | PASS, 6 of 6 (2026-12-10 04:28) | `results-T2.txt` | A |
| T3 chiller fault | fault during run -> disabled within 2 s, alarm, P01 runs on 120 s then stops; no restart before reset and min off | PASS, 9 of 9 (2026-12-10 04:51) | `results-T3.txt` (a first run, `results-T3-run1-loaded-station.txt`, FAIL 8 of 9: the 2 s read at 2.1 s while other test streams loaded the station) | A |
| T4 start-up | 0 -> 40 kW at 20 degC: demand after 2 min, order secondary, P21, P01, CH01, each step after the previous one proven; CH01 running within 4 min | PASS, 5 of 5 (2026-12-10 22:45) | `results-T4.txt` | B |
| T5 stage up | 40 -> 160 kW at 25 degC: stages in order, >= 10 min apart; supply within set value + 1.5 K 30 min after the last | PASS, 5 of 5 (2026-12-11 04:16): CH02 alone after 1690..1703 s, both 676 s later; supply 0.39..0.51 K under the set value 30 min after | `results-T5.txt` | E |
| T6 stage down | 160 -> 30 kW: stages in order, no run < 15 min, no restart < 10 min after a stop | PASS, 5 of 5 (2026-12-11 04:24): first change after 1094..1105 s, the next 901 s later; CH01 off for 967..982 s before it ran again; no violation flag | `results-T6.txt` | E |
| T7 rotation | run hours CH01 1200, CH02 1000, lead CH01, stage 1: at 06:00 lead CH02, supply within +-1 K | PASS, 6 of 6 (2026-12-11 04:34): lead CH02 at Mon 06:00, CH02 running and CH01 off from 06:01; supply -0.85..-0.38 K against the set value | `results-T7.txt` | E |
| T8 chiller fault | CH02 faults at 50 kW -> CH01 running within 2 min (or its min off), alarm B, supply within set value + 1 K in 20 min | **FAIL, 4 of 5** (2026-12-11 03:56, from a settled plant): CH02 out of the table within 7 s, CH01 running after 70..80 s, alarm B: pass. Supply 2.8..4.2 K above the set value 20..25 min after the fault. Reason below the table | `results-T8.txt` (= `results-T8-run4-settled-stage.txt`; earlier runs: `-run1-equal-loads`, `-run2-stimulus-during-start-up`, `-run3-stage-not-settled`) | D |
| T9 interlock | P01 fault while CH01 runs -> CH01 off within 5 s, alarm A | PASS, 3 of 3 (2026-12-10 22:37) | `results-T9.txt` | B |
| T10 free cooling | 60 kW, outdoor 20 -> -10 degC and back (as a ramp of 10 K/h, see Deviations): mechanical -> partial -> full and back, each once per direction, none within 30 min of the last, supply within +-1.5 K | **FAIL, 4 of 5** (2026-12-11 05:46): modes 0>1 at +2.2 degC outdoor, 1>2 at -2.9, 2>1 at +9.8, 1>0 at +14.8, gaps 1801 / 9665 / 1801 s, every mode drove its outputs (342 reads), no frost trip: pass. Supply between -2.19 and +3.98 K of the set value. Reason below the table | `results-T10.txt` (= `results-T10-run1-build-E.txt`) | E |
| T10b partial guard (not in the full prompt) | partial: V01 by its PI with cold glycol; closed while the glycol is warmer than the return; open again after | PASS, 4 of 4 (2026-12-11 05:55): V01 5.7 % and rising with glycol at 1.1 degC; outdoor stepped to 16 degC: glycol 13.3 against a return of 13.0 degC, V01 0 %, mode still partial, fans 100 %; outdoor back to 0 degC: V01 opens again | `results-T10b.txt` | F |
| T11 reset | AHU01 valve forced, counting double -> dp set value rises, then chilled water set value falls >= 1 K within 45 min; all valves < 50 % -> R reaches 0 % (14 degC, 25 kPa) | PASS, 5 of 5 (2026-12-11 05:02): +3 % per interval with AHU01 counting double; dp set value 55.8 -> 60 kPa first, then the chilled water set value 14.0 -> 12.6 degC after about 35 min; R 0 % after 2.50 h (30 steps of -2 %): the full prompt's 2 h is not met, see Deviations | `results-T11.txt` | E |
| T12 pumps | P11 fault -> P12 running within 10 s, dp within +-10 % after 60 s; Monday 10:00 changeover with 15 s overlap | PASS, 6 of 6 (2026-12-10 23:02); a first run on build B failed the dp check (fixed in C) | `results-T12.txt` | C |
| T13 frost | -25 degC, 10 kW, full free: TT03 never < 2 degC; secondary flow fault -> V01 0 % within 5 s; TT03 forced 1.5 degC -> trip latched, fans off | PASS, 9 of 9 (2026-12-11 09:09): one model hour at -25 degC (glycol down to -22.8 degC): lowest TT03 3.56 degC, no trip, V01 0..7 %, supply within +-0.6 K; flow lost: V01 0 % after 0.7..1.7 s, open again with the flow back; TT03 forced: no trip in the first 3 s, trip after 6.2..7.2 s, V01 0 %, fans off against an override of 100 %, P11 running, alarm A, latched with TT03 back at 13 degC, cleared by the reset. A first run on build F failed (4 of 9): frost trip at -25 degC, fixed in G | `results-T13.txt`, reads of the cold hour in `results-T13-cold-phase.csv` (first run: `results-T13-run1-build-F.txt`) | G |
| T14 no demand | valves < 5 % -> chillers off after 20 min; run-ons 120 s / 180 s / 5 min kept; restart on demand | PASS, 7 of 7 (2026-12-10 23:14) | `results-T14.txt` | C |
| T15 sensors | TT21, TT01, PDT01 faults react as stated | PASS, 9 of 9 (2026-12-11 09:31): PDT01 with a bad status: duty pump fixed at 80 %, alarm B, no changeover, dp control again after; TT01 out of range: both chillers on their own set value (7 degC), alarm B, the stage holds for 15 min with CH01 at 98 % load, plant set value and staging again after; TT21 with a bad status in partial: mechanical after 3..15 s (reason safety), alarm B, V01 0 %, stays mechanical for 10 min, free cooling again 19 min after the sensor is good. A first run on build G failed (6 of 9): a bad status was not seen, fixed in H | `results-T15.txt` (first run: `results-T15-run1-build-G.txt`) | H |
| T16 KPIs | steady 100 kW: Q within +-3 % of the model, COP within +-5 % of the formula | PASS, 3 of 3 (2026-12-11 13:44): 100 kW at 25 degC outdoor, mechanical, both chillers running, 8 samples over about 320 model s after 600 s settled: cooling KPI 100.0 kW against 100.0 kW served in the model (-0.02 %); plant COP 3.51 against 3.52 from the formula (-0.11 %), electric 28.43 against 28.44 kW (chillers 22.55, pumps 5.02, fans 0.80). A first run stopped in the COP check on a fault of the test's own text formatting; its Q check had passed | `results-T16.txt` (first run: `results-T16-run1-test-aborted.txt`) | H |

**Why T10's supply check fails.** Two things, both visible on the trend page. (1) The reset and the stand-in
valves hunt: the set value creeps up by the trim until the first valves request, then drops by up to 1 K in one
step, and the supply runs after it through the tank; in full free the supply was up to 2.2 K under a set value
that had just been trimmed up. (2) At the end of full free the exchanger runs out of capacity while the outdoor
air rises; the valves saturate, the reset lowers the set value to 7 degC, and the fall-back rule waits for
"supply above set value + 1 K for 10 min" before the chillers may start: 4 K at that moment. The run also showed
a fault that build F removes: partial holds for its 30 min while the outdoor air rises past the return, and the
fully open valve then sent glycol of 15.5 degC through HX01 against a return of 12.1 degC (T10b tests the guard).
T10 was not run again on build F: (1) and (2) follow from the full prompt's reset and fall-back rules and would remain.

**Why T8's supply check fails** (not fixed: it follows from the full prompt's numbers, and one more chiller is not there
to help). CH01 has 60 kW for the 50 kW load, but its primary pump moves 2.4 l/s. The stand-in valves take the flow
that brings their return to 13 degC, and the reset raises the supply until the valves are nearly open: at 50 kW
that is a supply of about 11 degC and a secondary flow of about 6 to 7 l/s (computed from the model's formulas). With more secondary than primary flow the tank mixes return water
into the supply: the supply stays 2 to 3 K above what CH01 delivers. The valves then saturate, every consumer
requests, and the reset lowers the set value by about 1 K per 5 min (R 98 %, set value 7.3 degC at the end of the
window), while the 10 kW of spare capacity cools the 1.5 m3 tank by only about 0.1 K per min. The supply does come
down, but not to within 1 K of a set value that falls ahead of it. With CH02 available the staging answers this
state with a stage-up on temperature; here CH02 is the faulted machine.

## Deviations from the full prompt

- **Program objects** for sequencing, staging, T&R, every timer, the PIs and the model: kitControl's timers and
  LoopPoint run in real time only (no test time factor) and LoopPoint cannot track.
- **Model clock for tests**; the station schedules are the production source of the 06:00 and Monday / Wednesday
  10:00 events: a test cannot wait for a real Monday.
- **Consumers are stand-in valves**: the floor's and AHU01's valves are not bound, AHU01's supply air deviation
  is a test point, and the rooms' condensation guards do not get the plant's supply temperature (Bindings).
- **Roles are not handed back**: P11 in Hand or faulted makes P12 duty, CH01 in Hand or faulted makes CH02 lead,
  and neither returns by itself after the reset (until the weekly changeover, the rotation or the operator's
  selection). Right for the duty pump; it means the 120 kW machine can lead at night after one CH01 fault.
- **A fixed lead holds only while that chiller is available**: the full prompt does not say; otherwise "on fault the
  next stage without it starts" fails for lead CH02.
- **FT01 faulted = no stage-up on load**, read from "staging on temperature only"; stage-down still uses the
  chillers' own load, which does not depend on FT01.
- **Sensor points have a null fallback**: a writable point skips an input with a bad status and shows its
  fallback, so with a fallback value a sensor with a fault status reads "0.0 ok". With a null fallback the point
  reads null, and the sensor check behind it holds the last good value and reports the fault.
- **Sensor fault includes a flat line** (no change for 30 min) besides status and range; the model's noise makes
  it detectable. Valve signals are checked against -5..105 %.
- **Secondary pump flow proven at 0.5 l/s**, not 50 % of the 7.2 l/s design (`plant.json` `proof_flow`; P01,
  P02 and P21 prove at half their design flow). The pump type proves flow when `Flow` > `Proof_Flow` for 10 s
  (`PumpCore`). The secondary flow comes from the model's hydraulics: it follows the valves, not the pump speed.
  At the 10 kW night load the stand-in valves open less than 40 %, and the model's formulas give about 1.9 to
  2.9 l/s at 14 degC supply (25..60 kPa) and about 0.5 l/s at 7 degC and 60 kPa. With 3.6 l/s the duty pump
  would never prove flow at night: start-up step 1 would wait (step timeout alarm), no chiller would start and
  V01 would stay shut. These figures are computed from the formulas, not measured. At 7 degC and 10 kW the flow
  sits at the proof value itself; whether it stays proven there is not tested (in T13, at 10 degC supply
  and 10 kW, FT01 read 0.65 to 1.0 l/s and the flow stayed proven). The P11 faceplate picture
  shows 1.18 l/s, flow proven.
- **Partial free cooling modulates V01** (the full prompt: V01 100 %, fans 100 %). The model's exchanger is limited by
  its water side (HX01 leaving water = 0.25 x return + 0.75 x glycol), and at part load the dry cooler holds the
  glycol within 1 to 2 K of the outdoor air. At 60 kW the fully open valve cools the return to about 7.5 degC at
  the moment partial starts (outdoor 4.5 degC), below the chillers' leaving set value of about 10 degC: the supply
  would run up to 5 K under its set value, and below about -1 degC outdoor HX01's leaving water would fall under
  2 degC and trip the frost protection, in every cold start. So in partial a PI holds TT03 at the chillers' leaving
  set value with V01: fully open whenever the exchanger cannot reach it (the full prompt's partial), cut back otherwise,
  and opening from 0 % without a jump. V01 stays closed in partial while the glycol is not at least 0.5 K colder
  than the return (the mode holds for 30 min while the outdoor air can rise past the return). The figures are computed from the model's formulas; the fully open valve
  was not run on the station.
- **The frost limit of V01 is taken off the command** (the full prompt: TT03 < 4 degC -> V01 limited, 20 %/K): the
  valve gets its command minus 20 % per K below 4 degC. Built first as a cap (100 % at 4 degC, 0 % at -1 degC) it
  did nothing where it is needed: the glycol pump moves 10 l/s, so with glycol at -19 degC 1 % of V01 carries about
  9 kW, the 10 kW night load needs under 1 %, and the cap still allows 60 % at 2 degC. T13's first run tripped on
  frost with the valve at 3 %. Taken off the command, a few % of valve are shut 0.2 K below 4 degC, and the mode's
  PI follows the real valve by its tracking. In very cold weather the valve works in its lowest few % and the
  limit takes part in the control: in T13 V01 moved between 0 and 7 % and TT03 between 3.6 and 13 degC.
- **T13 reaches -25 degC as a step from full free at 0 degC**, with `Set/CHW_Max` at 10 degC for the test: at
  10 kW the reset trims the set value to 14 degC, the stand-in consumers take nothing above 13 degC supply, and
  HX01 would carry no load. The hour at -25 degC runs at time factor 5 (the frost limit is a fast loop).
- **"No chiller available" alarm** counts only while the plant is in step 4 outside full free, after 30 s: in
  full free no chiller is wanted.
- **Pump exercise** every Wednesday 10:00 for pumps idle >= 7 days (in season no pump is that idle); the V01
  stroke comes every such Wednesday while the plant is off, not once.
- **T10 sweep at 10 K/h**: outdoor 20 -> -10 degC in 3 h of model time and back in 3 h, not 6 h each way (the
  whole sweep is then 36 min on the bench at time factor 10). Every mode still gets its 15 min delay and its
  30 min minimum. The faster ramp makes the supply check harder, not easier.
- **T11 limits**: trimming R from 50 % at -2 % per 5 min takes 25 x 5 min = 125 min, more than the full prompt's 2 h;
  the test uses the computed limit (R / 2 + 1) x 5 min and says whether 2 h was met. "One valve forced" is read as
  AHU01's valve at 100 % with its supply air 2 K high (it counts double, so 2 requests, +3 % per 5 min): one
  request alone is ignored. From R 50 % (where a start-up leaves R) the dp set value is already at 60 kPa and
  cannot rise, so the test first trims to R 44 %.
- **The stand-in consumers have different load weights** (`plant.json`, rooms 0.83 to 1.17 of the mean): with
  the same load per design load everywhere all ten valves requested together and T&R swung between -2 % and
  +7 % (0.98 K on the set value). A model choice, not control logic.
- **Pages** (`make_hmi.py`, against the full prompt's description of the pages). Nothing moves on the pages:
  - fans: four circles, filled green while the fans run, speed as a number; they do not turn.
  - pumps: circle with triangle, green running, red stopped (the same red as a fault lamp); no turning mark.
  - pipes: fixed colours (supply blue, return orange, glycol purple), not coloured by temperature.
  - no flow marks in the pipes.
  - TK01: four layers with their temperatures as numbers, in fixed colour bands (warm top, cold bottom), not
    a gradient from the values.
  - V01: a three-way symbol with its opening as a number; the drawing does not show the share.
  - consumers: one block (largest valve, requests, dp, dp set value), not one valve per consumer.
  - flows on the schematic: FT01 only; the primary and glycol flows are on the faceplates.
  - trend: three charts (supply, set value, outdoor; stage and mode; load), each opens on "Today", not a fixed
    24 h window; no stage-change markers.
  - as asked: chiller colours by state with a load bar, mode banner with reason and time in mode, KPI card,
    both faceplates, the operator page, one pipe cut at each crossing, 0 overlap findings from `make_hmi.py`.

## Not tested

- The station schedules as the event source (`Clock_Station` true); every test uses the model clock.
- The alarms no test provokes: step timeout, glycol below -16 degC, service hours, exercise failed, changeover
  failed, supply high for 20 min, consumer valve signal fault, "no chiller available".
- Sensor faults of TT02, TT03 (other than the frost test), TT11, TT12 and FT01; all valve signals faulted; a
  frozen sensor (flat line). After build H a sensor point reads null at the start of the station or of an apply
  until its first value comes: sensor alarms can come once then (not looked at).
- Pump exercise and the V01 stroke.
- A start of free cooling at -25 degC from mechanical (through partial with the fans at 100 %): T13 enters full
  free at 0 degC first.
- `keep.py` as a scripted test: it was proven by hand in the build B apply (`Set/CHW_Min` set to 7.5 before,
  "restored" and read back after, 16 values carried, then set back to 7.0).
- Binding to real valves, sensors and drives.

## Buttons in a browser

Until 2026-12-26 the 20 buttons of `Pump.px` (3), `Chiller.px` (5), `Plant.px` (2) and `Operator.px` (10) that set a value did nothing when clicked in a browser (in
Workbench they worked): the argument of each `ActionBinding` was written as a text attribute, and the station answers
such a click with a page reload and invokes nothing. The generator (the skill's `npx.button()`) now writes the argument
typed; the pages look as before. Test: the skill's `scripts/npxclick.py` clicks every button of a page in headless
Chrome and reads the station's audit after each click (the action invoked, with the button's value), then writes the
old value back. Results: `results-TB-Pump.txt`, `results-TB-Chiller.txt`, `results-TB-Plant.txt`, `results-TB-Operator.txt`; each `-old` file is the page before the repair (its value buttons fail).
