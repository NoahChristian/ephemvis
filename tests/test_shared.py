"""Rules every renderer must follow: escaping, per-SVG scoping, theme names, label placement."""
import re
import xml.etree.ElementTree as ET

import pytest
from test_decennials import _chart as _dec
from test_firdaria import _chart as _fird
from test_profection_wheel import _chart as _prof
from test_snapshots import SAMPLE_CHART, SAMPLE_CROSS, SAMPLE_OUTER
from test_transit_wheel import MONTH, WHOLE
from test_vedic_chart import _chart as _vedic
from test_wheel import _quad_chart
from test_zodiacal_releasing import _chart as _zr

import ephemvis as ev
from ephemvis._svg import text_width

NS = "{http://www.w3.org/2000/svg}"


def _vim(as_of="2003-01-01"):
    maha = {"ruler": "Moon", "start": "2000-01-01", "end": "2010-01-01",
            "age_start": 0.0, "age_end": 10.0, "subs": []}
    return {"vimshottari": {"age": 3, "as_of": as_of, "timeline": [maha],
                            "moon_nakshatra": {"name": "Rohini", "lord": "Moon"},
                            "current": {"maha": "Moon", "antar": "Mars"}}}


TITLED = {
    "wheel": lambda **k: ev.render_svg(SAMPLE_CHART, **k),
    "biwheel": lambda **k: ev.render_biwheel_svg(SAMPLE_CHART, SAMPLE_OUTER, **k),
    "profection": lambda **k: ev.render_profection_wheel_svg(_prof(), **k),
    "firdaria": lambda **k: ev.render_firdaria_svg(_fird(), **k),
    "decennials": lambda **k: ev.render_decennials_svg(_dec(), **k),
    "releasing": lambda **k: ev.render_zodiacal_releasing_svg(_zr(), **k),
    "vimshottari": lambda **k: ev.render_vimshottari_svg(_vim(), **k),
    "transit": lambda **k: ev.render_transit_wheel_svg(MONTH, chart=WHOLE, **k),
    "south": lambda **k: ev.render_vedic_square_svg(_vedic(), style="south", **k),
    "north": lambda **k: ev.render_vedic_square_svg(_vedic(), style="north", **k),
    "east": lambda **k: ev.render_vedic_square_svg(_vedic(), style="east", **k),
}
ALL = {**TITLED,
       "grid": lambda **k: ev.render_aspect_grid_svg(SAMPLE_CHART, **k),
       "synastry": lambda **k: ev.render_synastry_grid_svg(SAMPLE_CHART, SAMPLE_OUTER, SAMPLE_CROSS, **k)}


@pytest.mark.parametrize("name", TITLED)
def test_title_cannot_inject_markup(name):
    for title in ('x" onload="alert(1)', "x' onload='alert(1)", "<script>alert(1)</script>"):
        root = ET.fromstring(TITLED[name](title=title))
        for el in root.iter():
            assert "onload" not in el.attrib and not el.tag.endswith("script")


@pytest.mark.parametrize("name", TITLED)
@pytest.mark.parametrize("char", ["\x00", "\x08", "\x1b", "\ud800", "\uffff"])
def test_title_with_characters_xml_forbids(name, char):
    root = ET.fromstring(TITLED[name](title=f"a{char}b").encode("utf-8"))
    assert root.get("aria-label") == "a\ufffdb"
    if name != "profection":                                   # draws its title in the header only
        assert "a\ufffdb" in [t.text for t in root.iter(f"{NS}text")]


@pytest.mark.parametrize("text", ['" onload="alert(1)', "<script>x</script>", "a\x1bb"])
def test_body_names_and_warnings_cannot_break_the_svg(text):
    c = dict(SAMPLE_CHART, warnings=[text], bodies={**SAMPLE_CHART["bodies"], text: {"lon": 200.0}})
    for draw in (ev.render_svg, ev.render_aspect_grid_svg, lambda c: ev.render_biwheel_svg(c, c),
                 lambda c: ev.render_synastry_grid_svg(c, c, []),
                 lambda c: ev.render_transit_wheel_svg(MONTH, chart=c, center_label=text),
                 *(lambda c, s=s: ev.render_vedic_square_svg(dict(c, zodiac="sidereal"), style=s)
                   for s in ("south", "north", "east"))):
        for el in ET.fromstring(draw(c)).iter():
            assert "onload" not in el.attrib and not el.tag.endswith("script")


@pytest.mark.parametrize("name", ALL)
def test_unknown_theme_raises(name):
    with pytest.raises(ValueError, match="unknown theme 'lihgt'.*infrared"):
        ALL[name](theme="lihgt")


@pytest.mark.parametrize("name", ["wheel", "biwheel", "transit"])
@pytest.mark.parametrize("theme", ["light", "auto", "infrared"])
def test_styles_and_ids_are_scoped(name, theme):
    s = ALL[name](theme=theme)
    scope = ET.fromstring(s).get("class")
    css = "".join(re.findall(r"<style>(.*?)</style>", s)[1:])        # [0] is the @font-face
    css = css.replace("@media (prefers-color-scheme: dark){", "")
    selectors = re.findall(r"([^{}]+)\{[^}]*\}", css)
    assert len(selectors) > 20
    for sel in selectors:
        assert sel.startswith(f".{scope} .") or re.fullmatch(rf"#\w+-{scope}", sel), sel
    assert all(i.endswith(scope) for i in re.findall(r'\bid="([^"]+)"', s))
    assert set(re.findall(r"url\(#([^)]+)\)", s)) <= set(re.findall(r'\bid="([^"]+)"', s))
    assert "\x00" not in s


@pytest.mark.parametrize("name", ["wheel", "biwheel", "transit"])
@pytest.mark.parametrize("theme", ["prism", "infrared", "rainbow"])
def test_ring_colors_run_on_from_arc_to_arc(name, theme):
    """Each arc of a ring starts in the color the one before it ends in, all the way around."""
    s = ALL[name](theme=theme)
    for ring in "zh":
        stops = re.findall(rf'id="halo{ring}-\d+-[^>]+><stop stop-color="(#\w{{6}})"/><stop offset="1" '
                           r'stop-color="(#\w{6})"', s)
        assert len(stops) == 36
        for (_, end), (start, _) in zip(stops, stops[1:] + stops[:1], strict=True):
            assert all(abs(int(end[i:i + 2], 16) - int(start[i:i + 2], 16)) <= 1 for i in (1, 3, 5))


def test_scope_differs_between_charts_and_themes():
    names = {ET.fromstring(s).get("class") for s in (
        ev.render_svg(SAMPLE_CHART, theme="light"), ev.render_svg(SAMPLE_CHART, theme="infrared"),
        ev.render_svg(SAMPLE_OUTER, theme="light"))}
    assert len(names) == 3


@pytest.mark.parametrize("name", ALL)
def test_text_outside_the_embedded_font_uses_one_font(name):
    s = ALL[name](**({"title": "Rāśi"} if name in TITLED else {}))
    # visible text only: a <title> tooltip is drawn by the browser
    for el in ET.fromstring(s).iter(f"{NS}text"):
        if re.search("[āśīṃ›—]", el.text or ""):
            assert "Astroglyphs" not in el.get("style", "Astroglyphs"), el.text


MISSING = ["asteroid engine unavailable: No module named 'spiceypy'",
           "Chiron: Chiron: SPK kernel not found at kernels/chiron.bsp. Generate it with fetch_kernels.py"]


@pytest.mark.parametrize("name", ["wheel", "grid", "biwheel", "synastry"])
def test_missing_asteroids_do_not_raise_the_badge(name):
    draw = {"wheel": ev.render_svg, "grid": ev.render_aspect_grid_svg,
            "biwheel": lambda c: ev.render_biwheel_svg(c, SAMPLE_OUTER),
            "synastry": lambda c: ev.render_synastry_grid_svg(c, SAMPLE_OUTER, [])}[name]
    assert "chart data warning" not in draw(dict(SAMPLE_CHART, warnings=MISSING))
    s = draw(dict(SAMPLE_CHART, warnings=MISSING + ["tz uncertain"]))
    assert "chart data warning" in s and "tz uncertain" in s and "spiceypy" not in s
    assert "chart data warning" in draw(dict(SAMPLE_CHART, warnings=["planet engine unavailable: x"]))


@pytest.mark.parametrize("mc", range(0, 360, 5))
@pytest.mark.parametrize("title", ["Demo", "Somebody Longname, 15 May 1990, New York, NY", "W" * 45])
def test_wheel_title_clears_the_mc_label(mc, title):
    c = _quad_chart()
    c["angles"] = {"asc": c["angles"]["asc"], "mc": float(mc)}
    root = ET.fromstring(ev.render_svg(c, theme="light", title=title))
    t = next(e for e in root.iter(f"{NS}text") if e.get("class") == "title")
    label = next(e for e in root.iter(f"{NS}text")
                 if e.get("class") == "anglelab" and "Midheaven" in e.findtext(f"{NS}title"))
    m = re.search(r"font-size:([\d.]+)px", t.get("style", ""))
    fs = float(m[1]) if m else 760 * 0.0197
    x, y, half = float(t.get("x")), float(t.get("y")), text_width(title, fs) / 2
    lx, ly = float(label.get("x")), float(label.get("y"))
    assert x - half >= 0 and x + half <= 760
    beside = abs(x - lx) >= half + 17                           # 17px: half the "MC" label
    below = ly - 760 * 0.0315 * 0.75 >= y + fs * 0.25           # label's cap top under the title
    assert beside or below


@pytest.mark.parametrize("name", ["firdaria", "decennials", "releasing", "vimshottari"])
def test_timeline_date_has_its_own_row(name):
    texts = list(ET.fromstring(TITLED[name]()).iter(f"{NS}text"))
    date = next(t for t in texts if re.fullmatch(r"[A-Z][a-z]+ \d+, \d{4}", t.text or ""))
    subtitle = next(t for t in texts if t.get("font-size") == "15.5")
    # the date's top edge is below the subtitle's descenders
    assert float(date.get("y")) - 13 * 0.8 > float(subtitle.get("y")) + 15.5 * 0.25


def test_timeline_date_flips_left_at_the_right_edge():
    s = ev.render_vimshottari_svg(_vim(as_of="2009-12-01"), max_age=10)
    assert re.search(r'text-anchor="end">December 1, 2009<', s)


@pytest.mark.parametrize("style", ["south", "north", "east"])
def test_vedic_badge_sits_in_the_margin(style):
    s = ev.render_vedic_square_svg(dict(_vedic(), warnings=["tz"]), style=style, size=620)
    x, y, r = map(float, re.search(r'chart data warning"><title>tz</title>'
                                   r'<circle cx="([\d.]+)" cy="([\d.]+)" r="([\d.]+)"', s).groups())
    margin = 620 * (0.07 if style == "north" else 0.06)
    assert x - r >= 620 - margin and y + r <= margin and x + r <= 620 and y - r >= 0
