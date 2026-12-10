import pytest

from tab_recipe.units import Qty, format_qty, metricize_text, to_metric

from .factories import ing


@pytest.mark.parametrize(
    ("ingredient", "expected"),
    [
        (ing("a", "Weizenmehl", 1, "cup"), "125 g"),
        (ing("a", "Zucker", 2, "tbsp"), "25 g"),
        (ing("a", "Salz", 1, "tsp"), "6 g"),
        (ing("a", "Natron", 0.25, "tsp"), "1,5 g"),
        (ing("a", "Milch", 1, "cup", kind="liquid"), "235 ml"),
        (ing("a", "Olivenöl", 2, "tbsp", kind="liquid"), "30 ml"),
        (ing("a", "Milch", 500, "g", kind="liquid"), "500 ml"),
        (ing("a", "Butter", 1, "stick"), "115 g"),
        (ing("a", "Hackfleisch", 1, "lb"), "450 g"),
        (ing("a", "Kartoffeln", 2.5, "lb"), "1,15 kg"),
        (ing("a", "Wasser", 1.5, "l", kind="liquid"), "1,5 l"),
        (ing("a", "Tomaten", 1, "can", grams_per_unit=400), "400 g"),
        (ing("a", "Kokosmilch", 1, "can", kind="liquid"), "1 Dose"),
        (ing("a", "Eier", 2, "piece", kind="countable"), "2"),
        (ing("a", "Knoblauch", 2, "clove", kind="countable", amount_max=3), "2–3 Zehen"),
        (ing("a", "Muskat", 1, "pinch"), "1 Prise"),
        (ing("a", "Pfeffer", None, "to_taste"), "nach Geschmack"),
        (ing("a", "Petersilie", 0.5, "cup", grams_per_ml=0.25), "30 g"),
    ],
)
def test_metric_conversion(ingredient, expected):
    assert format_qty(to_metric(ingredient)) == expected


def test_table_density_beats_llm_and_word_end_matching():
    # LLM density ignored for known staples; "reis" must not match "Preiselbeeren".
    assert format_qty(to_metric(ing("a", "Weizenmehl", 1, "cup", grams_per_ml=1.0))) == "125 g"
    assert format_qty(to_metric(ing("a", "Preiselbeeren", 1, "cup", grams_per_ml=0.6))) == "140 g"


def test_scaling_counts_and_metric():
    assert format_qty(Qty(2, None, "piece").scaled(0.75)) == "1½"
    assert format_qty(to_metric(ing("a", "Mehl", 250, "g")).scaled(3)) == "750 g"
    assert format_qty(Qty(None, None, "to_taste").scaled(2)) == "nach Geschmack"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Bake at 350°F for 25 min", "Bake at 175 °C for 25 min"),
        ("Ofen auf 425 F vorheizen", "Ofen auf 220 °C vorheizen"),
        ("9x13 inch pan", "23 × 33 cm pan"),
        ("in 1-inch cubes", "in 2,5 cm cubes"),
        ("8 oz Käse", "225 g Käse"),
        ("180 °C, 20 Min.", "180 °C, 20 Min."),
        ("175 °C (350 °F)", "175 °C"),
        ("Kastenform 10 x 20 cm (4 x 8 inch)", "Kastenform 10 x 20 cm"),
        ("Pan (9 inch)", "Pan (23 cm)"),
        ("nur 1/2 Tasse Zucker verwenden", "nur 100 g Zucker verwenden"),
        ("1 1/2 cups milk", "350 ml milk"),
        ("mit 2 EL Öl beträufeln", "mit 30 ml Öl beträufeln"),
        ("½ TL Salz", "3 g Salz"),
        ("1 lb Hackfleisch", "450 g Hackfleisch"),
    ],
)
def test_metricize_text(text, expected):
    assert metricize_text(text) == expected


def test_metricize_text_uses_ingredient_density():
    assert metricize_text("0,5 Tasse für weniger süß", 0.85) == "100 g für weniger süß"
