"""Write tests/data/transits.json, the saved openephem results that the transit wheel tests draw.

    python tools/make_transit_fixture.py de440s.bsp

Needs openephem with openephem.transits. The birth details are made up.
"""
import json
import sys
from datetime import date
from pathlib import Path

from openephem import assemble, resolve
from openephem.planets_skyfield import SkyfieldPlanetEngine
from openephem.transits import PLANETS, month, transit_arcs, week, year

bsp = sys.argv[1]
engine = SkyfieldPlanetEngine(bsp)
ranges = {"year_2027": year(2027), "year_2020": year(2020), "month": month(2027, 3),
          "week": week(date(2027, 2, 8))}
data = {name: transit_arcs(*days, tz="America/Los_Angeles", engine=engine) for name, days in ranges.items()}
for t in data.values():                     # the wheel does not draw sign changes
    for body in t["bodies"].values():
        body["ingresses"] = []

birth = dict(date=(1990, 5, 15), lat=40.7128, lon=-74.0060, tz="America/New_York")
bodies = [*PLANETS, "TrueNode"]
for name, clock, system in (("placidus", (14, 30), "Placidus"), ("whole_sign", (14, 30), "WholeSign"),
                            ("unknown_time", "unknown", "Placidus")):
    chart = assemble(resolve(time=clock, **birth), house_system=system, de440=bsp, bodies=bodies)
    data[name] = {k: chart[k] for k in ("zodiac", "house_system", "angles", "cusps", "bodies")} | {"warnings": []}

out = Path(__file__).resolve().parent.parent / "tests" / "data" / "transits.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
print(f"wrote {out.name}, {out.stat().st_size} bytes")
