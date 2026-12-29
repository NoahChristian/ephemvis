"""Draw transit wheels for a year: one for each rising sign, and one over a birth chart.

    pip install "ephemvis[compute]"
    python examples/transit_wheels.py 2027

The first run downloads de440.bsp (about 120 MB) into the current folder. The birth details
below are made up; put in your own.
"""
import sys
from pathlib import Path

from openephem import assemble, resolve
from openephem.transits import contacts, transit_arcs, year

from ephemvis import render_transit_wheel_svg

SIGNS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio",
         "Sagittarius", "Capricorn", "Aquarius", "Pisces"]

when = int(sys.argv[1]) if len(sys.argv) > 1 else 2027
out = Path("transit_wheels")
out.mkdir(exist_ok=True)

t = transit_arcs(*year(when), tz="America/New_York")
for i, sign in enumerate(SIGNS, 1):
    svg = render_transit_wheel_svg(t, rising=sign, theme="rainbow", title=f"{sign} rising")
    (out / f"{i:02d}-{sign.lower()}.svg").write_text(svg, encoding="utf-8")

birth = resolve(date=(1990, 5, 15), time=(14, 30), lat=40.7128, lon=-74.0060, tz="America/New_York")
chart = assemble(birth, house_system="Placidus",
                 bodies=["Sun", "Moon", "Mercury", "Venus", "Mars", "Jupiter", "Saturn",
                         "Uranus", "Neptune", "Pluto", "TrueNode"])
svg = render_transit_wheel_svg(t, chart=chart, theme="rainbow", title="Sample birth chart")
(out / "birth-chart.svg").write_text(svg, encoding="utf-8")

for hit in contacts(t, chart):
    if hit["event"] != "planet":
        print(hit["date"], hit["body"], hit["event"], hit["kind"], hit["aspect"], hit["point"])
print(f"wrote 13 wheels to {out}")
