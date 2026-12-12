# Example prompt: a housing company's yard from one outlet type

The result is the yard and common areas of a Finnish housing company in one station folder: 24 car heating outlets
from one outlet type and a JSON list (lead time from the outdoor temperature, cabin socket, one-off departures,
maximum on-time, load supervision with an overload interlock, monthly billing), an 18 kW feeder limit with rotation,
two snow melting zones on a slab model, eight lighting groups on an astronomical clock and a lux sensor, a garage
with CO / NO2 staged extract fans, a booked sauna and laundry with a drying room, and a site power budget with a
shedding ladder and a price signal. About 2600 components and 64 Program objects, generated as text and loaded into
a running station; everything runs against plant models in the same station with a model clock (date, time factor,
jumps). Three operator pages: a site plan, one outlet pop-up shared by all 24 places, a booking calendar.

The build followed the full prompt below: the parts by name (OUTLET, SNOWZONE, LIGHTGROUP, GARAGE, SAUNA and
LAUNDRY, SITE), the PLANT MODEL, the numbered TESTS and the STRETCH. The sources and the test scripts cite it as
"the full prompt, <heading>". The short prompt is what a user might type first; it leaves most of the numbers to the
agent.

Fits: `niagara-workbench-skill` as published with this example, Niagara 4.15.

## Short prompt

```text
In my Niagara station, build the yard of a housing company: 24 car heating outlets from one reusable outlet type
and a JSON list (lead time from the outdoor temperature, departure times per weekday, an 18 kW feeder limit with
rotation, billing per month), snow melting for the ramp and the entrance, yard and stair lighting on an
astronomical clock with a lux sensor, garage ventilation by CO and NO2, a booked sauna and laundry, and a site power
budget with a shedding ladder and a price signal. No I/O: use plant models with a time factor. Prove one outlet
first, then the rest. Operator pages: a site plan, one outlet pop-up, a booking calendar.
```

## Full prompt

```text
Build the yard and common areas of a housing company in my Niagara 4.15 station with the Niagara skill, generated
as text. The site: one building with stairs A, B, C, 24 outdoor parking places with car heating outlets in two rows
(P01..P12, P13..P24), a garage under the yard (two zones, a ramp from the street), a main entrance, a common sauna,
a laundry with a drying room, four EV-ready charging points, one site power budget. No I/O on the bench: every
input from the PLANT MODEL in the station, settable from a test script, and one model clock (date and time, a time
factor, jumps) that every timer uses. Numbers marked "rule of thumb" or "check" are for the builder to confirm.

STAGES, each verified before the next: S1 one OUTLET (TESTS 1-4), S2 24 outlets, group limit, billing (5-6), S3
snow melting, lighting, garage (7-11), S4 sauna and laundry booking (12-14), S5 site power budget and price
(15-16), S6 the PAGES; then the STRETCH.

OUTLET (one parking place) = one type, 24 copies from outlets.json (place, apartment, departure per weekday or
null, contactor, meter current / energy / none, cabin socket yes / no, row); adding a place = one entry plus a
regenerate. Lead time from the outdoor temperature as an editable curve (rule of thumb): >= +5 degC none (1 K
hysteresis), +5..0: 0.5 h, 0..-5: 0.5 -> 1 h, -5..-10: 1 h, -10..-20: 1 -> 2 h, below: 2 h. On at departure -
lead, off at departure + 15 min. Cabin socket (up to 1.5 kW) only the last 30 min and below 0 degC. One-off
"leaving at HH:MM" replaces that day's time once. Max on-time 3 h. On and under 0.3 A for 60 s: a "no load" note
and the place frees its share; over 12 A for 5 s: off, overload alarm, off until reset. Energy per place per month
(metered, or 230 V x I, or on-time x 0.6 kW marked estimated), 12 months, roll-over at 00:00 on the 1st. Feeder
limit 18 kW: closest departure first, the rest rotate in 10 min slices, at most 2 starts per 10 s.

SNOWZONE x 2 (ramp 60 m2 18 kW, entrance 20 m2 6 kW: about 300 W/m2, rule of thumb; output kind a parameter:
contactor steps, 0..100 % thyristor or a hydronic valve 0..100 %): melt when the slab is below +3 degC and the
moisture sensor says wet, off above +4 or after the after-run, 60 min after it went dry; off below -15 degC
outdoor, back above -14; optional idle hold (per zone, off by default) at -2 degC while outdoor is -15..+3 degC;
energy and on-hours; a ground or moisture sensor fault -> run on the outdoor temperature and the precipitation
input (on below +2 degC while snowing), alarm.

LIGHTGROUP x 8 from lights.json (Yard A, Yard B, Path, Facade, Garage entrance, Stair A, B, C): astronomical clock
in the controller from the date, latitude phi, longitude lambda (east +) and zone offset Z (h, with summer time):
N day of year; declination d = -23.44 deg x cos(360/365 x (N + 10)); B = 360/365 x (N - 81); equation of time
E = 9.87 sin 2B - 7.53 cos B - 1.5 sin B (min); noon = 12:00 + Z - lambda/15 h - E; cos w0 = (sin(-0.833 deg) -
sin phi sin d) / (cos phi cos d), clamped to -1..1 (polar day / night); sunrise / sunset = noon -/+ w0/15 h.
Check: 60.17 N, 24.94 E, UTC+2, 21 December -> sunrise 09:24, sunset 15:13 (+-5 min). On at sunset + 15 min, off
at sunrise - 15 min. Lux dark below 20 lx for 120 s, light above 40 lx for 300 s, the darker wins; below 5 lx for
2 h while the sun is above +10 deg -> lux fault (snow on it), clock alone, alarm. Yard groups 30 % 23:00-05:00;
stairs 100 % for 3 min on PIR or push button, else 10 % at night as orientation, off by day. Burn hours; lamp
fault: lit and the current below 70 % of the learned nominal (mean of the first 10 lit hours) for 60 s -> alarm.

GARAGE x 2 zones (2500 m2 x 2.5 m each, a CO and an NO2 sensor and an extract fan on a VFD per zone): stage by the
worst sensor, thresholds a rule of thumb (a real project takes them from its ventilation design): stage 1 (50 %,
2000 l/s) at CO >= 30 ppm or NO2 >= 0.5, stage 2 (100 %, 4000 l/s) at CO 50 / NO2 1.0, alarm at CO 75 / NO2 2.0
for 60 s; down a stage 20 % below the threshold, at least 10 min per stage; stage 1 for 20 min every hour 06-22; a
sensor fault (bad status, out of range) -> that zone stage 2 and an alarm. Entrance alarm lamp: flashing at an
alarm, steady on a fault.

SAUNA and LAUNDRY: one weekly booking table bookings.json, editable at runtime: sauna 1 h slots Mon-Sat
17:00-22:00, laundry 3 h slots 07-10, 10-13, 13-16, 16-19, 19-22, each slot an apartment or empty. Sauna heater
9 kW, 80 degC at the room sensor; start at the slot start - heat-up time (50 min, a parameter), contiguous slots
keep it on, off at the end of the last; a safety maximum of 6 h on (a design choice: a real heater follows its own
approval under EN 60335-2-53); a timed start only with the door closed (open at the start -> no start, note); room
above 100 degC or a sensor fault -> off, latched alarm, operator reset. Laundry: 2 washers, 1 tumble dryer, 1
drying cabinet on enable contactors and a door tag reader that gives the apartment id; enabled only after the
slot's apartment shows its tag in the slot; a running machine (> 0.5 A) may finish up to 60 min past the end.
Drying room: fan run-on 30 min after each slot; fan and 2 kW heater on above 50 %RH, off below 45 %RH, at most 4 h
after the slot. Energy per booking (sub-meters) per apartment.

SITE: the main meter's P_site, limit P_max 120 kW (a parameter); available for flexible loads = P_max - (P_site -
flexible loads now). Shed from the bottom: snow melting to 50 % (at most 30 min, never off while melting), outlets
in their lead window, sauna in a booked slot, drying heater, EV points 16 -> 6 A then paused; garage fans and
lighting never; a shed load stays off at least 5 min, restore one step per 30 s. The outlet feeder limit (OUTLET)
sits inside that. Four EV points, minimal: a plugged input and the set current 16 / 6 A / paused. A price 0 cheap /
1 normal / 2 expensive written from outside (the controller never fetches it), stale after 2 h -> normal; only
where service does not suffer: expensive blocks the idle hold, delays the drying heater, sets EV to 6 A; cheap
allows EV 16 A; outlets, melting while wet, the sauna and lighting ignore it.

PLANT MODEL, every input settable from the test script, one test clock and a time factor 1..600 for every timer:
- Weather: outdoor temperature, snowfall (mm/h water equivalent), precipitation type, cloud 0..1. Lux from the sun
  elevation h (sin h = sin phi sin d + cos phi cos d cos w, w the hour angle): E = (400 x 10^(h/2.7) for h < 0,
  else 400 + 120000 sin h) x (1 - 0.75 cloud); about 2 lx at -6 deg.
- Slab: c dTs/dt = P/A - U (Ts - Tout) - q_melt, U = 15 W/(m2 K), c = 81 kJ/(m2 K) (tau about 1.5 h). Snow grows
  with the snowfall; at Ts >= 0 the surplus melts it (334 kJ/kg, 1 mm = 1 kg/m2); the water film dries at 0.2 mm/h
  above +2 degC; moisture sensor = a layer > 0.
- Sauna: C dT/dt = P - UA (T - 20), UA = 75 W/K, C = 290 kJ/K (20 -> 80 degC in about 45 min at 9 kW); a door.
- Garage: dc/dt = G/V - (Q/V) c per zone; CO 5 g and NO2 0.2 g per car movement (cold start, rule of thumb);
  movements per hour and a direct ppm injection (1 ppm CO = 1.15 mg/m3, NO2 = 1.88 mg/m3).
- Loads: plugged per place, engine heater 0.55 kW, cabin heater 1.5 kW, I = P/230, no-load and overload
  injection; lighting currents and laundry currents.

TESTS, each with a stimulus, a pass condition and a time limit, pass / fail, results as files; every test restores
what it changed and reads it back. Over a slow link judge times on values the station latches (edge times,
delays), not on reads. One OUTLET (P01) first:
(1) departure 07:00 at +2, -7, -25 degC -> on at 06:30, 06:00, 05:00 (+-1 min), off 07:15; +6 degC: no heating.
(2) one-off 05:40 -> on at the right lead, the weekday time ignored once. (3) forced on -> off after 3 h +-1 min.
(4) no load -> note within 70 s, share freed; overload -> off within 6 s, alarm, off until reset (an interlock).
(5) group limit: all 24 plugged, departure 07:00, -25 degC, limit 18 kW -> outlet power never over the limit
longer than 10 s, at most 2 starts per 10 s, every place heated >= 60 min before 07:00, rotation log kept.
(6) billing: one simulated month -> per-place kWh within 2 % of the model's integral; the month roll-over.
(7) snow truth table per zone: cold+dry (-5, dry) off; cold+wet (-5, 2 mm/h for 1 h) on, surface clear within 2 h
of the snow stopping, after-run 60 min, off; warm+wet (+5, rain) off; very cold (-18, snow) off; each case held
30 min unless stated. (8) ground sensor fault -> fallback and alarm.
(9) lighting: 30 days in time warp at the check position -> on / off within 10 min of a reference sunset /
sunrise table plus the offsets; cloud 1 at noon in December (lux < 20) -> yard on; lux stuck dark -> fault after
2 h, clock alone; yard 30 % 23:00-05:00; stair hold 3 min; a lamp fault alarm.
(10) garage zone 1 CO 35 ppm -> stage 1 within 60 s, zone 2 untouched; 55 -> stage 2; 80 -> alarm and lamp; back
down with hysteresis and the minimum stage time. (11) NO2 sensor fault -> stage 2, alarm.
(12) sauna slot 18:00 -> on 17:10, >= 75 degC at 18:00, off 19:00 (+-1 min). (13) interlocks: the model forces
105 degC -> off within 5 s, latched; door open at the start -> no start.
(14) laundry: wrong tag -> no enable; right tag -> enable; a running washer finishes past the end, off by +60 min;
drying run-on and humidity stop; energy per booking within 2 %.
(15) budget: P_max lowered while everything demands -> shed EV, drying, sauna, outlets in that order, melting
kept >= 50 %, restore in reverse. (16) price: expensive blocks the idle hold, EV 6 A, outlets unchanged; stale ->
normal.

STRETCH, after S6: EV points with charging scheduling; a learned sauna heat-up (mean of the last 5 heat-ups 20 ->
75 degC, scaled for the start temperature); yard presence (a yard PIR brings 100 % for 5 min); humidity-controlled
drying.

PAGES: a site plan (the building with stairs A, B, C, sauna, laundry; two rows of 12 places, the ramp, the main
entrance, yard light posts, the garage with its two zones; places lit while heating with their time to departure
and a plug mark, snow marks while it snows, ramp and entrance by melting state, lamps on / dimmed / off, garage
zones by air quality with a fan turning only while it runs, the entrance alarm lamp; a weather card and a power
budget bar with a segment per holder, shed ones hatched), ONE outlet pop-up for all 24 places (departures per
weekday, one-off request, cabin, state, current, energy this month and last, notes, alarms), a booking calendar
for the sauna and the laundry with the live slot, the sauna's heat-up trend, machines and drying RH. Cards, large
values, simple drawn symbols, nothing overlapping or cut off. Two or three numbered styles side by side first.
```

## What the builder added by hand

- The model clock as a calendar (day of year, weekday, month, summer time) and the clock jump the tests use.
- Values latched in the station for the tests (contactor edge times, trip delays), because one read over a slow
  link took 2-8 s, minutes of model time at a time factor of 60.
- A start grace for every supervision and Program inputs that start on their operator value: an apply starts the
  Programs before their links arrive.
- A clock jump ends a running heating session (a test that jumped back a day found a session kept 21 h early).
- Where the full prompt could not be met as written: see the README's deviations (cloud at noon in December, the lux
  fault in December, the slab's water film).
