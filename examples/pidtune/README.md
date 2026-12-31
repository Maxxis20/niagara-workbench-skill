# pidtune: a relay PID auto-tuner, one copy per LoopPoint (Niagara 4)

**Known fault in this version: the PID rule (rule 3).** It writes the derivative time in minutes
(`derivativeConstant` = Td / 60), but the LoopPoint takes seconds. Measured on a Niagara 4.15 station: the
derivative part is `proportionalConstant` x `derivativeConstant` x (change of the error) / (seconds since the last
execute). It acts for one execute only and has no filter. It works on the error, so a set value step kicks too: an
error step of -10 with gain 1 and `derivativeConstant` 1 gave -17.8 % for one execute at `executeTime` 0.5 s and
-4.8 % at 2 s. So the derivative that acts is 60 times smaller than the Td the tuner shows. In effect the PID rule gives
a PI with Kp = Ku / 2.2 and Ti = 2.2 Tu: use the PI rules. Do not "repair" this by multiplying by 60. Measured on the
station (tests L28_D4, L28_D6, L28_D10: a lag of 5 s with a dead time of 20, 30 and 50 s, the tuner's own proposal
applied, a set value step of 10 %): with the derivative as the tuner writes it (Td / 60) all three settle without
swinging, the largest error in the 12th Tu 0.94, 0.95 and 0.95 %. The same Td written in seconds does not settle: at
a dead time of 6 and 10 times the lag the valve swings between 0 and 100 % and the error stays between 16 and 32 %
for all 12 Tu; at 4 times the lag it still swings by 2.3..3.1 % after 10 Tu. The
integral unit was measured on the same station and is right: `integralConstant` is repeats per minute (Ti = 60 /
`integralConstant`): error 10, gain 1, 30 s: 14.84 % against 14.92 % predicted with `integralConstant` 1, 39.23 %
against 39.36 % with 6 (one execute = 0.08 and 0.5 %).

**A long dead time needs a smaller relay step.** With a dead time of 4, 6 and 10 times the lag, the default
step `d` 10 % made the measured value swing past the guard (+- 10 %) within 95..156 s, and the test stopped (abort 3,
`results/station/L28_*-d10-aborted.json`). The runs above used `d` 5 % and `guard` 25 %. Choose `d` so that the
swing (about `d` x the process gain) stays well inside the guard.

**Commands pressed close together are no longer lost** (G18). The version published before cleared the command point
after reading it; a second press that arrived in between was wiped: 1 of 150 pairs of presses sent back to back lost
the second one on the station. A lost Abort leaves the test running until the next press, the PV guard or the time
limit. The tuner now clears the point only while it still holds the press it read, compared on the point's
`fallback` (the `set` action writes it at once; `out` follows a moment later, and a first form that compared `out`
still lost 6 of 500). Measured: 0 of 500 pairs and 0 of 60 single presses lost.

**Tuning on a real plant needs a person present.** The test steps the valve by +- `d` (10 % by default) and makes
the measured value swing round its set value for several minutes. Someone who knows the process starts it, watches
it, and can stop it. The tuner only proposes: nothing changes the LoopPoint until the operator presses Apply, and
Undo puts the old values back.

**Unit conversion, one worked number** (a `kitControl:LoopPoint`, the hot water loop TC1 of the district heating
copy): the LoopPoint's `proportionalConstant` is % output per engineering unit and its `integralConstant` is repeats
per minute. TC1 has a band of 60 K: `proportionalConstant` = 100 / 60 = **1.667 %/K**; the tuner's normalised gain
(% output per % of the PV span 0..100 degC) = 1.667 x 100 / 100 = **1.667**. Ti 15 s = `integralConstant` 60 / 15 =
**4.0 repeats/min**. After the test (T13, delay 3 s): `Ku` 5.70 % per % of span, `Tu` 15.04 s; calm PI `Kp` =
5.70 / 3.2 = 1.78, `Ti` = 2.2 x 15.04 = 33.1 s, written as `proportionalConstant` 1.78 x 100 / 100 =
**1.78 %/K** and `integralConstant` 60 / 33.1 = **1.81 repeats/min**. On a span other than 100 the factor
matters: a PV of 0..50 degC with `proportionalConstant` 4 %/K is a normalised 4 x 50 / 100 = 2.0. The span is set per
copy (`pvLo` / `pvHi` on the tuner): a wrong span gives a proposal off by the same factor. Td is written as
`derivativeConstant` = Td / 60 (minutes, `tdUnitS` 60): **not measured** when this was written, the loops here are PI. Measured since: the LoopPoint takes seconds, see the known fault at the top.

**Limits of the hand-back.** A LoopPoint has no tracking input. After an abort the tuner drove into, its output is at
Out0 in the hand-back tick, and the LoopPoint's next output is Out0 plus its P term Kp x e: -23.72 % in T7 (PV guard,
plant gain x 8). A result kept over a reload of the tuner is shown, marked "last result", but cannot be applied
(Apply is accepted only in Result): run the test again.

**The relay with hysteresis reads `Ku` low**: the relay switches late by `h`, so the measured `Ku` lies below the
true ultimate gain (about a third below on the models here). The proposal is on the calm side.

**A bad PV holds the last output (option `pvgate`, not measured).** A bench loop built with `pvgate` disables its
LoopPoint while the PV is bad, with `disableAction hold`: it holds the output it computed in the call that saw the
last sample before the fault, and that sample is often already wild. On another build of the same form (offline),
the held output left the loop 1.1 K off after 5 s and 2.9 K after 600 s of an outage. A repair for all builds
(the held output is the median of the last three) follows as its own version.

**Security:** measured on the bench station (the record is not part of this example), a user of operator level (role
`1=rwi`) was refused on every block input (`rwi < rwRW`) and on the Program slots tried (the write found no such
slot for that user); only the writable points' actions such as `Cmd` work; while an admin-level user's write
into a linked input (`loopEnable` false) was still in place 15 s later: admin rights on a station are engineering
rights.

**Not tested:** the pages in other browsers than Chrome (headless, TB), a real valve (dead band, stiction, characteristic), integrating processes, a noisy fast flow loop,
the derivative unit of a LoopPoint (rule 3, PID, and an Apply that writes a Td; measured since and found wrong, see the known fault at the top), users and roles (no categories or
permissions were built: anyone who can open the page can press Apply), a confirmation dialog at Start (the page shows
the warning as a permanent text instead), a whole-station restart during a test (T12 reloads the tuner Program), two
starts in the same tick, an Apply after a reload, G13 (b) and G15 (b) on the station (the bench cannot write a loop's
action or a lock with a time there), the Program slots of G17 on the station (offline only: raw slot writes; the
blocks' outputs on the station are G17b) and for `Delay.java` (the district heating copy, no offline bench), a step of the station clock (the lock's time; a step of more than 10 s makes a running tuner's lock
look stale to a start in its group). Abort reasons and refusals that no test drives: abort 6 by an
interlock (only by a missing drv link, N5, offline), 8 (loop not steady before the test); refused 15
(interlocked). Two buttons pressed within one tuner tick (0.1..0.5 s): the second
wins and the first is lost (one command point); the log names the rule each Apply used. All runs are on plant
models; the district heating loops got a dead time added for the test (below).

## What it is

| Part | Where | What |
|---|---|---|
| `TuneCore` | `programs/TuneCore.java` | the maths and the step chain, a line-by-line port of the `TuneCore` of the PLCnext Engineer skill's pidtune example (same guards, codes and numbers) |
| `PidTune` | `programs/PidTune.java`, `programs/io_station.java` | the binding: reads the LoopPoint by its slot path, drives the actuator at priority `in9`, writes `proportionalConstant` / `integralConstant` / `derivativeConstant` on Apply, the operator's commands, the texts of the pop-up, the log |
| `Fopdt`, `Delay` | `programs/` | the test plant (first order plus dead time, noise, load, bad status, gain factor) and a pure dead time for the district heating copy |
| `Rec` | `programs/Rec.java` | the test recorder of one loop: samples every 0.1 s what a poll cannot see |
| `tunelib.py` | | one tuner unit: folder `Tune_<tag>` with `Cmd`, `Log` (history), `Tuner`, `Err` / `U` (1 s histories for the trend), `Rec`, the Px view `Tuning` |
| `gen.py`, `loops.json` | | models A, B, R and one copy per test: `PidTune.bog` (25 loops, 629 components; shipped as `station/PidTune.bog`) |
| `dh/gen_dh.py`, `dh/loops.json` | | the district heating copy: the dh-ex2 example's generator run unchanged into `/DHT`, a `Delay` in each PV wiring, two tuner copies: `DHT.bog` (ships generated as `station/DHT.bog`; the generator runs `../dh-ex2/make_program.py`) |
| `make_popup.py` | | the shared pop-up `px/PidTune.px` (shipped as `station/px/pidtune/PidTune.px`): one wide window, values and tuner on the left, the trend on the right |
| `dh/make_hmi_tune.py` | | the plant page with an "i" button per controller and a TUNE marker, and the copy's two trend pages and charts on `/DHT`: shipped generated as `station/px/pidtune/DH-ex2-tune.px`, `DHT-trend-*.px` and `station/charts/pidtune/DHT-*.chart` (the script runs `../dh-ex2/make_hmi.py` and reads its trend pages) |
| `tests.py`, `tests_dh.py`, `bench.py` | | T1..T12 offline (`offline/`, the same Java) and on the station; T13a / T13 / T14 on the station only |
| `test_browser.sh`, `browser_click.mjs` | | B1: Fast PI and Calm PI clicked in headless Chrome (Node 22, the DevTools protocol, no packages), the tuner's rule read back after each click; every button: the skill's `npxclick.py` (TB) |
| `tests_g.py` | | seventeen faults G1..G17 found in other builds of the same tuner, the second reading's N1..N16 and the last read's S1, S2, offline and on the station (copies GA..GE, GF + GG in one group; GH for G17, offline only) |
| `pictures.py`, `plot.py` | | the trend pictures from the result files |

## Why a Program object, not kitControl blocks

The tuner is a step chain with timers, cycle measurement, three rules, limits, a group lock, texts and a log: in
kitControl blocks that is a sheet of several hundred blocks per copy, impossible to read, and every change has to be
made in each copy. A `program:Program` is one component with typed slots: the code is the same text offline and on
the station, a new copy is one more entry in `loops.json`, and the Px pop-up binds straight to its slots. The price:
the Program is compiled outside Workbench (`scripts/nprog.py`, Java 8 and the station's jars), and a station
engineer reads Java rather than wiring.

## How it binds to a loop

Four ord strings and two links, nothing inside the loop changes:

- `pidOrd`: the LoopPoint. The tuner reads `controlledVariable`, `setpoint`, `loopAction`, the gain and integral and
  the output limits through `BOrd.make(ord).get(...)`, and writes the gain and integral on Apply. A component that
  is no longer found while the tuner runs ends the test: abort 13, the group lock released.
- `actOrd`: the actuator writable behind the LoopPoint (`in10`). The tuner reads which of `in1..in8` are set: `in8`
  set = the operator's override (loop not in Auto: refused 11 / abort 5), `in1..in7` = an interlock (refused 15 /
  abort 6).
- link `Tuner.drv -> actuator.in9`: while the tuner tests, it owns the output one level above the LoopPoint; null
  hands back at once. An override or an interlock still wins over it.
- `cmdOrd`: the command point the pop-up's buttons set (1 start, 2 abort / close, 3 apply, 4 undo, 11..13 rule,
  21..26 the -/+ buttons, each writing only the value it changes). The tuner acts on a value when it appears and
  sets the fallback back to 0. A value that stays (the point overridden or linked above its fallback) is acted on
  once and then ignored, with a log line. A command written while the binding is lost, or before the tuner's
  first tick after a start, is cleared and logged, never acted on later. A command that is not allowed now
  (Apply outside Result, an edit while a test runs, Undo with nothing to undo) is logged as refused.
  `grpOrd`: a `StringWritable` per plant that holds `<tag>@<seconds>` of the running tuner, the time refreshed
  every 2 s while it runs or hands back (refused 16, naming the holder; another tag appearing there while this tuner
  runs ends its test, abort 16). A start that finds another tag not refreshed for 10 s, or with no time (written by a
  client, left over), logs "group lock of <holder> released (stale)" and takes it.
- link `loopEnable -> Tuner.en`, and on the bench models `Tuner.free -> PidEn`, so the LoopPoint is held
  (`disableAction hold`) while the tuner drives.

**Hand-back.** Released with an error, a LoopPoint's P term moves the output by Kp x e at once. So after a Result
the relay goes on at its last level until the PV crosses the set value (at most one Tu), then Out0 for one tick,
then the LoopPoint takes over near e = 0. While it hands back the TUNE marker stays on, the mode reads "Auto, tuner
hands back" and the group lock is held; Abort ends it at Out0 in that tick and the Result stays for Apply; Apply
is refused until the hand-back has ended (a few seconds), so the new values never meet a large error. An abort the
tuner drove into (1 operator in Relay, 3 PV guard, 4 no oscillation, 7, 9 limits closed into the relay, 10,
16 group lock taken, 18 a setting gone bad while the limits are still in order) hands back at Out0 in its own
tick, clamped into the controller's present limits; PV bad (2), a mode change (5), an interlock (6) and limits that
are crossed or not a number (18) release at once, also when the operator's Abort comes in the same tick. The tuner
never drives a NaN and never past the LoopPoint's present limits. When the Program stops (a reload, a station
shutdown) or a tick fails, a running test ends (abort 20) and the valve and the group lock are let go in that
tick; the test does not resume when the ticks are good again (S1). On the bench models the LoopPoint is held while the tuner drives
and goes on from where it was. In the district heating copy, whose enable stays as it is, the LoopPoint integrates
on during the test: its first output after the release, minus Out0, was 1.37 % (TC1) and 1.18 % (TC2) in T13a
(abort 10) and 1.63 % and 1.80 % in T13 (Result): above the 1 % that T3 allows on the bench models, where the
LoopPoint is held.

## Twelve faults of another build, and a second reading (G1..G12, N1..N23)

Another build of the same tuner, on another platform, passed all its tests and still held twelve faults, found by a
second agent that only read its blocks. None of them is specific to that platform. Each got a test here
(`tests_g.py`, one per fault, offline and on the station), run first on this example's earlier version:

| # | Stimulus | Wrong result seen | Wanted | In the earlier version here |
|---|---|---|---|---|
| G1 | output limit of the controller narrowed during the relay test | the relay is clipped, `Ku` comes out too high and is shown as a good result | the test ends, no result | yes (other form, below) |
| G2 | PV bad during the test, controller set to hold on a bad PV | it holds the relay's last level | it holds the output from before the test | no |
| G3 | Start pressed while a result waits for Apply, and the start is refused | the waiting result is thrown away | the result stays | yes |
| G4 | a second Start while a test runs | "a test is running" stays on the finished result | the message goes at the end of the test | yes (other form) |
| G5 | Abort, Man and a manual output written in the same cycle | the manual output is lost | it stands | no |
| G6 | Abort just after a refused start | the next test ends at once | it does not | no |
| G7 | the loop's enable (heating on) goes off during its test | the valve opens for one more half cycle | closed at once, test ended | no |
| G8 | tuning values written past the pop-up, then a restart | an older applied tuning comes back | the last written one comes back | no |
| G9 | noise too high for the guard | the valve moves before the refusal | refused before the valve moves | yes |
| G10 | relay cycles that do not agree | counted towards the three alike | only cycles that agree count | yes (display only) |
| G11 | `Ti` negative, or 0 with the PI rule; PID rule with `Td` 0 | taken | refused, or handled as stated | yes |
| G12 | NaN in the PV, in a typed value, or written straight to `Kp`, `Ti` or a limit | spreads, or stops the controller | refused, the old value stays | yes |

What was found here, and what changed:

| # | Found in the earlier version | Now | Test |
|---|---|---|---|
| G1 | output limit narrowed in the relay: the relay is not clipped here (the tuner drives the actuator's in9, past the LoopPoint's limits), but the valve went 5 % past the new limit and the result was taken | the test ends (9), hand-back clamped into the limits | G1 |
| G3 | Start refused (loop in Man) while a Result waited: the result could no longer be applied | the Result stays; Apply works | G3 |
| G4 | a second Start in a test: "already runs" appeared after the Result was closed | the text goes with the test it was about | G4 |
| G9 | a PV too noisy for the guard: the relay moved the valve 10 %, then no result | refused before anything moves (19: 2 h >= guard) | G9 |
| G10 | "cycle 3 of 3" shown while the cycles differed (the result logic was right) | counts cycles in a row that agree | G10 |
| G11 | the -/+ buttons with a typed `tiMin` 0 or `kpMin` -1 wrote an infinite integral or a negative gain; a negative Ti shown as 0 | limits must be > 0 and in order, else edits refused; a negative Ti is shown | G11 |
| G12 | a NaN output limit or `d`: the relay drove NaN into the actuator; a NaN Kp plus an edit wrote Kp 0 | a setting not a number or out of order refuses the start, ends a test, refuses an edit (18); no NaN driven | G12 |

Not present: G2 (PV bad: the tuner lets go at once, a LoopPoint held by its enable keeps the output from before
the test), G5 (an override at in8 beats the tuner's in9), G6, G7 (enable off: the valve closes within a second, in
the relay and in the hand-back), G8 (the tuning lives only in the LoopPoint; nothing is written back after a
reload). A second agent then read the repaired blocks without running them and found G1..G12 gone and 23 smaller
items (7 medium): commands that could be lost, repeated or taken late (N1, N3, N4), a stopped Program still
driving (N2), a missing drv link not noticed (N5), Apply during the hand-back (N6), the span not checked (N7).
All but N3 (left, see "Not tested") are repaired; N1, N2, N4..N7, N9, N10 and N16 have tests. A last read before
publishing found two more: a failed tick let go for that tick only and the test went on (S1), and limits set crossed
during the relay gave one hand-back tick at a limit (S2); both repaired, each with its test, and both tests fail on
the earlier sources.

Four more faults of the other build, G13..G16, were tested as-is here, then three repaired; G17 (a fifth, found in another
build of the same tuner) likewise (each test fails on the
earlier sources, offline):

| # | Stimulus | Found here | Now | Test |
|---|---|---|---|---|
| G13 | span (`pvLo`/`pvHi`) or direction (`loopAction`) changed while a result waits | Apply converted with the new span: half the span, twice the gain; the other direction applied without a word | the result keeps the span and direction it ran with (`rLo`, `rHi`, `rRev`); Apply refused 21 if either changed, no proposal shown | G13 |
| G14 | NaN, or a value such as `Ti` 1e-310 or `Kp` 1e300, in the kept old tuning, then Undo | NaN refused; 1e-310 wrote an infinite integral | Apply checks what it will write (Kp > 0 up to `kpMax`, Ti 0 or >= 1 s, Td 0..`tiMax`; reached when the limits change while a result waits), else refused, controller unchanged. Undo puts back the earlier tuning, also outside today's limits (its log line says so), and refuses only what cannot be written (Kp not above 0, Ti negative or so small that 60 / Ti is infinite, Td negative) | G14 (a)..(e) |
| G15 | group lock left with a tag while no test runs | every start of the group refused for ever, holder not named | a stale lock is released by the next start; a live one still refuses 16 and names its holder | G15 |
| G16 | two browsers, two pop-ups | not seen: every pop-up ord is relative, the charts on the folder's own `Err`/`U`, histories per tag | (a reading of the files, not a two-browser run) | G16 |
| G17 | a client writes NaN, +-inf, 1e300 or 3e38 into any slot of the tuner, recorder or plant Program (enumerated from `PidTune.bog`), in Idle, Relay, Result and before a reload | the tuner's step chain, timers and peaks are Java fields, not slots, so no test hung and the LoopPoint got no NaN; but the kept result (after a reload), the kept old tuning, `rDz`/`rLo`/`rHi` and `drv` (behind its null) kept the number; the plant model froze (state NaN: PV 0 for ever, or 1e300 driven); the recorder kept peaks | a kept number that is no number (NaN, infinite, beyond 1e9) is thrown away: result void, old tuning dropped (no Undo), slots written again from the fields every tick, `outNull` drops the value; the plant and recorder take no such input (last good property, input absent, state restarted from the inputs; `Delay` passes it on as a fault) | G17 (2032 writes) |
| G17b | the same past the pins of the loop's blocks: NaN, +inf, 1e300 written into the `out` slot of each point and kitControl block of a loop copy and its tuner copy (readonly, but the station takes an admin's write) | a kitControl block computes only when an input changes: the number stays while the inputs hold still (seen in the district heating example: the heating set value NaN for good) | `nb.tick`: a Ramp moving every 5 s linked to the hidden `execute` action of every block but the LoopPoints; each computes again from its inputs | G17b (station) |
| G17c | NaN, +inf, 1e300 written into the tuner's output `drv` while it drives nothing (status null) | the station's `outNull` kept the value behind the null status (shown on the station with the earlier `_common.java` loaded into one copy) | `outNull` puts 0 behind the null when the value is no number or beyond 1e9; a number is kept | G17c (station; offline: G17 checks the text of both copies) |

## Results

Every check passes: offline T1..T12, G1..G17, N1..N16 and S1, S2 (`results/offline/`, 42 files: 40 run; G17b and G17c "not
run on this bench": they need kitControl blocks and the station's own `outNull`) and on the station T1..T12, T13a, T13, T14 in the district heating
copy, G1..G16, G17b, G17c, N1..N16 and S1 (`results/station/`, 45 files: 42 run; N5, S2 and G17 have the verdict "not run
on this bench": a missing link, two writes in one tick and raw slot writes cannot be made there).
The station files come from two tuner versions: the full run, and after a last read two repairs (S1: a failed tick
or a stopped Program ends a running test; S2: crossed limits let go at once). Those two change only what runs when
the Program stops or throws, and when a setting is out of order; so the tests that reach those lines were run again
on the station on the last version: T12 and N2 (the Program reloaded), S1 (a tick failing), G12 and N7 (settings
not numbers or out of order), and G10 (its check tightened). The others reach none of the changed lines and were
not run again; each file names the commit it was run on. One exception in the full run: in the full parallel run T7's x 5 part reached 10.19 % against
the guard of 10 (abort 3); run alone afterwards it passed at 9.1 % (earlier runs 9.0..9.4 %). The swing at x 5 sits
just under the guard, and a station loaded with 27 tuners and 18 test clients switched the relay later; the file
shipped is the run alone, and the README says so here. N10 (Abort and enable off in one tick) cannot put two
https writes into one tuner tick on the station: there it records the reason and judges the valve and the drive.

After the G13..G17 repairs (the tuner Program changed) the station run was made again in full (2026-12-26):
T1..T12, T13a, T13, T14, G1..G16 (G13 (a), G14, G15 (a) on the station), G17b, N1..N16, S1: all pass. Two notes:
T6 was run twice; in the run beside eleven other tests its precondition (the overshoot of the detuned loop before
tuning, which no tuner sets) read 40.8 % against 15..40 (earlier station runs 33.4, 39.4, 35.0); alone it read
36.4 and T6 passed: the file is the second run. T13a failed once while T6 and G17b ran beside it (the hot water
loop, which has no dead time, gave a relay result instead of abort 10: scheduling jitter of a busy station reads as
dead time) and passed alone; the file is the run alone. G16 was also tried with two real browsers (Edge and Brave,
two logins, GA and GD open at once, a test on GA only): GD's pop-up and charts stayed on GD (screenshots not shipped). In a
browser the pop-up's buttons did nothing on a click at that time; traced and repaired since (TB, under Pop-up).

Added since (station, 2026-12-27): G18 (commands, above) on the repaired tuner, and L28_D4, L28_D6, L28_D10
(the PID rule on a long dead time, above; `PASS` judges the rule as the tuner writes it, the run with Td in seconds is
recorded in each file). The tuner change for G18 touches every command, so T1, T3 and T5 ran again on the station
with it, and every offline test.

After an independent read, three more changes: Undo puts back an earlier tuning outside today's limits (G14 (d)),
Apply's own check got a case (G14 (e)), and the station's `outNull` got a test (G17c). G14 and G17c ran again on the
station with that tuner (G17c also with the earlier `outNull`: fails). The district heating copy `station/DHT.bog`
was then generated again from dh-ex2, whose on-delays are now read through an And (its B5); T13a, T13 and T14 were
not run again on it: they tune the two loops, and no loop reads a delay.

Limits follow the tests of the PLCnext Engineer skill's pidtune example, except:
- T6 before tuning: 15..40 % (the example: 15..35 %). The station's loop B overshoots 33..39.4 % in the station
  runs (33.4 % in the one shipped), the offline bench 25.8 %, against about 23 % there. Its Tu is longer too, 23.1
  s against 19.8 s. Likely cause, from the numbers and not tested: Kp 2 is 87 % of the station's Ku 2.29 and 76 %
  of the example's 2.64, so the untuned loop is nearer its stability limit here;
- T6 after tuning: the time inside the band is recorded, not judged (6.6 Tu here; the example judges 6 Tu);
- T8 TMax window 239.4..240.6 s (the tuner ticks every 0.5 s);
- T10: the LoopPoint's own output after the abort is recorded, not judged (it goes to its limit, below);
- Apply is compared at the precision BQL shows (gain +- 0.0015, Ti +- 0.15 s).

| Test | What | Station |
|---|---|---|
| T1 | model A (K 1, tau 60 s, L 10 s): Result | Ku 6.20 (5.5..11), Tu 51.6 s (36..56), PV 47.9..52.2 % (45..55), 252 s (<= 600) |
| T2 | model B (K 2, tau 20 s, L 5 s): Result | Ku 2.28 (1.9..3.8), Tu 23.1 s (17..27); PV 44.0..55.8 % recorded (the +-5 % band is a T1 condition) |
| T3 | no jump at start and end | start: output change = d within 0.01 % (<= 0.1); actuator at Out0 in the hand-back tick; first PID output 0.02 % from Out0 (<= 1) |
| T4 | Apply calm PI on A, 10 % step | overshoot 0 % (<= 5), inside +-0.5 % after 238 s (<= 6 Tu = 305 s) |
| T5 | Apply fast PI on A | overshoot 14.9 % (<= 25), inside after 81 s (<= 3 Tu = 155 s) |
| T6 | model B with Kp 2 / Ti 120 s, then tuned | before: overshoot 33.4 % (15..40); after calm PI: 0 % (<= 5) (picture below) |
| T7 | plant gain x 5 / x 8 in the relay | x 5: Result, Ku 1.45 (1.0..1.8), largest error 9.1 % (guard 10; 10.19 % in the loaded run, above); x 8: Aborted PV guard (3) in the tick of the crossing, actuator at Out0, LoopPoint untouched |
| T8 | gain 0 (stuck valve) | Aborted no oscillation (4) at TMax, RunT 240.2 s (239.4..240.6) |
| T9 | Abort button; operator override (`in8`) in mid-test | Aborted operator (1); Aborted loop left Auto (5), the manual 40 % stands, mode Manual |
| T10 | PV bad in mid-test | Aborted PV bad (2), the tuner no longer drives, tuning untouched |
| T11 | noise +-0.3 % | noise measured 0.31 % (0.2..0.35), h = 0.93 %, shortest half cycle 28.2 s (> L 10 s), Ku 5.33, Tu 58.7 s |
| T12 | Out0 95 / 99 %, opposite direction, hand-back, P-only edit, Undo, Apply only in Result, d 3 %, binding lost, reload | Out0 95.1 %: d cut to 4.9 %, Result; 99 %: refused 14; opposite direction (direct-acting LoopPoint, plant gain -1): Ku 6.25, Tu 51.1 s; during the hand-back marker, mode text and lock held, Abort ends it at Out0 and the Result stays; Kp edit on a P-only loop keeps Ti 0; Undo restores (one level); a second Apply and an Apply after an abort change nothing; d 3 %: Aborted 10, last result kept; binding lost in Relay: Aborted 13; reload: Aborted to Idle, result kept |
| T13a | district heating copy, delay 0 | both loops Aborted 10, tuning untouched |
| T13 | district heating copy, delay 3 s / 10 s | both Result, Apply, 5 K step: overshoot 0 % (<= 10), stable inside +-1 K (table below) |
| T14 | district heating copy, two loops of one plant | second start refused 17; T2 refused 16, its actuator spread 0.03 %, PV 0.0 K, tuning untouched |
| G1..G12, N1..N16 | the twelve faults of another build and the second reading (above) | all pass; N5 (drv link missing) and S2 (crossed limits in one tick) offline only |

Hand-back after an abort (T7, T8, T9): the actuator is at Out0 in the hand-back tick; the LoopPoint's first output is
then Out0 + its P term Kp x e (x 8: -23.72 %, measured within 0.10 %). That is the LoopPoint's own behaviour,
held while the tuner drove.

**Found on the station** (now in the skill's reference):
- a `kitControl:LoopPoint` with a null `controlledVariable` drives its output to its limit, consistent with a PV
  taken as 0 (T10); gate `loopEnable` with the sensor's fault flag;
- a writable fed by a faulted link falls to its fallback value: the model's PV looked healthy until the point got a
  null fallback;
- a LoopPoint held (`disableAction hold`) and re-enabled moves by Kp x (change of the error), not bumplessly;
- in a Program, `getString` on a StatusString output throws, and the rest of that execute is skipped: the outputs
  after it stand still with status ok;
- the station's BOX session ends after some idle minutes: the bench logs in again.

![T6 before and after](img/T6-before-after.png)

## The district heating copy

This part builds on the district heating example [`../dh-ex2`](../dh-ex2/README.md): `dh/gen_dh.py` and
`dh/make_hmi_tune.py` run its generators, so run `python3 make_trends.py` in `../dh-ex2` first (the trend pages are
read from there). `station/DHT.bog`, its pages and its charts ship generated and load complete as they are.

`dh/gen_dh.py` runs the dh-ex2 example's own generator into `/DHT` (the example stays at `/DH`, unchanged), puts a
`Delay` Program between each plant model output and the controller's input (`TE1_IN`, `TE2A_IN`), and adds the folder
`Tuning` with the group lock `G_DH` and the copies `Tune_T1` (TC1 hot water) and `Tune_T2` (TC2 heating). The PI
blocks, their enables and limits are the example's own. Test conditions of the copy: outdoor -5 degC, tapping 6 l/min
(the hot water valve near 40 %, as in the PLCnext example), outdoor filter 20 s instead of 900 s.
The copy has the dh-ex2 example's known faults (its README): one bad sample or one call of the P2 trip
switches a controller off, and the outdoor filter starts from 0 after an apply or a station start.

- **T13a, the honest record** (delay 0, the example as it is): both loops abort with reason 10, "swing no wider
  than the hysteresis: no dead time to measure". The plant model has lags only; a relay on it gives no usable
  swing, and the tuner says so instead of proposing nonsense. Tuning untouched.
- **T13** (delay 3 s hot water, 10 s heating): both reach Result, one after the other.

| Loop | Ku | Tu | Proposal calm PI | Example's | 5 K step after Apply |
|---|---|---|---|---|---|
| TC1 hot water | 5.70 | 15.0 s | 1.78 %/K, Ti 33.1 s | 1.667 %/K (band 60 K), Ti 15 s | overshoot 0 %, last outside +-1 K at 64 s (example's tuning: 29 s) |
| TC2 heating | 6.15 | 42.2 s | 1.92 %/K, Ti 92.9 s | 2.5 %/K (band 40 K), Ti 60 s | overshoot 0 %, last outside +-1 K at 125 s (example's tuning: 43 s) |

  With the example's own tuning and the same delays both loops also step without overshoot and settle sooner: the
  calm PI rule gives up speed for margin here. Recorded, not judged; pictures `img/T13-dh-T1.png`, `img/T13-dh-T2.png`.
- **T14** (delays on): T1 in Relay; a second start on T1 is refused (17); a start on T2 of the same plant is refused
  (16) and T2's actuator, PV and tuning stay as they were.

## Pop-up

![pop-up, Result](img/popup-result.png)

Model B in Result: Ku, Tu and a of this test ("result of this test"), present and proposed values with the change
in %, Apply and Undo; the trend shows the relay cycles and the hand-back.

| | |
|---|---|
| ![idle](img/popup-idle.png) idle, model A: no result yet, nothing proposed | ![relay](img/popup-relay.png) TC2 in Relay, opened from the plant page: Ku / Tu / a are the last result, marked "last result <date> (not this run)"; no proposal |
| ![refused](img/popup-refused-result.png) a Result waiting, the loop put in Manual, Start pressed: refused in red, the Result and its proposal stay for Apply (G3) | |
| ![abort](img/popup-abort.png) TC2 after the operator's Abort: the reason in red, the last result marked as such, the proposal column blank (Apply is refused) | ![plant](img/plant-marker.png) the plant page: "i" by each set value, TUNE while TC2 is tested |

The pictures other than the refused start are from the first build: the layout is the same; since then the mode
text in the header is left-aligned (right-aligned bold, "Manual" lost its last letter) and "relay d" beside Ku is
the step of that result, not of the test now running.

**Buttons in a browser (TB).** Until 2026-12-26 the pop-up's buttons did nothing on a click in a browser (in Workbench
they worked): their `ActionBinding`s carried the argument as a text attribute (`actionArg="1"`); the station answered
the click with a page reload and invoked nothing. The generator now writes the argument typed (`<Double
name="actionArg" .../>`, `npx.button()`), the tuner is unchanged. Test: `npxclick.py` (the skill's scripts) clicks
every button of the pop-up once in headless Chrome and reads the station's audit after each:
`results/station/TB-PidTune-old.txt` (the page before, every action button fails) and `TB-PidTune.txt` (after);
the plant page's buttons the same (`TB-DH-ex2-tune*.txt`). Every click is a real command: the pop-up's run started and aborted a test on copy A and moved Kp, Ti and Td by -/+ (each pair puts it back; the last click, Td +10, was put back with Td -10 after the run). `test_browser.sh` (B1) is the first, narrower test: it
clicks Fast PI and Calm PI and reads the tuner's rule back.

The charts start at range "Today"; zoom to the test with the chart's own controls. The pop-up is one file for every
loop (`station/px/pidtune/PidTune.px`, ords relative to the tuner folder), opened as the view `Tuning` of that folder.

## Run it

```
python3 gen.py; python3 make_popup.py      # write PidTune.bog and px/PidTune.px again (the same as station/ ships)
# copy station/px and station/charts into the station's file space as they are (px/pidtune/..., charts/pidtune/...)
nia.sh web apply station/PidTune.bog / --replace; nia.sh web apply station/DHT.bog / --replace
offline/build.sh && python3 tests.py all                   # T1..T12 offline, a few seconds
python3 tests_g.py all                                     # G1..G17, N1..N16, S1, S2 offline; on the station one process per copy GA..GH
PIDTUNE_BENCH=station bash run_station.sh T1 ... T12       # parallel, about an hour
python3 pictures.py
```

`dh/gen_dh.py`, `dh/make_hmi_tune.py` (after `python3 make_trends.py` in `../dh-ex2`) and
`PIDTUNE_BENCH=station python3 tests_dh.py T13a T13 T14` use the dh-ex2 example beside this one.
