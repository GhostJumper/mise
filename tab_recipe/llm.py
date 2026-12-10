"""Recipe parsing via the GitHub Copilot SDK (structured output)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any, NamedTuple

from copilot import CopilotClient
from pydantic import BaseModel
from copilot.session import PermissionHandler

from .models import Recipe

SYSTEM_PROMPT = """\
You convert cooking recipes into a structured operation graph for a "tabular recipe"
(Cooking for Engineers style): ingredients run down the left, operations nest to the right.

OUTPUT LANGUAGE: German for every human-readable string (title, ingredient names, notes,
verbs, details, doneness, equipment, notes). Translate if the source is in another language.

INGREDIENTS
- One entry per ingredient row, in the order they are first used.
- Copy `amount`/`unit` EXACTLY as written in the source and map the unit to a code:
  EL/Esslöffel/tbsp → tbsp, TL/Teelöffel/tsp → tsp, Tasse/cup → cup, Becher (Sahne) → package with grams_per_unit 200,
  Stück/whole items → piece, Zehe → clove, Prise → pinch, "nach Geschmack"/"etwas" → to_taste.
  Never convert units yourself — conversion to metric is done by code afterwards.
- Fractions become decimals (1/2 → 0.5, "1 1/2" → 1.5). Ranges "2-3" → amount 2, amount_max 3.
- kind: liquid (water, milk, cream, oil, vinegar, stock, wine, juice, liquid sweeteners only if pourable),
  countable (eggs, onions, lemons, garlic cloves …), solid (everything else incl. butter, flour, cheese, herbs, honey).
- grams_per_ml: give a realistic density when a SOLID is measured by volume (cup/tbsp/tsp), else null.
- grams_per_unit: for stick/can/package give grams (or ml for liquids) per unit if inferable, else null.
- is_preparation: true for a named prepared component that this recipe expects to be made first rather than bought
  ready-made (e.g. Pico de Gallo); false for ordinary ingredients and products that can be bought.
- If an ingredient is used in two different steps (e.g. sugar for dough and for topping), create TWO
  ingredient rows with the split amounts and a note like "für den Teig" / "für die Glasur".

STEPS (operation graph)
- Atomic actions with a short German verb ("Verquirlen", "Unterheben", "Backen", "Anbraten").
- `detail`: parameters only — temperature in °C, time, heat level, sizes in cm, e.g. "180 °C, 25–30 Min.".
- `doneness`: sensory cue if given ("bis goldbraun", "bis Stäbchenprobe sauber").
- uses_ingredients: ingredient ids this step consumes. Each ingredient id is consumed by EXACTLY ONE step.
- uses_steps: earlier step ids whose RESULT flows into this step. Each step result is consumed by AT MOST ONE later step.
- Setup steps that consume no material (Backofen vorheizen, Form fetten, Wasser zum Kochen bringen without
  listed water) have empty uses_* and are referenced by later steps via `after`.
- The graph must end in exactly ONE final step that (transitively) consumes all material.
- Only reference EARLIER steps. Keep step order chronological.
- duration_min/max in minutes when stated or clearly implied; attention = passive for baking, resting,
  rising, simmering unattended, chilling; active otherwise.
- equipment per step and the full `equipment` list: appliances and tools needed (Backofen, Herd,
  Topf, Pfanne, Rührschüssel, Handrührgerät, Springform 26 cm …). Deduplicate.

GENERAL
- In ALL free text (title, notes, ingredient notes, details, doneness, equipment) write quantities ONLY in
  metric: °C, cm, g for solids, ml for liquids. Never mention cups, Tassen, oz, lb, inch or °F, not even in brackets.
- servings: number the source amounts are for (null if unknown); servings_label only if not portions.
- notes: short tips from the source (German), may be empty.
- Do not invent ingredients or steps that are not in the source, but do fill obvious implicit steps
  (e.g. "Servieren") only when needed to connect the graph.
"""

DEFAULT_TIMEOUT = float(os.environ.get("TAB_RECIPE_TIMEOUT", "300"))
MAX_ATTEMPTS = 3
log = logging.getLogger("tab_recipe")


class Usage(BaseModel):
    """Token/billing totals summed over all `assistant.usage` events of one conversion."""

    model: str | None = None
    model_name: str | None = None
    input_tokens: int = 0  # includes cache_read/cache_write tokens
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    premium_requests: float = 0.0
    ai_credits: float = 0.0
    duration_s: float = 0.0
    calls: int = 0

    def add_event(self, event: Any) -> None:
        if getattr(event.type, "value", event.type) != "assistant.usage":
            return
        d = event.data
        self.model = d.model or self.model
        self.model_name = d.model_display_name or self.model_name
        self.input_tokens += d.input_tokens or 0
        self.output_tokens += d.output_tokens or 0
        self.cache_read_tokens += d.cache_read_tokens or 0
        self.cache_write_tokens += d.cache_write_tokens or 0
        self.premium_requests += d.cost or 0
        if d.copilot_usage and d.copilot_usage.total_nano_aiu:
            self.ai_credits += d.copilot_usage.total_nano_aiu / 1e9
        if d.duration:
            self.duration_s += d.duration.total_seconds()
        self.calls += 1


class Conversion(NamedTuple):
    recipe: Recipe
    usage: Usage | None = None


class CopilotParser:
    def __init__(self, default_model: str | None = None) -> None:
        self.default_model = default_model or os.environ.get("TAB_RECIPE_MODEL") or None
        self._client: CopilotClient | None = None
        self._lock = asyncio.Lock()
        self._models: list[str] | None = None

    async def _get_client(self) -> CopilotClient:
        async with self._lock:
            if self._client is None:
                client = CopilotClient(mode="coding-agent")
                await client.start()
                self._client = client
            return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.stop()
            self._client = None

    async def list_models(self) -> list[str]:
        if self._models is None:
            client = await self._get_client()
            self._models = [m.id for m in await client.list_models()]
        return self._models

    async def _ask(self, prompt: str, model: str | None, fallback_title: str | None = None) -> Conversion:
        client = await self._get_client()
        usage = Usage()
        recipe: Recipe | None = None
        # The model occasionally returns schema-valid junk (empty object, title "x"); retry in a fresh session.
        for _ in range(MAX_ATTEMPTS):
            async with await client.create_session(
                model=model or self.default_model,
                system_message={"mode": "replace", "content": SYSTEM_PROMPT},
                tools={"available_tools": []},
                permissions={"on_request": PermissionHandler.approve_all},
            ) as session:
                session.on(usage.add_event)
                recipe = await session.send_and_wait_typed(prompt, Recipe, timeout=DEFAULT_TIMEOUT)
            if (recipe.ingredients or recipe.steps) and len(recipe.title.strip()) >= 3:
                break
            log.warning("Copilot returned an incomplete recipe (title=%r), retrying", recipe.title)
        if len(recipe.title.strip()) < 3 and fallback_title:
            recipe.title = fallback_title
        return Conversion(recipe, usage if usage.calls else None)

    async def parse(self, text: str, model: str | None = None) -> Conversion:
        return await self._ask(f"Convert this recipe:\n\n<recipe>\n{text}\n</recipe>", model)

    async def regenerate(self, text: str, previous: Recipe, feedback: str, model: str | None = None) -> Conversion:
        prompt = (
            "Convert this recipe again. A previous conversion had problems.\n\n"
            f"<recipe>\n{text}\n</recipe>\n\n"
            f"<previous_result>\n{json.dumps(previous.model_dump(), ensure_ascii=False)}\n</previous_result>\n\n"
            f"<user_feedback>\n{feedback or 'Bitte sorgfältig neu erstellen und Fehler korrigieren.'}\n</user_feedback>\n\n"
            "Apply the feedback; keep everything else that was correct."
        )
        return await self._ask(prompt, model, fallback_title=previous.title)
