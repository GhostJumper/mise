"""Turn a recipe operation graph into a tabular (Cooking-for-Engineers) grid."""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Recipe, Step

VIRTUAL_FINAL_ID = "_final"


@dataclass
class OpCell:
    step: Step
    rowspan: int
    depth: int


@dataclass
class Layout:
    rows: list[str]  # ingredient ids, top to bottom
    setup: list[Step]  # steps without material inputs (preheat, grease pan …)
    grid: list[list[OpCell | str | None]]  # None = flow band, "skip" = covered by rowspan
    ncols: int
    unused_rows: set[str] = field(default_factory=set)


@dataclass
class Timing:
    total_min: float
    total_max: float
    active_min: float
    active_max: float

    @property
    def known(self) -> bool:
        return self.total_max > 0


def sanitize(recipe: Recipe) -> tuple[Recipe, list[str]]:
    """Repair the graph so it can be laid out as a table.

    Guarantees: ids are unique; references point to earlier steps / existing
    ingredients; each ingredient and each step result is consumed at most once;
    steps without material inputs are only referenced via ``after``.
    """
    r = recipe.model_copy(deep=True)
    warnings: list[str] = []

    seen: set[str] = set()
    for i, ing in enumerate(r.ingredients):
        if not ing.id or ing.id in seen:
            ing.id = f"i_auto{i}"
        seen.add(ing.id)
    ing_ids = {i.id for i in r.ingredients}

    seen = set()
    for i, st in enumerate(r.steps):
        if not st.id or st.id in seen or st.id in ing_ids:
            st.id = f"s_auto{i}"
        seen.add(st.id)

    consumed_ing: set[str] = set()
    consumed_step: set[str] = set()
    earlier: list[str] = []
    material: set[str] = set()
    for st in r.steps:
        uses_i = []
        for iid in st.uses_ingredients:
            if iid in ing_ids and iid not in consumed_ing:
                uses_i.append(iid)
                consumed_ing.add(iid)
            elif iid in consumed_ing:
                warnings.append(f"Zutat {iid} wird mehrfach verwendet – nur die erste Verwendung bleibt.")
        st.uses_ingredients = uses_i

        uses_s, after = [], [a for a in st.after if a in earlier and a != st.id]
        for sid in st.uses_steps:
            if sid not in earlier or sid == st.id:
                continue
            if sid in consumed_step or sid not in material:
                after.append(sid)
            else:
                uses_s.append(sid)
                consumed_step.add(sid)
        st.uses_steps = uses_s
        st.after = list(dict.fromkeys(a for a in after if a not in uses_s))
        if st.uses_ingredients or st.uses_steps:
            material.add(st.id)
        earlier.append(st.id)

    roots = [s for s in r.steps if s.id in material and s.id not in consumed_step]
    unused = [i.id for i in r.ingredients if i.id not in consumed_ing]
    if len(roots) > 1:
        r.steps.append(Step(
            id=VIRTUAL_FINAL_ID, verb="Fertigstellen", detail=None, doneness=None,
            uses_ingredients=unused, uses_steps=[s.id for s in roots], after=[],
            duration_min=None, duration_max=None, attention="active", equipment=[],
        ))
    elif len(roots) == 1 and unused:
        roots[0].uses_ingredients.extend(unused)
    elif not roots and r.ingredients:
        r.steps.append(Step(
            id=VIRTUAL_FINAL_ID, verb="Zusammenfügen", detail=None, doneness=None,
            uses_ingredients=unused, uses_steps=[], after=[],
            duration_min=None, duration_max=None, attention="active", equipment=[],
        ))
    return r, warnings


def build_layout(recipe: Recipe) -> Layout:
    """Expects a sanitized recipe."""
    steps = {s.id: s for s in recipe.steps}
    order = {s.id: n for n, s in enumerate(recipe.steps)}
    ing_order = {i.id: n for n, i in enumerate(recipe.ingredients)}
    material = [s for s in recipe.steps if s.uses_ingredients or s.uses_steps]
    consumed = {sid for s in material for sid in s.uses_steps}
    roots = [s for s in material if s.id not in consumed]
    setup = [s for s in recipe.steps if not (s.uses_ingredients or s.uses_steps)]

    col: dict[str, int] = {}

    def column(s: Step) -> int:
        if s.id not in col:
            col[s.id] = 1 + max((column(steps[c]) for c in s.uses_steps), default=-1)
        return col[s.id]

    rows: list[str] = []
    span: dict[str, tuple[int, int]] = {}

    def visit(s: Step) -> None:
        start = len(rows)
        for c in sorted(s.uses_steps, key=order.__getitem__):
            visit(steps[c])
        rows.extend(sorted(s.uses_ingredients, key=ing_order.__getitem__))
        span[s.id] = (start, len(rows))

    for root in sorted(roots, key=lambda s: order[s.id]):
        visit(root)
        column(root)

    unused = [i.id for i in recipe.ingredients if i.id not in set(rows)]
    rows.extend(unused)
    ncols = max(col.values(), default=-1) + 1
    grid: list[list[OpCell | str | None]] = [[None] * ncols for _ in rows]
    for sid, (a, b) in span.items():
        if b <= a:
            continue
        c = col[sid]
        grid[a][c] = OpCell(steps[sid], b - a, c)
        for rr in range(a + 1, b):
            grid[rr][c] = "skip"
    return Layout(rows=rows, setup=setup, grid=grid, ncols=ncols, unused_rows=set(unused))


def compute_timing(recipe: Recipe) -> Timing:
    """Critical path (total) and summed hands-on time, in minutes."""
    fin_min: dict[str, float] = {}
    fin_max: dict[str, float] = {}
    active_min = active_max = 0.0
    for s in recipe.steps:
        dmin = s.duration_min or 0.0
        dmax = s.duration_max if s.duration_max is not None else dmin
        dmax = max(dmax, dmin)
        deps = [d for d in (*s.uses_steps, *s.after) if d in fin_min]
        fin_min[s.id] = max((fin_min[d] for d in deps), default=0.0) + dmin
        fin_max[s.id] = max((fin_max[d] for d in deps), default=0.0) + dmax
        if s.attention == "active":
            active_min += dmin
            active_max += dmax
    return Timing(
        total_min=max(fin_min.values(), default=0.0),
        total_max=max(fin_max.values(), default=0.0),
        active_min=active_min,
        active_max=active_max,
    )
