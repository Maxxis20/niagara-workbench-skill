# Example prompt: district heating substation (DH-ex2)

The result is a district heating substation in one station folder: a domestic hot water loop and a heating loop,
each with a heat exchanger, a control valve and a pump, an outdoor temperature with range check, fallback and slow
filter, a heating curve with summer stop, temperature and pump alarms with a common alarm, a simple plant model that
closes both loops, an operator page with the two loops as a drawn schematic, and a trend pop-up per loop. Everything
is generated as text (kitControl blocks, control points, a Px page) and loaded into a running station; the response
tests run from a script.

Fits: `niagara-workbench-skill` as published with this example, Niagara 4.15. What was built and tested: [README.md](README.md).

## Short prompt

```text
Build a district heating substation in my Niagara station: a domestic hot water loop at 58 degC and a heating
loop on an outdoor compensation curve, each with exchanger, valve and pump, alarms, a plant model so it runs
without I/O, and an operator page with both loops drawn and a trend per loop. Test it and show me the numbers.
```

## Full prompt

```text
Build a district heating substation in my Niagara 4.15 station, in one folder (call it DH), as generated text
with the Niagara skill. No I/O yet: a plant model drives the inputs.

Outdoor temperature:
- range check -45..+50 degC; out of range = sensor fault, use a fallback of 0 degC
- a slow first-order filter of 900 s for the heating curve and the summer stop

Domestic hot water (TC1): exchanger, control valve TV1, circulation pump P1, supply temperature TE1.
- set value 58 degC, PI with a proportional band of 60 degC and an integral time of 15 s
- alarm when TE1 is below 50 or above 65 degC for 300 s
- a P1 trip is an alarm only; TV1 keeps controlling

Heating (TC2): exchanger, control valve TV2, pump P2, supply temperature TE2A.
- set value from a heating curve: 58 degC at -20, 41 degC at 0, 20 degC at +20 degC outdoor, limited to 18..70
- PI with a proportional band of 40 degC and an integral time of 60 s
- summer stop: filtered outdoor above 18 degC for 3600 s stops heating, below 16 degC starts it again at once
- the controller runs only while P2 runs and TE2A is plausible; a P2 trip closes TV2
- alarm when TE2A is below 8 or above 80 degC for 600 s

Alarms: sensor faults, the temperature alarms and both pump trips into one common alarm. Enable switches for both
loops. Every set value an operator would change as a writable point in a Set folder; delays and tuning may stay
block properties, but list where each one lives.

Plant model: simple, not calibrated. TE1 falls with hot water tapping (0..12 as a test input) and rises with TV1;
TE2A follows TV2 with a lag of about 30 s and drops to room level when P2 stops. Test inputs for outdoor
temperature, tapping and a trip of each pump.

Operator page: white cards, the two loops as a schematic with the district heating mains on the left and the house
side on the right, large live values, the alarms as lamps with their names, buttons for the plant model (trip and
reset each pump, tapping 0 / 6 / 12, outdoor +1 / -1). A trend button per loop that opens a pop-up: TE1, its set
value and TV1; TE2A, its set value, TV2 and the outdoor temperature. Histories every 5 s.

Tests, as a script with pass / fail per check:
1. settled at -5 degC outdoor: TE1 at 58, heating set value about 45, no alarm
2. P2 trip: common alarm, TV2 to 0 %, TE2A falls; reset clears it
3. P1 trip: common alarm, TV1 keeps controlling
4. tapping 0 -> 6: TE1 drops, TV1 opens, TE1 back at 58
5. outdoor -5 -> -15 (shorten the filter for the test, then restore it): heating set value 53.75, TE2A follows
Report the numbers as tables, and what was not tested.
```

## What the prompt alone did not produce

- The page style. The operator chose it from six variants of the same page shown side by side; the choice was
  the simple drawn symbols. Ask for the style you want, or ask to see variants.
- The hot water exchanger's house side. It has three connections: hot water out at the top, the circulation
  return with P1 in at mid-height, cold water in at the bottom. This was added on request.
- The PID dead band of 0.5 degC of the longer description of this plant was not built: the kitControl LoopPoint has
  none.
- Sensor supervision on status. The first build checked the sensors' ranges only. A second reader of the
  generators found that a dead sensor link read a healthy 0.0, that not-a-number passed the range checks, that
  set values and the tapping input had no limits, and that four of five tests did not check what they named; all
  fourteen findings were repaired with a test each (README.md, "Second reading"). Ask for it in the prompt:
  "every sensor fault by status and by value, test both; limits on every set value".
- Bad numbers. Asked for after the first repairs: not-a-number, infinity and 1e300 written into every numeric
  setting (set values, block properties) and into the output of the blocks, one at a time; nothing may stop, spread
  or stick. Four faults were found and repaired (README.md, "Bad numbers" and "Block memory"): not-a-number passed
  the set values' limits; 1e300 in a controller's minimum output reached the valve; infinity in the outdoor filter
  stayed in it for good; a not-a-number written into the heating curve's output stayed while the outdoor value
  stood still. Ask for it in the prompt: "bad numbers into every setting and block output, test each".
- Not checked in this example: the temperature alarms after their delays, the summer stop after 3600 s, a whole
  station restart (only the settle step after an apply), the page in a browser.

## What you need

- A Niagara 4.15 station and Workbench (installed and licensed; licence decisions stay with you).
- The skill `niagara-workbench-skill` installed in your agent, with access to the station as its README describes.
- No I/O or controller hardware: the plant model stands in for it.
