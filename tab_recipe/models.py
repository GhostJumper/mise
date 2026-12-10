"""Recipe document model.

The same model is used as the structured-output schema for the LLM and as the
stored document. All fields are required (nullable where optional) because
strict structured-output providers require every property to be listed.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

UnitCode = Literal[
    # metric
    "g", "kg", "mg", "ml", "cl", "dl", "l",
    # imperial / US / German volume measures
    "tsp", "tbsp", "cup", "fl_oz", "oz", "lb", "pint", "quart", "gallon",
    # converted via grams_per_unit
    "stick", "can", "package",
    # countables / vague amounts (kept as-is)
    "piece", "clove", "pinch", "bunch", "slice", "sprig", "leaf", "handful", "to_taste",
    "none",
]

IngredientKind = Literal["liquid", "solid", "countable"]
Attention = Literal["active", "passive"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Ingredient(_Strict):
    id: str = Field(description="Stable id like 'i1', 'i2' …")
    name: str = Field(description="German ingredient name, e.g. 'Weizenmehl (Type 405)'")
    is_preparation: bool = Field(
        description="True if this is a prepared component that must be made first, not bought ready-made, e.g. Pico de Gallo",
    )
    note: str | None = Field(description="German preparation note, e.g. 'gewürfelt', 'zimmerwarm'")
    amount: float | None = Field(description="Amount exactly as written in the source (lower bound of ranges)")
    amount_max: float | None = Field(description="Upper bound if the source gives a range like '2-3', else null")
    unit: UnitCode = Field(description="Unit as written in the source, mapped to a code. Do NOT convert yourself.")
    kind: IngredientKind = Field(
        description="liquid = pourable (water, milk, oil, stock, wine, cream); "
        "countable = whole items (eggs, onions, garlic cloves); solid = everything else"
    )
    grams_per_ml: float | None = Field(
        description="Density estimate for solids measured by volume (cup/tbsp/tsp), e.g. flour 0.53, sugar 0.85"
    )
    grams_per_unit: float | None = Field(
        description="Weight (or ml for liquids) of one stick/can/package/piece if known, e.g. 1 can tomatoes = 400"
    )


class Step(_Strict):
    id: str = Field(description="Stable id like 's1', 's2' …")
    verb: str = Field(description="Short German verb/action, e.g. 'Verrühren', 'Backen', 'Anbraten'")
    detail: str | None = Field(description="German parameters: temperature in °C, time, size in cm, heat level")
    doneness: str | None = Field(description="German sensory finish cue, e.g. 'bis goldbraun'")
    uses_ingredients: list[str] = Field(description="Ingredient ids consumed by this step")
    uses_steps: list[str] = Field(description="Step ids whose result is consumed by this step")
    after: list[str] = Field(description="Non-consumed prerequisite step ids, e.g. a preheat step")
    duration_min: float | None = Field(description="Minimum duration in minutes")
    duration_max: float | None = Field(description="Maximum duration in minutes")
    attention: Attention = Field(description="active = hands-on; passive = waiting (baking, resting, simmering)")
    equipment: list[str] = Field(description="German equipment used in this step")


class Recipe(_Strict):
    title: str = Field(description="German recipe title")
    servings: float | None = Field(description="Number of servings/portions the amounts are for")
    servings_label: str | None = Field(description="German label if not portions, e.g. 'Stück', 'Kuchen (26 cm)'")
    ingredients: list[Ingredient]
    steps: list[Step]
    equipment: list[str] = Field(description="All German equipment & appliances needed, e.g. 'Backofen', 'Schneebesen'")
    notes: list[str] = Field(description="Short German tips/notes from the source; may be empty")
