# Graphics (Px): operator pages

Niagara 4.15, proven in Workbench's Px Viewer unless marked. The generator is `scripts/npx.py` (read its head for
the XML); this page is about what makes a page good.

## The way in

```
python3 make_hmi.py                                              # your page on top of npx.py -> Plant.px, prints
                                                                 # the screen position of every button
scripts/station.sh put Plant.px px/Plant.px                      # file:^px/Plant.px (again after every change)
scripts/nia.sh web pxview /Plant Overview file:^px/Plant.px      # once; or nbog.PxView in the generated program
                                                                 # a view name must differ from every child's name
scripts/nia.sh show /Plant Overview                              # on the screen, then look: scripts/nia.sh shot
```

After an `apply --replace` of the folder a view sits on, a Workbench that still shows that view says "Cannot
display page: Target object has been removed" (the folder is a new object): `show` any other component once, then
the view again (**proven** 4.15).

A page is a view of one folder; its ords are relative to that folder (`slot:TC1/TE1`, a boolean block's output as
`slot:TC1/Alarm/out`). Canvas up to about 1000 x 820 fits the viewer of a maximised Workbench on a 1400x1050
screen without scrolling; the viewer centres a smaller canvas (`Page.origin()`).

## Layout that reads well

- **Cards**: `card(x, y, w, h, title)` for each group (the process schematic, the alarms, the operator's
  controls) on a light grey page; one bold title per page.
- **Values**: the two or three values the operator looks for (the controlled temperatures) large (size 24 to 26)
  and in one colour, their set values smaller beside them; everything else size 11 to 13. `value()` with
  `bg=None` puts the number on the card without a box.
- **Alarms by name**: one `lamp()` with a `label()` per alarm, grey when quiet, red when active; the common
  alarm in bold. States as words with `state()` ('TRIPPED' red / 'ok' green).
- **Buttons** in rows: what it is, its live value, then the buttons (`step` for -5 / +5, `button` for Trip /
  Reset). `Page.positions()` gives every button's place on the screen for `vm.sh gui 'click x y'`.
- **Coils** in counter-flow: the supply water enters on the side where the air leaves, the return leaves on the
  air-entering side; the control valve sits on the return. A heating coil with its own pump: pump on the supply into
  the coil, a bypass with a check valve from the coil return (ahead of the valve) to the supply ahead of the pump.
  Lay the circuit out so no pipe crosses another (supply on one line, return on the other): better than a cut.
- **Pipes**: `pipe([(x, y), ...], colour, width)`; supply red, return blue, a warm return orange. Symbols sit
  centred on their pipes. Where two pipes cross without being joined, only one is shown cut: draw the pipe that
  stays whole last, with `cut='white'` (the colour behind). A joint is an end of one pipe on the other: no cut.
  Shared mains with branches to each consumer show the plant better than loose stubs per loop.
- **Nothing overlaps**: no text, value, button, bar or chart on another, no text on a pipe or a symbol. Leave
  4 px or more between them. `Page.write()` prints every overlap it can see on stderr (`npx:` lines, from
  `overlaps()`: text widths estimated from the characters, a live value counted as 7): fix them all before
  loading, then look at the screenshot anyway: shapes drawn with `line`/`polygon`/`rect` are not checked.
- **Nothing cut off**: a text or value longer or taller than its box is clipped by the widget, a button text too
  long for the button too; an element over the canvas edge or over the edge of its card is cut or looks it.
  `overlaps()` reports these as `cut off:` lines (from the estimated text width): widen the box, shorten the
  text, or move it inside its card. On the screenshot: every text whole, no last letter missing.
- Drawing order is document order: pipes first, symbols on top, texts last.
- **Ducts**: a filled `rect` band per duct, the components inside it as shapes, values above or below it.
  `overlaps()` does not check rects: keep texts off the bands and look at the screenshot.
- **A selector** (off / manual / auto): three buttons `set 0|1|2` on one numeric writable, a `lamp()` beside each
  bound to an `Equal` block: which one is active reads at a glance, no enum point needed.

## Buttons in a browser (**proven** 4.15, headless Chrome on the station's Hx pages)

- An `ActionBinding` whose argument is written as a text attribute (`actionArg="true"`, `actionArg="6"`) works in
  Workbench and **does nothing in a browser**. What the user sees there: the click makes the whole page reload (it
  goes blank for a moment and comes back as it was), the value stays as it was, no message. Behind it: the page posts
  the mouse press, the station answers `window.location.reload(true);`, no action is invoked (nothing in
  `nweb.py audit`). Same for any argument, ord form, target media, a scaled or a plain page.
- Written **typed**, as a child of the binding, it acts in both: `<ActionBinding ord="slot:Pt/set"
  widgetEvent="actionPerformed"><Boolean name="actionArg" value="true"/></ActionBinding>` (`<Double ...
  value="6.0"/>` for a number, `<String .../>` for a text). `npx.button()` writes it so since 2026-12-26; pages
  generated before carry the text form: generate them again.
- An `ActionBinding` without an argument (`fire`) opens a confirm dialog in the browser; it acts after its Ok.
  `step()` (`IncrementSetPointBinding`) acts at once in both.
- Test a page's buttons in a real browser, never only in Workbench: `scripts/npxclick.py PAGE.px BASE VIEW_ORD` clicks
  every action and step button of the page in headless Chrome (`scripts/nclick.mjs`: Node 22, the DevTools protocol,
  no packages; it logs in through the station's own pages), reads the station's audit after each click (the action
  invoked, with the button's value) and writes the old value back. Every click is a real write: a plant that may take it.

## Symbols: drawn, or from a library

Drawn (`pump`, `valve`, `rect` + `line` for a plate exchanger): any size, any colour, a pump filled green or red
by its state. **The default**: simple drawn symbols read best and look the same on every page; the page that was
chosen from six variants on the bench is cards + large values + drawn symbols. Take library pictures only when
the user asks for them.

Library pictures (`picture`, `symbol`): folders of pictures inside modules, ord `module://<module>/<path>`. Names
and natural sizes are in the module's palette (`module.palette` inside its `-wb.jar`, a BOG: `nbog.py parse`).

| Module | What | Note |
|---|---|---|
| `kitPxHvac` | GIF: pumps, valves, plate and shell exchangers, coils, fans, ducts, pipe pieces | pumps and fans are **animated** while their boolean is true (`...True.gif` / `...False.gif`); small (pump 41x25): use `scale='fitRatio'` at 2x |
| `kitPxGraphics` | larger 3D PNG / animated `_On.gif` of the same families | other art than kitPxHvac: do not mix |
| `kitPxN4svg` | SVG of the same families, boilers, chillers, tanks, sensors, flow arrows | scales cleanly, no animation seen, state barely visible: add a lamp |
| `kitPxBuilding` | pumps with four pictures (running, idle, alarm, actuated), plate exchanger, meters | seen rendered; not built into a page |
| `DINsymbol` | line symbols in the style of a DIN schematic (pump, 2-way valve with motor, heat exchanger, sensor), transparent or white | where installed (a vendor's kit); seen rendered |

- A picture at its natural size: `picture(x, y, w, h, image)`; scaled into the box: `scale='fitRatio'`.
- Two pictures switched by a boolean (a pump): `symbol(x, y, w, h, 'slot:Plant/P1_ON/out', true_image,
  false_image, scale=)`. An animated GIF plays as long as it is shown: the running picture turns, the stopped one
  stands. Add a small `lamp()` beside a symbol whose two states look alike.
- Lay the pipes to the symbol's connection points, not to its box. Measured for kitPxHvac, as fractions of the
  box: pump 41x25: stubs at 0.31 (left) and 0.69 (right) of the height; `valves/globeValve2Way.gif` 25x50: pipe
  axis at 0.615 of the height; `equipment/heatExchangerPF.gif` 60x80: top nozzles at x 0.223 and 0.622, standing
  up; bottom nozzles on the axis 0.854 of the height, pointing sideways. For another symbol: put it on a test
  page at 4x, take a screenshot, read the points off.
- A valve cannot show its opening by itself: the number beside it (`value`), a `bar` if there is room.

## Motion: animated drawn symbols (**proven** 4.15 Px Viewer, an AHU page)

Fans that turn, air and water marks that run along ducts and pipes, lamps that blink: own animated GIFs in the
page's drawn style, swapped by a boolean. Two screenshots a second apart differ exactly in the animated areas.

- **How**: draw every frame with PIL at the size it is shown, save an animated GIF (`save_all`, `append_images`,
  `duration`, `loop=0`), `station.sh put x.gif px/<plant>/x.gif` (the put makes the sub-folder; one call per
  file: under zsh `for f in $(...)` passes all names as one argument and fails quietly, use `... | while read f`;
  about 1 put in 18 loses its answer although the file arrived: retry when the `file:^...` line is missing), and show it with `symbol(x, y, w, h, '<bool>/out', 'file:^px/<plant>/x.gif',
  'file:^px/<plant>/x_off.gif', scale='none')`: animated while true, a still one-frame GIF while false.
  `scale='none'` gives a `Picture`, which `overlaps()` does not count, so a strip may lie under symbols and
  values: draw it right after its duct or pipe, before the symbols on it.
- **What worked**: a fan as a disk with a three-blade impeller, 8 frames of 15 degrees (one blade pitch: a seamless
  loop), 90 ms. Air marks: two staggered rows of short dashes on a transparent strip, one strip per duct section
  and colour, moved 3 px a frame over a 24 px period (8 frames, 100 ms). Water marks the same on a strip as wide as
  the pipe, one per straight piece (16 px period), running while the pump runs. Blink: 10 frames of 100 ms, 5 red
  then 5 grey (a lamp; a bar under a white text for the common alarm).
- Only a boolean `out` switches it (binding `IBooleanToSimple`, `image`): for a numeric condition add a compare
  block (`TV2_Open` = TV2 > 1 %).

| Trap | Fix |
|---|---|
| Frames pile up on each other | GIF has one transparent index, no alpha: quantize all frames to one shared palette, pass that index as `transparency`, and `disposal=2` |
| Ragged edge on a round shape | no antialias against transparency: draw the full disk (supersampled), make only the corners transparent |
| Jump in the motion | loop on a whole period: shift x frames = the period |
| A 2-frame GIF of 500 ms frames does not blink (always shows the last frame) | 10 frames of 100 ms |
| 5 red + 5 grey frames still come out as 2 frames | PIL merges identical frames: make each differ by one pixel that survives quantizing (one pixel at 80 % brightness, moving) |

Not tried: a turn rate or rotation by a value (one GIF per speed band would do), colours per season.

## Trends

- A point records when it has a history extension (any `control:NumericPoint`, also a kitControl block such
  as a `Minimum` or a `LoopPoint`: they are numeric points; `nweb.py type` shows the chain): `point.add(nbog.NumericIntervalHistoryExt('Trend',
  interval_s=5))` in the generated program (`BooleanCovHistoryExt` for a boolean). The history is named after the
  point; 500 records by default, the oldest dropped.
- Read it as data: `nweb.py ord 'station:|history:^<PointName>|bql:select timestamp, value, status|view:file:ITableToCsv'`.
- A chart on a page: `chart(x, y, w, h, 'slot:TC1/TE1', title)` for one point (its history, continued live), or
  several series from a chart file: `npx.chart_file('Plant.chart', [('station:|slot:/Plant/TC1/TE1', '#1f5fd0'),
  ...])`, `station.sh put Plant.chart charts/Plant.chart`, `chart(.., 'file:^charts/Plant.chart')`. The chart
  brings its own tool bar (time range, zoom, export). A chart wants room: about 950 x 330 for a readable one, so
  give trends a page of their own. The value axis scales itself and may stop just under the largest value.
- Trends during a test: a small trend page per loop (about 520 x 330), opened as a **pop-up window** over the
  page by `popup(x, y, w, 'Trend', 'station:|slot:/Plant|view:TrendTC1', size=(584, 428), position=(376, 540))`:
  the operator page stays live beside it. Make the pop-up page with `Page(w, h, fit=True)`: no scroll pane, the
  canvas scales to the window, so no scroll bars. Window `size` = page + about 64 x 98 (frame, title bar);
  `position` is on the screen: put each loop's trend over the other loop. Close it with its window's x (top
  right of the window).
- **A pop-up's `position` is in screen pixels of the Workbench machine**: a value taken for a larger screen
  (1300 on a 1400 wide one) opens the window almost off the screen. Keep position + size inside the real screen
  (`vm.sh shot` shows its size); a window that did open outside is dragged back by its title bar
  (`vm.sh gui 'drag x1 y1 x2 y2'`), then closed with its x. Put a faceplate over the cards of the page, not over
  the schematic it belongs to.
- **Faceplates**: one page per unit type, opened from the unit's name on the schematic
  (`popup(.., 'station:|slot:/Plant/P11|view:Faceplate')`); a generator check that every ord of the faceplate
  exists on EVERY instance keeps a slot one unit lacks from showing as an error box (**proven**: 448 ords, 7
  units). Trends as their own pop-up page with two or three charts: a 452 x 330 chart shows its date line whole.
- **One pop-up page for every copy of a template**: relative ords only (`slot:IO/T`, a chart on `slot:IO/T`
  too), each copy its own `PxView` to the same file (`nbog.PxView('Room', 'file:^px/floor/Room.px')` in the
  generated room), opened by `popup(.., 'station:|slot:/Floor1/CR103|view:Room')`: the page shows the room it is
  opened on (**proven**, three rooms). A `StringConst` `Name` per copy gives the title. The pop-up window shows
  Workbench's view frame inside its own (a second frame left and top): seen, not removable from the page.
- **A floor plan**: rooms as rects from the JSON file. Three colours from two booleans: two rects on top of each
  other, the upper one's false brush `null` (see-through): blue / green from `Too_Cold` below, orange / null from
  `Too_Warm` above. An outline rect (`fill="null"`) whose `stroke` follows a boolean (`IBooleanToSimple
  name="stroke"`) marks an occupied room (**proven**).
- A narrow chart (about 314 x 280, one point, legend hidden) cuts its own date line by a few pixels; a 596 x 322
  chart showed it whole (seen, not resolved). The value axis scales to everything stored: one test spike of -40
  flattens the real curve to a line. Before a screenshot delete the history (`blocks.md`, "Reading and testing")
  and let it record for ten minutes.
- **Words on a tile**: every status word in its own widget and place (mode word, FORCED beside it, ALARM, ROGUE
  beside it, one row for what holds a valve). One text chosen by a chain of switches hides every cause but the
  first; a sensor fault was once shown as INTERLOCK that way. `Page.write()`'s overlap check tells when a
  new word does not fit.
- Screenshots of a blinking GIF: two shots exactly one period apart land in the same phase; take three or four
  at uneven intervals.
- A page that replaces the current one: `link(x, y, w, 'Trends', 'station:|slot:/Plant|view:Trends')`.

## A faceplate on a Program (**proven** 4.15)

Bind straight to the Program's slots: `value(x, y, 'slot:Tuner', fmt='%kp.value%')`, `state(.., 'slot:Tuner/marker', ..)`,
`bar(.., 'slot:Tuner/progress')`. No mirror points. A literal `%` inside the format breaks the label: let the Program
write whole texts (`"0.0 .. 100.0 %"`). One shared pop-up with ords relative to the folder it is a view of; buttons
set a command point the Program reads and sets back to 0 (`examples/pidtune/make_popup.py`).

## Not proven

Tabs and includes, the page in a browser beyond the buttons above and Chrome (other browsers, the HTML5 profile), an arrow
head element (draw it with `polygon`).

## Hiding a widget by a boolean

**proven** (4.15 Px Viewer, 2026-12-09): a second binding on any widget, `ValueBinding` on a boolean with
`npx.Page.bool_to('visible', 'Boolean', 'false', 'true')`, hides the widget while the boolean is true. Use: a
sensor value that is replaced by the word "fault" while its fault flag is on (two labels in the same place, the
number hidden by the flag, the word a `state(.., 'fault', '')`), so a page never shows a plausible-looking wrong
number. `kitControl:StatusNumericToStatusString` cannot build such a text (it truncates).
