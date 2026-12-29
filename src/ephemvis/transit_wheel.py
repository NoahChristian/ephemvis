#!/usr/bin/env python3
"""
transit_wheel.py — how far each planet moves over a range of dates, as an SVG wheel.  [SHIP]

Takes the dict from ``openephem.transits.transit_arcs()`` (or any dict of that shape) and draws each planet
as a colored band over the degrees it covers, with dots where it starts, ends and turns retrograde
or direct. Eclipses sit outside the zodiac ring. The wheel is set to a rising sign, or to a birth
chart, whose planets then fill an outer ring.

Everything here is drawing. The dates, degrees and arcs all come from the dict.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, timedelta

from ._fontdata import GLYPH_METRICS
from ._svg import SCOPE, font_attr, scope_svg, text_width
from ._svg import esc as _esc
from .wheel import (
    _D,
    _L,
    _NICE_NAMES,
    PLANET_GLYPHS,
    SIGN_GLYPHS,
    SIGN_NAMES,
    SYM_FAMILY,
    TXT_FAMILY,
    _dm_round,
    _halo_ring,
    _house_of_lon,
    _is_wholesign_cusps,
    _lerp_hex,
    _spread,
    _theme_markup,
    _warn_badge,
    resolve_palette,
)

INNER = ("Mercury", "Venus")
OUTER = ("Mars", "Jupiter", "Saturn", "Uranus", "Neptune", "Pluto")

# Band colors for light and dark grounds. Neighboring rings stay apart for color-blind readers.
COLORS = {
    "Sun": "#ffc21a", "Moon": "#8b90a0", "Mercury": "#4a3aa7", "Venus": "#7fb800",
    "Mars": "#e34948", "Jupiter": "#2a78d6", "Saturn": "#eb6834", "Uranus": "#1baf7a",
    "Neptune": "#eda100", "Pluto": "#e87ba4",
}
COLORS_DARK = {
    "Sun": "#ffe9a0", "Moon": "#c3c9d6", "Mercury": "#8d7df2", "Venus": "#98cf1f",
    "Mars": "#f0605f", "Jupiter": "#4c95ee", "Saturn": "#f0794a", "Uranus": "#2cc98f",
    "Neptune": "#f0b429", "Pluto": "#f092b5",
}
_OTHER = "#7a828c"                     # a body with no color of its own

_VS = "\ufe0e"                         # asks for the text form of a symbol, not the emoji
_ANGLE_BODIES = {"Ascendant", "Descendant", "Midheaven", "ImumCoeli"}   # drawn as angles
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_HALF = 600.0                          # TransitLayout units are those of a 1200-wide drawing
_RING_LABEL = 78.0                     # length of a ring label, from the house ring outward
_THIN_RING = 10.0                      # a narrower ring cannot be read
_SHORT = 10                            # days; up to this, a banded planet that moves less than
_STILL = 8.0                           # this many degrees is drawn as its glyph alone
_KEY_WIDTH = 236.0
_SYMBOL = 24.0                         # drawn height of a planet's symbol beside its band
_SYMBOL_ALONE = 29.0                   # and in a short range, where symbols stand alone
_FAR_TO_NEAR = ("Pluto", "Neptune", "Uranus", "Saturn", "Jupiter", "Mars", "Sun", "Venus", "Mercury", "Moon")
_LANE = 20.0                           # width of a lane, where planets on the band overlap
_LANE_GAP = 4.0
_WIDE_ROOM = 34.0                      # added to the default layout, for wide bands
_LANES_DEEP = 100.0                    # the most that all the lanes together may take


@dataclass(frozen=True)
class TransitLayout:
    """Sizes for :func:`render_transit_wheel_svg`, in units of a 1200-wide drawing. The two label
    gaps are in degrees."""

    zodiac_outer: float = 520.0
    zodiac_inner: float = 478.0
    hub_radius: float = 152.0          # the house ring: outer edge and width
    hub_width: float = 34.0
    band_outer: float = 444.0          # the band the slow planets share
    band_width: float = 26.0
    ring_outer: float = 292.0          # the planet rings, from the outside in
    ring_width: float = 24.0
    ring_gap: float = 6.0
    label_size: float = 15.0
    ring_label_size: float = 14.0
    label_gap: float = 2.9
    ring_label_gap: float = 9.5
    dot_radius: float = 5.0
    natal_width: float = 94.0          # the birth chart, around the house ring; all else moves out by it


# -- choosing what to draw -----------------------------------------------------

def _default_tracks(days: int) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """``(bands, rings)`` for a range this long."""
    if days <= 45:
        return OUTER, ("Moon", "Venus", "Mercury", "Sun")
    return OUTER[1:], ("Mars", "Venus", "Mercury")


def _tracks(transits: dict, days: int, bands, rings) -> tuple[list[str], list[str]]:
    have = transits["bodies"]
    for asked in (bands, rings):
        missing = [n for n in asked or () if n not in have]
        if missing:
            raise ValueError(f"not in the transit data: {', '.join(missing)}; "
                             f"it has {', '.join(have)}")
    if bands is not None and rings is not None:
        both = [n for n in bands if n in rings]
        if both:
            raise ValueError(f"in both bands and rings: {', '.join(both)}")
        return list(bands), list(rings)
    usual_bands, usual_rings = _default_tracks(days)
    b = list(bands) if bands is not None else [n for n in usual_bands if n in have and n not in (rings or ())]
    r = list(rings) if rings is not None else [n for n in usual_rings if n in have and n not in b]
    if bands is None and rings is None and not b and not r:
        r = list(have)                 # the caller asked for planets this range usually leaves out
    return b, r


def _ring_sizes(count: int, lay: TransitLayout, label: float, core: float) -> tuple[float, float]:
    """``(width, gap)`` so that ``count`` rings fit between ``ring_outer`` and their labels."""
    room = lay.ring_outer - (core + label + 8.0)
    width, gap = lay.ring_width, lay.ring_gap
    if count * width + (count - 1) * gap > room:
        gap = min(gap, 4.0)
        width = (room - (count - 1) * gap) / count
        if width < _THIN_RING:
            fit = max(0, int((room + gap) // (_THIN_RING + gap)))
            raise ValueError(f"{count} rings do not fit; this layout has room for {fit}. Move some "
                             "planets to bands, or change ring_outer or hub_radius")
    return width, gap


def _lanes(arcs: dict[str, tuple[float, float]], pad: float = 1.5) -> dict[str, tuple[int, int]]:
    """``{name: (lane, lanes)}``. Arcs that overlap get lanes of their own, in the order of the
    planets' distance: the farthest is outermost."""
    def meet(a, b):
        (a0, a1), (b0, b1) = arcs[a], arcs[b]
        return (b0 - a0) % 360.0 < a1 - a0 + pad or (a0 - b0) % 360.0 < b1 - b0 + pad

    out: dict[str, tuple[int, int]] = {}
    left = sorted(arcs, key=lambda n: _FAR_TO_NEAR.index(n) if n in _FAR_TO_NEAR else len(_FAR_TO_NEAR))
    order = {n: i for i, n in enumerate(left)}
    while left:
        group, queue = [], [left.pop(0)]
        while queue:
            name = queue.pop(0)
            group.append(name)
            near = [n for n in left if meet(name, n)]
            left = [n for n in left if n not in near]
            queue += near
        lane: dict[str, int] = {}
        for name in sorted(group, key=order.__getitem__):
            lane[name] = max([lane[n] + 1 for n in lane if meet(name, n)], default=0)
        for name in group:
            out[name] = (lane[name], max(lane.values()) + 1)
    return out


# -- words ---------------------------------------------------------------------

def _deg(lon: float) -> str:
    _, d, m = _dm_round(lon)
    return "%d°%02d′" % (d, m)


def _place(lon: float) -> str:
    return "%s %s" % (_deg(lon), SIGN_NAMES[_dm_round(lon)[0]])


def _range_label(start: date, end: date) -> list[str]:
    """The range in as few words as it takes: '2027', 'Mar 2027', 'Feb 8–14, 2027'."""
    def md(d):
        return "%s %d" % (_MONTHS[d.month - 1], d.day)

    whole_months = start.day == 1 and (end + timedelta(days=1)).day == 1
    if whole_months and start.month == 1 and end.month == 12:
        return [str(start.year) if start.year == end.year else "%d–%d" % (start.year, end.year)]
    if start.year != end.year:
        return ["%s, %d –" % (md(start), start.year), "%s, %d" % (md(end), end.year)]
    if whole_months:
        first, last = _MONTHS[start.month - 1], _MONTHS[end.month - 1]
        return ["%s %d" % (first if first == last else first + "–" + last, end.year)]
    if start == end:
        return ["%s, %d" % (md(start), end.year)]
    last = str(end.day) if start.month == end.month else md(end)
    return ["%s–%s, %d" % (md(start), last, end.year)]


# -- colors ----------------------------------------------------------------------

def _is_dark(pal: dict) -> bool:
    r, g, b = (int(pal["bg"][0][i:i + 2], 16) for i in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b < 128


def _luminance(color: str) -> float:
    parts = [int(color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    r, g, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _legible(color: str, bg: str) -> str:
    """``color``, moved toward black or white until it stands out from ``bg`` by 3 to 1."""
    ground = _luminance(bg)
    toward = "#ffffff" if ground < 0.18 else "#000000"
    for i in range(20):
        c = _lerp_hex(color, toward, i * 0.05)
        high, low = sorted((_luminance(c), ground), reverse=True)
        if (high + 0.05) / (low + 0.05) >= 3.0:
            return c
    return toward


def _rules(pal: dict, names: list[str], colors: dict) -> str:
    dark = _is_dark(pal)
    base = {**(COLORS_DARK if dark else COLORS), **colors}
    bg, ink = pal["bg"][0], pal["title"]
    rx, direct = ("#ff7d9c", "#5fc3e8") if dark else ("#d81e5b", "#0b7fab")
    fill = {"tw-bg": bg, "tw-ink": ink, "tw-start": bg, "tw-end": ink, "tw-rx": bg, "tw-direct": direct,
            "tw-solar": "#14121c", "tw-lunar": "#cfcbdc",
            "tw-ground": _lerp_hex(bg, pal["anglelab"], 0.08), "tw-plain": _lerp_hex(bg, pal["tick"], 0.30)}
    stroke = {"tw-start": ink, "tw-end": bg, "tw-rx": rx, "tw-direct": bg, "tw-line": ink, "tw-gap": bg,
              "tw-solar": "#f0a500", "tw-lunar": "#8d88a3" if dark else ink,
              "tw-cusp": _lerp_hex(bg, pal["hdiv"], 0.55), "tw-edge": pal["hdiv"], "tw-natal": pal["hdiv"],
              "tw-angle": _lerp_hex(pal["hdiv"], ink, 0.5), "tw-text": bg}
    fill["tw-text"] = fill["tw-birth"] = ink
    stroke["tw-birth"] = fill["tw-ground"]
    out = [".%s .%s{fill:%s}" % (SCOPE, k, v) for k, v in fill.items()]
    out += [".%s .%s{stroke:%s}" % (SCOPE, k, v) for k, v in stroke.items()]
    for i, name in enumerate(names):
        c = base.get(name, _OTHER)
        back = _lerp_hex(c, "#000000", 0.45 if dark else 0.38)
        out.append(".%s .tw-p%d{fill:%s;stroke:%s}" % (SCOPE, i, c, c))
        out.append(".%s .tw-r%d{fill:%s;stroke:%s}" % (SCOPE, i, back, back))
        out.append(".%s .tw-s%d{fill:%s;stroke:%s}" % (SCOPE, i, bg, c))
        out.append(".%s .tw-g%d{fill:%s;stroke:%s}" % (SCOPE, i, _legible(c, bg), bg))
        out.append(".%s .tw-t%d{stroke:%s}" % (SCOPE, i, _legible(c, bg)))
        ground = fill["tw-ground"]     # under the birth chart
        out.append(".%s .tw-b%d{fill:%s;stroke:%s}" % (SCOPE, i, _legible(c, ground), ground))
    return "".join(out)


def _styles(theme: str, names: list[str], colors: dict) -> str:
    if theme == "auto":
        return ("<style>%s@media (prefers-color-scheme: dark){%s}</style>"
                % (_rules(_L, names, colors), _rules(_D, names, colors)))
    return "<style>%s</style>" % _rules(resolve_palette(theme), names, colors)


def _check_colors(colors: dict | None) -> dict:
    for name, value in (colors or {}).items():
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)):
            raise ValueError(f"color for {name} must look like '#e34948', not {value!r}")
    return dict(colors or {})


# -- the drawing -------------------------------------------------------------------

class _Pen:
    """Collects SVG fragments. ``turn`` is the longitude at the left; the zodiac runs
    counterclockwise from there."""

    def __init__(self, turn: float):
        self.turn = turn
        self.out: list[str] = []

    def at(self, r: float, lon: float) -> tuple[float, float]:
        a = math.radians(180.0 + lon - self.turn)
        return r * math.cos(a), -r * math.sin(a)

    def arc(self, r0, r1, a, b, cls="", tip=""):
        b = min(b, a + 360.0)
        k = max(2, int((b - a) / 1.5) + 1)
        lons = [a + (b - a) * i / k for i in range(k + 1)]
        pts = " ".join("%.1f,%.1f" % self.at(r1, x) for x in lons)
        pts += " " + " ".join("%.1f,%.1f" % self.at(r0, x) for x in reversed(lons))
        self.out.append(f'<polygon points="{pts}" class="{cls}" stroke-width="0.6">{_tip(tip)}</polygon>')

    def circle(self, r, cls, width=1.4):
        self.out.append(f'<circle r="{r:.1f}" fill="none" class="{cls}" stroke-width="{width}"/>')

    def line(self, p, q, cls="tw-line", width=1.2, dash=""):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.out.append(f'<line x1="{p[0]:.1f}" y1="{p[1]:.1f}" x2="{q[0]:.1f}" y2="{q[1]:.1f}" '
                        f'class="{cls}" stroke-width="{width}"{d}/>')

    def dot(self, p, r, cls, tip="", width=2.2):
        self.out.append(f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="{r:.1f}" class="{cls}" '
                        f'stroke-width="{width}">{_tip(tip)}</circle>')

    def text(self, p, lines, size, *, anchor="middle", rot=None, symbol=False,
             tip="", edge=True, cls="tw-text"):
        """``lines``: strings, one per line, or markup already escaped by the caller."""
        turn = f' transform="rotate({rot:.1f} {p[0]:.1f} {p[1]:.1f})"' if rot is not None else ""
        lines = [lines] if isinstance(lines, str) else list(lines)
        step = size * 1.1
        spans = "".join(f'<tspan x="{p[0]:.1f}" dy="{(-step * (len(lines) - 1) / 2 if i == 0 else step):.1f}">{s}</tspan>'
                        for i, s in enumerate(lines)) if len(lines) > 1 else lines[0]
        halo = ' paint-order="stroke" stroke-width="4" stroke-linejoin="round"' if edge else ' stroke="none" style="stroke:none"'
        self.out.append(f'<text x="{p[0]:.1f}" y="{p[1]:.1f}"{turn} text-anchor="{anchor}" '
                        f'dominant-baseline="central" font-family="{SYM_FAMILY if symbol else TXT_FAMILY}" '
                        f'font-size="{size:.1f}" class="{cls}"{halo}>'
                        f'{_tip(tip)}{spans}</text>')

    def symbol(self, p, name, height, cls, tip="", edge=True):
        """A planet's symbol, ``height`` tall as drawn. At one font size the font draws Mars a
        quarter shorter than Jupiter."""
        _, low, high, _, _ = GLYPH_METRICS.get(ord(PLANET_GLYPHS.get(name, " ")[0]), (0.0,) * 5)
        if high - low < 0.3:           # not in the font, or set in letters
            low, high = 0.0, 0.71
        size = height / (high - low)
        self.text((p[0], p[1] + ((low + high) / 2.0 - 0.355) * size), _glyph(name), size, symbol=True,
                  tip=tip, edge=edge, cls=cls)

    def radial(self, r, lon, lines, size, *, outward=False, **kw):
        """Text along the radius, always reading left to right. It runs inward from ``r``, or
        outward."""
        a = (180.0 + lon - self.turn) % 360.0
        left = 90.0 < a < 270.0
        self.text(self.at(r, lon), lines, size, rot=(180.0 - a) if left else -a,
                  anchor="start" if left != outward else "end", **kw)


def _tip(text: str) -> str:
    return f"<title>{_esc(text)}</title>" if text else ""


def _gap(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


@dataclass
class _Mark:
    """One dot: a planet's start, end or station."""

    body: str
    what: str                          # start, end, R, D, or at: where a glyph alone stands
    lon: float
    day: date
    r: float = 0.0
    r_in: float = 0.0                  # inner edge of its band, where the leader leaves
    label: str = ""                    # in place of the date and degree

    @property
    def is_station(self) -> bool:
        return self.what in ("R", "D")

    @property
    def sentence(self) -> str:
        return {"R": "turns retrograde", "D": "turns direct"}.get(self.what, self.what)

    @property
    def prefix(self) -> str:
        return {"R": "℞ ", "D": "D "}.get(self.what, "")


_DOT_CLASS = {"start": "tw-start", "end": "tw-end", "R": "tw-rx", "D": "tw-direct"}


def _marks(name: str, body: dict, start: date, end: date, stations: bool) -> list[_Mark]:
    out = [_Mark(name, "start", body["start_lon"], start), _Mark(name, "end", body["end_lon"], end)]
    if stations:
        out += [_Mark(name, "R" if s["kind"] == "R" else "D", s["lon"], date.fromisoformat(s["date"]))
                for s in body["stations"]]
    return out


def _standing(name: str, body: dict, day: date) -> _Mark:
    """A planet that barely moves: one place mid-arc, with its degree, or both ends if they differ
    by a quarter degree or more. ℞ marks one that is retrograde throughout."""
    a, b = body["start_lon"], body["end_lon"]
    label = _deg(a) if _gap(a, b) < 0.25 else f"{_deg(a)} to {_deg(b)}"
    if body["retrograde"] and not body["stations"]:
        label += " ℞"
    return _Mark(name, "at", (body["low"] + body["high"]) / 2.0, day, label=label)


def _clear_inside(glyphs: list[_Mark], rings: list[dict], ring_labels: list[float]) -> list[int]:
    """Which of ``glyphs``, by index, have open space from the zodiac ring to the house ring: no arc,
    no ring label and no neighbor that stays at the rim."""
    def from_arc(lon, body):
        if (lon - body["low"]) % 360.0 <= body["high"] - body["low"]:
            return 0.0
        return min(_gap(lon, body["low"]), _gap(lon, body["high"]))

    clear = [i for i, m in enumerate(glyphs)
             if all(from_arc(m.lon, b) >= 7.0 for b in rings) and all(_gap(m.lon, s) >= 7.0 for s in ring_labels)]
    while True:
        stay = [m.lon for i, m in enumerate(glyphs) if i not in clear]
        keep = [i for i in clear if all(_gap(glyphs[i].lon, lon) >= 5.5 for lon in stay)]
        if keep == clear:
            return clear
        clear = keep


def render_transit_wheel_svg(
        transits: dict, *, rising: str | None = None, chart: dict | None = None,
        bands: Iterable[str] | None = None, rings: Iterable[str] | None = None,
        layout: TransitLayout | None = None, show_eclipses: bool = True, show_stations: bool = True,
        shade_retrograde: bool = True, show_natal_lines: bool = True, show_labels: str = "all",
        show_key: bool = True, show_warnings: bool = True, colors: dict | None = None, center_label: str | None = None,
        title: str | None = None, theme: str = "auto", size: int = 1200) -> str:
    """Draw a ``transit_arcs()`` dict as a wheel and return the SVG.

    Pass exactly one of ``rising``, a sign name that becomes house 1 (whole-sign), or ``chart``, an
    ``assemble()`` dict whose cusps and planets are drawn. ``bands`` lists the planets that share
    the outer band and ``rings`` those with a ring each, from the outside in; leave either out for a
    choice that suits the length of the range. ``size`` is the height; the key adds to the width.
    ``show_labels`` is "all", "stations" or "none".
    ``colors`` maps a planet to a hex color. ``layout`` holds the sizes; without one, they
    adapt to a short range and to overlapping planets. The default theme follows the viewer's light
    or dark setting."""
    if (rising is None) == (chart is None):
        raise ValueError("pass exactly one of rising= or chart=")
    if show_labels not in ("all", "stations", "none"):
        raise ValueError(f"unknown show_labels {show_labels!r}; choose from: all, stations, none")
    lay = layout or TransitLayout()
    pal = resolve_palette(theme)
    extra = _check_colors(colors)
    start, end = date.fromisoformat(transits["start"]), date.fromisoformat(transits["end"])
    days = (end - start).days + 1
    names, ringed = _tracks(transits, days, None if bands is None else list(bands),
                            None if rings is None else list(rings))

    arcs = {n: (transits["bodies"][n]["low"], transits["bodies"][n]["high"]) for n in names}
    still = [n for n in names if days <= _SHORT and arcs[n][1] - arcs[n][0] < _STILL]
    for n in still:
        del arcs[n]
    lanes = _lanes(arcs)
    stacked = [n for n in names if n in lanes and lanes[n][1] > 1]
    airy = days <= _SHORT and not arcs and layout is None      # nothing on the band but glyphs
    ring_label_length = _RING_LABEL
    if airy:
        # The rings move out into the space the band left, and their labels fit on one line.
        ring_label_length = 112.0
        lay = replace(lay, hub_radius=140.0, ring_outer=346.0, ring_width=16.0, ring_gap=7.0, ring_label_gap=7.4)
    elif stacked and layout is None:
        # Lanes reach inward, so the rings and the hub make way for the labels between them.
        inward = 11.0 * (min(3, max(lanes[n][1] for n in stacked)) - 1)
        lay = replace(lay, hub_radius=lay.hub_radius - inward, ring_outer=lay.ring_outer - inward,
                      ring_label_gap=lay.ring_label_gap + inward / 18.0)
    core = lay.hub_radius                                      # the current planets start outside this
    push = 0.0                                                 # how far everything outside core moves out
    if layout is None:
        push += _WIDE_ROOM
        lay = replace(lay, ring_width=24.0, band_width=30.0)
    if chart is not None:
        push += lay.natal_width
        core += lay.natal_width
    # Farther out, the same label takes fewer degrees.
    lay = replace(lay, zodiac_outer=lay.zodiac_outer + push, zodiac_inner=lay.zodiac_inner + push,
                  band_outer=lay.band_outer + push, ring_outer=lay.ring_outer + push,
                  ring_label_gap=lay.ring_label_gap * (lay.hub_radius + 8.0) / (core + 8.0),
                  label_gap=lay.label_gap * lay.ring_outer / (lay.ring_outer + push))

    # -- orientation and houses
    cusps: list[float] | None
    angles: dict
    if rising is not None:
        sign = str(rising).strip().capitalize()
        if sign not in SIGN_NAMES:
            raise ValueError(f"unknown sign {rising!r}; choose from: {', '.join(SIGN_NAMES)}")
        first = SIGN_NAMES.index(sign)
        cusps = [(first + i) % 12 * 30.0 for i in range(12)]
        angles, label = {}, f"{sign} rising"
    else:
        assert chart is not None
        zodiac = chart.get("zodiac", "tropical")
        if zodiac != transits.get("zodiac", "tropical"):
            raise ValueError(f"the chart is {zodiac} and the transit data {transits.get('zodiac')}")
        cusps, angles, label = chart.get("cusps"), chart.get("angles") or {}, "birth chart"
    whole = rising is not None or bool(cusps and _is_wholesign_cusps(cusps, angles.get("asc")))
    pen = _Pen(cusps[0] if cusps else 0.0)

    def house(lon):
        return ", house %d" % _house_of_lon(lon, cusps) if cusps else ""

    def day_label(d):
        year = " '%02d" % (d.year % 100) if start.year != end.year else ""
        return "%s %d%s" % (_MONTHS[d.month - 1], d.day, year)

    rim = lay.zodiac_outer
    half = rim + 85.0
    if layout is not None and chart is None:
        half = max(half, _HALF * lay.zodiac_outer / 520.0)
    hub_in = lay.hub_radius - lay.hub_width

    # -- the zodiac and house rings
    for band, r0, r1 in (("z", lay.zodiac_inner, lay.zodiac_outer), ("h", hub_in, lay.hub_radius)):
        if pal.get("halo"):
            pen.out.append(_halo_ring(band, 0.0, 0.0, r0, r1, pal, theme, pen.turn))
        else:
            pen.arc(r0, r1, 0.0, 360.0, "tw-plain")
        for r in (r0, r1):
            pen.circle(r, "tw-edge", 1.0)
    houses = cusps or []
    for i, c in enumerate(houses):
        pen.line(pen.at(lay.hub_radius, c), pen.at(lay.zodiac_inner, c), "tw-cusp", 1.6)
        pen.line(pen.at(hub_in, c), pen.at(lay.hub_radius, c), "tw-edge", 1.2)
        middle = c + (houses[(i + 1) % 12] - c) % 360.0 / 2.0
        pen.text(pen.at((hub_in + lay.hub_radius) / 2.0, middle), str(i + 1), 19, edge=False)
    for i in range(12):
        lon = i * 30.0
        if not whole:
            pen.line(pen.at(lay.zodiac_inner, lon), pen.at(lay.zodiac_outer, lon), "tw-edge", 1.4)
        pen.text(pen.at((lay.zodiac_inner + lay.zodiac_outer) / 2.0, lon + (0.0 if whole else 15.0)),
                 SIGN_GLYPHS[i] + _VS, 32, symbol=True, edge=False,
                 tip=SIGN_NAMES[i] + (house(lon) if whole else ""))

    # Every planet with a color, current ones first: a birth planet has the color it has today.
    coded = names + ringed
    if chart is not None:
        coded += [n for n in chart.get("bodies") or {} if n not in coded and (n in COLORS or n in extra)]
        _draw_natal(pen, lay, chart, angles, core, house, show_natal_lines, coded)

    # -- bands and rings
    edges: dict[str, tuple[float, float]] = {}
    for n, (lane, count) in lanes.items():
        width, top = lay.band_width, lay.band_outer
        if count > 1:                  # their symbols sit on the lanes, so these can start higher
            width = min(_LANE, (_LANES_DEEP - _LANE_GAP * (count - 1)) / count)
            top = lay.zodiac_inner - 10.0 - lane * (width + _LANE_GAP)
        edges[n] = (top - width, top)
    if ringed:
        width, gap = _ring_sizes(len(ringed), lay, ring_label_length, core)
        for i, n in enumerate(ringed):
            top = lay.ring_outer - i * (width + gap)
            edges[n] = (top - width, top)

    drawn = names + ringed
    marks: dict[str, list[_Mark]] = {}
    glyphs: list[_Mark] = []           # planets drawn as a glyph alone
    for n in drawn:
        if n in still:
            body = transits["bodies"][n]
            turns = [m for m in _marks(n, body, start, end, show_stations) if m.is_station]
            glyphs += turns or [_standing(n, body, start)]
            marks[n] = []
            continue
        body, (r0, r1) = transits["bodies"][n], edges[n]
        cls = drawn.index(n)
        pen.arc(r0, r1, body["low"], body["high"], f"tw-p{cls}",
                f"{n}: {_place(body['low'])} to {_place(body['high'])}")
        for a, b in body["retrograde"] if shade_retrograde else ():
            pen.arc(r0, r1, a, b, f"tw-r{cls}", f"{n} retrograde")
        marks[n] = _marks(n, body, start, end, show_stations)
        step = (r1 - r0) / 3.0 if r1 - r0 >= 15.0 else 0.0     # start and end part when they meet
        for m in marks[n]:
            m.r = (r0 + r1) / 2.0 + {"start": step, "end": -step}.get(m.what, 0.0)
            m.r_in = r0

    # An outer planet with no band of its own is marked on the day it turns.
    singles: list[_Mark] = []
    if show_stations:
        found = [s for s in transits.get("station_marks") or () if s["body"] not in drawn]
        middle = lay.band_outer - lay.band_width / 2.0
        singles = [_Mark(s["body"], "R" if s["kind"] == "R" else "D", s["lon"],
                         date.fromisoformat(s["date"]), middle, middle - lay.dot_radius) for s in found]
    if days <= _SHORT:
        glyphs, singles = glyphs + singles, []

    taken: list[tuple[float, float, float]] = []    # (radius, longitude, size) of labels outside the rings

    def labels(items, gap, radius, room, size, draw):
        shown = [m for m in items if show_labels == "all" or (show_labels == "stations" and m.is_station)]
        size = min([size] + [size * room / text_width(words(m), size) for m in shown])
        spots = {i: d for i, _, d in _spread([(i, m.lon % 360.0) for i, m in enumerate(shown)], min_gap=gap)}
        for i, m in enumerate(shown):
            ends = pen.at(m.r_in - 1.0, m.lon), pen.at(radius + 2.0, spots[i])
            if m.body in stacked or (m.body in ringed and m.body != ringed[-1]):     # crosses other bands
                pen.line(*ends, "tw-gap", 4.5)
            pen.line(pen.at(m.r, m.lon), ends[0])
            pen.line(*ends)
        for m in items:
            r0, r1 = edges.get(m.body, (0.0, 99.0))
            pen.dot(pen.at(m.r, m.lon), min(lay.dot_radius, max(3.4, (r1 - r0) * 0.4)), _DOT_CLASS[m.what],
                    f"{m.body} {m.sentence}, {day_label(m.day)}, {_place(m.lon)}{house(m.lon)}")
        for i, m in enumerate(shown):
            draw(m, radius, spots[i], size)
            if m.body not in ringed:
                length = text_width(words(m), size)
                taken.extend((radius - length * k / 10.0, spots[i], size / 2.0) for k in range(11))
        return list(spots.values())

    def words(m):
        if m.label:
            return m.label
        when = f"{m.prefix}{day_label(m.day)}"
        if m.body in ringed and not airy:
            return f"☿ {when}"
        return f"{'☿ ' if m.body in ringed or m.body in stacked else ''}{when} · {_deg(m.lon)}"

    def named(m, text):
        return (f'<tspan font-family="{SYM_FAMILY}" class="tw-g{drawn.index(m.body)}">{_glyph(m.body)}</tspan>'
                f" {m.prefix}{text}")

    def band_label(m, radius, lon, size):
        one_line = f"{day_label(m.day)} · {_deg(m.lon)}"
        pen.radial(radius, lon, named(m, one_line) if m.body in stacked else words(m), size)

    def ring_label(m, radius, lon, size):
        day, degree = day_label(m.day), _deg(m.lon)
        pen.radial(radius, lon, [named(m, f"{day} · {degree}")] if airy else [named(m, day), degree], size)

    outside = min([lay.band_outer - lay.band_width] + [edges[n][0] for n in stacked]) - 10.0
    labels([m for n in names for m in marks[n]] + singles, lay.label_gap, outside,
           outside - (lay.ring_outer if ringed else core) - (13.0 if stacked else 5.0),
           lay.label_size, band_label)
    ring_spots = labels([m for n in ringed for m in marks[n]], lay.ring_label_gap, core + ring_label_length,
           ring_label_length - 5.0, lay.ring_label_size, ring_label)

    # -- planet symbols: outside the shared band, and on the rings
    middles = [(n, (low + high) / 2.0 % 360.0) for n, (low, high) in arcs.items() if n not in stacked]
    middles += [(f"{i}", m.lon % 360.0) for i, m in enumerate(singles)]
    beside: list[tuple[float, float]] = []                     # what the lanes' symbols keep clear of
    for key, _, lon in _spread(middles, min_gap=4.6):
        body = key if key in arcs else singles[int(key)].body
        beside.append(((lay.band_outer + lay.zodiac_inner) / 2.0 + 2.0, lon))
        pen.symbol(pen.at(*beside[-1]), body, _SYMBOL,
                   f"tw-g{drawn.index(body)}" if body in drawn else "tw-text", body)
    _ring_symbols(pen, lay, transits, stacked, edges, marks, drawn, beside)

    # A glyph alone: a tick on the zodiac ring at its true degree, the glyph, then its label. One
    # with nothing between it and the center moves in among the rings, on a line from its tick.
    z = lay.zodiac_inner
    inside = _clear_inside(glyphs, [transits["bodies"][n] for n in ringed], ring_spots) if airy and ringed else []
    depth = (max(edges[n][1] for n in ringed) + min(edges[n][0] for n in ringed)) / 2.0 if inside else 0.0
    labeled = [m for m in glyphs if show_labels == "all" or (show_labels == "stations" and m.is_station)]
    places = [(i, m.lon % 360.0) for i, m in enumerate(glyphs)]
    for i, _, lon in [*_spread([p for p in places if p[0] not in inside], min_gap=5.2),
                      *_spread([p for p in places if p[0] in inside], min_gap=8.5)]:
        m = glyphs[i]
        r = depth if i in inside else z - 33.0
        where = (f"at {m.label} {_place(m.lon).split()[1]}" if m.what == "at"
                 else f"{m.sentence}, {day_label(m.day)}, {_place(m.lon)}")
        own = drawn.index(m.body) if m.body in drawn else None
        pen.line(pen.at(z, m.lon), pen.at(z - 12.0, lon), "tw-line" if own is None else f"tw-t{own}", 3.0)
        if i in inside:
            pen.line(pen.at(z - 12.0, lon), pen.at(r + 21.0, lon), "tw-line" if own is None else f"tw-t{own}", 1.5)
            taken.append((r, lon, 17.0))
        pen.symbol(pen.at(r, lon), m.body, _SYMBOL_ALONE, "tw-text" if own is None else f"tw-g{own}",
                   f"{m.body} {where}{house(m.lon)}")
        if m in labeled:
            pen.radial(r - 25.0, lon, m.label.replace(" to ", " to|").split("|") if m.label
                       else [f"{m.prefix}{day_label(m.day)}", _deg(m.lon)], lay.label_size)
            taken += [(r - 25.0 - k, lon, 17.0) for k in (15.0, 35.0, 55.0)]
    outer = _outside_symbols(pen, transits, ringed, edges, marks, drawn, taken,
                             _SYMBOL_ALONE if airy else _SYMBOL)
    _ring_symbols(pen, lay, transits, [n for n in ringed if n not in outer], edges, marks, drawn,
                  [*outer.values(), *((m.r, m.lon) for n in outer for m in marks[n])])

    if show_eclipses:
        _draw_eclipses(pen, transits.get("eclipses") or [], rim, lay.zodiac_inner, day_label, house, show_labels == "all")

    # -- words
    center = [center_label] if center_label is not None else _range_label(start, end)
    fits = min([34.0] + [34.0 * 1.7 * hub_in / max(1.0, text_width(s, 34.0) * 1.08) for s in center])
    pen.text((0.0, 0.0), [f"<tspan{font_attr(s)}>{_esc(s)}</tspan>" for s in center], fits, edge=False)
    if title:
        pen.out.append(f'<text x="{-half + 26:.0f}" y="{-half + 40:.0f}" font-size="24" '
                       f'font-family="{TXT_FAMILY}" class="tw-ink"{font_attr(title)}>{_esc(title)}</text>')
    if show_warnings:
        warnings = [*(transits.get("warnings") or []), *((chart or {}).get("warnings") or [])]
        if days > 400:
            warnings.append(f"This wheel covers {days} days, so the faster planets lap themselves "
                            "and their bands overlap.")
        pen.out.append(_warn_badge(warnings, x=half - 36.0, y=-half + 36.0, scale=1.5))

    full = 2.0 * half
    wide = full
    if show_key:
        wide += _KEY_WIDTH
        shown = [m.what for ms in marks.values() for m in ms] + [m.what for m in singles]
        shown += ["still"] if any(m.label.endswith("℞") for m in labeled) else []
        shown += [f"glyph {m.what}" for m in labeled if m.is_station]
        backward = [i for i, n in enumerate(drawn) if n not in still and transits["bodies"][n]["retrograde"]]
        _draw_key(pen, half, coded, shown, backward if shade_retrograde else [],
                  [e["body"] for e in transits.get("eclipses") or []] if show_eclipses else [],
                  chart is not None and show_natal_lines, bool(angles), day_label(start), day_label(end))
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-half:.0f} {-half:.0f} {wide:.0f} {full:.0f}" '
            f'width="{size * wide / full:.0f}" height="{size}" class="{SCOPE}" style="cursor:default" role="img" '
            f'aria-label="{_esc(title or "transit arcs, " + " ".join(_range_label(start, end)) + ", " + label)}">')
    ground = (f'<rect x="{-half:.0f}" y="{-half:.0f}" width="{wide:.0f}" height="{full:.0f}" '
              f'fill="url(#bggrad-{SCOPE})"/>')
    return scope_svg(head + _theme_markup(theme, 760) + _styles(theme, coded, extra) + ground
                     + "".join(pen.out) + "</svg>")


def _draw_key(pen: _Pen, left: float, drawn: list[str], dots: list[str],
              backward: list[int], eclipses: list[str], natal: bool, angles: bool, first: str, last: str) -> None:
    """What each mark means, to the right of the wheel. It lists only what the wheel shows."""
    groups: list[tuple[str, list[tuple[str, str, str]]]] = []      # (heading, [(mark, class, words)])
    planets = [("band", f"tw-p{i}", n) for i, n in enumerate(drawn)]
    if backward:
        planets.append(("band", f"tw-r{backward[0]}", "Darker: retrograde"))
    if "still" in dots:
        planets.append(("℞", "", "Retrograde all along"))
    # A glyph alone has no station dot, so its letter is explained here unless a dot's row does.
    planets += [(sign, "", words) for what, sign, words in (
        ("R", "℞", "Turns retrograde"), ("D", "D", "Turns direct"))
        if f"glyph {what}" in dots and what not in dots]
    groups.append(("Planets", planets))
    groups.append(("Dots", [("dot", cls, words) for what, cls, words in (
        ("start", "tw-start", f"Start, {first}"), ("end", "tw-end", f"End, {last}"),
        ("R", "tw-rx", "℞ turns retrograde"),
        ("D", "tw-direct", "D turns direct")) if what in dots]))
    groups.append(("Eclipses", [("dot", cls, words) for body, cls, words in (
        ("Sun", "tw-solar", "Solar eclipse"), ("Moon", "tw-lunar", "Lunar eclipse")) if body in eclipses]))
    birth = [("line", "tw-natal", "Birth planet")] if natal else []
    groups.append(("Birth chart", birth + ([("dash", "tw-angle", "Birth angle")] if angles else [])))
    groups = [g for g in groups if g[1]]

    row, gap = 29.0, 20.0
    y = -(sum(row * (len(rows) + 1) for _, rows in groups) + gap * (len(groups) - 1)) / 2.0 + row / 2.0
    x = left + 14.0
    for heading, rows in groups:
        pen.text((x, y), heading, 19, anchor="start", edge=False)
        pen.line((x, y + 14.0), (x + _KEY_WIDTH - 40.0, y + 14.0), "tw-edge", 1.0)
        y += row
        for mark, cls, words in rows:
            if mark == "band":
                pen.out.append(f'<rect x="{x:.1f}" y="{y - 6:.1f}" width="26" height="12" class="{cls}" stroke-width="0.6"/>')
            elif mark == "dot":
                pen.dot((x + 13.0, y), 6.0, cls)
            elif mark in ("℞", "D"):
                pen.text((x + 13.0, y), mark, 18, edge=False)
            else:
                pen.line((x, y), (x + 26.0, y), cls, 1.6, "7 4" if mark == "dash" else "2 4")
            at = x + 38.0
            if heading == "Planets" and words in drawn:
                pen.symbol((at + 10.0, y), words, 16.0, f"tw-g{drawn.index(words)}", edge=False)
                at += 28.0
            pen.text((at, y), f"<tspan{font_attr(words)}>{_esc(words)}</tspan>", 16, anchor="start", edge=False)
            y += row
        y += gap


def _glyph(name: str) -> str:
    glyph = PLANET_GLYPHS.get(name)
    return _esc(glyph + _VS if glyph else str(name)[:2])


def _draw_natal(pen: _Pen, lay: TransitLayout, chart: dict, angles: dict, core: float, house, lines: bool,
                coded: list[str]) -> None:
    """The birth planets and angles, between the house ring and a thin circle at ``core``. Their
    lines run outward from there, across the bands."""
    hub = lay.hub_radius
    pen.arc(hub, core, 0.0, 360.0, "tw-ground")
    for c in chart.get("cusps") or []:
        pen.line(pen.at(hub, c), pen.at(core, c), "tw-cusp", 1.6)
    pen.circle(hub, "tw-edge", 1.0)
    pen.circle(core, "tw-edge")
    points = [(n, b["lon"], bool(b.get("retro")) and "Node" not in n, False)
              for n, b in (chart.get("bodies") or {}).items() if n not in _ANGLE_BODIES]
    for near, far, key in (("Asc", "DC", "asc"), ("MC", "IC", "mc")):
        if angles.get(key) is not None:
            points += [(near, angles[key], False, True), (far, (angles[key] + 180.0) % 360.0, False, True)]
    gap = math.degrees(max(27.0 / (core - 24.0), 15.0 / (hub + 6.0)))      # glyphs, then degrees, clear
    spots = {i: d for i, _, d in _spread([(i, p[1] % 360.0) for i, p in enumerate(points)], min_gap=gap)}
    for i, (name, lon, retro, angle) in enumerate(points):
        own = coded.index(name) if name in coded else None
        if lines or angle:
            plain = "tw-angle" if angle else "tw-natal"
            pen.line(pen.at(core, lon), pen.at(lay.zodiac_inner, lon), plain if own is None else f"tw-t{own}",
                     1.3 if own is None else 1.6, "7 4" if angle else "2 4")
        pen.line(pen.at(core, lon), pen.at(core - 9.0, spots[i]), "tw-line" if own is None else f"tw-t{own}", 2.0)
        nice = _NICE_NAMES.get(name, name)
        star = (chart.get("bodies") or {}).get(name, {}).get("kind") == "star"
        at, tip = pen.at(core - 24.0, spots[i]), f"Birth {nice}, {_place(lon)}{house(lon)}"
        if angle or star:
            pen.text(at, _esc(name) if angle else "✦", 15 if angle else 27, symbol=star, cls="tw-birth", tip=tip)
        else:
            pen.symbol(at, name, 19.5, "tw-birth" if own is None else f"tw-b{own}", tip)
        text = _deg(lon) + (" ℞" if retro else "")
        room = core - 41.0 - hub - 4.0
        pen.radial(core - 41.0, spots[i], text, min(14.0, 14.0 * room / text_width(text, 14.0)), cls="tw-birth")


def _ring_symbols(pen: _Pen, lay: TransitLayout, transits: dict, ringed: list[str], edges: dict,
                  marks: dict, drawn: list[str], avoid=()) -> None:
    """Each ring planet's symbol, in a disc on its own band: clear of the dots, of the symbols on
    other rings and of the leaders. An arc too short to hold it has it alongside."""
    placed: list[tuple[float, float]] = []                     # (radius, longitude)
    busy = [(m.r, m.lon) for n in ringed for m in marks[n]] + list(avoid)

    def room(r, lon, others):
        """Distance to the nearest of ``others``, in drawing units."""
        x, y = pen.at(r, lon)
        return min([math.hypot(x - u, y - v) for u, v in (pen.at(*o) for o in others)] or [999.0])

    for n in ringed:
        (r0, r1), body = edges[n], transits["bodies"][n]
        r, disc = (r0 + r1) / 2.0, min(16.0, (r1 - r0) / 2.0 + 5.5)
        low, span = body["low"], min(body["high"] - body["low"], 360.0)
        clear = disc + lay.dot_radius + 3.0

        def score(lon, r=r, disc=disc):
            return min(room(r, lon, busy), room(r, lon, placed) - disc)

        spots = [low + span * k / 72.0 for k in range(2, 71)]
        best = max(spots, key=lambda lon: min(score(lon), 60.0) - _gap(lon, low + span / 2.0) / 60.0)
        if score(best) < clear:
            step = math.degrees(clear / r)
            beside = [e for k in (1.0, 1.7, 2.4) for e in (low - k * step, low + span + k * step)]
            best = next((lon for lon in beside if score(lon) >= clear - 1.0), max([*beside, best], key=score))
        placed.append((r, best))
        p = pen.at(r, best)
        pen.dot(p, disc, f"tw-s{drawn.index(n)}", n, 2.5)
        pen.symbol(p, n, disc * 1.1, f"tw-g{drawn.index(n)}", n, edge=False)


def _outside_symbols(pen: _Pen, transits: dict, ringed: list[str], edges: dict, marks: dict,
                     drawn: list[str], taken: list[tuple[float, float, float]],
                     size: float) -> dict[str, tuple[float, float]]:
    """Each ring planet's symbol just outside its band, near the middle of the arc, where it is
    clear of the other bands, the dots and the labels in ``taken``. A planet with no such place is
    left for :func:`_ring_symbols`. Returns where the symbols went."""
    placed: dict[str, tuple[float, float]] = {}
    solid = [(*pen.at(r, lon), rad) for r, lon, rad in taken]      # (x, y, radius) of what is in the way
    solid += [(*pen.at(m.r, m.lon), 6.0) for n in ringed for m in marks[n]]
    for n in ringed:
        (r0, r1), body = edges[n], transits["bodies"][n]
        k = max(1, int((body["high"] - body["low"]) / 1.5))
        solid += [(*pen.at((r0 + r1) / 2.0, body["low"] + (body["high"] - body["low"]) * i / k), (r1 - r0) / 2.0)
                  for i in range(k + 1)]
    for n in ringed:
        (_, r1), body = edges[n], transits["bodies"][n]
        low, high = body["low"], min(body["high"], body["low"] + 360.0)

        def clear(spot):
            x, y = pen.at(*spot)
            return min(math.hypot(x - u, y - v) - rad for u, v, rad in solid)

        middle, reach = (low + high) / 2.0, max((high - low) / 2.0, 1.0) + 8.0
        spots = [(r1 + out, middle + reach * i / 48.0) for out in (size / 2.0 + 4.0, size / 2.0 + 8.0)
                 for i in range(-48, 49)]
        best = max(spots, key=lambda s: min(clear(s), size / 2.0 + 1.0) - _gap(s[1], middle) / 40.0)
        if clear(best) < min(size / 2.0, 12.0):
            continue
        placed[n] = best
        solid.append((*pen.at(*best), size / 2.0))
        pen.symbol(pen.at(*best), n, size, f"tw-g{drawn.index(n)}", n)
    return placed


def _draw_eclipses(pen: _Pen, eclipses: list, rim: float, tick: float, day_label, house, labels: bool) -> None:
    spots = {i: d for i, _, d in _spread([(i, e["lon"] % 360.0) for i, e in enumerate(eclipses)], min_gap=9.0)}
    for i, e in enumerate(eclipses):
        name = "Solar" if e["body"] == "Sun" else "Lunar"
        when = day_label(date.fromisoformat(e["date"]))
        pen.line(pen.at(tick, e["lon"]), pen.at(rim + 5.0, e["lon"]), width=2)
        pen.dot(pen.at(rim + 9.0, e["lon"]), 7.0, "tw-solar" if name == "Solar" else "tw-lunar",
                f"{name} eclipse ({e['kind']}), {when}, {_place(e['lon'])}{house(e['lon'])}", 3)
        if labels:
            pen.text(pen.at(rim + 52.0, spots[i]),
                     [name, when, _deg(e["lon"])], 14.5)
