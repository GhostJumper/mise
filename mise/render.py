"""Render a recipe as themed HTML (fragment or standalone document)."""

from __future__ import annotations

import base64
import json
import re
from functools import lru_cache
from html import escape
from pathlib import Path

from .layout import OpCell, Timing, build_layout, compute_timing, sanitize
from .models import Ingredient, Recipe
from .units import Qty, density_for, format_qty, metricize_text, to_metric

PKG = Path(__file__).parent
STATIC = PKG / "static"
DEFAULT_THEME = "classic"


@lru_cache
def themes() -> dict[str, dict]:
    return json.loads((PKG / "themes.json").read_text(encoding="utf-8"))


def theme_css(theme_id: str) -> str:
    t = themes()[theme_id]
    tints = "\n".join(
        f"  --rgf-tint-{i}: {c};\n  --rgf-on-{i}: {t['onTints'][i]};" for i, c in enumerate(t["tints"])
    )
    return f""".rgf.rgf--{theme_id} {{
  --rgf-ground: {t['ground']};
  --rgf-surface: {t['surface']};
  --rgf-surface-alt: {t['surfaceAlt']};
  --rgf-ink: {t['ink']};
  --rgf-ink-soft: {t['inkSoft']};
  --rgf-rule: {t['rule']};
  --rgf-accent: {t['accent']};
  --rgf-qty: {t['qty']};
{tints}
  --rgf-font: {t['font']};
  --rgf-title-font: {t['titleFont']};
  --rgf-mono: {t['monoFont']};
  --rgf-radius: {t['radius']};
  --rgf-gap: {t['gap']};
  --rgf-shadow: {t['shadow']};
  --rgf-title-tracking: {t['titleTracking']};
  --rgf-verb-case: {t['verbCase']};
  --rgf-verb-variant: {t['verbVariant']};
  --rgf-verb-tracking: {t['verbTracking']};
}}
"""


def all_themes_css() -> str:
    return "\n".join(theme_css(t) for t in themes())


# --- formatting helpers ----------------------------------------------------


def fmt_minutes(m: float) -> str:
    m = int(round(m))
    if m < 60:
        return f"{m} Min."
    h, rest = divmod(m, 60)
    return f"{h} Std." + (f" {rest} Min." if rest else "")


def fmt_range(a: float, b: float) -> str:
    if round(a) == round(b):
        return fmt_minutes(a)
    if a < 60 and b < 60:
        return f"{int(round(a))}–{int(round(b))} Min."
    return f"{fmt_minutes(a)} – {fmt_minutes(b)}"


def fmt_servings(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.1f}".replace(".", ",")


def _e(s: str | None) -> str:
    return escape(metricize_text(s) or "")


def equipment_list(recipe: Recipe) -> list[str]:
    seen: dict[str, str] = {}
    for item in [*recipe.equipment, *(e for s in recipe.steps for e in s.equipment)]:
        key = item.strip().lower()
        if key and key not in seen:
            seen[key] = item.strip()
    return list(seen.values())


def scale_factor(recipe: Recipe, servings: float | None) -> float:
    if servings and recipe.servings and servings > 0:
        return servings / recipe.servings
    return 1.0


def ingredient_qty(ing: Ingredient, factor: float) -> Qty:
    return to_metric(ing).scaled(factor)


def overview(recipe: Recipe, factor: float) -> list[tuple[str, str]]:
    """Aggregate ingredients by name (an ingredient split across steps appears once)."""
    groups: dict[str, tuple[str, dict[str, Qty]]] = {}
    for ing in recipe.ingredients:
        key = re.sub(r"\s+", " ", ing.name.strip().lower())
        name, by_unit = groups.setdefault(key, (ing.name.strip(), {}))
        q = ingredient_qty(ing, factor)
        if q.unit in by_unit and q.value is not None and by_unit[q.unit].value is not None:
            prev = by_unit[q.unit]
            lo = prev.value + q.value
            hi = None
            if prev.value_max is not None or q.value_max is not None:
                hi = (prev.value_max or prev.value) + (q.value_max or q.value)
            by_unit[q.unit] = Qty(lo, hi, q.unit)
        else:
            by_unit.setdefault(q.unit, q)
    out = []
    for name, by_unit in groups.values():
        amounts = [format_qty(q) for q in by_unit.values()]
        out.append((name, " + ".join(a for a in amounts if a)))
    return out


def shopping_list(recipe: Recipe, factor: float = 1.0) -> str:
    """Return a copy-ready list of buyable ingredients and components to prepare."""
    groups: dict[tuple[bool, str], tuple[str, dict[str, Qty]]] = {}
    for ing in recipe.ingredients:
        key = (ing.is_preparation, re.sub(r"\s+", " ", ing.name.strip().lower()))
        name, by_unit = groups.setdefault(key, (ing.name.strip(), {}))
        q = ingredient_qty(ing, factor)
        if q.unit in by_unit and q.value is not None and by_unit[q.unit].value is not None:
            prev = by_unit[q.unit]
            lo = prev.value + q.value
            hi = None
            if prev.value_max is not None or q.value_max is not None:
                hi = (prev.value_max or prev.value) + (q.value_max or q.value)
            by_unit[q.unit] = Qty(lo, hi, q.unit)
        else:
            by_unit.setdefault(q.unit, q)

    sections = []
    for is_preparation, heading in ((False, "EINKAUFEN"), (True, "VORHER SELBST ZUBEREITEN")):
        lines = []
        for (preparation, _), (name, by_unit) in groups.items():
            if preparation != is_preparation:
                continue
            amounts = " + ".join(filter(None, (format_qty(q) for q in by_unit.values())))
            lines.append(f"- {amounts} {name}".strip())
        if lines:
            sections.append("\n".join([heading, *lines]))
    return "\n\n".join(sections)


# --- HTML --------------------------------------------------------------------


def _ing_cell(ing: Ingredient, factor: float, alt: bool) -> str:
    qty = format_qty(ingredient_qty(ing, factor))
    dens = None if ing.kind == "liquid" else density_for(ing)
    note = f' <span class="rgf__note">{escape(metricize_text(ing.note, dens) or "")}</span>' if ing.note else ""
    q = f'<span class="rgf__qty">{escape(qty)}</span>' if qty else ""
    cls = "rgf__ing rgf__ing--alt" if alt else "rgf__ing"
    return f'<td class="{cls}">{q}<span class="rgf__name">{_e(ing.name)}</span>{note}</td>'


def _tint(depth: int, ncols: int) -> int:
    # Spread the 5-step colour ramp over however many columns the table has.
    if ncols <= 5:
        return depth
    return round(depth * 4 / (ncols - 1))


def _op_cell(cell: OpCell, ncols: int) -> str:
    s = cell.step
    passive = s.attention == "passive"
    cls = f"rgf__op rgf__op--d{_tint(cell.depth, ncols)}" + (" rgf__op--passive" if passive else "")
    detail = s.detail
    if not detail and s.duration_min:
        detail = fmt_range(s.duration_min, s.duration_max or s.duration_min)
    parts = [f'<span class="rgf__verb">{_e(s.verb)}</span>']
    if detail:
        parts.append(f'<span class="rgf__detail">{_e(detail)}</span>')
    if s.doneness:
        parts.append(f'<span class="rgf__cue">{_e(s.doneness)}</span>')
    if passive:
        parts.append('<span class="rgf__tag">Wartezeit</span>')
    rs = f' rowspan="{cell.rowspan}"' if cell.rowspan > 1 else ""
    return f'<td class="{cls}"{rs}>{"".join(parts)}</td>'


def _facts(recipe: Recipe, servings: float | None, timing: Timing, n_steps: int) -> str:
    items = []
    if servings:
        label = recipe.servings_label or "Portionen"
        items.append(f'<li class="rgf__fact rgf__fact--hero"><b>{fmt_servings(servings)}</b> {escape(label)}</li>')
    if timing.known:
        items.append(f'<li class="rgf__fact rgf__fact--hero"><b>{fmt_range(timing.total_min, timing.total_max)}</b> gesamt</li>')
        if timing.active_max > 0:
            items.append(f'<li class="rgf__fact"><b>{fmt_range(timing.active_min, timing.active_max)}</b> aktiv</li>')
    items.append(f'<li class="rgf__fact"><b>{len(recipe.ingredients)}</b> Zutaten</li>')
    items.append(f'<li class="rgf__fact"><b>{n_steps}</b> Schritte</li>')
    return f'<ul class="rgf__facts">{"".join(items)}</ul>'


def render_fragment(recipe: Recipe, theme: str = DEFAULT_THEME, servings: float | None = None) -> str:
    if theme not in themes():
        theme = DEFAULT_THEME
    clean, _ = sanitize(recipe)
    factor = scale_factor(clean, servings)
    shown_servings = servings if factor != 1.0 else clean.servings
    layout = build_layout(clean)
    timing = compute_timing(clean)
    ings = {i.id: i for i in clean.ingredients}

    setup_rows = []
    span = 1 + max(layout.ncols, 1)
    for s in layout.setup:
        detail = s.detail or (fmt_range(s.duration_min, s.duration_max or s.duration_min) if s.duration_min else "")
        d = f'<span class="rgf__setup-detail">{_e(detail)}</span>' if detail else ""
        tag = '<span class="rgf__tag">Wartezeit</span>' if s.attention == "passive" else ""
        setup_rows.append(
            f'<tr class="rgf__setup"><td colspan="{span}"><span class="rgf__setup-mark">vorab</span>'
            f"{_e(s.verb)}{d}{tag}</td></tr>"
        )

    body_rows = []
    for r, iid in enumerate(layout.rows):
        alt = r % 2 == 1
        tds = [_ing_cell(ings[iid], factor, alt)]
        if iid in layout.unused_rows and layout.ncols:
            tds.append(f'<td class="rgf__flow{" rgf__flow--alt" if alt else ""}" colspan="{layout.ncols}"></td>')
        else:
            for cell in layout.grid[r]:
                if cell == "skip":
                    continue
                if cell is None:
                    tds.append(f'<td class="rgf__flow{" rgf__flow--alt" if alt else ""}"></td>')
                else:
                    tds.append(_op_cell(cell, layout.ncols))
        body_rows.append(f"<tr>{''.join(tds)}</tr>")

    gear = equipment_list(clean)
    gear_html = "".join(f'<li class="rgf__gear-item">{_e(g)}</li>' for g in gear)
    ov_rows = "".join(
        f'<tr><td class="rgf__ov-qty">{escape(q)}</td><td>{_e(n)}</td></tr>' for n, q in overview(clean, factor)
    )
    notes = "".join(f"<li>{_e(n)}</li>" for n in clean.notes)
    notes_html = f'<section class="rgf__notes"><h4>Hinweise</h4><ul>{notes}</ul></section>' if notes else ""
    n_steps = sum(1 for s in clean.steps if s.id != "_final")

    return f"""<figure class="rgf rgf--{theme}">
  <figcaption class="rgf__head">
    <h3 class="rgf__title">{escape(clean.title)}</h3>
    {_facts(clean, shown_servings, timing, n_steps)}
  </figcaption>
  <hr class="rgf__hr"/>
  <table class="rgf__table"><tbody>
{''.join(setup_rows)}
{''.join(body_rows)}
  </tbody></table>
  <div class="rgf__overview">
    <section class="rgf__ov-ing"><h4>Zutaten</h4><table class="rgf__ov-table"><tbody>{ov_rows}</tbody></table></section>
    <section class="rgf__ov-gear"><h4>Geräte &amp; Utensilien</h4><ul class="rgf__gear">{gear_html}</ul></section>
  </div>
  {notes_html}
  <p class="rgf__credit">Tabellarisches Rezept nach Michael Chu (Cooking for Engineers) · Farbschema „{escape(themes()[theme]['name'])}“ nach tabularrecipe.com</p>
</figure>"""


# --- standalone export -------------------------------------------------------

_FONT_FACE_RE = re.compile(r"@font-face\{font-family:'([^']+)';[^}]*src:url\('/static/fonts/([^']+)'\)[^}]*\}")


def _embedded_fonts(theme: str) -> str:
    t = themes()[theme]
    wanted = " ".join([t["font"], t["titleFont"], t["monoFont"]])
    out = []
    for m in _FONT_FACE_RE.finditer((STATIC / "fonts.css").read_text(encoding="utf-8")):
        family, file = m.group(1), m.group(2)
        if f'"{family}"' in wanted:
            data = base64.b64encode((STATIC / "fonts" / file).read_bytes()).decode()
            out.append(m.group(0).replace(f"/static/fonts/{file}", f"data:font/woff2;base64,{data}"))
    return "\n".join(out)


def render_document(recipe: Recipe, theme: str = DEFAULT_THEME, servings: float | None = None) -> str:
    available_themes = themes()
    safe_theme = theme if theme in available_themes else DEFAULT_THEME
    safe_servings = servings if isinstance(servings, (int, float)) and float("-inf") < float(servings) < float("inf") else None
    css = (STATIC / "recipe.css").read_text(encoding="utf-8")
    bg = available_themes[safe_theme]["ground"]
    return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{escape(recipe.title)}</title>
<style>
{_embedded_fonts(safe_theme)}
{css}
{theme_css(safe_theme)}
body {{ margin: 0; padding: 2rem 1rem; background: {bg}; }}
.rgf {{ max-width: 1000px; margin: 0 auto; }}
</style></head>
<body>
{render_fragment(recipe, safe_theme, safe_servings)}
</body></html>
"""
