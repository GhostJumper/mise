"""Deterministic metric conversion and German formatting.

Rule: liquids → ml, everything else → g. Whole items (eggs, onions, cloves …)
and vague amounts (Prise, nach Geschmack) stay as counts, because "1 Ei" makes
more sense in a kitchen than "58 g Ei".
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .models import Ingredient

VOLUME_ML = {
    "ml": 1.0, "cl": 10.0, "dl": 100.0, "l": 1000.0,
    "tsp": 5.0, "tbsp": 15.0, "cup": 236.6, "fl_oz": 29.57,
    "pint": 473.2, "quart": 946.4, "gallon": 3785.4,
}
MASS_G = {"mg": 0.001, "g": 1.0, "kg": 1000.0, "oz": 28.35, "lb": 453.6}

# (singular, plural) German labels for units we keep as counts.
COUNT_LABELS = {
    "piece": ("", ""),
    "none": ("", ""),
    "clove": ("Zehe", "Zehen"),
    "pinch": ("Prise", "Prisen"),
    "bunch": ("Bund", "Bund"),
    "slice": ("Scheibe", "Scheiben"),
    "sprig": ("Zweig", "Zweige"),
    "leaf": ("Blatt", "Blätter"),
    "handful": ("Handvoll", "Handvoll"),
    "stick": ("Stange", "Stangen"),
    "can": ("Dose", "Dosen"),
    "package": ("Packung", "Packungen"),
}
DEFAULT_GRAMS_PER_UNIT = {"stick": 113.0}  # US butter stick

# Grams per ml for common solids measured by volume. More specific keys first.
DENSITY_TABLE: list[tuple[tuple[str, ...], float]] = [
    (("puderzucker", "powdered sugar", "icing sugar", "confectioners"), 0.50),
    (("brauner zucker", "brown sugar", "rohrzucker"), 0.93),
    (("zucker", "sugar"), 0.85),
    (("vollkornmehl", "whole wheat flour"), 0.51),
    (("speisestärke", "maisstärke", "stärke", "cornstarch", "cornflour"), 0.54),
    (("mehl", "flour"), 0.53),
    (("erdnussbutter", "peanut butter"), 1.08),
    (("butter",), 0.96),
    (("backpulver", "baking powder"), 0.80),
    (("natron", "baking soda", "bicarbonate"), 1.10),
    (("trockenhefe", "dry yeast", "instant yeast"), 0.64),
    (("meersalz", "flockensalz", "flaky salt", "kosher salt"), 0.60),
    (("salz", "salt"), 1.20),
    (("kakao", "cocoa"), 0.42),
    (("haferflocken", "oats"), 0.38),
    (("reis", "rice"), 0.85),
    (("honig", "honey"), 1.42),
    (("ahornsirup", "maple syrup", "sirup", "syrup"), 1.32),
    (("parmesan",), 0.40),
    (("geriebener käse", "grated cheese", "shredded cheese"), 0.45),
    (("gemahlene mandeln", "mandelmehl", "almond flour", "ground almonds"), 0.40),
    (("semmelbrösel", "paniermehl", "breadcrumbs"), 0.45),
    (("pfeffer", "pepper"), 0.50),
    (("zimt", "cinnamon"), 0.55),
    (("schokoladenstückchen", "chocolate chips", "schokotropfen"), 0.72),
]
FALLBACK_DENSITY = 0.70


@dataclass
class Qty:
    """A quantity in canonical metric form."""

    value: float | None
    value_max: float | None
    unit: str  # "g", "ml" or a count unit code from COUNT_LABELS / "to_taste"

    def scaled(self, factor: float) -> "Qty":
        if self.unit == "to_taste" or self.value is None:
            return self
        return Qty(self.value * factor, None if self.value_max is None else self.value_max * factor, self.unit)


def _ends_word(key: str, text: str) -> bool:
    # German compounds end in their head noun (Weizenmehl, Meersalz), so match
    # keys at word ends — avoids "reis" in "Preiselbeeren".
    return re.search(re.escape(key) + r"(?![a-zäöüß])", text) is not None


def density_for(ing: Ingredient) -> float:
    name = ing.name.lower()
    for keys, density in DENSITY_TABLE:
        if any(_ends_word(k, name) for k in keys):
            return density
    if ing.grams_per_ml and 0.05 < ing.grams_per_ml < 3:
        return ing.grams_per_ml
    return FALLBACK_DENSITY


def to_metric(ing: Ingredient) -> Qty:
    unit, amt, amt_max = ing.unit, ing.amount, ing.amount_max
    if unit == "to_taste" or (amt is None and unit not in COUNT_LABELS):
        return Qty(None, None, "to_taste")
    if amt is None:
        return Qty(None, None, unit)

    def conv(factor: float) -> tuple[float, float | None]:
        return amt * factor, None if amt_max is None else amt_max * factor

    liquid = ing.kind == "liquid"
    if unit in MASS_G:
        v, vm = conv(MASS_G[unit])
        # Liquids given by weight → ml (≈ water density).
        return Qty(v, vm, "ml" if liquid else "g")
    if unit in VOLUME_ML:
        v, vm = conv(VOLUME_ML[unit])
        if liquid:
            return Qty(v, vm, "ml")
        d = density_for(ing)
        return Qty(v * d, None if vm is None else vm * d, "g")
    if unit in ("stick", "can", "package"):
        per = ing.grams_per_unit or DEFAULT_GRAMS_PER_UNIT.get(unit)
        if per:
            v, vm = conv(per)
            return Qty(v, vm, "ml" if liquid else "g")
    return Qty(amt, amt_max, unit)


def nice_round(v: float, unit: str) -> float:
    if unit in ("g", "ml"):
        if v < 1:
            step = 0.1
        elif v < 5:
            step = 0.5
        elif v < 20:
            step = 1
        elif v < 250:
            step = 5
        elif v < 1000:
            step = 10
        else:
            step = 50
    else:
        step = 0.25
    r = round(v / step) * step
    return r if r > 0 else step


def _de_number(v: float, max_dec: int = 2) -> str:
    s = f"{v:.{max_dec}f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


_FRACTIONS = {0.25: "¼", 0.5: "½", 0.75: "¾"}


def _count_number(v: float) -> str:
    whole, frac = int(math.floor(v)), round(v - math.floor(v), 2)
    if frac in _FRACTIONS:
        return f"{whole or ''}{_FRACTIONS[frac]}"
    return _de_number(v)


def _metric_parts(v: float, unit: str) -> tuple[float, str]:
    if unit == "g" and v >= 1000:
        return v / 1000, "kg"
    if unit == "ml" and v >= 1000:
        return v / 1000, "l"
    return v, unit


def format_qty(q: Qty) -> str:
    if q.unit == "to_taste":
        return "nach Geschmack"
    if q.value is None:
        return COUNT_LABELS.get(q.unit, ("", ""))[0]
    v = nice_round(q.value, q.unit)
    vm = None if q.value_max is None else nice_round(q.value_max, q.unit)
    if q.unit in ("g", "ml"):
        big = max(v, vm or 0)
        _, disp_unit = _metric_parts(big, q.unit)
        div = 1000 if disp_unit in ("kg", "l") else 1
        num = _de_number(v / div)
        if vm is not None and vm != v:
            num += "–" + _de_number(vm / div)
        return f"{num} {disp_unit}"
    num = _count_number(v)
    if vm is not None and vm != v:
        num += "–" + _count_number(vm)
    sing, plur = COUNT_LABELS.get(q.unit, ("", ""))
    label = sing if max(v, vm or 0) <= 1 else plur
    return f"{num} {label}".strip()


# --- free-text conversion (safety net for step details) -------------------

_F_RE = re.compile(
    r"(\d{2,3})\s*(?:°\s*F\b|º\s*F\b|degrees?\s*F(?:ahrenheit)?\b|Grad\s*Fahrenheit\b|F\b(?=[\s,.;)]|$))",
    re.IGNORECASE,
)
_INCH_PAIR_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)\s*[- ]?(?:inch(?:es)?|in\.|zoll|\"|″)",
    re.IGNORECASE,
)
_INCH_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[- ]?(?:inch(?:es)?|in\.|zoll|\"|″)", re.IGNORECASE)
_OZ_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:oz|ounces?|unzen)\b", re.IGNORECASE)


def _f_to_c(f: float) -> int:
    return int(round((f - 32) * 5 / 9 / 5) * 5)


_PAREN_IMPERIAL_RE = re.compile(
    r"\s*\([^()]*(?:°\s*F|Fahrenheit|inch|Zoll|\boz\b|ounces?|\bcups?\b|Tassen?\b|\blbs?\b)[^()]*\)", re.IGNORECASE
)
_HAS_METRIC_RE = re.compile(r"\d\s*(?:°\s*C|cm|mm|g|kg|ml|l)\b")


def _cm(inches: str) -> str:
    cm = float(inches.replace(",", ".")) * 2.54
    return _de_number(round(cm * 2) / 2, 1)


_NUM = r"(\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?\s*[½¼¾⅓⅔]?|[½¼¾⅓⅔])"
_VOL_WORDS = [
    (r"cups?|Tassen?", 236.6),
    (r"tablespoons?|tbsps?\.?|Esslöffel|EL", 15.0),
    (r"teaspoons?|tsps?\.?|Teelöffel|TL", 5.0),
    (r"fl\.?\s*oz|fluid\s+ounces?", 29.57),
    (r"pints?", 473.2),
    (r"quarts?", 946.4),
]
_VOL_RE = re.compile(
    _NUM + r"\s*(" + "|".join(w for w, _ in _VOL_WORDS) + r")(?![A-Za-zäöüß])(\s+[A-Za-zÄÖÜäöüß-]+)?",
    re.IGNORECASE,
)
_LB_RE = re.compile(_NUM + r"\s*(?:lbs?\.?|pounds?)(?![A-Za-z])", re.IGNORECASE)
_UNICODE_FRAC = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3}


def _parse_num(s: str) -> float:
    s = s.strip()
    frac = 0.0
    if s and s[-1] in _UNICODE_FRAC:
        frac, s = _UNICODE_FRAC[s[-1]], s[:-1].strip()
    if not s:
        return frac
    if "/" in s:
        parts = s.split()
        whole = float(parts[0]) if len(parts) == 2 else 0.0
        n, d = parts[-1].split("/")
        return whole + float(n) / float(d) + frac
    return float(s.replace(",", ".")) + frac


def _table_density(word: str) -> float | None:
    word = word.lower()
    for keys, density in DENSITY_TABLE:
        if any(_ends_word(k, word) for k in keys):
            return density
    return None


def _vol_sub(m: re.Match, density: float | None) -> str:
    ml = _parse_num(m.group(1)) * next(f for w, f in _VOL_WORDS if re.fullmatch(w, m.group(2), re.IGNORECASE))
    tail = m.group(3) or ""
    d = _table_density(tail) if tail.strip() else None
    d = d or density
    q = Qty(ml * d, None, "g") if d else Qty(ml, None, "ml")
    return format_qty(q) + tail


def metricize_text(text: str | None, density: float | None = None) -> str | None:
    """Convert imperial/US units in free text to metric.

    `density` (g/ml) turns volumes into grams when the text belongs to a solid
    ingredient; a following ingredient word ("½ cup sugar") takes precedence.
    """
    if not text:
        return text
    # "175 °C (350 °F)" → "175 °C": drop bracketed imperial values next to metric ones.
    if _HAS_METRIC_RE.search(_PAREN_IMPERIAL_RE.sub("", text)):
        text = _PAREN_IMPERIAL_RE.sub("", text)
    text = _F_RE.sub(lambda m: f"{_f_to_c(float(m.group(1)))} °C", text)
    text = _INCH_PAIR_RE.sub(lambda m: f"{_cm(m.group(1))} × {_cm(m.group(2))} cm", text)
    text = _INCH_RE.sub(lambda m: f"{_cm(m.group(1))} cm", text)
    text = _VOL_RE.sub(lambda m: _vol_sub(m, density), text)
    text = _OZ_RE.sub(lambda m: format_qty(Qty(float(m.group(1).replace(",", ".")) * 28.35, None, "g")), text)
    text = _LB_RE.sub(lambda m: format_qty(Qty(_parse_num(m.group(1)) * 453.6, None, "g")), text)
    return text
