# Tab-Rezept

Füge ein beliebiges Rezept ein (jede Sprache, Cups/oz/°F …) und erhalte ein
**tabellarisches Rezept** im Stil von [Cooking for Engineers](https://www.cookingforengineers.com/)
bzw. [tabularrecipe.com](https://tabularrecipe.com): Zutaten links, Arbeitsschritte
verschachtelt rechts – plus Zutaten- und Geräteübersicht. Ausgabe auf Deutsch,
Mengen immer metrisch.

Das Parsen übernimmt **GitHub Copilot** über das
[Copilot SDK](https://github.com/microsoft/copilot-sdk); Umrechnung, Layout und
Rendering passieren deterministisch im Code.

## Funktionen

- Rezepttext → Operationsgraph (Copilot, strukturierte JSON-Ausgabe) → Tabelle
- **Metrisch:** Flüssigkeiten in ml, alles andere in g; Stückzutaten (Eier, Zwiebeln,
  Zehen, Prisen) bleiben Stück. °F → °C, Zoll → cm auch im Fließtext.
- Übersicht: aggregierte Zutatenliste, Geräte & Utensilien, Hinweise
- Kopierbare Einkaufsliste: summiert gleiche Zutaten, skaliert mit den Portionen und trennt Einkäufe von selbst zuzubereitenden Komponenten
- Gesamtzeit (kritischer Pfad) und aktive Zeit; Wartezeiten schraffiert
- Portionen skalieren
- 12 Farbschemata von tabularrecipe.com
- Export: PNG, Drucken/PDF, eigenständige HTML-Datei (Fonts eingebettet)
- Verlauf mit Versionen: **neu generieren** mit Korrekturhinweis oder JSON manuell bearbeiten
- Pro Version: verwendetes Modell, Ein-/Ausgabe-Tokens, Premium-Requests, AI Credits und Dauer
  (aus den `assistant.usage`-Events des SDK)

## Modell

Ohne Auswahl nutzt Copilot sein Standardmodell (derzeit Claude Sonnet 5.5). Ändern lässt es sich
pro Umwandlung über das Auswahlfeld „Modell“ oder dauerhaft mit `TAB_RECIPE_MODEL`, z. B.
`$env:TAB_RECIPE_MODEL="gpt-6.2-sol"; uv run tab-recipe`. Eine Umwandlung kostet typischerweise
einen Premium-Request (je nach Modell-Multiplikator) bei rund 4–6 k Eingabe- und 1–3 k Ausgabe-Tokens.

## Voraussetzungen

- [uv](https://docs.astral.sh/uv/)
- Ein GitHub-Konto mit Copilot-Zugang. Das SDK nutzt den angemeldeten Copilot-CLI-Benutzer
  (`copilot` einmal starten und `/login` ausführen) oder ein Token in `GH_TOKEN`/`GITHUB_TOKEN`.

## Starten

```powershell
uv sync
uv run tab-recipe            # http://127.0.0.1:8000
uv run tab-recipe --port 9000
```

Zum Beenden `Strg+C` im Server-Terminal drücken oder aus einem zweiten Terminal
im selben Projekt `uv run tab-recipe stop` ausführen. Bei abweichendem Host oder
Port dieselben Optionen wie beim Start angeben, z. B.
`uv run tab-recipe stop --port 9000`.

`uv.lock` gehört ins Git-Repository. Die lokale SQLite-Datenbank unter `data/`,
die virtuelle Umgebung und `.env`-Dateien werden ignoriert.

Optionale Umgebungsvariablen:

| Variable             | Bedeutung                                         |
| -------------------- | ------------------------------------------------- |
| `TAB_RECIPE_MODEL`   | Standardmodell (sonst Copilot-Standard)           |
| `TAB_RECIPE_TIMEOUT` | Timeout pro Copilot-Anfrage in Sekunden (300)     |
| `TAB_RECIPE_DB`      | Pfad zur SQLite-Datenbank (`data/recipes.db`)     |

## Tests

```powershell
uv run pytest
```

## Aufbau

| Datei                      | Aufgabe                                                        |
| -------------------------- | -------------------------------------------------------------- |
| `tab_recipe/models.py`     | Rezeptschema (auch Schema für die strukturierte LLM-Ausgabe)   |
| `tab_recipe/llm.py`        | Copilot-SDK-Anbindung und System-Prompt                        |
| `tab_recipe/units.py`      | Metrische Umrechnung, Dichtetabelle, deutsche Formatierung     |
| `tab_recipe/layout.py`     | Graph reparieren, Tabellenraster berechnen, Zeiten             |
| `tab_recipe/render.py`     | HTML-Fragment / eigenständiges Dokument, Farbschemata          |
| `tab_recipe/storage.py`    | SQLite-Verlauf mit Versionen                                   |
| `tab_recipe/app.py`        | FastAPI-App                                                    |
| `tab_recipe/static/`       | Oberfläche, Fonts (Fontsource, OFL), html-to-image (MIT)       |

Tabellenlayout nach Michael Chu (Cooking for Engineers); Farbschemata nach tabularrecipe.com.
