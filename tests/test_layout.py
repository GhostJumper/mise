from tab_recipe.layout import OpCell, build_layout, compute_timing, sanitize

from .factories import ing, pancakes, step


def _spans(layout):
    out = {}
    for r, row in enumerate(layout.grid):
        for c, cell in enumerate(row):
            if isinstance(cell, OpCell):
                out[cell.step.id] = (r, r + cell.rowspan, c)
    return out


def test_pancake_layout_is_nested_and_contiguous():
    clean, warnings = sanitize(pancakes())
    lay = build_layout(clean)
    assert not warnings
    assert [s.id for s in lay.setup] == ["s0"]
    assert lay.rows == ["i1", "i2", "i3", "i4", "i5", "i6"]
    assert lay.ncols == 4
    spans = _spans(lay)
    assert spans["s1"] == (0, 3, 0)
    assert spans["s2"] == (3, 6, 0)
    assert spans["s3"] == (0, 6, 1)
    assert spans["s5"] == (0, 6, 3)


def test_late_ingredient_gets_flow_band():
    r = pancakes()
    r.ingredients.append(ing("i7", "Puderzucker", 1, "tbsp"))
    r.steps[-1].uses_ingredients.append("i7")
    lay = build_layout(sanitize(r)[0])
    row = lay.grid[lay.rows.index("i7")]
    assert row[:3] == [None, None, None]  # band runs through cols 0–2 to the final step
    assert row[3] == "skip"


def test_sanitize_repairs_double_use_and_multiple_roots():
    r = pancakes()
    r.steps[1].uses_ingredients.append("i4")  # milk consumed twice
    r.steps.append(step("s6", "Sirup erwärmen", ings=[]))
    r.ingredients.append(ing("i7", "Ahornsirup", 100, "ml", kind="liquid"))
    r.steps.append(step("s7", "Sirup köcheln", ings=["i7"], steps=["s99"]))  # second root + bad ref
    clean, warnings = sanitize(r)
    assert any("i4" in w for w in warnings)
    final = clean.steps[-1]
    assert final.id == "_final" and final.uses_steps == ["s5", "s7"]
    lay = build_layout(clean)
    spans = _spans(lay)
    assert spans["_final"] == (0, len(lay.rows), lay.ncols - 1)
    assert sorted(lay.rows) == sorted(i.id for i in clean.ingredients)


def test_timing_uses_critical_path_and_active_sum():
    t = compute_timing(sanitize(pancakes())[0])
    # s1/s2 in parallel (2) → s3 (2) → rest (10) → bake (15–20); preheat (3) is off the critical path.
    assert (t.total_min, t.total_max) == (29, 34)
    # active: 3 + 2 + 2 + 2 + 15–20
    assert (t.active_min, t.active_max) == (24, 29)
