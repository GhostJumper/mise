"""FastAPI web app."""

from __future__ import annotations

import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Protocol

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from .models import Recipe
from .render import STATIC, all_themes_css, render_document, render_fragment, scale_factor, shopping_list, themes
from .storage import Store

log = logging.getLogger("mise")
ROOT = Path(__file__).resolve().parent.parent
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


class Parser(Protocol):
    """parse/regenerate return a (Recipe, Usage | None) pair, see llm.Conversion."""

    async def parse(self, text: str, model: str | None = None) -> tuple[Recipe, Any]: ...
    async def regenerate(self, text: str, previous: Recipe, feedback: str,
                         model: str | None = None) -> tuple[Recipe, Any]: ...
    async def list_models(self) -> list[str]: ...
    async def close(self) -> None: ...


class ConvertIn(BaseModel):
    text: str
    model: str | None = None


class RegenerateIn(BaseModel):
    feedback: str = ""
    version: int | None = None
    model: str | None = None


class ThemeIn(BaseModel):
    theme: str


def _check_recipe(r: Recipe) -> Recipe:
    if not r.ingredients and not r.steps:
        raise HTTPException(422, "Im Text wurde kein Rezept erkannt.")
    return r


def _used_model(usage: dict | None, requested: str | None) -> str | None:
    # The model Copilot actually ran ("auto"/default resolve to a concrete id).
    return (usage or {}).get("model") or requested


def create_app(parser: Parser | None = None, store: Store | None = None) -> FastAPI:
    if parser is None:
        from .llm import CopilotParser

        parser = CopilotParser()
    store = store or Store(os.environ.get("MISE_DB", ROOT / "data" / "recipes.db"))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await parser.close()

    app = FastAPI(title="Mise", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    def _get(rid: int, version: int | None = None) -> tuple[int, Recipe]:
        got = store.get_version(rid, version)
        if got is None:
            raise HTTPException(404, "Rezept oder Version nicht gefunden.")
        return got

    async def _llm(coro) -> tuple[Recipe, dict | None]:
        try:
            recipe, usage = await coro
            return _check_recipe(recipe), (usage.model_dump() if usage else None)
        except HTTPException:
            raise
        except TimeoutError:
            raise HTTPException(504, "Zeitüberschreitung bei Copilot – bitte erneut versuchen.")
        except Exception as exc:  # SDK/model errors surface as a readable message
            log.exception("LLM call failed")
            raise HTTPException(502, f"Copilot-Fehler: {exc}")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/themes.css", include_in_schema=False)
    async def themes_css() -> Response:
        return Response(all_themes_css(), media_type="text/css")

    @app.get("/api/themes")
    async def list_themes() -> list[dict]:
        return [
            {"id": k, "name": t["name"], "tagline": t["tagline"],
             "swatches": [t["ground"], t["tints"][2], t["accent"]]}
            for k, t in themes().items()
        ]

    @app.get("/api/models")
    async def list_models() -> list[str]:
        try:
            return await parser.list_models()
        except Exception:
            log.exception("list_models failed")
            return []

    @app.get("/api/recipes")
    async def list_recipes() -> list[dict]:
        return store.list()

    @app.post("/api/recipes")
    async def convert(body: ConvertIn) -> dict:
        text = body.text.strip()
        if len(text) < 20:
            raise HTTPException(422, "Bitte ein vollständiges Rezept einfügen.")
        recipe, usage = await _llm(parser.parse(text, body.model))
        rid = store.create(text, recipe, _used_model(usage, body.model), usage)
        return {"id": rid, "version": 1}

    @app.get("/api/recipes/{rid}")
    async def get_recipe(rid: int, version: int | None = None) -> dict:
        meta = store.get(rid)
        if meta is None:
            raise HTTPException(404, "Rezept nicht gefunden.")
        n, recipe = _get(rid, version)
        return {**meta, "version": n, "recipe": recipe.model_dump()}

    @app.post("/api/recipes/{rid}/regenerate")
    async def regenerate(rid: int, body: RegenerateIn) -> dict:
        meta = store.get(rid)
        if meta is None:
            raise HTTPException(404, "Rezept nicht gefunden.")
        _, previous = _get(rid, body.version)
        recipe, usage = await _llm(
            parser.regenerate(meta["source_text"], previous, body.feedback.strip(), body.model))
        n = store.add_version(rid, recipe, "regenerate", body.feedback.strip() or None,
                              _used_model(usage, body.model), usage)
        return {"id": rid, "version": n}

    @app.put("/api/recipes/{rid}")
    async def save_manual(rid: int, body: dict) -> dict:
        if store.get(rid) is None:
            raise HTTPException(404, "Rezept nicht gefunden.")
        try:
            for ingredient in body.get("ingredients", []):
                ingredient.setdefault("is_preparation", False)
            recipe = Recipe.model_validate(body)
        except ValidationError as exc:
            raise HTTPException(422, f"Ungültiges Rezept-JSON: {exc.errors(include_url=False)}")
        n = store.add_version(rid, recipe, "manual")
        return {"id": rid, "version": n}

    @app.put("/api/recipes/{rid}/theme")
    async def set_theme(rid: int, body: ThemeIn) -> dict:
        if body.theme not in themes():
            raise HTTPException(422, "Unbekanntes Farbschema.")
        store.set_theme(rid, body.theme)
        return {"ok": True}

    @app.delete("/api/recipes/{rid}")
    async def delete(rid: int) -> dict:
        if not store.delete(rid):
            raise HTTPException(404, "Rezept nicht gefunden.")
        return {"ok": True}

    @app.get("/api/recipes/{rid}/render", response_class=HTMLResponse)
    async def render(rid: int, version: int | None = None,
                     theme: str = Query("classic", pattern=r"^[a-zA-Z0-9_-]+$"),
                     servings: float | None = Query(None, gt=0, le=1000)) -> str:
        _, recipe = _get(rid, version)
        safe_theme = theme if theme in themes() else "classic"
        return render_fragment(recipe, safe_theme, servings)

    @app.get("/api/recipes/{rid}/shopping-list", response_class=PlainTextResponse)
    async def get_shopping_list(rid: int, version: int | None = None,
                                servings: float | None = Query(None, gt=0, le=1000)) -> str:
        _, recipe = _get(rid, version)
        return shopping_list(recipe, scale_factor(recipe, servings))

    @app.get("/api/recipes/{rid}/export")
    async def export(rid: int, version: int | None = None,
                     theme: str = Query("classic", pattern=r"^[a-zA-Z0-9_-]+$"),
                     servings: float | None = Query(None, gt=0, le=1000)) -> Response:
        _, recipe = _get(rid, version)
        safe_theme = theme if theme in themes() else "classic"
        title = recipe.title.lower().translate(_UMLAUTS)
        slug = re.sub(r"[^a-z0-9]+", "-", title).strip("-") or "rezept"
        return Response(
            render_document(recipe, safe_theme, servings),
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}.html"'},
        )

    return app
