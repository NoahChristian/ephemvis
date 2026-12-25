"""_svg.py — small helpers shared by every renderer: escaping, scoping, text and warnings."""

from __future__ import annotations

import hashlib
import re
from datetime import date as _date

from . import _fontdata

# Stands in for the per-SVG scope name while a renderer builds its markup; scope_svg() swaps in
# the real one. esc() removes NUL from chart text, so the two never clash.
SCOPE = "\x00"

# The embedded font has no accented letters. Text that needs one is set in this stack instead.
_FALLBACK_FAMILY = _fontdata.TXT_FAMILY.split(",", 1)[1]

# Characters XML 1.0 forbids, even escaped: one of these makes the whole SVG unreadable.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

_MONTHS = ("January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December")


def esc(s) -> str:
    """Escape ``s`` for use as SVG text or inside a quoted attribute.

    Characters XML forbids (control characters, half of a surrogate pair) become U+FFFD.
    """
    s = _NOT_XML.sub("\ufffd", str(s))
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def scope_svg(svg: str) -> str:
    """Replace :data:`SCOPE` with a name unique to this drawing.

    CSS classes and gradient ids are global to an HTML page, so two inline charts would otherwise
    restyle each other. The name is a hash of the drawing, which keeps output deterministic. The
    embedded font is left out of the hash so that a font refresh does not rename every scope.
    Ten digits, because twelve would look like a MAC address to a secrets scanner.
    """
    drawing = svg.replace(_fontdata.font_face_css(), "")
    name = "ev-" + hashlib.sha256(drawing.encode("utf-8", "replace")).hexdigest()[:10]
    return svg.replace(SCOPE, name)


def font_attr(text) -> str:
    """A ``style`` attribute that sets ``text`` wholly in system fonts when the embedded font lacks
    any of its characters, else ``""``. Browsers substitute fonts per character, so "Rāśi" would
    otherwise mix embedded and system letters in one word."""
    if all(ord(ch) in _fontdata.GLYPH_METRICS for ch in str(text)):
        return ""
    return f' style="font-family:{_FALLBACK_FAMILY}"'


def text_width(text, font_size: float) -> float:
    """Estimated width of ``text``, from the embedded font's advances."""
    default = (0.6, 0, 0, 0, 0)
    return font_size * sum(_fontdata.GLYPH_METRICS.get(ord(ch), default)[0] for ch in str(text))


def asof_label(iso: str, x: float, y: float, x_max: float, ink: str) -> str:
    """The as-of date beside a timeline's age marker at ``x``: to its right, or to its left when
    the text would run past ``x_max``."""
    d = _date.fromisoformat(iso[:10])
    label = f"{_MONTHS[d.month - 1]} {d.day}, {d.year}"
    tx, anchor = x + 8, ""
    if tx + text_width(label, 13) * 1.1 > x_max:
        tx, anchor = x - 8, ' text-anchor="end"'
    return (f'<text x="{tx:.1f}" y="{y:.0f}" fill="{ink}" font-family="{_fontdata.TXT_FAMILY}" '
            f'font-size="13" font-weight="600"{anchor}>{label}</text>')


def badge_warnings(warnings) -> list[str]:
    """The warnings that merit the caution badge: all of them except missing asteroid data.

    openephem's default body list includes asteroids, so an install without their kernels reports
    this on every chart, whatever the birth data. openephem's warnings are plain strings with no
    category, hence the match on wording: text it does not recognize still raises the badge.
    """
    items = warnings if isinstance(warnings, (list, tuple)) else [warnings]
    texts = [str(w) for w in items if w]
    return [t for t in texts
            if not t.startswith("asteroid engine unavailable:") and "SPK kernel not found" not in t]
