"""SQLite history: recipes with numbered versions (parse / regenerate / manual edit)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import Recipe

SCHEMA = """
CREATE TABLE IF NOT EXISTS recipes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  source_text TEXT NOT NULL,
  theme TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
  n INTEGER NOT NULL,
  doc TEXT NOT NULL,
  origin TEXT NOT NULL,
  feedback TEXT,
  model TEXT,
  usage TEXT,
  created_at TEXT NOT NULL,
  UNIQUE(recipe_id, n)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dumps(obj: dict | None) -> str | None:
    return None if obj is None else json.dumps(obj)


class Store:
    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(versions)")}
        if "usage" not in cols:  # databases created before usage tracking
            self.db.execute("ALTER TABLE versions ADD COLUMN usage TEXT")

    def create(self, source_text: str, recipe: Recipe, model: str | None, usage: dict | None = None) -> int:
        now = _now()
        with self.db:
            cur = self.db.execute(
                "INSERT INTO recipes(title, source_text, created_at, updated_at) VALUES (?,?,?,?)",
                (recipe.title, source_text, now, now),
            )
            rid = cur.lastrowid
            self.db.execute(
                "INSERT INTO versions(recipe_id, n, doc, origin, model, usage, created_at) VALUES (?,?,?,?,?,?,?)",
                (rid, 1, recipe.model_dump_json(), "parse", model, _dumps(usage), now),
            )
        return rid

    def add_version(self, rid: int, recipe: Recipe, origin: str, feedback: str | None = None,
                    model: str | None = None, usage: dict | None = None) -> int:
        now = _now()
        with self.db:
            n = self.db.execute("SELECT COALESCE(MAX(n),0)+1 FROM versions WHERE recipe_id=?", (rid,)).fetchone()[0]
            self.db.execute(
                "INSERT INTO versions(recipe_id, n, doc, origin, feedback, model, usage, created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (rid, n, recipe.model_dump_json(), origin, feedback, model, _dumps(usage), now),
            )
            self.db.execute("UPDATE recipes SET title=?, updated_at=? WHERE id=?", (recipe.title, now, rid))
        return n

    def set_theme(self, rid: int, theme: str) -> None:
        with self.db:
            self.db.execute("UPDATE recipes SET theme=? WHERE id=?", (theme, rid))

    def list(self) -> list[dict]:
        rows = self.db.execute(
            "SELECT r.id, r.title, r.updated_at, (SELECT MAX(n) FROM versions v WHERE v.recipe_id=r.id) AS versions "
            "FROM recipes r ORDER BY r.updated_at DESC, r.id DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def get(self, rid: int) -> dict | None:
        r = self.db.execute("SELECT * FROM recipes WHERE id=?", (rid,)).fetchone()
        if r is None:
            return None
        versions = self.db.execute(
            "SELECT n, origin, feedback, model, usage, created_at FROM versions WHERE recipe_id=? ORDER BY n", (rid,)
        ).fetchall()
        out = [dict(v) for v in versions]
        for v in out:
            v["usage"] = json.loads(v["usage"]) if v["usage"] else None
        return {**dict(r), "versions": out}

    def get_version(self, rid: int, n: int | None = None) -> tuple[int, Recipe] | None:
        if n is None:
            row = self.db.execute(
                "SELECT n, doc FROM versions WHERE recipe_id=? ORDER BY n DESC LIMIT 1", (rid,)
            ).fetchone()
        else:
            row = self.db.execute("SELECT n, doc FROM versions WHERE recipe_id=? AND n=?", (rid, n)).fetchone()
        if row is None:
            return None
        doc = json.loads(row["doc"])
        for ingredient in doc.get("ingredients", []):
            ingredient.setdefault("is_preparation", False)
        return row["n"], Recipe.model_validate(doc)

    def delete(self, rid: int) -> bool:
        with self.db:
            return self.db.execute("DELETE FROM recipes WHERE id=?", (rid,)).rowcount > 0
