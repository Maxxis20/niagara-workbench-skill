# Housing company yard and common areas (Niagara 4.15)

A Finnish housing company: one building with stairs A, B, C, 24 outdoor parking places with car heating outlets in
two rows, a garage under the yard (two zones), a main entrance, a common sauna, a laundry with a drying room, four EV
points, one site power budget. Every outlet comes from the **same outlet function** in `make_outlet.py`, one copy per
entry of `outlets.json`; the lighting groups, snow zones and garage zones likewise from their lists. Run on Niagara
4.15 (a soft station on Windows, Workbench 4.15) against plant models in the same station, on a model clock with a
date. The prompt a stranger would give for this result: [`PROMPT.md`](PROMPT.md); its full prompt names the parts,
the plant model and the numbered tests the sources cite ("the full prompt, SNOWZONE").

**What was built**: one station folder `/Yard` of about 2600 components, 3670 links and **64 Program objects in 22
classes**, three alarm classes with a console recipient, three operator pages (site plan, ONE outlet pop-up for all
24 places, booking calendar). Everything with state, a loop over a list, a timer a test must speed up, or a model is
a small Program (`programs/*.java`); kitControl blocks carry the interlocks an operator should see on the wire
sheet (each contactor is an `And` of the Program's demand, the feeder grant, "not tripped" and "enabled").

## Files and commands

| File | What |
|---|---|
| `outlets.json`, `lights.json`, `zones.json`, `bookings.json`, `site.json` | the places, lighting groups, snow and garage zones, the weekly booking table, the site budget and price |
| `make_program.py` | the root: model clock, weather model (`Wx`), shared sensors (`IO`), alarm classes, the views; calls every part |
| `make_outlet.py` | S1/S2: the OUTLET type, the feeder's group limit, the outlet model |
| `make_snow.py`, `make_light.py`, `make_garage.py` | S3: SNOWZONE, astronomical clock + LIGHTGROUP, GARAGE zone, with their models |
| `make_sauna.py`, `make_laundry.py`, `make_site.py` | S4/S5: booking, sauna, laundry and drying room, site budget, price, EV points, main meter model |
| `plantlib.py`, `programs/_common.java` | one `Sheet` per folder, kitControl helpers, Programs with the model time factor (from the energy example) |
| `check_programs.py` | offline: every slot a Program's Java names exists, also data-driven names (prefix + id over `ids`) |
| `apply.sh`, `keep.py` | generate, check, load into the running station, carry the operator values over (the list of them: `keep.txt`, written by `make_program.py`) |
| `test.sh`, `test.py`, `ytest.py`, `tests_outlet.py`, `tests_s3.py`, `tests_s45.py` | one verb per test (`t1`..`t16`), `base`, `state` |
| `offline/` | the emulator (`emu.py`: the Programs' own Java against stubs, the BOG's blocks and links), dry runs per part, `pxrender.py` (page previews) |
| `make_hmi.py` | writes the pages into `px/` (`--style v1|v2|v3`), with the overlap and ord checks; `px/preview/` offline previews |
| `scene.sh`, `shots.sh`, `pictures/` | the winter morning for the pictures, screenshots cut to the page |
| `results-T*.txt`, `.csv` | one file per test run: stage, stimulus, pass condition, values seen, OVERALL PASS / FAIL |

Generated, not shipped: `Yard.bog`, `AlarmClasses.bog`, `programs.txt`, `keep.txt` (`make_program.py`), `px/`
(`make_hmi.py`), `offline/build/` (the emulator); `keep-values.txt` is written by `apply.sh` (the operator's values
of your station). The generated station files as they were loaded are in `station/` (below).

```bash
cd examples/yard
python3 make_program.py && python3 check_programs.py      # generate offline: 0 findings expected
python3 offline/emu.py build && python3 offline/scen_outlet.py   # dry runs (not the station)
./apply.sh --classes --no-keep                            # first load: alarm classes and /Yard
./apply.sh                                                # later loads: operator values kept
./test.sh state ; ./test.sh t1                            # one test; results-T1.txt; exit 0 = every check passed
python3 make_hmi.py                                       # the pages: overlaps 0, every ord in Yard.bog
for p in Site Site_v2 Site_v3 Booking Outlet; do ../../scripts/station.sh put px/$p.px px/yard/$p.px; done
```

`apply.sh`, `keep.py` and `test.sh` reach the station through the skill's `nweb.py`. Default: the skill's
`../../scripts/nia.sh web --password-env NIA_STATION_PW`, with the station user's password in the environment
variable `NIA_STATION_PW`; or set `W` to your own command. Over a slow link raise `NIA_HTTP_TIMEOUT` (600). One test at a time on the station.

## Load it without the generator

`station/` holds what the generators wrote from the published sources:

| File | What | Goes to |
|---|---|---|
| `station/Yard.bog` | the whole yard (`make_program.py`): outlets, snow zones, lighting, garage, sauna, laundry, site budget, EV points, the 64 Program objects with their compiled classes and Java sources, the models, the views | the station's root: `/Yard` |
| `station/AlarmClasses.bog` | the alarm classes `Yard_A`, `_B`, `_C` and their console recipient | `/Services/AlarmService` |
| `station/px/yard/` | `Site.px` (with its earlier styles `Site_v1.px` .. `Site_v3.px`), `Outlet.px`, `Booking.px` (`make_hmi.py`) | the station's file space, `px/yard/` |

- **Workbench**: open `station/Yard.bog` (File > Open), copy its `Yard` folder and paste it into the station's
  Config; the same for the children of `AlarmClasses.bog` under `Services/AlarmService`. Copy the folder
  `station/px` into the station's file space (its Files node): the views name the pages there. The Program objects
  carry their compiled classes: nothing is compiled on the station. The yard has no links to points outside it.
- **With the skill**: `../../scripts/nia.sh web apply station/Yard.bog / --replace` and
  `.../apply station/AlarmClasses.bog /Services/AlarmService --replace`; each page with
  `../../scripts/station.sh put station/px/yard/<file> px/yard/<file>`. That is what `apply.sh --classes` and the
  page step above do after generating.
- **Check that they are the generators' output**: `python3 make_program.py && python3 make_hmi.py`, then compare
  with `station/`. The pages and `AlarmClasses.bog` are byte for byte the same. `Yard.bog` differs in one thing
  only: every Program class gets a new random name at each generation (`Prog_<32 hex digits>`), and its compiled
  class carries that name. Compare with those two replaced: `sed -E 's/Prog_[0-9a-f]{32}/Prog_X/g;
  s/(n="classFile"[^>]*v=")[^"]*/\1X/'` on both files, then `cmp` (checked when they were published).

## The site (`/Yard`)

| Folder | Content |
|---|---|
| `Clock` | `TF` (model time factor, every Program's `tf`), `Jump_To` (hours since 1 Jan), the model clock: day of year, weekday, month, summer time, `Text` |
| `Wx`, `IO` | weather model (sun elevation, lux, outdoor temperature, precipitation) and its test inputs; the shared sensors `Tout`, `Lux`, `Snowing`, `Raining` |
| `Outlets/Param`, `Outlets/Group`, `Outlets/P01..P24` | the outlet parameters (lead curve, timers, limits), the feeder limit, the places (THE OUTLET TYPE) |
| `Snow/Ramp`, `Snow/Entr` | the snow zones (one type) |
| `Light/Astro`, `Light/Lux`, `Light/<group>` | the astronomical clock, the lux logic, the eight groups (one type) |
| `Garage/Z1`, `Z2`, `Garage/Lamp` | the garage zones (one type), the entrance alarm lamp |
| `Book`, `Sauna`, `Laundry` | the booking tables (string points, editable at runtime), the sauna, the laundry and drying room |
| `Site`, `EV` | the power budget, shed ladder, price signal; four EV points (16 / 6 A / paused) |
| `OutletSim`, `SnowSim`, `LightSim`, `GarageSim`, `SaunaSim`, `LaundrySim`, `SiteSim` | the models and their test inputs |

## The OUTLET type

Operator points: `Dep_Mon`..`Dep_Sun` (hour of day, -1 = no heating), `One_Off` (hour of day, -1 none), `Enabled`,
`Cabin_En`, `Manual_On`, `Reset`. Meter input per json: `I_A` (current), `E_Reg` (energy register) or none. `Core`
(Outlet Program) decides the session; the contactors are `Heat_Out = And(Core.rq, Group grant, not overload,
Enabled)` and `Cabin_Out` likewise.

- **Session**: the next departure among yesterday / today / tomorrow whose off time is still ahead. Lead from the
  outdoor temperature by the editable curve `Outlets/Param/CT1..CT5`, `CH1..CH5` (+5 / 0.5 h, 0 / 0.5 h, -5 / 1 h,
  -10 / 1 h, -20 / 2 h, linear between, 2 h below): none at >= +5 degC, back below +4 (1 K hysteresis). On at
  departure - lead, off at departure + 15 min. A clock jump ends a running session (planned again from the new time).
- **One-off**: a new value is for today if still ahead, else tomorrow; it replaces that day's weekday time once
  (also after its use), then the weekday table again. To ask for the same time twice: -1 first.
- **Cabin socket** (places with `cabin: true`, a second contactor): only the last 30 min before departure and only
  below 0 degC; planned 1.5 kW.
- **Max on-time** 3 h per session (also `Manual_On`), then off and a note.
- **Load supervision** (current meter): heating and I < 0.3 A for 60 s -> note "no load: not plugged, heater broken
  or breaker tripped" (they cannot be told apart), planned kW 0 (share freed), contactor stays on so a car plugged
  later is seen. I > 12 A for 5 s -> off, overload alarm (class A), off until a `Reset` edge. Supervision starts
  after a 10 s start grace with sane limits.
- **Energy**: 230 V x I, the energy register (plausible steps only), or on-time x 0.6 kW (+ cabin 1.5 kW) marked
  `Estimated`; 12 month buckets, roll-over when the clock's month changes (00:00 on the 1st).
- **Group limit** (`Outlets/Group/Limit`, GroupLimit Program): limit = min(18 kW feeder, what the site budget
  leaves); units = engine heater (planned: measured, else 0.6 kW) and cabin socket (1.5 kW); rank: engines before
  cabins, closest departure (30 min bins), least served in this session; over the limit the worst-ranked off at
  once; while some wait, every 10 min the set is planned again (rotation); at most 2 starts per 10 s.

## Snow, lighting, garage, sauna, laundry, site

- **SNOWZONE** (ramp 60 m2 18 kW, entrance 20 m2 6 kW; output kind a parameter): melt when the slab < +3 degC and the
  moisture sensor is wet; off above +4 degC or 60 min after dry (after-run); cut-out below -15 degC outdoor, back
  above -14; optional idle hold at -2 degC (off by default; blocked while the price is expensive); a ground or
  moisture sensor fault -> run on the outdoor temperature and the precipitation input (on below +2 degC while it
  snows), alarm. Energy and on-hours. The site budget can hold it at 50 % for at most 30 min.
- **LIGHTGROUP** x 8: astronomical clock in the controller (the full prompt, LIGHTGROUP: its formulas, -0.833 deg; 09:24 / 15:13 on 21 Dec
  at 60.17 N 24.94 E), on at sunset + 15 min, off at sunrise - 15 min; lux dark below 20 lx for 120 s, light above
  40 lx for 300 s, the darker wins; lux below 5 lx for 2 h while the sun is above +10 deg -> lux fault, clock
  alone, alarm; yard groups 30 % 23:00-05:00; stairs 100 % for 3 min on PIR or button, else 10 % at night; burn hours;
  lamp fault below 70 % of the learned nominal current (mean of the first 10 lit hours) for 60 s.
- **GARAGE** zone x 2: stage by the worst gas: stage 1 (50 %) at CO 30 ppm or NO2 0.5, stage 2 (100 %) at CO 50 / NO2
  1.0; alarm at CO 75 / NO2 2.0 for 60 s (only gases with a good sensor count); down 20 % below the threshold, at
  least 10 min per stage; stage 1 for 20 min every hour 06-22; a sensor fault (bad status, out of range) -> stage
  2, alarm; entrance lamp flashing at alarm, steady on fault.
- **SAUNA** 9 kW, 80 degC: start at slot start - 50 min (heat-up parameter), contiguous slots kept, off at the end of
  the last, 6 h maximum; timed start only with the door closed (open at start: no start for that slot, note);
  above 100 degC or a sensor fault -> off, latched trip, operator reset.
- **LAUNDRY**: machines enabled only after the slot's apartment shows its tag while the slot is live; a running
  machine (> 0.5 A) may finish up to 60 min past the end; drying room fan run-on 30 min after each slot, fan and 2
  kW heater on above 50 %RH, off below 45, at most 4 h after the slot; energy per booking.
- **Booking**: `Book/Sauna_Book`, `Book/Laundry_Book` (text like `tue18=B1`, editable at runtime), parsed in a
  Program; a malformed entry is not booked and named in a note; per-slot text points for the page.
- **SITE**: P_max 120 kW; available for flexible loads = P_max - (P_site - flexible now). Shed from the bottom, one
  step per 10 s after 10 s over: EV to 6 A, EV paused, drying heater, sauna, outlets (their feeder cap), snow melting
  to 50 % (at most 30 min, never off while melting); garage fans and lighting never; a shed step stays at least 5
  min, restore one per 30 s in reverse. A step is available by its demand (sauna session, drying RH, recent draw),
  not its power at that instant. Price 0 / 1 / 2 written from outside with a beat; stale after 2 h -> normal; expensive:
  no idle hold, drying heater held (at most 120 min), EV 6 A; cheap: EV 16 A.

## Bindings and how to add a place

Every input is a writable point in its unit's folder with `in10` from the model (`binding: "model"`); a driver
point's slot path in the json entry takes its place. Nothing on this bench is a live point (no I/O). **Add a place**:
one entry in `outlets.json`, then `./apply.sh`: the generator makes its folder from the same type with its
`Faceplate` view, adds it to the group limit and the model, and the site page draws its tile (`make_hmi.py`).
Operator values of the others survive (`keep.py`). A lighting group, snow zone or garage zone: one entry in
`lights.json` / `zones.json`.

## Pages

![Site plan](pictures/site.png)
Site plan on a winter Monday 06:20 (-12 degC, snowing): places lit warm while heating with their minutes to
departure, a car where a current meter sees load, ramp and entrance melting, yard and stair lamps, garage zone 1 at
stage 1 with its fan, weather card (sunrise 09:24, sunset 15:13 on 21 Dec), the power budget per holder.

![Outlet P01](pictures/outlet-P01.png) ![Outlet P14](pictures/outlet-P14.png)
The ONE outlet pop-up on P01 (current meter, a car plugged) and P14 (energy meter), each with its own values.

![Booking](pictures/booking.png)
The booking page: sauna and laundry week calendars, the live slot, the sauna's heat-up trend, machines, drying room.

Before building, three styles of the site plan side by side (`pictures/site-versions.png`); version 1 (plan on
cards) was built, the views `SiteV2` and `SiteV3` keep the others. Generated by `make_hmi.py` on top of the skill's
`npx.py`: 0 overlap findings, 3081 ords checked against `Yard.bog` (the pop-up against all 24 places), 0 missing.
The site view is `SitePlan`, not `Site`: `/Yard/Site` is a folder.

## Tests

Stages S1 to S6 are built, and tests 1-16 all ran on the station (Niagara 4.15 soft station, the build of this
commit), 2026-12-12, one test at a time over a slow link (2-8 s per read; times judged on values latched in the
station). Every test restores what it changed and reads it back. Failed runs are kept beside the result as `results-T<n>-run<k>-<cause>.txt`.

| Test | What | Result | Earlier runs |
|---|---|---|---|
| T1 | lead time from the outdoor temperature, edges to the minute at TF 60 | PASS 8/8 |  |
| T2 | one-off departure, then the weekday time again | PASS 5/5 |  |
| T3 | maximum on-time 3 h, manual start | PASS 4/4 | run 1 test fault (edge read too early); run 2 **real bug**: a session kept over a clock jump, fixed in `Outlet.java`, T1-T3 rerun |
| T4 | no load note, overload trip in 5 s, latched until reset | PASS 6/6 |  |
| T5 | 24 places on 18 kW: max 17.7 kW, 2 starts / 10 s, lowest heated 119 min, rotation | PASS 5/5 |  |
| T6 | billing over 31 December mornings (2 % metered, 10 % estimated), roll-over on the 1st | PASS 5/5 | run 1 passed its roll-over with 0 kWh before and after (proved nothing): now one November morning is heated first and the check requires > 0 |
| T7 | snow melting truth table per zone | PASS 12/12 |  |
| T8 | snow sensor fault: fallback and alarm | PASS 7/7 |  |
| T9 | astro clock, lux (darker wins, stuck dark), night dim, stair hold, lamp fault, 30 days over the DST change | PASS 16/16 | runs 1-3 test faults: cross-Program edge bounds of 2 ticks, then jitter at TF 120 (30 / 43 s); now `xtick()` (run 4) |
| T10 | garage CO staging, hysteresis, minimum stage time | PASS 10/10 |  |
| T11 | garage NO2 sensor fault: stage 2, alarm | PASS 7/7 |  |
| T12 | sauna slot: start 50 min before, 75 degC at the slot, off at the end | PASS 5/5 |  |
| T13 | sauna over-temperature trip, sensor fault, door open at start | PASS 6/6 |  |
| T14 | laundry tag, finishing late, drying room by RH, energy per booking | PASS 9/9 |  |
| T15 | site budget: ladder in order, melting >= 50 %, reverse restore, 30 min limit | PASS 6/6 |  |
| T16 | price: EV 6 / 16 A, drying delayed, stale after 2 h | PASS 7/7 | run 1 test fault (EV read in the same read that first saw stale) |

Also found on the station and fixed before the tests: all 24 outlets in OVERLOAD after the first apply (Program
inputs read their slot default 0 before their links arrived; start values and a 10 s start grace).
Offline dry runs (`offline/scen_*.py`, emulator with a 2-8 s read gap, not a station result): outlet 21/21, S3
52/52, S4/S5 38/38.

## Deviations and choices

Marked **[changes what a test proves]** where it does.

- **Lead extended by lost time**: a queued place is not started earlier; the rotation serves the least served first
  and its session ends at departure + 15 min as usual. T5 shows every place heated >= 60 min (lowest 119 min).
- **Group limit plans with 0.6 kW per unmetered engine heater** (the model draws 0.55 kW): the measured outlet power
  stayed under 18 kW (highest 17.7 kW).
- **Estimated billing** (no meter) is on-time x 0.6 kW + cabin 1.5 kW: 9 % above the model's 0.55 kW heater, marked
  estimated; T6 judges it against 10 %, the metered places against 2 % **[changes what a test proves]**.
- **T9, cloud 1 at noon in December**: the lux model of the full prompt, PLANT MODEL, gives about 3.4 klx, never below 20 lx; the test records
  that and makes the dark sensor with the lux fault input (2 lx) **[changes what a test proves]**. The lux-stuck fault
  needs the sun above +10 deg, never at 60 N in December: that part runs on 21 March.
- **Slab model**: the water film keeps at most 0.2 mm and the rest drains; with all melt water kept, drying at
  0.2 mm/h would keep the surface wet for about 10 h and "clear within 2 h, after-run, off" could never happen.
- **Garage model**: a leakage of 0.2 air changes per hour, otherwise a still garage fills without limit.
- **Site budget**: after 30 min at 50 % the melting goes back to 100 % and is locked out of the ladder for the rest
  of the episode (`Site/Budget_Reset` ends it); if still over, `Alm_Budget`.
- **Door open at the timed start**: that slot gets no start even if the door is shut later (note).
- **EV points** are minimal (a plugged input, 16 / 6 A / paused); the EV stretch (scheduling) is not built.
- **Not kept over an apply**: Program state (sessions, billing months, burn hours, learned lamp currents, snow
  energy) and the booking texts; `keep.py` keeps numeric and boolean operator values only.
- **Pages**: Px has no per-cell condition without a boolean per cell: the live booking slot is shown in a bar under
  each calendar; the power budget is one bar per holder (no running sums); an outlet without a current meter shows
  -1.00 A ("-1 = no meter"); the pop-up's times read "none" where the value is -1 (no departure): "heating from"
  and "departure at" by `Has_Dep`, every weekday row, the one-off and its "at" by a flag each (`Has_Mon` ..
  `Has_Sun`, `Has_One_Off`, `Has_One_Off_At`: the value >= 0); the sauna trend runs in station time (a test at TF 10 compresses a heat-up).

## Buttons in a browser

Until 2026-12-26 the 28 buttons of `Outlet.px` (26) and `Booking.px` (2) that set a value did nothing when clicked in a browser (in
Workbench they worked): the argument of each `ActionBinding` was written as a text attribute, and the station answers
such a click with a page reload and invokes nothing. The generator (the skill's `npx.button()`) now writes the argument
typed; the pages look as before. Test: the skill's `scripts/npxclick.py` clicks every button of a page in headless
Chrome and reads the station's audit after each click (the action invoked, with the button's value), then writes the
old value back. Results: `results-TB-Outlet.txt`, `results-TB-Booking.txt`; each `-old` file is the page before the repair (its value buttons fail).

## Not tested

- A JACE or other embedded controller, and Niagara 5: only a Niagara 4.15 soft station on Windows.
- Real I/O of any kind: every input is the model (no live point on this bench).
- The stretch, not built: EV scheduling, learned sauna heat-up, yard presence (PIR on the yard groups), humidity-controlled
  drying beyond the RH thermostat.
- The idle hold under an expensive price, the outlet cabin allowance at the feeder limit beyond T5, a CO alarm with a
  bad NO2 sensor (a fix with no test of its own), the station clock as the source (`Clock_Station`).
- The pages in a browser beyond their buttons (clicked in headless Chrome, above; the pictures are from the Workbench Px viewer); a click on the site plan's place opening
  its pop-up (the pop-up was shown as a view).
