"""The transit wheel, drawn from saved openephem.transits results (no ephemeris needed).

``data/transits.json`` holds four ranges in Pacific time (the years 2020 and 2027, March 2027, and the
week of 8 February 2027) and one made-up birth chart in three forms: Placidus, Whole Sign and
unknown birth time. tools/make_transit_fixture.py writes it.
"""
import copy
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from test_snapshots import SNAP_THEMES, _check

from ephemvis import PALETTES, TransitLayout, render_transit_wheel_svg
from ephemvis._fontdata import GLYPH_METRICS
from ephemvis.transit_wheel import (
    COLORS,
    COLORS_DARK,
    OUTER,
    _clear_inside,
    _lanes,
    _legible,
    _luminance,
    _Mark,
    _range_label,
)

DATA = json.loads((Path(__file__).parent / "data" / "transits.json").read_text(encoding="utf-8"))
YEAR, YEAR_2020, MONTH, WEEK = (DATA[k] for k in ("year_2027", "year_2020", "month", "week"))
PLACIDUS, WHOLE, UNKNOWN = (DATA[k] for k in ("placidus", "whole_sign", "unknown_time"))
NS = "{http://www.w3.org/2000/svg}"


def _draw(t=YEAR, **kw):
    if "chart" not in kw:
        kw.setdefault("rising", "Leo")
    return render_transit_wheel_svg(t, **{"theme": "light", **kw})


def _tips(svg):
    return [t.text for t in ET.fromstring(svg).iter(f"{NS}title")]


def _texts(svg):
    return ["".join(t.itertext()) for t in ET.fromstring(svg).iter(f"{NS}text")]


def _banded(svg):
    """Planets drawn as a band or ring, in drawing order."""
    return [t.split(":")[0] for t in _tips(svg) if re.match(r"\w+: \d", t)]


# -- snapshots

@pytest.mark.parametrize("theme", SNAP_THEMES)
def test_year_snapshot(theme):
    _check(f"transit_year_{theme}.svg", _draw(theme=theme, title="Sample"))


@pytest.mark.parametrize("name,transits,chart", [
    ("month", MONTH, None), ("week", WEEK, None), ("overlap", YEAR_2020, None),
    ("placidus", YEAR, PLACIDUS), ("whole_sign", YEAR, WHOLE), ("unknown_time", MONTH, UNKNOWN),
])
def test_other_snapshots(name, transits, chart):
    _check(f"transit_{name}.svg", _draw(transits, **({"chart": chart} if chart else {})))


def test_rainbow_keeps_each_sign_its_color():
    """0 Aries is red whichever sign is rising."""
    def at_aries(rising):
        svg = _draw(rising=rising, theme="rainbow")
        # The first arc of the zodiac ring starts at 0 Aries.
        return re.search(r'id="haloz-0-[^>]+><stop stop-color="(#\w{6})"', svg)[1]
    assert at_aries("Leo") == at_aries("Capricorn") == "#f68e8e"


# -- which planets

def test_default_tracks_follow_the_length_of_the_range():
    assert _banded(_draw(YEAR)) == ["Jupiter", "Saturn", "Uranus", "Neptune", "Pluto", "Mars", "Venus", "Mercury"]
    assert set(_banded(_draw(MONTH))) == set(COLORS)                     # all ten
    assert _banded(_draw(WEEK)) == ["Moon", "Venus", "Mercury", "Sun"]   # the rest are glyphs alone


def test_week_places_every_outer_planet():
    """A glyph each, with its degree; the planet that turns that week shows its station instead."""
    tips = _tips(_draw(WEEK))
    standing = [t.split(" at ")[0] for t in tips if " at " in t]
    assert sorted(standing) == ["Jupiter", "Mars", "Neptune", "Pluto", "Saturn"]
    assert not [t for t in tips if t.split()[0] in OUTER and re.search(r" (start|end),", t)]
    assert "Uranus" in [t.split(" at ")[0] for t in _tips(_draw(WEEK, show_stations=False)) if " at " in t]
    assert not [t for t in _tips(_draw(MONTH)) if " at " in t]
    root = ET.fromstring(_draw(WEEK))
    assert not [c for c in root.iter(f"{NS}circle") if (c.findtext(f"{NS}title") or "").split(" ")[0] in OUTER]
    assert any(t.endswith("5°06′ to2°29′ ℞") for t in _texts(_draw(WEEK)))          # Mars, retrograde


def test_a_fast_planet_keeps_its_band_in_a_week():
    svg = _draw(WEEK, bands=["Moon", "Pluto"], rings=[])
    assert _banded(svg) == ["Moon"]
    assert [t for t in _tips(svg) if t.startswith("Moon start")] and [t for t in _tips(svg) if t.startswith("Pluto at")]


def test_week_shows_one_outer_station():
    tips = _tips(_draw(WEEK))
    turns = [t for t in tips if "turns" in t and t.split()[0] in OUTER]
    assert turns == ["Uranus turns direct, Feb 8, 1°41′ Gemini, house 11"]
    assert not [t for t in _tips(_draw(WEEK, show_stations=False)) if "turns" in t]
    # Data that leaves the outer planets out still marks the station.
    lean = {**WEEK, "bodies": {n: b for n, b in WEEK["bodies"].items() if n not in OUTER},
            "station_marks": [{"body": "Uranus", **WEEK["bodies"]["Uranus"]["stations"][0]}]}
    assert [t for t in _tips(_draw(lean)) if "turns" in t and t.split()[0] in OUTER] == turns


def test_caller_chooses_bands_and_rings():
    svg = _draw(bands=["Saturn"], rings=["Sun", "Mars"])
    assert _banded(svg) == ["Saturn", "Sun", "Mars"]
    assert "Mars" not in _banded(_draw(bands=[]))[3:]
    assert _banded(_draw(bands=["Mars"])) == ["Mars", "Venus", "Mercury"]   # not drawn twice
    only = {**YEAR, "bodies": {"Sun": YEAR["bodies"]["Sun"]}}
    assert _banded(_draw(only)) == ["Sun"]                                  # asked for, so drawn


@pytest.mark.parametrize("kw,words", [
    ({"bands": ["Mars"], "rings": ["Mars"]}, "both"),
    ({"bands": ["Chiron"]}, "Chiron"),
    ({"rings": ["Sun", "Moon", "Mars", "Venus", "Mercury", "Jupiter", "Saturn"], "bands": []}, "room for 6"),
    ({"rising": "Leo", "chart": WHOLE}, "exactly one"),
    ({"rising": None}, "exactly one"),
    ({"rising": "Ophiuchus"}, "Ophiuchus"),
    ({"show_labels": "some"}, "some"),
    ({"colors": {"Mars": "red;}*{display:none"}}, "Mars"),
    ({"theme": "beige"}, "beige"),
    ({"chart": {**WHOLE, "zodiac": "sidereal"}}, "sidereal"),
])
def test_bad_arguments_are_refused(kw, words):
    with pytest.raises(ValueError, match=words):
        _draw(**kw)


def test_overlapping_planets_get_their_own_lanes():
    arcs = {n: (b["low"], b["high"]) for n, b in YEAR_2020["bodies"].items() if n in OUTER[1:]}
    lanes = _lanes(arcs)
    assert [lanes[n] for n in ("Pluto", "Saturn", "Jupiter")] == [(0, 3), (1, 3), (2, 3)]   # farthest outside
    assert lanes["Uranus"] == (0, 1)                                        # alone, so full width
    assert _lanes({"a": (355.0, 365.0), "b": (3.0, 6.0)}) == {"a": (0, 2), "b": (1, 2)}   # over 0 Aries


def _radii(svg, name):
    """(inner, outer) radius of a planet's band."""
    band = next(p for p in ET.fromstring(svg).iter(f"{NS}polygon")
                if (p.findtext(f"{NS}title") or "").startswith(f"{name}: "))
    r = [math.hypot(*map(float, pt.split(","))) for pt in band.get("points").split()]
    return min(r), max(r)


def _symbol(svg, name):
    return next(t for t in ET.fromstring(svg).iter(f"{NS}text")
                if (t.findtext(f"{NS}title") or "").split(" ")[0] == name)


def test_overlapping_planets_stack_inward_at_full_width():
    svg = _draw(YEAR_2020)
    pluto, saturn, jupiter = (_radii(svg, n) for n in ("Pluto", "Saturn", "Jupiter"))
    assert pluto[0] > saturn[1] and saturn[0] > jupiter[1] > _radii(svg, "Mars")[1]
    assert all(hi - lo == pytest.approx(20, abs=0.5) for lo, hi in (pluto, saturn, jupiter))
    assert any(t.startswith("♇") and "Oct 4" in t for t in _texts(svg))     # their labels say whose they are
    assert not [t for t in _texts(svg) if t.startswith("♅") and "Aug 15" in t]


def test_week_puts_ring_symbols_outside_their_bands():
    svg = _draw(WEEK)
    for name in ("Moon", "Venus", "Mercury", "Sun"):
        t = _symbol(svg, name)
        assert math.hypot(float(t.get("x")), float(t.get("y"))) > _radii(svg, name)[1] + 10


def test_ring_symbols_go_outside_where_there_is_room():
    def outside(svg, name):
        t = _symbol(svg, name)
        return math.hypot(float(t.get("x")), float(t.get("y"))) > _radii(svg, name)[1] + 10
    year = _draw(YEAR)
    assert outside(year, "Mars") and outside(year, "Venus")
    assert not outside(year, "Mercury")                     # Venus circles the whole wheel around it
    assert outside(_draw(MONTH), "Moon")


@pytest.mark.parametrize("transits,names", [(YEAR, ["Mars", "Venus", *OUTER[1:]]), (WEEK, list(COLORS))])
@pytest.mark.parametrize("who", [{"rising": "Leo"}, {"chart": PLACIDUS}])
def test_symbols_beside_the_bands_are_drawn_the_same_height(transits, names, who):
    svg = _draw(transits, **who)
    heights = []
    for name in names:
        t = _symbol(svg, name)
        _, low, high, _, _ = GLYPH_METRICS[ord("".join(s for s in t.itertext() if s != t[0].text)[0])]
        heights.append(float(t.get("font-size")) * (high - low))
    assert max(heights) - min(heights) < 0.2


@pytest.mark.parametrize("who", [{"rising": "Leo"}, {"chart": PLACIDUS}])
def test_week_moves_in_the_planets_with_clear_space(who):
    svg = _draw(WEEK, **who)

    def radius(name):
        t = _symbol(svg, name)
        return math.hypot(float(t.get("x")), float(t.get("y")))
    moon = _radii(svg, "Moon")[1]
    assert all(radius(n) < moon for n in ("Mars", "Jupiter", "Pluto"))
    assert all(radius(n) > moon for n in ("Saturn", "Uranus", "Neptune"))       # the Moon's arc is in the way


def test_week_symbol_stays_on_its_band_under_the_moon():
    """With the Moon's arc just outside it all the way, Venus has no room outside its band."""
    moon = WEEK["bodies"]["Moon"]
    middle = (moon["low"] + moon["high"]) / 2.0
    venus = {**WEEK["bodies"]["Venus"], "start_lon": middle - 4, "end_lon": middle + 4, "low": middle - 4,
             "high": middle + 4}
    svg = _draw({**WEEK, "bodies": {**WEEK["bodies"], "Venus": venus}})
    t = _symbol(svg, "Venus")
    assert math.hypot(float(t.get("x")), float(t.get("y"))) < _radii(svg, "Moon")[0] - 10


def test_clear_inside_looks_at_arcs_labels_and_neighbors():
    def at(*lons):
        return [_Mark("Mars", "at", lon, None) for lon in lons]
    moon = {"low": 350.0, "high": 440.0}                                        # over 0 Aries, to 80
    assert _clear_inside(at(20, 84, 100, 345, 200), [moon], []) == [2, 4]
    assert _clear_inside(at(100, 200), [moon], [204.0]) == [0]
    assert _clear_inside(at(86, 90, 94, 120), [moon], []) == [3]                # each held back by the one before


# -- color

def test_planet_symbols_carry_the_planet_color():
    for svg in (_draw(WEEK), _draw(MONTH), _draw(YEAR)):
        for name in ("Saturn", "Venus"):
            assert re.search(r"tw-g\d+", _symbol(svg, name).get("class"))
    assert re.search(r"\.tw-g\d+\{fill:#123456", _draw(WEEK, colors={"Saturn": "#123456"}))


def test_birth_and_current_planets_share_a_color():
    svg = _draw(chart=PLACIDUS, colors={"Venus": "#123456"})
    root = ET.fromstring(svg)

    def color(cls):
        return re.search(rf"\.{cls}\{{fill:(#\w{{6}})", svg)[1]
    birth = {t.findtext(f"{NS}title").split(",")[0][6:]: t.get("class") for t in root.iter(f"{NS}text")
             if (t.findtext(f"{NS}title") or "").startswith("Birth ")}
    assert color(birth["Venus"]) == color(_symbol(svg, "Venus").get("class")) == "#123456"
    assert birth["Mars"][4:] == _symbol(svg, "Mars").get("class")[4:]       # the same number, so one color
    assert len({birth[n] for n in COLORS}) == len(COLORS)
    assert birth["Asc"] == "tw-birth"
    # The Sun and Moon are only in the birth chart here, and the key still names them.
    assert "Sun" not in _banded(svg) and {"Sun", "Moon"} <= set(_texts(svg))


@pytest.mark.parametrize("theme", [t for t in PALETTES if t != "auto"])
def test_symbol_colors_stand_out_from_the_ground(theme):
    bg = PALETTES[theme]["bg"][0]
    for color in (*COLORS.values(), *COLORS_DARK.values()):
        high, low = sorted((_luminance(_legible(color, bg)), _luminance(bg)), reverse=True)
        assert (high + 0.05) / (low + 0.05) >= 3.0


# -- houses and the birth chart

def test_house_numbers_come_from_the_cusps():
    def houses(chart):
        return {t.split(",")[0]: t.rsplit(" ", 1)[1] for t in _tips(_draw(chart=chart)) if t.startswith("Birth")}
    placidus, whole = houses(PLACIDUS), houses(WHOLE)
    assert placidus.keys() == whole.keys() and placidus != whole
    assert (placidus["Birth Asc"], whole["Birth Asc"]) == ("1", "1")


@pytest.mark.parametrize("transits", [YEAR, YEAR_2020, MONTH, WEEK])
@pytest.mark.parametrize("chart", [PLACIDUS, WHOLE, UNKNOWN])
def test_birth_planets_sit_inside_the_current_ones(transits, chart):
    svg = _draw(transits, chart=chart)
    root = ET.fromstring(svg)

    def radius(t):
        return math.hypot(float(t.get("x")), float(t.get("y")))
    birth = [radius(t) for t in root.iter(f"{NS}text") if (t.findtext(f"{NS}title") or "").startswith("Birth ")]
    assert len(birth) >= len(chart["bodies"])
    separators = [float(c.get("r")) for c in root.iter(f"{NS}circle") if c.get("fill") == "none"]
    now = min(_radii(svg, n)[0] for n in _banded(svg))
    assert any(max(birth) < r < now for r in separators)


@pytest.mark.parametrize("transits,width", [(YEAR, 24), (YEAR_2020, 24), (MONTH, 19), (WEEK, 24)])
@pytest.mark.parametrize("who", [{"rising": "Leo"}, {"chart": PLACIDUS}])
def test_ring_widths(transits, width, who):
    svg = _draw(transits, **who)
    for name in ("Venus", "Mercury"):
        low, high = _radii(svg, name)
        assert high - low == pytest.approx(width, abs=0.5)


def test_a_custom_layout_still_fits_a_birth_chart():
    ET.fromstring(_draw(chart=PLACIDUS, layout=TransitLayout(hub_radius=140, label_size=16)))


def test_unknown_birth_time_keeps_the_planets_only():
    tips, texts = _tips(_draw(chart=UNKNOWN)), _texts(_draw(chart=UNKNOWN))
    assert "Birth Sun, 24°33′ Taurus" in tips
    assert not [t for t in tips if "house" in t]
    assert not {"Asc", "MC", "1", "12"} & set(texts)


def test_whole_sign_puts_signs_on_the_cusps_and_others_center_them():
    assert "Leo, house 1" in _tips(_draw())
    assert "Leo" in _tips(_draw(chart=PLACIDUS))


# -- switches

def test_switches():
    assert not [t for t in _tips(_draw(show_eclipses=False)) if "eclipse" in t]
    assert len([t for t in _tips(_draw()) if "eclipse" in t]) == 5
    assert not [t for t in _tips(_draw(shade_retrograde=False)) if t.endswith("retrograde")]
    assert len(_texts(_draw(show_labels="none"))) < len(_texts(_draw(show_labels="stations"))) < len(_texts(_draw()))
    assert _draw(chart=WHOLE, show_key=False).count('stroke-dasharray="2 4"') == len(WHOLE["bodies"])
    assert 'stroke-dasharray="2 4"' not in _draw(chart=WHOLE, show_natal_lines=False)
    assert "#123456" in _draw(colors={"Mars": "#123456"})
    assert "My year" in _texts(_draw(center_label="My year"))
    assert _draw(layout=TransitLayout(hub_radius=140)) != _draw()
    assert ET.fromstring(_draw(size=500)).get("height") == "500"


def test_key_lists_what_the_wheel_shows():
    plain, birth = _texts(_draw()), _texts(_draw(chart=PLACIDUS))
    for words in ("Planets", "Mars", "Darker: retrograde", "Start, Jan 1", "End, Dec 31",
                  "℞ turns retrograde", "D turns direct", "Solar eclipse", "Lunar eclipse"):
        assert words in plain, words
    assert "Birth planet" not in plain and "Birth planet" in birth and "Birth angle" in birth
    assert "Birth angle" not in _texts(_draw(MONTH, chart=UNKNOWN))
    assert "Solar eclipse" not in _texts(_draw(MONTH)) + _texts(_draw(show_eclipses=False))
    assert "Turns direct" in _texts(_draw(WEEK)) and "Turns direct" not in plain
    assert "Retrograde all along" in _texts(_draw(WEEK)) and "Retrograde all along" not in plain
    bare = _draw(show_key=False)
    assert "Planets" not in _texts(bare)
    root = ET.fromstring(bare)
    assert root.get("width") == root.get("height") == "1200"


def test_auto_theme_carries_light_and_dark():
    svg = _draw(theme="auto")
    assert COLORS["Mars"] in svg and "#f0605f" in svg and "prefers-color-scheme: dark" in svg


def test_long_ranges_warn_and_add_the_year():
    long = {**YEAR, "start": "2026-07-01"}
    assert "chart data warning" in _draw(long) and "chart data warning" not in _draw()
    assert "chart data warning" not in _draw(long, show_warnings=False)
    assert "R Apr 1 '27" not in _texts(_draw()) and any("Apr 1 '27" in t for t in _texts(_draw(long)))
    assert "chart data warning" in _draw(chart={**WHOLE, "warnings": ["zone unsure"]})


@pytest.mark.parametrize("start,end,label", [
    ("2027-01-01", "2027-12-31", "2027"), ("2026-01-01", "2027-12-31", "2026–2027"),
    ("2028-02-01", "2028-02-29", "Feb 2028"), ("2027-01-01", "2027-03-31", "Jan–Mar 2027"),
    ("2027-02-08", "2027-02-14", "Feb 8–14, 2027"), ("2027-02-22", "2027-03-05", "Feb 22–Mar 5, 2027"),
    ("2026-12-28", "2027-01-03", "Dec 28, 2026 – Jan 3, 2027"), ("2027-02-08", "2027-02-08", "Feb 8, 2027"),
])
def test_center_label(start, end, label):
    from datetime import date
    assert " ".join(_range_label(date.fromisoformat(start), date.fromisoformat(end))) == label


def test_drawing_leaves_the_data_alone():
    before = copy.deepcopy((YEAR, PLACIDUS))
    _draw(chart=PLACIDUS)
    assert (YEAR, PLACIDUS) == before
