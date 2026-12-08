# Graphics (Px): operator pages

Niagara 4.15, proven in Workbench's Px Viewer unless marked. The generator is `scripts/npx.py` (read its head for
the XML); this page is about what makes a page good.

## The way in

```
python3 make_hmi.py                                              # your page on top of npx.py -> Plant.px, prints
                                                                 # the screen position of every button
scripts/station.sh put Plant.px px/Plant.px                      # file:^px/Plant.px (again after every change)
scripts/nia.sh web pxview /Plant Overview file:^px/Plant.px      # once; or nbog.PxView in the generated program
scripts/nia.sh show /Plant Overview                              # on the screen, then look: scripts/nia.sh shot
```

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
- **Pipes**: `pipe([(x, y), ...], colour, width)`; supply red, return blue, a warm return orange. Symbols sit
  centred on their pipes. Where two pipes cross without being joined, only one is shown cut: draw the pipe that
  stays whole last, with `cut='white'` (the colour behind). A joint is an end of one pipe on the other: no cut.
  Shared mains with branches to each consumer show the plant better than loose stubs per loop.
- **Nothing overlaps**: no text, value, button, bar or chart on another, no text on a pipe or a symbol. Leave
  4 px or more between them. `Page.write()` prints every overlap it can see on stderr (`npx:` lines, from
  `overlaps()`: text widths estimated from the characters, a live value counted as 7): fix them all before
  loading, then look at the screenshot anyway: shapes drawn with `line`/`polygon`/`rect` are not checked.
- Drawing order is document order: pipes first, symbols on top, texts last.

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
- A page that replaces the current one: `link(x, y, w, 'Trends', 'station:|slot:/Plant|view:Trends')`.

## Not proven

Tabs and includes, pictures of the station's own files, the page in a browser (Hx / HTML5 profile), an arrow
head element (draw it with `polygon`).
