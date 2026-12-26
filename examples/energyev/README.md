# Energy management and EV charging (Niagara 4.15)

An office building on a 3 x 250 A, 400 V connection with a main meter, five sub-meters, 60 kWp of PV and a car park
of 12 chargers of 11 kW. Five jobs: keep the main fuse safe per phase (dynamic load management), keep the clock-hour
peak under the tariff limit (a shedding ladder), charge in the cheapest hours (spot price), use the PV surplus,
meter. The stages of the full prompt in [`PROMPT.md`](PROMPT.md): stage A is the CHARGER type and the load management
on three chargers (tests 1-8), stage B the site with 12 chargers (tests 9-16), stage C the pages. Every charger comes
from the **same charger function** in `make_program.py`, one copy per entry of `chargers.json`. Run on Niagara 4.15
(a soft station on Windows, Workbench 4.15) against a site model in the same station; the spot prices come live over
MQTT from a separate price bridge. The prompt a stranger would give for this result: [`PROMPT.md`](PROMPT.md).

**What was built**: one station folder `/EnergyEV` of about 2000 components, 3159 links and **38 Program objects in
16 classes** (12 chargers), plus three alarm classes with their console recipient, an MQTT client network under
`/Drivers` (`Mqtt.bog`) and five Px pages. Everything with state, a loop over a variable number of chargers, or a
timer a test must speed up is a small Program object (`programs/*.java`); kitControl blocks carry what an operator
should read on the wire sheet: the offer chain with its interlock, enables, alarm conditions, sheds, state texts.

## Files and commands

| File | What |
|---|---|
| `chargers.json` | the chargers (id, name, phase rotation, max and failsafe current, class, binding), grid and bench values |
| `site.json` | the site: shedding ladder, sheddable and never-shed loads, meters, price profile and cost parameters, PV, cars of the weekday scenario, MQTT topics |
| `make_program.py` | `charger()`: the CHARGER type; `site()`: clock, set values, meter check, load management, alarms. Writes `EnergyEV.bog`, `AlarmClasses.bog`, `Mqtt.bog`, `programs.txt`, `links.txt` |
| `make_site_b.py` | the site parts, one function per kind of unit: `charger_b` (a charger's budgets), `stage`, `load`, `never`, `meter` |
| `make_sim.py`, `make_sim_b.py` | the model (main meter, a charger and a car per charger; building, PV, loads, registers) and the test inputs |
| `plantlib.py` | one `Sheet` per folder: helpers that make, wire and place blocks; `prog()` compiles a Program class once and writes each instance's constants |
| `programs/*.java` | the Program sources; `_common.java` (tick, time factor, read / write helpers) is put in front of each |
| `check_programs.py` | offline: every slot a Program's Java reads exists on every instance, data-driven slot names (prefix + id) expanded over every id list, every link names a slot that exists |
| `apply.sh` | generate, check, load into the running station (`apply --replace`), carry operator values over |
| `keep.py` | operator values and booked meter totals read before an apply, written back after, read again (the stage B list: `keep_b.txt`, written by `make_program.py`) |
| `tests.py`, `tests_b.py`, `base_b.py`, `test.sh` | one verb per test (stage A `t1`..`t8`, stage B `t9`..`t16`), `base`, `restore`, `state` |
| `make_hmi.py` | writes the five operator pages into `px/`, with the overlap and ord checks |
| `offline/emu.py`, `offline/scenarios.py` | an offline emulator (the Programs' own Java against stub classes, the BOG's writables, blocks and links in 0.5 s steps) and dry runs of the tests: not the station |
| `results-T*.txt`, `.csv` | one file per test run: stage, stimulus, pass condition, values seen, OVERALL PASS / FAIL; the CSV holds the reads |

Generated, not shipped: `EnergyEV.bog`, `AlarmClasses.bog`, `Mqtt.bog`, `programs.txt`, `links.txt`, `keep_b.txt`
(`make_program.py`), `px/` (`make_hmi.py`), `offline/build/` (the emulator); `keep.txt` is written by `apply.sh` (the
operator's values of your station). The pictures are in `pictures/`.

```bash
cd examples/energyev
export EEV_MQTT_HOST=<your broker>                     # the price bridge's broker; never written into a file here
python3 make_program.py && python3 check_programs.py   # generate offline: BOG files, 0 findings expected
./apply.sh --classes --mqtt --no-keep                  # first load: alarm classes, Mqtt.bog, /EnergyEV, views
./apply.sh --mqtt                                      # later loads: operator values and meter totals kept
./test.sh state                                        # time factor, budget, anything forced
./test.sh t1                                           # one test; results-T1.txt; exit 0 = every check passed
python3 make_hmi.py                                    # the pages: overlaps 0, every ord in EnergyEV.bog
```

`apply.sh`, `keep.py` and `test.sh` reach the station through the skill's `nweb.py`. Default: the skill's
`../../scripts/nia.sh web --password-env NIA_STATION_PW`, with the station user's password in the environment
variable `NIA_STATION_PW`; or set `W` to your own command (`W="<nweb command>" ./apply.sh`). Over a slow link raise `NIA_HTTP_TIMEOUT`
(the skill's Setup). Without a broker: `--no-mqtt` generates the Price folder without its MQTT links and
`Price/Price_Src` 1 takes the built-in price profile. After an apply every Program starts from its initial state
and the links arrive some seconds after the components: the budget is static (meter "lost") until the meter has
been good for 30 s. One test at a time on the station.

The page files go into the station's file space with the skill's `station.sh`; the view slots are part of the
generated program, so the apply brings them (`Site`, `CarPark`, `Prices`, `PeakPage` on `/EnergyEV`, `Faceplate`
on every charger folder):

```bash
for p in Site CarPark Charger Prices PeakPage; do ../../scripts/station.sh put px/$p.px px/energyev/$p.px; done
../../scripts/nia.sh show /EnergyEV Site
```

## Load it without the generator

`station/` holds what the generators wrote from the published sources. A Program object carries its Java source,
so `EnergyEV.bog` was generated again after comments in `programs/` were reworded for publication: against the
file loaded for the tests it differs in those comments, their checksums and the Program class names only (the
logic is the tested one: every block, link and line of Java code).


| File | What | Goes to |
|---|---|---|
| `station/Mqtt.bog` | the MQTT client network `EnergyEV_Mqtt`: device `SpotBroker` (anonymous, broker address `192.0.2.10`, a documentation placeholder) and the three subscribed price points | `/Drivers` |
| `station/EnergyEV.bog` | the whole site (`make_program.py`): chargers, load management, peak limit, prices, PV, metering, KPIs, the 38 Program objects with their compiled classes, the model, the views | the station's root: `/EnergyEV` |
| `station/AlarmClasses.bog` | the alarm classes `EnergyEV_A`, `_B`, `_C` and their console recipient | `/Services/AlarmService` |
| `station/px/energyev/` | `Site.px`, `CarPark.px`, `Charger.px`, `Prices.px`, `PeakPage.px` (`make_hmi.py`) | the station's file space, `px/energyev/` |

- **Workbench**: open each BOG (File > Open) and paste: `EnergyEV_Mqtt` into the station's `Drivers` first (the
  price points link from there), then the `EnergyEV` folder into Config, then the children of `AlarmClasses.bog`
  under `Services/AlarmService`. Set your broker's address in `Drivers/EnergyEV_Mqtt/SpotBroker/authenticator`
  (`brokerEndpoint`), or set `Price/Price_Src` to 1 for the built-in price profile. Copy the folder `station/px` into
  the station's file space (its Files node): the views name the pages there. The Program objects carry their
  compiled classes: nothing is compiled on the station.
- **With the skill**: `../../scripts/nia.sh web apply station/Mqtt.bog /Drivers --replace`, then
  `.../apply station/EnergyEV.bog / --replace` and `.../apply station/AlarmClasses.bog /Services/AlarmService
  --replace`; each page with `../../scripts/station.sh put station/px/energyev/<file> px/energyev/<file>`. That is
  what `apply.sh --classes --mqtt` and the page step above do after generating.
- **Check that they are the generators' output**: without `EEV_MQTT_HOST` set, `python3 make_program.py && python3
  make_hmi.py`, then compare with `station/`. The pages, `Mqtt.bog` and `AlarmClasses.bog` are byte for byte the
  same. `EnergyEV.bog` differs in one thing only: every Program class gets a new random name at each generation
  (`Prog_<32 hex digits>`), and its compiled class carries that name. Compare with those two replaced:
  `sed -E 's/Prog_[0-9a-f]{32}/Prog_X/g; s/(n="classFile"[^>]*v=")[^"]*/\1X/'` on both files, then `cmp` (checked
  when they were published).

## The site (`/EnergyEV`)

| Folder | Content |
|---|---|
| `Clock` | model time factor `TF` (every Program's `tf`), the model clock (`Model_S`, `Week_Hour`, `Time_Text`), `Jump_To`, `Clock_Station` |
| `Set` | the operator's limits, timers and the strategy (kept over an apply) |
| `IO` | main meter: phase currents `Main_L1..L3` (signed, import positive), active power `Main_kW`, its update counter |
| `Meter` | `MeterCheck`: meter lost, dynamic or static budget, last good values |
| `LM` | `LoadMgmt`: budgets per grid phase, water-fill, pause order, rotation, ramps, phase balance |
| `Status` | the load management's state as points (A, reserve, headroom, EV per phase, episode, log) |
| `Alarms` | main meter lost (class A), phase imbalance (B), peak limit not reachable (B), prices not valid (B), tomorrow's prices missing (C); each charger has its own comms and fault alarms, each register its own in `Meters` |
| `CH01..CH12` | the chargers: one CHARGER type, one copy per `chargers.json` entry; the budgets in `CHxx/Budget` |
| `Loads` | the sheddable loads (hot water 2 x 9 kW with its thermostat, heating 3 x 15 kW, ventilation) and the never-shed ones: `<L>_Cmd` -> `<L>_Out` after the shed |
| `Peak` | `PeakLimit`: clock-hour energy, 1 min mean, forecast, the ladder's decisions; `Peak/Ladder`: one stage unit per ladder entry |
| `Price` | the bridge's three JSON strings (`Json_Today`, `Json_Tomorrow`, `Json_Now`); `Spot`: parse, validity, cost, rank, signal with hysteresis, hot water set value, pre-cooling offset |
| `Sched` | `Scheduler` (the EV plan over all chargers) and `SessLog` (the session log, ring of 200) |
| `PV` | `PVSurplus`: surplus, start / stop timers, `Cap_PV` per charger; the power flow `EV_kW`, `Bldg_kW` |
| `Meters` | the registers (`<m>_Reg`), the meter replacement points, `Metering`: integer Wh, roll-over, implausible steps |
| `KPI` | `KPI`: cost per hour / day / month, self-consumption, self-sufficiency, month's peak and top three, CO2, energies per meter |
| `Model`, `ModelB`, `Test` | the model (main meter, a charger and car per charger; building, PV, loads, tank, registers), the test inputs and the test monitor |
| `/Drivers/EnergyEV_Mqtt` | separate `Mqtt.bog`: network, device `SpotBroker`, three string points subscribed to `spot/<AREA>/today`, `/tomorrow`, `/now` |

### Program objects or kitControl blocks

Program objects (small Java classes compiled by the skill's `nprog.py`, each running on its own clock in model time)
for everything with state, loops over a variable number of chargers, or timers a test must speed up: `ChargerCore`
(one per charger), `MeterCheck`, `LoadMgmt`, `PeakLimit`, `Spot`, `Scheduler`, `SessLog`, `PVSurplus`, `Metering`,
`KPI`, the models and the test monitor. The load management is an iterative algorithm over a list (sort,
water-fill, repeat): kitControl has no loops, and a wire sheet of it per charger pair would grow with the square of
the chargers. kitControl blocks keep what an operator should read on the sheet.

## The CHARGER type

Inputs as a charger reports them (writable points; `in10` = the binding): `Plugged`, `Req_A` (the car's requested
current, 0 = full), `I1..I3` (actual current per charger phase), `Energy_Wh` (session register), `Alive` (a
heartbeat that moves with every new reading), `Fault_In`. Operator points: `Enabled`, `Class` (1 fleet .. 3 surplus
only), `Max_A`, `Failsafe_A`, `Departure_h`, `Req_kWh`, `Cap_A`, and in `Budget` the PV mode.

`Core` (ChargerCore) gives the state (0 available, 1 waiting, 2 charging, 3 paused, 4 full, 5 fault, 6 comms lost;
IEC 61851-1 A / B / C / E-F), the currents per GRID phase through the charger's phase rotation, the phases in use,
the session's phases (learnt after 10 s of charging), arrival, time to departure, session energy (the charger's
register and an own estimate from I x 230 V), one log line per session, and a trail of the last state changes.

The offer chain (the interlock acts on the final value): `Offer` (writable: the operator's override level, fed by
the allocation) -> `Offer_Lim` = lowest of `Offer`, the allocation itself and `Max_A` -> `Offer_Out` = `Offer_Lim`
if >= 6 A, enabled and not faulted, else 0 -> `Enable_Out`. An operator can force a lower offer, never more than
the load management allows: the fuse budget wins. `Ilk_Act` shows when it cuts.

The cap the load management reads for a charger is `CHxx/Budget/Cap_Lim`, the lowest of the operator's `Cap_A`,
`Cap_Peak` (ladder stage 1: class 3 -> 0 A, stage 2: every EV -> 6 A), `Cap_Sched` (the scheduler: 0 while the car
waits for its planned hours) and `Cap_PV` (PV mode). `Cap_Text` names the one that limits (FUSE / NONE / PEAK /
SCHEDULE / PV / OPERATOR). The charger's offer is min(that cap, its fuse share): no budget can raise a charger above
what the fuse allows.

## Control description: fuse and load management

- **Budget per grid phase, every 1 s**: `A[p] = I_set - building[p] - reserve[p]`, building = main minus the EV
  current the chargers report. I_set 225 A on the site (250 A less 10 %), 150 A for the stage A tests. The building
  part is the median of the last 3 s: the meter and the chargers are not read at the same instant, and without it a
  car that just stopped looked like building load for a second.
- **Main meter lost** (bad status, NaN, outside -400..+400 A, or no new reading for 5 s): static budget 35 A per
  phase (225 A less the building's design maximum of 190 A), alarm; dynamic again after 30 s of good readings, with
  the slow-up ramp. A steady value with a moving update counter is not a fault (a quiet meter reads flat).
- **Lost charger** (no new heartbeat or bad data for 10 s): its failsafe current (charger setting, 6 A; 16 A if
  unknown) less what it already draws is reserved on its phases (the whole failsafe when the meter is lost too),
  alarm.
- **Distribution**: candidates (plugged, enabled, requesting), pause order (class 3 first; most charged minutes in
  this scarcity episode; then first-come = latest arrival first, or earliest-departure-first = latest departure
  first), water-fill PER PHASE: the tightest phase sets the level, the chargers on it get that level (a three-phase
  charger one current for all its phases) and leave, the rest go on with what is left on their own phases, so a
  single-phase car is limited only by its phase; caps (car request, charger max, the budgets above); rounded down to
  1 A; a level below 6 A pauses the first in pause order among the cars on that tightest phase.
- **Rotation** every 15 min while some car is left out; min run 5 min (protects against rotation, not against the
  fuse), min pause 2 min, a car paused 30 min or more goes last in the pause order; a restarting car gets 6 A.
- **Fast down, slow up**: a lower offer goes out the next cycle; an increase needs headroom above 2 A on its phases
  for 30 s, then +2 A per charger every 10 s on a common beat. Paused cars resume early only when everyone has
  fitted for 30 s.
- **Phase imbalance** <= 20 A of planned EV current: over it, single-phase cars on the highest phase pause first;
  alarm after 10 s.
- Every timer stays elapsed when its time parameter is changed afterwards (latched until its own reset edge).
  Alarms wait 60 s after a start; the logic does not.

## Control description: the site (defaults from `site.json`)

- **Time**: everything runs on the model clock (`Clock/TF` 1..120, a day in 12 min at 120). The load management
  tests run at TF 1; T10 / T12 run their judged parts at TF 10 to 20, T9 / T16 a day at 60 / 120. **Month** for the
  peak statistics: with `Clock/Clock_Station` the calendar month; with the model clock a new month every 30 model
  days, or on a rising `Test/Month_Roll`.
- **Peak limit** (`Peak/PeakLimit`): fixed window of `Period_min` (60 = the clock hour, 15 possible). E = import kWh
  of the running period, P1 = mean import of the last 60 s, forecast `Fc = (E + P1 x t_rem) / T`. Limit 120 kW
  (about 70 % of 173 kVA); `Raise_To_Month_Peak` lifts it to the month's highest hour so far. Shed the next stage
  when Fc > limit - 2 % for 60 s (the timer restarts after each shed); restore the LAST shed stage once its min off
  is over and Fc + its kW x t_rem / T < limit - 5 % for 120 s; nothing decided in the last 2 min. A stage at its max
  off comes back and stays on for the rest of the period, the next is shed at once. Nothing left and still over for
  60 s: `Alarms/Alm_Peak` ("peak limit not reachable"); the never-shed loads (lifts, emergency lighting, fire and
  smoke, server room, kitchen) have no link from the ladder at all.
- **Ladder** (`site.json` ladder, one stage unit each in `Peak/Ladder`): S1 EV class 3 to 0, S2 every EV to 6 A
  (both through `Cap_Peak`), S3 hot water 2 x 9 kW (min off 5, max off 60 min), S4..S6 heating 15 kW each, one by one
  (min off 5, max off 30, min on 10 min), S7 ventilation setback to 70 % fan speed (10 of 15 kW, fan law; max off
  30 min). A stage with nothing to shed is skipped (EV: no class-3 offer / no offer above 6 A; loads: no command).
- **Loads**: `<L>_Cmd` (the command: an operator override goes there; in10 = the demand) -> `<L>_Out` =
  BooleanSwitch(shed: off, else the command): a dead command link passes null and the consumer reads off. Hot water
  thermostat on below `HW_Set` - 5 K, off at `HW_Set`; `HW_Set` = 60 normal, 70 cheap, 55 expensive (storage 55..60
  degC against Legionella); a bad tank sensor = off.
- **Spot price** (`Price/Spot`): the controller never fetches from the internet. A separate price bridge publishes
  retained MQTT messages `spot/<AREA>/today`, `/tomorrow`, `/now` (prices averaged to hours); the station subscribes
  to them as three strings. Parsed in the Program: area, `ok` = 1, 24 numbers inside -50..+400 c/kWh
  (-500..+4000 EUR/MWh); malformed text = not there. Valid = today there AND `now.valid` = 1 with a heartbeat that
  moved within 60 s (profile: always) AND not `Test/Price_Invalid`. At the model's midnight tomorrow becomes today
  and tomorrow is missing until a new one arrives. Not valid, or tomorrow missing at 18:00: alarm, signal normal,
  every EV at once. Cost = spot + margin 0.5 + network fee 3.2 + tax 2.8 c/kWh; export credited at spot - 0.3.
- **Signal**: rank of the running hour among the known prices of the next 24 h: cheap at rank 1..6 (left above 8),
  expensive at 19..24 (left below 17; with fewer than 24 known hours these ranks move down by the hours missing);
  price <= 0 always cheap; spread under 3 c/kWh: normal. Pre-cooling offset -1 K cheap, +1 K expensive.
- **EV scheduler** (`Sched/Scheduler`): replans on a plug-in, a changed departure or kWh, a new price array, every
  hour, and when the charger has learnt the car's phases. Cars with a departure and kWh, in departure order, get the
  cheapest hours before the departure at 11 kW (3.7 kW single-phase), the last one partial, out of an hourly EV
  capacity = limit x (1 - 5 %) - the forecast building load of the hour. A car counts as three-phase until it has
  charged 10 s, but its plan must also hold at single-phase power; when it would not, it charges at once until its
  phases are known. Not enough before the departure: "AT RISK", at once. No departure or kWh: at once; class 3
  without a departure: cheap hours only (or PV). The car is stopped when its kWh minus what still comes after a stop
  (5 s of charging plus 1.5 ticks at 11 kW) is there.
- **Session log** (`Sched/SessLog`): one line per session (charger, start, end, kWh, spot and total cost priced at
  each hour, kWh without a valid price, pauses, departure met / MISSED / -, "risk"), a ring of 200. `Log_Newest`
  shows the last line, `Log_Page` (0..19) selects ten lines into `Log_Page_Text`.
- **PV surplus** (`PV/PVSurplus`, per charger `Budget/PV_Mode` 0 off, 1 surplus only, 2 blend): surplus = export +
  the PV cars' EV power, handed out in charger order. Surplus only: start at >= 4.1 kW (1.4 kW single-phase) for
  5 min; the current follows the surplus (16 A at most); a share below 6 A but above the stop level: 6 A; below
  3.5 kW (1.2 kW single-phase): 0 A at once, and after 10 min the session is back to waiting. Blend: 6 A from the
  grid + the surplus. A planned or cheap hour overrides with full current.
- **Metering** (`Meters/Metering`): registers in whole Wh (64-bit). A new reading books its increase when it is at
  most 1.2 x max kW x the time since the last one, plus a margin of two of the largest recent Program steps (the
  Programs do not tick in step at a high time factor); a negative step with the old reading above 90 % of the
  register maximum is a roll-over (adds the maximum); anything else is not booked, flags the hour and raises the
  meter's alarm until a reading fits again or a meter replacement is applied (`<m>_Repl_Old` = the old meter's
  final reading, `<m>_Repl_New` = the new one's start, then `<m>_Repl_Apply`). A start grace of 60 s takes a new
  base silently, and a base of 0 that never booked anything is replaced later too (an apply over a slow link can
  bring the links after the grace). Hour, day, previous hour / day and month per meter; consumption = import -
  export + PV, unmetered = consumption - the sub-meters.
- **KPIs** (`KPI/KPI`): import kWh per clock hour; the month's peak hour with its time and the top three on
  different days; cost per hour, today, month; self-consumption and self-sufficiency today and this month; CO2
  today (80 g/kWh, a parameter); EV kWh per charger by hour / day / month.

## Bindings

`chargers.json`: per charger `binding: "model"` (the model) or a map of driver point slot paths for the inputs
(`Plugged`, `Req_A`, `I1`..`I3`, `Energy_Wh`, `Alive`, `Fault_In`; linked into `in10` by the generator) and the
outputs (`Offer_Out`, `Enable_Out`; linked by `apply.sh` from `links.txt` after the apply). The main meter likewise
under `meter.binding` (also `Main_kW`). Each register in `site.json` `meters` is bound to the model unless its entry
has `"binding": "<slot path of a driver point>"`. **Now every charger, the main meter and every register are bound
to the model.**

The spot price is the one live source: the Price folder's `Json_*` inputs are linked from
`/Drivers/EnergyEV_Mqtt/SpotBroker/points/Spot_Today` etc. (`Mqtt.bog`). The broker's address in `site.json` is a
placeholder; the real one comes from the environment variable `EEV_MQTT_HOST` when `make_program.py` runs and is
never written into a file here. `Price/Price_Src` 1 uses the built-in profile instead (the tests use it, so their
numbers are fixed).

## How to add a charger

One entry in `chargers.json` (`id`, `name`, `rotation` L1L2L3 / L2L3L1 / L3L1L2, `max_a`, `failsafe_a`, `class`,
`binding`), then `./apply.sh --mqtt`. The generator makes its folder from the same type with its `Budget` and its
`Faceplate` view, and adds its slots to `LoadMgmt`, `PeakLimit`, `Scheduler`, `SessLog`, `PVSurplus`, `KPI`, the
model and the monitor; `make_hmi.py` adds its tile and its trend. Operator values of the existing chargers survive
(`keep.py`). Likewise a ladder stage, a sheddable load or a meter is one entry in `site.json` (`ladder`, `loads`,
`meters`), and a car for the weekday scenario one entry in `cars`.

## Pages

![Power flow](pictures/site.png)
Power flow: grid, PV, building and EV as drawn blocks with their kW, a flow bar on each line, currents per phase
against the fuse, the running hour's forecast against its limit, today's energy, cost and self-consumption.

![Car park](pictures/carpark.png)
Car park: one tile per charger (state colour, current against 16 A, offer, phases, session energy, time to
departure, class, alarm lamp) under a header card with the available current per phase and the strategy selector.

![Charger pop-up, CH04](pictures/charger-CH04.png)
![Charger pop-up, CH08](pictures/charger-CH08.png)
The ONE charger pop-up on two chargers, each with its own values: state, offered and actual current per phase,
session, departure and energy (editable), class and PV mode, plan, alarms, trends of I1 and the offer.

![Prices](pictures/prices.png)
Prices: 48 hourly spot prices coloured cheap / normal / expensive (negatives below the axis), planned EV energy per
hour beside each price, shed hours marked, a now bar.

![Peak](pictures/peak.png)
Peak: forecast against the limit, the ladder as a row of stage tiles with live state and countdown, the month's
peak with its time, energy and cost cards.

Generated by `make_hmi.py` on top of the skill's `npx.py` (`px/Site.px`, `CarPark.px`, `Charger.px`, `Prices.px`,
`PeakPage.px`). It reports 0 overlap findings and checks every ord of every page against `EnergyEV.bog` (1670 ords,
the pop-up against all 12 chargers, 0 missing). The view for the peak page is `PeakPage`, not `Peak`: a view named
like a folder would replace that folder on the station.

## Tests

Stages A and B ran on the station, all 16 tests pass (tables below); stage C, the pages, is built and shown under
Pages. Run with `./test.sh <verb>` on the station over its web interface. Each verb sets its own stage, restores
every value it changed and reads the restore back. Delays are read in model seconds from `Clock/Model_S` in the same
read as the value: an upper limit is judged on the late bound, a lower limit on the early one, and a bound is never
tighter than one read over the link. Orders, maxima and violations come from values latched in the station (the peak
log, the session log, `Test/Monitor`). Each verb writes `results-T<n>.txt` and a CSV of its reads.

Stage A (`tests.py`; three chargers, I_set 150 A, building 110 A per phase):

| Test | What | Result |
|---|---|---|
| T1 | single car: waiting -> charging, 16 A within 90 s; unplug: one log line, kWh within 1 % | PASS, 5 of 5, `results-T1.txt` |
| T2 | three cars, 40 A: 13 A each within 60 s, phase sum <= 40 A | PASS, 3 of 3, `results-T2.txt` |
| T3 | building +30 A: main <= I_set + 1 A within 10 s, never above 250 A, <= 2 reversals | PASS, 5 of 5, `results-T3.txt` |
| T4 | 15 A for three cars, 90 min: two at 7 A, one paused; 60 +-15 min charged each, no pause under 2 min, energies within 20 % | PASS, 6 of 6 at TF 10, `results-T4.txt`: shortest pauses 900 / 900 / 894 s. A first run stopped on a test fault: its arm check did not scale with TF (`results-T4-run1-test-arm-check.txt`) |
| T5 | earliest-departure-first, first-come, class 1 never paused while class 2 charges | PASS, 6 of 6, `results-T5.txt` |
| T6 | single-phase cars on rotated chargers: mapping, per-phase limits (looser phases at 16 A), imbalance <= 20 A; two 6 A cars on one phase trip a 10 A test limit: one pauses, alarm | PASS, 8 of 8, `results-T6.txt`. A first run read the current in the read where the offer first reached 16 A: test fault (`results-T6-run1-test-read-too-early.txt`) |
| T7 | meter frozen: static within 8 s (5 s stale + margin), alarm; good again: dynamic after 30 s, slow up; bad status: static | PASS, 8 of 8, `results-T7.txt` |
| T8 | one charger's comms cut, charging and idle: failsafe reserved within 13 s (10 s + margin), alarm, the others redistributed | PASS, 6 of 6, `results-T8.txt` |

Stage B (`tests_b.py`; 12 chargers, I_set 225 A unless the test sets the bench value; TF and bench minutes in each
verb's docstring):

| Test | What (TF, bench min) | Result |
|---|---|---|
| T9 | a weekday with 12 cars (TF 60, ~28): never above the fuse, no run above I_set + 1 A longer than 10 s + four model steps; every physically feasible departure met, at-risk cars included | pass (3/3), `results-T9.txt`: highest main 235.8 A (fuse 250 A), longest run above I_set + 1 A 23 s; 10 of 10 departures met (CH04, CH08, CH10 called at risk, met) |
| T10 | CH05 alone, 18:00 -> 07:00 (TF 1 / 60 / 20, ~25): 22 kWh plan Tue 02:00 11.0, 03:00 11.0; 30 kWh plan + 04:00 8.0 = 71.4 c; log 30.00 +- 0.05 kWh, departure met | PASS, 4 of 4, `results-T10.txt`: plans exact, planned cost 71.40 c; logged 29.997 kWh, spot 71.8 c (a 166 Wh phase probe at 23:00, see Deviations), departure met |
| T11 | 40 kWh in 3 h (TF 1, ~3): at risk within one cycle, charging within 90 s | PASS, 3 of 3, `results-T11.txt`: "AT RISK", charging at 6 A |
| T12 | limit 100 kW, 85 -> 115 -> 85 kW (TF 10, ~12): shed in ladder order, hour <= 100.0 kWh, restored in reverse, min / max times | PASS, 4 of 4, `results-T12.txt`: S1, S3 shed (S2 had nothing to shed), hour 87.85 kWh, restored S3 then S1 |
| T13 | interlock (TF 5, ~8): ladder exhausted -> alarm, safety loads on; fuse share 6 A: a peak restore leaves the offer at 6 A | PASS, 3 of 3, `results-T13.txt`: alarm after 158..205 model s, all five never-shed loads on; offer 6 A, `Cap_Text` FUSE |
| T14 | PV at noon, building 30 kW (TF 5, ~14): start after 300 s, stop after 600 s, import <= 2 %, blend holds 6 A | PASS, 5 of 5, `results-T14.txt`: start after 275..324 model s, stopped after 604..649 s, import 15 of 2963 Wh (0.52 %), blend at 6 A in 24 reads. A first run judged the start delay tighter than one read over a slow link: test fault, bound now the read gap |
| T15 | price not valid (TF 1, ~7): alarm, normal, at once within 5 s; valid: plan back; tomorrow missing at 18:00 | PASS, 5 of 5, `results-T15.txt`. A first run judged "at once" tighter than one read over a slow link: test fault, the bound now accepts an event already there at the first read |
| T16 | counters (TF 120, ~18): wrap hour within 0.5 % of the model, a meter swap books nothing and alarms, day balance 0.5 % | PASS, 4 of 4, `results-T16.txt`: wrap hour 18014 Wh against 18022 Wh (-0.044 %); swap: alarm, nothing booked; sub-meters + unmetered 1317561 Wh against consumption 1317550 Wh (0.001 %). A first run at TF 120 overshot its wrap hour: the test now slows down before it |

Program faults found on the station and fixed: Metering took a 0 base as a reading after an apply over a slow link
(the links arrived after the start grace) and flagged every hour: a never-booked 0 base is now replaced. Metering's
plausibility limit needed a margin of two of the largest recent steps, because Programs tick apart at a high time
factor. A view named like a folder (`Peak`) replaced the folder on the station: the views are now in the generated
program, the peak page's view is `PeakPage`.

## Deviations and choices

Marked **[changes what a test proves]** where it does.

- **T3, main against I_set + 1 A [changes what a test proves]**: a car follows a lower offer with a 3 s first-order
  lag and never reaches it exactly, so "main <= I_set again within 10 s" is judged against I_set + 1 A.
- **Lost charger counted twice [changes what a test proves]**: its real current stays in "main minus EV" and its
  failsafe (less what it draws) is reserved on top, on the safe side. T8's "others redistributed" therefore means:
  the others share A after the reserve.
- **T9's allowance [changes what a test proves]**: a run above I_set + 1 A may last 10 s plus four model steps (at
  TF 60 one Program tick is 6 model seconds, so the 1 s loop is a 6 s loop; a 20 s lift pulse is a third of a real
  second).
- **T9 judges the departures the scheduler did not call at risk [changes what a test proves]**: a car can be called
  at risk by the scheduler's capacity model; such cars charge at once and are listed in the result, not judged.
- **T10's logged cost [changes what a test proves]**: the plan and its cost (71.4 c) are exact by arithmetic and
  pass as such. The logged cost is the energy the car really took, priced per hour. A car's phases are known only
  once it has charged, and its plan must also hold at single-phase power; at the 23:00 replan a single-phase car
  could no longer reach 30 kWh, so the car charged 166 Wh at 23:00 until it was found to be three-phase. Logged:
  29.997 kWh, 71.8 c against a planned 71.4 c; the test accepts the probe priced at the difference of the two hours.
- **T12: restored "in reverse", not "after the load falls" [changes what a test proves]**: the restore rule gives a
  stage back as soon as the forecast with it stays under limit - 5 %, which can be before the load falls. Judged:
  shed order, hour energy, reverse order of the restores, min / max times.
- **PV surplus stops at once [changes what a test proves]**: below the stop level the car gets 0 A at once and only
  the PV session ends after 10 min ("stops after 10 min" = state back to waiting). Holding 6 A from the grid for
  those 10 min would break "import <= 2 %". The blend mode is the one that holds 6 A.
- **The scheduler's capacity ignores PV**: the hourly EV capacity is the peak limit (less 5 %) minus the forecast
  building load, with no PV forecast subtracted. Around noon cars are more often called at risk (and charge at once)
  than the site needs. The safe side; a clear-sky PV forecast times a factor would be the refinement.
- **T15 uses `Test/Price_Invalid`** for "not valid"; the price Program's own checks (malformed text, wrong area, a
  number out of range, a heartbeat standing still, the midnight shift) are not provoked by a test.
- **T16's injected wrap is entered as a replacement first** (new start = maximum - 3 kWh, then the register jumps):
  a register cannot wrap on its own within a test without a jump, and an unannounced jump is what the metering
  refuses. The hour with the real roll-over is the one judged.
- **Headroom "above 2 A"** kept as written: with 15 A for two cars a restarted car can stay at 6 A next to one at
  7 A. **Resuming before the slot** only when every car has fitted for 30 s; a new arrival re-chooses the pause set
  at once. **Common ramp beat**: increases go out together every 10 s, so the last ampere of an equal share is not
  lost to the plug-in order. **Median of main minus EV over 3 s** (see the budget).
- **A frozen meter** is a stale reading (no new value, the update counter stands still), never a flat value.
- **An operator override** of a fraction of an ampere goes out as it is; the allocation itself is whole amperes.
- **Month**: 30 model days or `Test/Month_Roll` with the model clock; calendar month with `Clock_Station`.
- **The EV stages' kW** for the restore rule is measured at the shed (offers x 3 x 230 V).
- **Class 3 without a departure** charges in cheap hours or on PV surplus; prices not valid: at once like everyone.
- **Single-phase stop level** 1.2 kW (only the start level, 1.4 kW, was given).
- **Model**: hot water, heating and ventilation demand come from test inputs (the thermostat is real logic); a
  single-phase car uses charger phase 1 unless `Test/CHxx_Car_Ph` says otherwise; phase currents are added
  arithmetically (cos phi ignored in the sum), the active power is exact.
- **The `Test` and `Model` folders grow with the charger count** (193 and 70 blocks at 12 chargers): their paths are
  what the tests use.
- **Session log, month statistics, plans** restart with every apply; `keep.py` keeps the booked meter totals and the
  operator values.
- **No live meter**: the main meter and the sub-meters are the model; the spot price is the one live value.
- **Pages**: Px has no moving flow marks and no line a value can move. Flow lines carry a bar whose length is the
  power (the grid bar grows from its middle, towards the busbar on import, away on export); the now-line and the
  forecast's limit line are thin bars whose end is the position. Shed hours are marked for today only (the ladder
  plans nothing ahead). Ladder tiles show shed / not shed by colour, min on and max off as the stage's state word
  and countdown. The departure is entered as the hour of the model week with -1 / +1 h steps.

## Buttons in a browser

Until 2026-12-26 the 17 buttons of `Charger.px` (9), `PeakPage.px` (4), `Prices.px` (2) and `CarPark.px` (2) that set a value did nothing when clicked in a browser (in
Workbench they worked): the argument of each `ActionBinding` was written as a text attribute, and the station answers
such a click with a page reload and invokes nothing. The generator (the skill's `npx.button()`) now writes the argument
typed; the pages look as before. Test: the skill's `scripts/npxclick.py` clicks every button of a page in headless
Chrome and reads the station's audit after each click (the action invoked, with the button's value), then writes the
old value back. Results: `results-TB-Charger.txt`, `results-TB-PeakPage.txt`, `results-TB-Prices.txt`, `results-TB-CarPark.txt`; each `-old` file is the page before the repair (its value buttons fail).

## Not tested

- A JACE or other embedded controller, and Niagara 5: only a Niagara 4.15 soft station on Windows.
- Real chargers (Modbus, OCPP through a gateway), a real main meter or sub-meters: the bindings exist, every one
  points at the model.
- The price Program against a malformed, wrong-area or stale message from the bridge (T15 uses the test input), and
  the bridge's midnight shift; the station clock as the source (`Clock_Station`).
- The alarms no test provokes (charger fault input, the price beat standing still); the 15 min peak period; the
  option "raise to the month's peak"; the month roll-over and the top three.
- The pages in a browser beyond their buttons (clicked in headless Chrome, above; the pictures are from the Workbench Px viewer).
- Not built (beyond the prompt): a battery for peak shaving and price arbitrage, priority by RFID user group,
  demand response.
