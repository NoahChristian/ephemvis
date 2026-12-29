# ephemvis

[![CI](https://github.com/NoahChristian/ephemvis/actions/workflows/ci.yml/badge.svg)](https://github.com/NoahChristian/ephemvis/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/ephemvis.svg)](https://pypi.org/project/ephemvis/)
[![Python](https://img.shields.io/pypi/pyversions/ephemvis.svg)](https://pypi.org/project/ephemvis/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/NoahChristian/ephemvis/blob/main/LICENSE)

Themeable **SVG rendering** for astrological chart data — the display layer that
pairs with [openephem](https://github.com/NoahChristian/openephem) (the calculation
core). ephemvis turns a chart dict into self-contained Scalable Vector Graphics (SVG):
chart wheels and bi-wheels, transit wheels, aspect and synastry grids, profection
wheels, time-lord timelines, and Vedic squares.

The split is deliberate: **openephem computes, ephemvis draws.** The math core
stays small and auditable; the visuals can be forked and restyled freely without
touching (or destabilizing) the calculations.

## Install

```bash
pip install ephemvis              # pure renderer, zero runtime dependencies
pip install "ephemvis[compute]"   # also installs openephem, with place and time zone lookup
```

## Use

```python
from openephem import resolve, assemble          # needs ephemvis[compute]
from ephemvis import render_svg, render_aspect_grid_svg

chart = assemble(resolve(date=(1990, 5, 15), time=(14, 30),
                         place="New York, NY"))
open("wheel.svg", "w", encoding="utf-8").write(render_svg(chart, theme="prism"))
open("grid.svg",  "w", encoding="utf-8").write(render_aspect_grid_svg(chart, theme="prism"))
```

The first run downloads `de440.bsp`, the planetary data from NASA's Jet Propulsion Laboratory
(about 120 MB), into the current folder. Looking up a place by name also needs a network
connection; to avoid that, pass `lat=`, `lon=` and `tz=` instead of `place=`.

`render_svg` and `render_aspect_grid_svg` accept any dict with the openephem
`ChartResult` shape (`angles`, `cusps`, `bodies`, `aspects`), so **any engine that
emits that shape can be rendered** — ephemvis has no dependency on how the chart
was computed.

The time-lord and Vedic charts below need more than the basic chart. Ask openephem for the
blocks you want; the examples in those sections use these two charts:

```python
moment = resolve(date=(1990, 5, 15), time=(14, 30), place="New York, NY")
as_of  = (2026, 6, 3)
chart  = assemble(moment, profection_as_of=as_of, firdaria_as_of=as_of,
                  releasing_as_of=as_of, decennials_as_of=as_of)
vedic  = assemble(moment, zodiac="sidereal", profection_as_of=as_of, vimshottari_as_of=as_of)
```

## Profections

Two ways to show profections, both from a chart dict carrying a `profections` block
(openephem's `assemble(..., profection_age=)` or `profection_as_of=` adds one):

**A dedicated wheel** — `render_profection_wheel_svg(chart, theme=…)` draws the
whole-sign profection wheel: twelve house wedges
(ASC..12th) with the natal planets in their houses, the signs on the rim, and
concentric **age rings** (each house lists the ages that profect there — 0,12,24… in
the 1st, 1,13,25… in the 2nd, …). The profected house + sign are highlighted for the
chart's age, and the age cells are a **heatmap** keyed to age along the theme's ramp
(a thermal map of life in `infrared`, black-light in `ultraviolet`). Options:

```python
from ephemvis import render_profection_wheel_svg
svg = render_profection_wheel_svg(chart, theme="infrared", max_age=83,
                                  title="Annual Profections", planets="classical")
```

`max_age` sets the final year (the outer ring is always completed: 83 → seven rings
0–83, 84 → eight rings 0–95). `planets` is `"classical"` (default), `"all"`, or a
list of body names. `title` sets the top-left heading. Each sign's outer-ring arc is
tinted with its **Lord of the Year** (domicile-ruler) color, with two stacked legends
below (the lord colors, then the age gradient).

Pass **`layout="spiral"`** to unroll the age rings into one continuous expanding coil
(birth at the center, one 12-year turn per loop). Because profections are exactly
12-periodic, each sign holds the same angle on every turn, so the recurrence reads as
aligned radial wedges. `layout="annulus"` (concentric rings) is the default.

**An overlay on the natal wheel** — `render_svg` also marks the profection on the
ordinary chart in the theme accent: a filled **band** on the annual profected sign and
a ring tagged **TL** on the **Lord of the Year** glyph, each with a hover tooltip. A
bottom-left **key** names the annual lord and rising sign (`Lord: Mars · Aries rising`)
and, when the chart carries an as-of date, tags each part of that date with the sign it
profects to (`June ♊ · 3rd ♐ · 2030 ♒` — month → Lord of the Month's sign, day →
Lord of the Day's, year → the annual sign). Pass `show_profection=False` to suppress it.
All whole-sign, counted from the Ascendant.

## Firdaria

`render_firdaria_svg(chart, theme=…)` draws the Persian firdaria time-lords as a
horizontal **timeline** (they're a temporal sequence, not a wheel): a top row of major
planetary periods and a bottom row of their sub-periods, each segment colored and
glyphed by its ruling planet, with the current major/sub outlined and a marker at the
current age. Needs a `firdaria` block (openephem's `assemble(..., firdaria_as_of=)`).

```python
from ephemvis import render_firdaria_svg
svg = render_firdaria_svg(chart, theme="dark", max_age=84, title="Firdaria")
```

`max_age` is the right edge (years). A companion table is trivially built from the same
`firdaria` block. Planet identity is carried by the glyph (nine categories can't all be
maximally distinct); color is a supporting cue.

**Chart style** — `render_firdaria_svg(chart, style="chart")` projects the sequence onto
the profection wheel instead (band = major lord, glyph = sub lord; the two nodes carried
through), sharing the natal core with every other chart. Add `layout="spiral"` for the
coil. Needs a `profections` block alongside the `firdaria` one.

## Zodiacal Releasing

`render_zodiacal_releasing_svg(chart, theme=…)` draws Valens' zodiacal releasing as a
horizontal **timeline** of nested periods: a top row of level-1 (L1) periods and a bottom
row of their level-2 (L2) sub-periods. Each band is colored by the **element** of its
sign (Fire/Earth/Air/Water — four categories separate cleanly for color-vision
deficiency) and carries the sign's glyph as the primary identifier. Peak periods (angular
from the Lot of Fortune) get an ink accent bar; a Loosing-of-the-Bond jump is marked where
it occurs; the current L1 period is outlined with a marker at the current age. Needs a
`zodiacal_releasing` block (openephem's `assemble(..., releasing_as_of=)`).

```python
from ephemvis import render_zodiacal_releasing_svg
svg = render_zodiacal_releasing_svg(chart, theme="dark", max_age=84,
                                    title="Zodiacal Releasing")
```

`max_age` is the right edge (years). The Lot released (Fortune by default, or any of the
seven Hermetic Lots) and the active L1→L4 path are named in the subtitle; a companion
table is trivially built from the same block.

**Chart style** — `render_zodiacal_releasing_svg(chart, style="chart")` projects releasing
onto the profection wheel, each cell colored by its L1 sign's element and glyphed by its
L2 sign (the angularity / peak / loosing-of-the-bond markers stay on the timeline). Add
`layout="spiral"` for the coil. Needs a `profections` block alongside the
`zodiacal_releasing` one.

## Decennials

`render_decennials_svg(chart, theme=…)` draws Valens' decennial time-lords as a horizontal
**timeline**: a top row of the general decennial periods (each a fixed 10 years 9 months)
and a bottom row of their planetary sub-periods (unequal — each planet's minor years as
months), colored and glyphed by ruling planet, with the current general/sub lord outlined
and a marker at the current age. Needs a `decennials` block (openephem's `assemble(...,
decennials_as_of=)`).

```python
from ephemvis import render_decennials_svg
svg = render_decennials_svg(chart, theme="dark", max_age=76, title="Decennials")
```

`max_age` is the right edge (years; a full cycle is ~75¼). The starting planet is named in
the subtitle; a companion table is trivially built from the same block. Planet identity is
carried by the glyph; color is a supporting cue.

**Chart style** — `render_decennials_svg(chart, style="chart")` rolls the decennial Gantt
onto the profection wheel (band = major lord, glyph = sub lord, radial ticks at the real
sub-period boundaries, or `sub_style="gradient"` for sub-lord color slices). Add
`layout="spiral"` for the coil. Needs a `profections` block alongside the `decennials` one.

## Jyotiṣa (Vedic) charts

`render_vedic_square_svg(chart, style=…)` draws the classical **rāśi square** in three
regional styles — `"south"` (South Indian fixed-sign grid), `"north"` (North Indian
fixed-house diamond), and `"east"` (East Indian / Bengali fixed-house). Grahas are placed by
their sidereal rāśi (Rāhu/Ketu included), the Lagna is marked, and each house scales its
contents so a dense stellium stays inside its cell. Needs a **sidereal** chart
(`assemble(..., zodiac="sidereal")`). The same function renders any **vārga** (divisional)
chart: pass it the result of `varga_chart(vedic, 9)`, from `openephem.varga`.

```python
from ephemvis import render_vedic_square_svg
svg = render_vedic_square_svg(vedic, style="south", theme="meadow", title="Rāśi")
```

`render_vimshottari_svg(chart, style=…, layout=…)` draws the **Vimśottarī daśā** — either a
horizontal **timeline** (Mahādaśā over Antardaśā, the balance at birth, an as-of marker) or,
with `style="chart"`, projected onto the shared wheel core (band = Mahādaśā, glyph =
Antardaśā) as concentric rings (`layout="annulus"`) or an expanding coil (`layout="spiral"`).
The seven classical lords share the firdaria/decennials theme colors; Rāhu/Ketu carry their
own. Needs a `vimshottari` block (openephem's `assemble(..., vimshottari_as_of=)`), and
`style="chart"` needs a `profections` block alongside it.

```python
from ephemvis import render_vimshottari_svg
svg = render_vimshottari_svg(vedic, style="chart", layout="spiral", theme="meadow")
```

## Bi-wheel & synastry

`render_biwheel_svg(inner, outer, …)` draws a **double wheel** — two charts on one
wheel, for comparing any pair: natal + transit, two transits, synastry
(compatibility), natal + solar/lunar return, natal + progressed. The **inner** chart
(the radix) owns the zodiac ring, the house cusps and the orientation; the **outer**
chart's planets are placed against that same ring on their own band. Between the two
planet bands sits a shared divider ring — every planet's short true-position tick
points to it — and the bands sit symmetric about it. Both rings carry the full readout
(glyph · degree · sign · minute) in the same order. The outer chart may be an untimed
transit (no houses of its own); only the inner chart needs a house framework.

Three aspect layers cross the hub, each switchable: **cross-aspects** (inner × outer,
bold, on by default) plus each chart's own internal aspects (faint, off by default).
Cross-aspects are computed upstream — openephem's `cross_aspects()` returns the list:

```python
from openephem import resolve, assemble, cross_aspects   # needs ephemvis[compute]
from ephemvis import render_biwheel_svg, render_synastry_grid_svg

natal   = assemble(resolve(date=(1990, 5, 15), time=(14, 30), place="New York, NY"))
transit = assemble(resolve(date=(2026, 9, 15), time=(12, 0),  place="New York, NY"))
cross   = cross_aspects(natal, transit)                  # flat 5° orb by default, adjustable

wheel = render_biwheel_svg(natal, transit, cross_aspects=cross,
                           labels=("Natal", "Transit"), theme="prism")
grid  = render_synastry_grid_svg(natal, transit, cross, labels=("Natal", "Transit"))
```

`labels` names the two charts (hover text, and a small legend when `key=True`); toggle
the intra-chart layers with `show_inner_aspects` / `show_outer_aspects`, or the cross
layer with `show_cross_aspects`. The renderer only draws — pass any two chart dicts and
a cross-aspect list, from any engine that emits the shape.

`render_synastry_grid_svg(inner, outer, cross, …)` is the companion **synastry grid**:
a rectangular matrix with the inner chart's bodies down the left and the outer chart's
across the top, each cell showing the cross-aspect between its row and column, colored
by nature — two folded aspectarians, its gradient falling inward from both corners.

## Transit wheel

`render_transit_wheel_svg(transits, …)` shows how far each planet moves over a year, a month, a week
or any other range of dates. Each planet is a colored band with dots where it starts, ends and
turns retrograde (℞) or direct (D); the darker stretches are retrograde. Eclipses sit outside the
zodiac ring. openephem's `transit_arcs()` does the calculating:

```python
from datetime import date
from openephem import resolve, assemble
from openephem.transits import transit_arcs, year, month, week
from ephemvis import render_transit_wheel_svg

t = transit_arcs(*year(2027), tz="America/New_York")  # or month(2027, 3), week(date(2027, 2, 8))
generic = render_transit_wheel_svg(t, rising="Leo")  # house 1 is Leo, whole-sign

natal = assemble(resolve(date=(1990, 5, 15), time=(14, 30), place="New York, NY"))
personal = render_transit_wheel_svg(t, chart=natal)  # over a birth chart, in its own house system
```

Pass either `rising` or `chart`. With a birth chart, the person's planets and angles sit around
the house ring, inside a thin circle. The current planets are outside it, and dotted lines carry
the birth planets outward to show which bands cross them. A planet has the same color in both. If the birth time is
unknown, the wheel leaves out the houses and angles.

**Which planets.** `bands` lists the planets that share the outer band, and `rings` those with a
ring each, from the outside in. The defaults follow the length of the range:

| Range | `bands` | `rings` |
| --- | --- | --- |
| Over 45 days | Jupiter to Pluto | Mars, Venus, Mercury |
| 45 days or less | Mars to Pluto | Moon, Venus, Mercury, Sun |

In a range of 10 days or less, a planet on the outer band that moves less than 8° is drawn as
its glyph alone, with its degree, or its station if it turns in that time. A tick on the zodiac
ring marks the exact place, and ℞ after the degree means retrograde throughout. A planet with
nothing between it and the center moves in among the rings, on a line from its tick.

Planets on the outer band that overlap get a lane each, the farthest planet outermost. A ring's
symbol sits just outside it where there is room, and on it where another ring is in the way.

**Look.** A key to the right of the wheel explains the marks; `size` is the height, and
`show_key=False` leaves the key out. `show_eclipses`, `show_stations`, `shade_retrograde`, `show_natal_lines` and
`show_labels` ("all", "stations" or "none") turn parts off. `colors={"Mars": "#e34948"}` changes a
planet's color and `center_label=` the words in the middle. Sizes and spacing are in
`TransitLayout`, in units of a 1200-wide drawing. Without a `layout`, the rings move to suit a
short range or overlapping planets; with one, your sizes are used as given:

```python
from ephemvis import TransitLayout

svg = render_transit_wheel_svg(t, rising="Leo", theme="rainbow", bands=["Jupiter", "Saturn"],
                               rings=["Mars", "Venus"], layout=TransitLayout(hub_radius=140, label_size=16))
```

[`examples/transit_wheels.py`](https://github.com/NoahChristian/ephemvis/blob/main/examples/transit_wheels.py)
draws all twelve rising signs for a year.

## Themes

`light`, `dark`, `auto`, and twelve modes with a colored ring: the pastels `prism`, `twilight`,
`aurora`, `opal`, `seafoam`, `meadow`, `dawn` and `blossom`, the dark-ground `infrared` and
`ultraviolet`, and `rainbow` and `rainbow-dark`, whose ring color follows the zodiac so that each
sign keeps its own. `auto` follows the viewer's light or dark setting; the colors
of the others are in `ephemvis.PALETTES`. An unknown name raises `ValueError`.

Styles and gradient ids are scoped to each SVG, so charts in different themes can be inlined
on one HTML page.

## Embedded glyphs

Every SVG embeds its astrology glyphs, numerals and basic Latin letters as `@font-face`
data URIs, so these use the same font on any device, whatever symbol fonts the viewer has.

The embedded font has no accented letters, dashes or angle quotes. A title or label that
contains any (`Rāśi`, `Vimśottarī`, the `›` in a releasing path, an accented name) is drawn
entirely in the viewer's system font, so that text varies between devices.

The glyphs are a curated subset of the **Noto** fonts, packaged by the
[`astroglyphs_2K`](https://github.com/NoahChristian/astroglyphs_2K) toolkit. The generated
`ephemvis/_fontdata.py` is committed, so ephemvis still has **zero runtime dependencies**.
The font data is under the SIL Open Font License 1.1 (see `NOTICE` and `LICENSES/OFL.txt`);
the code is under the MIT License.

## Warnings

When `chart["warnings"]` is not empty, a caution triangle is drawn in a corner, with the
messages in its tooltip. openephem's notices about missing asteroid data are left out: its
default body list includes asteroids, so an install without their kernels would show the
badge on every chart. They remain in `chart["warnings"]`. Pass `show_warnings=False` to
suppress the badge.

## Titles and labels

Text from the chart dict and `title=` is escaped, so it cannot add markup to the SVG.
Characters that XML does not allow, such as control characters, are drawn as `�`.

## The data contract

The keys the wheel and the aspect grid read, all present in what openephem's `assemble()`
returns. The other charts also need the block named in their section.

```python
{
  "angles": {"asc": float, "mc": float, ...} | None,   # ecliptic longitude, degrees
  "cusps":  [float] (12) | None,                        # house cusp longitudes
  "bodies": {name: {"lon": float, "retro": bool}},      # ecliptic longitude, degrees
  "aspects": [{"a": name, "b": name, "aspect": str, "orb": float}],
  "warnings": [str],
}
```

MIT © 2026 Elizabeth Huston, Ph.D. and Noah Christian, Ph.D.  
Contact: elpisastrology@gmail.com · elpisastrology.com
