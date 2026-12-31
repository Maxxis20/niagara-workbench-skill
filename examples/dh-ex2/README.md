# DH-ex2 on Niagara 4: district heating substation

A district heating substation in one station folder, `/DH`: a domestic hot water loop (TC1) and a heating loop
(TC2), each with a heat exchanger, a control valve and a pump; an outdoor temperature with sensor supervision,
fallback and a slow filter; a heating curve with summer stop; temperature, sensor and pump alarms with a common
alarm; a plant model of kitControl blocks that closes both loops, so the station runs without I/O; an operator page
with both loops drawn, and a trend pop-up per loop. Everything is generated as text (kitControl blocks, control
points, Px pages, chart files) and loaded into a running Niagara 4.15 station; the tests run from a script. The
same plant is built on other platforms by the sister skills (PLCnext, EBO), from the same requirements.

The prompt a stranger would give for this result: [PROMPT.md](PROMPT.md).

**Known fault (measured 2026-12-27 on the station, not repaired in this version): one bad sample switches a loop
off.** Each controller's `loopEnable` takes its sensor's fault flag at once (no delay), and a LoopPoint that is
disabled gives 0 % and restarts its integral from 0. Measured on a copy of this program with a twin of each
controller beside it (enabled by its pump only), a sensor value of 150 degC (range -20..120) for one write, 2 s
and 10 s: heating TC2 (output 24.4 % before): the valve went to 0 % and was more than 1 % off for 171 to 177 s;
the heating flow fell 4.9 K (one write, 2 s) and 6.8 K (10 s). Hot water TC1 (output 5.7 %, fast exchanger): more
than 1 % off for 5, 9 and 24 s; the hot water fell 9.1, 16.9 and 38.3 K. A plain PI fed the same raw value is no
answer either: the twins took the 150 degC into their integral (their output more than 1 % off for the whole 280 s
watched). The repair (a value out of range replaced by the last good value at once, the controller goes on; the
fault, its alarm and the safe state only after a delay) follows as its own version. Bench files: the twin copy and
its test are not part of this example. A not-a-number from a sensor takes the same path (the fault flag turns at
once).

**Known fault (found by reading 2026-12-30, not measured, not repaired in this version): one call of the pump P2
trip switches the heating controller off.** `Sim/P2_TRIP` reaches TC2's `loopEnable` through `P2_OK` and `TC2_EN`
with no delay, so the path is the one measured above: TC2 gives 0 % and restarts its integral from 0. The repair
(the trip acts on the controller only after 1 s) follows with the sensor repair.

**Known fault (by the lag's arithmetic 2026-12-30, not repaired in this version): the outdoor filter starts from 0,
not from the outdoor temperature.** After an apply or a station start `TE2B_F` (900 s, a LoopPoint used as a lag)
rises from 0 whatever the outdoor value is, so the heating curve reads a warmer outdoor temperature: with the curve's
0.85 K per K, the heating set value is 1.6 K low at -5 degC and 6.3 K low at -20 degC 15 min after the start, and
within 0.5 K only after 32 min (-5) and 53 min (-20). In summer weather the summer stop comes late the
same way: at 20 degC P2 runs about 35 min (the filter reaching 18 degC) plus the 60 min summer delay after a start. On the bench `./test.sh settle` hides it (below). The repair
(the mean of the values since the start until the filter time is over) follows as its own version.

**What was built** (as `make_program.py` prints it): **217 components**, the folder `/DH` and 216 under it (kitControl blocks and control
points; no Program objects), three Px pages, two chart files.

![operator page](pictures/page.png)

## What is where

Folder `/DH`:

| Folder | What |
|---|---|
| `Set` | the set values an operator changes, as writable points with the min / max of the requirements: `TOUT_FALLBACK`, `DHW_SP`, `DHW_HI_LIM`, `DHW_LO_LIM`, `SUM_START`, `SUM_STOP`, `CRV_N20`, `CRV_0`, `CRV_P20`, `TS_MIN`, `TS_MAX`, `HEAT_HI_LIM`, `HEAT_LO_LIM`, and the switches `DHW_ENABLE`, `HEAT_ENABLE` |
| `Sim` | the operator of the plant model (test inputs): `SIM_TOUT` outdoor, `SIM_TAP` hot water tapping 0..12, `P1_TRIP`, `P2_TRIP` |
| `OUTDOOR` | `TE2B_IN` (sensor point), `TE2B_FAULT`, `TE2B` (the value, clamped to the sensor range, or the fallback), `TE2B_F` (900 s filter), `TE2B_FV` (the filter while it is in range, else `TE2B`: what the curve and the summer stop read) |
| `TC1_DHW` | `TE1_IN`, `TE1_FAULT`, `P1_OUT`, `TC1` (PI), `TV1_OUT`, the temperature alarm `DHW_TEMP_ALM` (an And of its on-delay `DHW_TEMP_ALM_DLY` and its condition) |
| `TC2_HEAT` | `TE2A_IN`, `TE2A_FAULT`, the heating curve to `HEAT_SP`, summer stop `SUMMER` (set by `SUM_SET`, an And of the on-delay `SUM_SET_DLY` and its condition), `P2_OUT`, `TC2` (PI), `TV2_OUT`, `HEAT_TEMP_ALM` (an And of `HEAT_TEMP_ALM_DLY` and its condition) |
| `ALARM` | `ALM_SENSORS`, `ALM_PROCESS`, `OUT_BAD` (a controller output outside 0..100 %), `ALARM_SUM`, `ALARM_OUT` |
| `Plant` | the plant model: hot water exchanger, heating exchanger, the pumps' run state (`P1_ON`, `P2_ON`) |

Views of `/DH`: `Overview` (the operator page), `TrendDHW` and `TrendHeat` (the trend pop-ups).

Set values of the requirements that are block properties, not points:

| Requirement | In the station |
|---|---|
| outdoor filter 900 s | `OUTDOOR/TE2B_F.integralConstant` = 1200 / T (1.333) |
| TC1 band 60 degC, Ti 15 s | `TC1_DHW/TC1.proportionalConstant` = 100 / band (1.667 %/K), `.integralConstant` = 60 / Ti (4.0 repeats/min) |
| TC2 band 40 degC, Ti 60 s | `TC2_HEAT/TC2`: 2.5 %/K, 1.0 repeats/min |
| alarm delays 300 s / 600 s, summer delay 3600 s | `onDelay` of `DHW_TEMP_ALM_DLY`, `HEAT_TEMP_ALM_DLY`, `SUM_SET_DLY` |

**Sensors.** Each sensor point (`TE1_IN`, `TE2A_IN`, `TE2B_IN`) is fed by a link from the plant model and has a
null fallback: a dead link or a source with a bad status reads `{null}`, never a healthy-looking `0.0`. Its fault
flag (`TE1_FAULT` ...) is true when the point's status is fault, down, stale or null, or its value is outside the
sensor range (-20..120 degC; outdoor -45..50), not-a-number included. A fault disables that loop's controller, which
closes its valve; an outdoor fault switches the curve and the summer stop to `TOUT_FALLBACK` (0 degC). Each fault
goes into the common alarm.

**Bad numbers.** The facets of a set value refuse infinity and values out of its range, but a not-a-number passes
them (measured). So each numeric set value, and the tapping input, reaches the logic only through a range test of its
own (`<name>_GeMin` AND `<name>_LeMax`, both false on not-a-number) and a switch: in range, the value; otherwise the
default of the requirements and the flag `<name>_Bad`, which goes into `Set/SET_BAD` and the common alarm. Each valve
takes its controller's output only within 0..100 % (`TC1_V`, `TC2_V`); otherwise the valve shuts and `OUT_BAD`
raises the alarm. A number written into a block's memory stays there: an infinity in the outdoor filter's
`minimumOutput` was still in its integral after the property was put back. So the filter's `loopEnable` is its own
range test: out of range, it is disabled for one cycle, which clears the integral, and it starts again from 0, as
after an apply.

**Block memory.** The `out` slot of every block is flagged readonly, yet the station took an admin's write of NaN
over its web transport. A LoopPoint writes its output again at its next step; every other kitControl block computes
only when an input changes, so a NaN written into the heating curve's switch held the heating set value NaN, and the
heating off, for as long as the outdoor value stood still. `TICK` (a Ramp that moves every 5 s, made by the skill's
`nb.tick`) is linked to the hidden `execute` action of every control point but the LoopPoints: the logic blocks
(And, Or, Not, compares, switches, the latch of the summer stop, the curve, the guards) and the writable points
compute again from their inputs within 5 s; the LoopPoints (both controllers, the outdoor filter, the model's lags)
on their own next step. Not the three on-delays (`kitControl:BooleanDelay`): measured, an execute neither restarts
a running delay (each still acts after its `onDelay`, T9) nor recomputes its `out`: a value written there stays
until the delay's input changes. So each is read only through an And with its own condition (`DHW_TEMP_ALM` =
`DHW_TEMP_ALM_DLY` and the condition): a true written while the condition is false is dropped within one tick
(T9). A false written while the condition holds is not (Deviations).

**Plant model** (simple, not calibrated): TE1 = 8 + 82 v / (v + 3.66 (1 + tap)) with an 8 s lag (v = TV1 in %);
the tapping is taken as 0 below 0. TE2A = 25 + 70 v / (v + 60) with a 30 s lag while P2 runs, 20 degC when it
stops or trips. The hot water side does not depend on P1 (a circulation pump), so a P1 trip is an alarm only.

## Files and commands

| File | What |
|---|---|
| `make_program.py` | the controller and the plant model; writes `DH-ex2.bog` and `lags.txt` (each lag's path and time constant, for the settle step). `make_program.py NAME` writes the same plant for the folder `NAME` as `NAME.bog` (a test copy) |
| `make_hmi.py` | the operator page `DH-ex2.px`; `--svg` and `--lib`: the same page with Tridium's SVG symbols or the animated kitPxHvac symbols (variants, not tested here); `--folder NAME` for a copy |
| `make_trends.py` | the two trend pages and their chart files; `--folder NAME` for a copy |
| `check_offline.py` | the checks without a station (O1..O8, below) |
| `test.sh` | the station tests T1..T8, `settle` and `base`; each test writes `results/T<n>.txt` |
| `results/` | the results of the runs below |

```bash
cd examples/dh-ex2
python3 make_program.py && python3 make_hmi.py && python3 make_trends.py   # the station files again
python3 check_offline.py                                                  # O1..O8, exit 0 = all passed
# into the running station (the skill's scripts; or copy station/ as below):
nia.sh web apply DH-ex2.bog / --replace
station.sh put DH-ex2.px px/dh-ex2/DH-ex2.px        # and the two trend pages the same way,
station.sh put DH-dhw.chart charts/dh-ex2/DH-dhw.chart   # and DH-heat.chart
./test.sh settle                                    # after every apply or station start: the lags start at 0
./test.sh all                                       # T1..T8, about 2.5 hours (T8 alone about 2 hours 15 minutes)
```

`test.sh` reaches the station through the skill's `scripts/nia.sh web`, with the station user's password in the
environment variable `NIA_STATION_PW` (or the variable named in `NIA_STATION_PW_ENV`); or set `W` to your own
command (`W="<nweb command>" ./test.sh t1`). One test run at a time on the station. Each test sets its own stage
(`base`: outdoor -5, no tapping, no trip, both loops enabled, set values and filter at their defaults) and puts it
back at its end, on Ctrl-C and on a kill (TERM); a `kill -9` leaves the stage as it was: run `./test.sh base`.
The time constants are put back from `lags.txt` and read back.

## Load it without the generator

`station/` holds what the generators wrote, as it was loaded for the tests:

| File | Goes to |
|---|---|
| `station/DH-ex2.bog` | `nia.sh web apply station/DH-ex2.bog / --replace` (the folder `/DH`, its views included) |
| `station/px/dh-ex2/*.px` | the station's file space, `px/dh-ex2/` |
| `station/charts/dh-ex2/*.chart` | the station's file space, `charts/dh-ex2/` |

Copy `station/px` and `station/charts` into the station's file space as they are. The folder name `/DH` is fixed in
the trend pages and charts; for another name run the generators with that name.

## Tests

Niagara 4.15, a station on the Workbench machine (Windows), all values from the station's web interface. Offline
checks first, then the station tests one after another.

Offline (`check_offline.py`, `results/offline.txt`):

| | Check | Result |
|---|---|---|
| O1 | the generators run in a copy laid out as the published skill, and write exactly the shipped station files | pass |
| O2 | every sensor point has a null fallback; its fault flag reads the status and an in-range test that is false on not-a-number | pass |
| O3 | set values and the tapping input carry the min / max of the requirements; the model takes tapping below 0 as 0 | pass |
| O4 | the page has exactly the buttons of the prompt (outdoor -1 / +1, tapping 0 / 6 / 12, trip / reset per pump, a trend per loop) and nothing cut off or overlapping | pass |
| O5 | the heating trend shows the outdoor temperature measured and filtered, both with a history | pass |
| O6 | a copy in another folder names only its own folder and files | pass |
| O7 | `test.sh` uses the skill's scripts by default | pass |
| O8 | every numeric set value and the tapping input pass a range test that is false on not-a-number and infinity, with a flag into the common alarm; each valve takes its controller's output only within 0..100 %; the outdoor filter starts again when out of range, and the curve reads it only in range | pass |

Station (`test.sh all`, `results/T1.txt` .. `T8.txt`):

| Test | Checks | What was seen | Result |
|---|---|---|---|
| T1 settled at -5 degC (after `settle`) | 8 | TE1 58.00 (set 58), TV1 5.72 %, HEAT_SP 45.25, TE2A 45.19, TV2 24.36 %, no alarm; the three lags read back at 900 / 8 / 30 s | pass |
| T2 P2 trip | 11 | common alarm, TC2_EN false, TV2 0.00 %, TE2A 45.2 -> 36.6 within 10 s; after the reset the alarm goes and TV2 opens again (20.6 %) | pass |
| T3 P1 trip | 10 | common alarm, TC1 stays enabled, TV1 5.72 %, TE1 held at 58 for 20 s; the alarm goes after the reset | pass |
| T4 tapping 0 -> 6 | 8 | TE1 58.0 -> 50.98, TV1 5.7 -> 32.0 % (39.5 % at the end), TE1 back at 57.66 about 100 s after the step | pass |
| T5 outdoor -5 -> -15 (filter 20 s) | 11 | HEAT_SP 53.75, TE2A 53.08, TV2 40.69 %; back at -5: HEAT_SP 45.25; filter back at 900 s, read back | pass |
| T6 sensor faults | 36 | TE1, TE2A, TE2B each with the link cut and with not-a-number: fault flag and common alarm; TC1 / TC2 disabled, TV1 / TV2 0 %; outdoor on its fallback 0 degC; every fault clears when the sensor is back; outdoor -50: fault, fallback, clears | pass |
| T7 operator limits | 6 | `SIM_TAP` -3 and 13 refused, still 0; `DHW_SP` 95 refused, 60 taken, 58 put back | pass |
| T8 bad numbers | 1014 | not-a-number, +inf, -inf and 1e300 into each of the 13 set values, the 2 model inputs and 14 LoopPoint properties (constants, output limits, bias), one at a time; then NaN, +inf, 1e300 into the `out` slot of 10 blocks: the LoopPoints `TC1`, `TC2`, `TE2B_F` and the model's lags `TE1`, `TE2A` (back on their own next step), and `CRV`, `HEAT_SP`, `TE2B_FV`, `DHW_SP_V`, `TC1_V` (back by `TICK`); no on-delay (B5, T9): 156 cases, 85 taken by the station, 71 refused. After each: both valves 0..100 %, the heating set value 18..70, temperatures numbers; the value put back; the plant back at its set values within 3 minutes, no alarm | pass |
| T9 on-delays with TICK running | 42 | each on-delay shortened to 20 s and its condition held: hot water alarm after 21 s, heating alarm after 23 s, summer stop after 20 s (summer on, TV2 shut, winter again below `SUM_START`); `CRV_0` not-a-number: `SET_BAD`, common alarm, heating set value still a number; `TC2.minimumOutput` 1e300: `OUT_BAD`, common alarm, TV2 shut; a true written into `DHW_TEMP_ALM_DLY.out` with the condition false: no alarm within one tick (the And), and the next alarm comes; the delays put back to 300 / 600 / 3600 s | pass |

T1..T8 passed in one run of `./test.sh all` (07:13 to 09:50, 1104 checks). T9 then found B5: each on-delay is now
read through an And, three blocks added. On that build T1..T7 and T9 ran again, all passed (13:56 to 14:40, 132
checks; T9 two runs: the first had a check that the next alarm after a written true still waits for its delay, it
does not, see Deviations, and that check became a recorded measurement). T8 was not run again on the build with the
And blocks: its subjects (the set values, the LoopPoint properties, the `out` of ten blocks) and their numbers are
unchanged, the three And blocks sit after the delays, and a full T8 takes over two hours. The first line of each result
file names the commit of the development repository at the start of that test (a hash that is not in this public
copy) and `+dirty`: the example's changes for the bad numbers were committed after the run, from the files that ran;
other work was committed during the run.

## Second reading

After the first build had passed its five tests, a second reader read the generators and the test script without
running them and found fourteen faults (D1..D14). Each was repaired with a check that fails on the first build:
the offline checks O1..O7 fail there in full, and T6 / T7 fail on the first build loaded into the station (records
of those runs are not shipped).

| | Found | Repair, and its check |
|---|---|---|
| D1 | the sensor points had a fallback VALUE (0.0): a dead link read a healthy 0.0, the loop opened its valve to 100 %, and a dead outdoor sensor raised no alarm | null fallback on every sensor point, fault flag on status (O2, T6) |
| D2 | not-a-number passed the range checks (LessThan / GreaterThan are both false on NaN) | in-range test GreaterThanEqual AND LessThanEqual, inverted (O2, T6) |
| D3 | the page stepped outdoor by 5 and tapping by 3, not the +1 / -1 and 0 / 6 / 12 of the prompt | the prompt's buttons (O4) |
| D4 | tapping -3 was taken and drove the plant model through a divide by zero | `SIM_TAP` 0..12, the model takes tapping below 0 as 0 (O3, T7) |
| D5 | test 4 did not check that TE1 drops and TV1 opens | checked (T4) |
| D6 | test 2 did not check that TE2A falls, and "TV2 closed" passed on a valve shut before the trip | stage with both loops enabled and TV2 open; TC2 disabled, TE2A falls, TV2 opens again after the reset (T2) |
| D7 | test.sh put nothing back when interrupted, and never read the restored filter back | trap on INT / TERM, every write of the stage checked, time constants read back (all tests) |
| D8 | test 1 did not check the heating set value of about 45 | checked, after the settle step (T1) |
| D9 | test 3 did not check that TE1 stays at its set value, nor that the alarm clears | both checked (T3) |
| D10 | after an apply or a station start the lags start at 0: HEAT_SP read 41 instead of 45 for most of an hour | `test.sh settle` with `lags.txt` from the generator (T1) |
| D11 | the set values had no min / max: a hot water set value of 95 was taken | the requirements' limits as facets (O3, T7) |
| D12 | the heating trend showed the filtered outdoor value only | measured and filtered, both with a history (O5) |
| D13 | a copy in another folder showed `/DH`'s trends; the variant pages were stale | `--folder NAME`, variants regenerated (O6) |
| D14 | test.sh used a private wrapper by default | the skill's `nia.sh web` (O7) |

## Bad numbers

Asked for after the second reading: not-a-number, infinity and a huge finite number written into every numeric
setting and into the blocks' memory, one at a time; nothing may stop, spread or stick. On the build above, T8 found
four faults (their records are not shipped); each was repaired and T8 passes in full. T9 found a fifth (B5):

| | Found | Repair |
|---|---|---|
| B1 | a not-a-number passes the facets of a set value: NaN in a curve point or `TS_MIN` / `TS_MAX` made the heating set value NaN | each set value and the tapping input through its own range test and a switch to its default, flag into `SET_BAD` and the common alarm (O8) |
| B2 | 1e300 in `TC2.minimumOutput` put 1e300 on the heating valve | each valve takes its controller's output only within 0..100 %, else shut, `OUT_BAD` (O8) |
| B3 | +inf in the outdoor filter's `minimumOutput` stayed in its integral after the property was put back: the filter read +inf for good | the curve reads the filter only within the sensor range (else the unfiltered value), and the filter's own range test drives its `loopEnable`: it starts again from 0 (O8) |
| B4 | NaN written into the curve switch's `out` stayed while the outdoor value stood still: the heating set value NaN, the heating off | `TICK` executes every block every 5 s (O8) |
| B5 | true written into an on-delay's `out` with its condition false stayed for good (TICK does not recompute a BooleanDelay): a common alarm for good (seen over 6 min) | each on-delay read through an And with its own condition (O8, T9) |

## Deviations from the requirements

- The PID dead band of 0.5 degC of the longer description of this plant is not built: the kitControl LoopPoint has
  none.
- The low and high alarm limits of the hot water can be set so that they cross (`DHW_LO_LIM` up to 58,
  `DHW_HI_LIM` from 55): their facets come from the requirements' table, which allows it. The alarm is then on.
- Tuning and delays are block properties (table above), not points an operator sets on the page.
- A false written into an on-delay's `out` (`*_DLY`) while its condition holds keeps the alarm, or the summer stop,
  off until the condition changes (measured: the hot water alarm stayed off 40 s and more at a 20 s delay; T9 records
  it). A true written there while the condition is false is dropped from the alarm by the And within one tick, but
  the delay keeps it until its input changes: the first alarm after it comes without its delay (measured: 2 s
  instead of 20 s, once; T9 records it). Both need an administrator's write past the block's pins. An on-delay that
  heals both ways (a LoopPoint integrator) is not built.
- The page has no lamp of its own for a bad setting (`Set/SET_BAD`) or a bad valve position (`ALARM/OUT_BAD`): both
  show as the common alarm only, and the cause is read in those two points (T9 reads them on the station).
- After a bad number in the outdoor filter it starts again from 0 (B3), as after an apply: until it has caught up
  the curve reads the filtered value from 0 (below).
- After an apply or a station start every lag starts at 0 (a kitControl LoopPoint used as a lag): run
  `./test.sh settle`. Without it the heating curve reads the filtered outdoor value rising from 0 for most of an
  hour; in summer weather P2 would run until the filter and then the 3600 s summer delay have passed.

## Buttons in a browser

Until 2026-12-26 the 7 buttons of the operator page `DH-ex2.px` (and as many in the `--svg` / `--lib` variants, not clicked) that set a value did nothing when clicked in a browser (in
Workbench they worked): the argument of each `ActionBinding` was written as a text attribute, and the station answers
such a click with a page reload and invokes nothing. The generator (the skill's `npx.button()`) now writes the argument
typed; the pages look as before. Test: the skill's `scripts/npxclick.py` clicks every button of a page in headless
Chrome and reads the station's audit after each click (the action invoked, with the button's value), then writes the
old value back. Results: `results/TB-Overview.txt`; each `-old` file is the page before the repair (its value buttons fail).

## Not tested

The temperature alarms and the summer stop at their own delays (300 s, 600 s, 3600 s: T9 runs them at 20 s); T8 on the build
with the And blocks after the delays (above); a whole station restart
(only the settle step after an apply); a sensor with a `{down}` or `{stale}` status from a real driver (the tests cut
the link, which gives `{null}`, and write not-a-number); the page in a browser beyond its buttons (clicked in headless Chrome, above); the `--svg` / `--lib` page variants
on the station; what the trend pop-ups' charts draw (they open, with their series, but start at the range "Today"
and scale their own axes: their curves were not checked against the histories); a real plant, valves or pumps; bad numbers into the plant model's own properties (it is the test rig: a far value
there reads as a sensor out of range, the case of T6), into Boolean outputs, and into the `out` of every block (T8
writes ten; `TICK` covers all, O8 checks the links). All runs are on the plant model in the same station.
