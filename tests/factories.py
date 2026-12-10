from tab_recipe.models import Ingredient, Recipe, Step


def ing(id, name, amount, unit, kind="solid", **kw):
    return Ingredient(
        id=id, name=name, is_preparation=kw.get("is_preparation", False), note=kw.get("note"),
        amount=amount, amount_max=kw.get("amount_max"),
        unit=unit, kind=kind, grams_per_ml=kw.get("grams_per_ml"), grams_per_unit=kw.get("grams_per_unit"),
    )


def step(id, verb, ings=(), steps=(), after=(), dmin=None, dmax=None, attention="active", **kw):
    return Step(
        id=id, verb=verb, detail=kw.get("detail"), doneness=kw.get("doneness"),
        uses_ingredients=list(ings), uses_steps=list(steps), after=list(after),
        duration_min=dmin, duration_max=dmax, attention=attention, equipment=list(kw.get("equipment", [])),
    )


def pancakes() -> Recipe:
    return Recipe(
        title="Pfannkuchen",
        servings=4,
        servings_label=None,
        ingredients=[
            ing("i1", "Weizenmehl", 1.5, "cup"),
            ing("i2", "Zucker", 2, "tbsp"),
            ing("i3", "Salz", 0.5, "tsp"),
            ing("i4", "Milch", 1.25, "cup", kind="liquid"),
            ing("i5", "Eier", 2, "piece", kind="countable"),
            ing("i6", "Butter", 3, "tbsp", note="geschmolzen"),
        ],
        steps=[
            step("s0", "Pfanne erhitzen", dmin=3, detail="mittlere Hitze"),
            step("s1", "Vermischen", ings=["i1", "i2", "i3"], dmin=2, equipment=["Rührschüssel"]),
            step("s2", "Verquirlen", ings=["i4", "i5", "i6"], dmin=2, equipment=["Schneebesen"]),
            step("s3", "Verrühren", steps=["s1", "s2"], dmin=2),
            step("s4", "Ruhen lassen", steps=["s3"], dmin=10, attention="passive"),
            step("s5", "Ausbacken", steps=["s4"], after=["s0"], dmin=15, dmax=20, detail="350°F pan, 2 Min. je Seite",
                 doneness="bis goldbraun", equipment=["Pfanne"]),
        ],
        equipment=["Pfanne", "Herd"],
        notes=["Teig nicht zu lange rühren."],
    )
