# Example prompt: a PID auto-tuner for Niagara loops

Tried with the Niagara skill as of 2026-12-23 (Niagara 4.15, station on the Workbench machine).

## Short

> Build me a PID auto-tuner for my Niagara station: one reusable component I can copy next to any LoopPoint and
> bind to it. It should run a relay test, propose PI values (calm and fast rules), and only write them when I press
> Apply, with Undo. Put it behind a small settings button beside each controller on the plant page, as one shared
> pop-up with the values on the left and a trend of the test on the right. Prove it on two simulated loops first.

## Full

> I want an auto-tuner per control loop on my Niagara 4 station, built from generated files, not by hand.
>
> - The tuner is ONE reusable unit (a Program object is fine) that I copy per loop and bind to that loop's
>   kitControl LoopPoint and the output point it drives. It must not change anything inside the loop: it may
>   drive the output while it tests, and it writes the gain and integral only when the operator applies.
> - Method: relay test (Astrom-Hagglund). Output steps +-10 % around the mean output, hysteresis 0.5 % of the PV
>   span (or 3 x the measured noise), 30 s steady before the first step, discard the first cycle, then three
>   cycles in a row within 10 %. Ku = 4 d / (pi sqrt(a^2 - h^2)), Tu = the period. Proposal by calm PI
>   (Tyreus-Luyben, default), fast PI (Ziegler-Nichols) or PID. Clamp Kp 0.1..20, Ti 5..3600 s.
> - Guards: PV more than 10 % of span from the set value, no oscillation within the time limit, PV bad, the
>   operator switching to manual (an override on the output), the output interlocked, cycles not repeatable, a
>   swing no wider than the hysteresis: abort with the reason in words, output back at its mean value, tuning
>   untouched. Refuse a start when the output is too close to its limit, and refuse to tune two loops of the same
>   plant at once.
> - Units: the LoopPoint's gain is per engineering unit and its integral is in repeats per minute: convert, and
>   show one worked number in the README.
> - Prove it on two first-order-plus-dead-time model loops (K 1, tau 60 s, L 10 s; K 2, tau 20 s, L 5 s), with a
>   scripted pass / fail test per requirement (relay result ranges, no jump at start and end, set value step after
>   Apply: overshoot <= 5 % calm, <= 25 % fast, every guard), result files naming the bench and the commit.
> - Then bind one copy to each of the two loops of my district heating example (hot water and heating) without
>   changing its logic; if its plant model has no dead time, record that run honestly and add a sensor delay in the
>   copy's wiring (3 s / 10 s) for the real proposals.
> - HMI: a small "i" button beside every controller on the plant page opens ONE shared pop-up (relative ords):
>   left the PV, set value, output, mode, Kp / Ti / Td with -/+ buttons; below that Start, Abort, the step with
>   its condition and time, cycle n of 3, a progress bar, Ku / Tu / a, the rule, present and proposed values side
>   by side with the change in %, Apply and Undo; right the trend of the test (PV minus set value, output). A TUNE
>   marker on the plant page while a loop is being tuned.

## The district heating part

The full prompt's district heating step was run on the district heating example of this repository,
[`examples/dh-ex2`](../dh-ex2/README.md). `station/DHT.bog`, its pages and charts ship as generated; the generators
(`dh/gen_dh.py`, `dh/make_hmi_tune.py`) run that example's own generators, and the tests T13a, T13 and T14
(`tests_dh.py`) run on the copy. With your own plant, the step reads: bind one copy to each loop of your plant.

## What the builder added by hand

Nothing on the station was clicked except opening Workbench and taking screenshots. Decided during the build
(the prompt alone did not say it): where a LoopPoint without tracking takes over after the test (at the PV's
set value crossing), and a recorder Program per test loop for timing checks.
