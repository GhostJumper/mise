# Mise

[![CI](https://github.com/Unrea1/mise/actions/workflows/ci.yml/badge.svg)](https://github.com/Unrea1/mise/actions/workflows/ci.yml)
[![Docker](https://github.com/Unrea1/mise/actions/workflows/docker.yml/badge.svg)](https://github.com/Unrea1/mise/actions/workflows/docker.yml)
[![Docker Hub](https://img.shields.io/docker/v/unrea1/mise?sort=semver&label=Docker%20Hub)](https://hub.docker.com/r/unrea1/mise)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)

*Rezepte, aufgeräumt.* – benannt nach *mise en place*.

Füge ein beliebiges Rezept ein (jede Sprache, Cups/oz/°F …) und erhalte ein
**tabellarisches Rezept** im Stil von [Cooking for Engineers](https://www.cookingforengineers.com/)
bzw. [tabularrecipe.com](https://tabularrecipe.com): Zutaten links, Arbeitsschritte
verschachtelt rechts – plus Zutaten- und Geräteübersicht. Ausgabe auf Deutsch,
Mengen immer metrisch.

Das Parsen übernimmt **GitHub Copilot** über das
[Copilot SDK](https://github.com/microsoft/copilot-sdk); Umrechnung, Layout und
Rendering passieren deterministisch im Code.

## Vorschau

![Beispiel eines tabellarischen Rezepts für Chicken-Fajita-Burritos](docs/images/recipe-preview.png)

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
pro Umwandlung über das Auswahlfeld „Modell“ oder dauerhaft mit `MISE_MODEL`, z. B.
`$env:MISE_MODEL="gpt-6.2-sol"; uv run mise`. Eine Umwandlung kostet typischerweise
einen Premium-Request (je nach Modell-Multiplikator) bei rund 4–6 k Eingabe- und 1–3 k Ausgabe-Tokens.

## Voraussetzungen

- [uv](https://docs.astral.sh/uv/)
- Ein GitHub-Konto mit Copilot-Zugang. Das SDK nutzt den angemeldeten Copilot-CLI-Benutzer
  (`copilot` einmal starten und `/login` ausführen) oder ein Token in `GH_TOKEN`/`GITHUB_TOKEN`.

## Starten

```powershell
uv sync
uv run mise            # http://127.0.0.1:8000
uv run mise --port 9000
```

Zum Beenden `Strg+C` im Server-Terminal drücken oder aus einem zweiten Terminal
im selben Projekt `uv run mise stop` ausführen. Bei abweichendem Host oder
Port dieselben Optionen wie beim Start angeben, z. B.
`uv run mise stop --port 9000`.

`uv.lock` gehört ins Git-Repository. Die lokale SQLite-Datenbank unter `data/`,
die virtuelle Umgebung und `.env`-Dateien werden ignoriert.

Optionale Umgebungsvariablen:

| Variable               | Bedeutung                                                    |
| ---------------------- | ------------------------------------------------------------ |
| `MISE_MODEL`           | Standardmodell (sonst Copilot-Standard)                      |
| `MISE_TIMEOUT`         | Timeout pro Copilot-Anfrage in Sekunden (300)                |
| `MISE_DB`              | Pfad zur SQLite-Datenbank (`data/recipes.db`)                |
| `COPILOT_GITHUB_TOKEN` | Copilot-Token statt CLI-Login (siehe [Docker](#docker))      |

## Docker

Fertige Images für `linux/amd64` und `linux/arm64` gibt es auf
[Docker Hub](https://hub.docker.com/r/unrea1/mise). Im Container gibt es kein `/login`,
deshalb braucht Copilot ein Token:

1. Auf GitHub unter **Settings → Developer settings → Personal access tokens →
   [Fine-grained tokens](https://github.com/settings/personal-access-tokens/new)** ein Token anlegen.
   *Resource owner* ist dein **persönliches Konto** (keine Organisation); unter
   **Account permissions** nur **Copilot Requests** auf *Read-only* setzen. Repository-Zugriff
   wird nicht benötigt. Klassische Tokens (`ghp_…`) funktionieren mit Copilot **nicht**.
2. Token als `COPILOT_GITHUB_TOKEN` übergeben:

```bash
docker run -d --name mise -p 8000:8000 \
  -e COPILOT_GITHUB_TOKEN=github_pat_… \
  -v mise-data:/data \
  unrea1/mise:latest
```

Oder mit Compose: `.env.example` nach `.env` kopieren, Token eintragen, dann
`docker compose up -d`. Die Datenbank liegt im Volume unter `/data`.

Mise hat keine eigene Anmeldung – jede Person, die den Port erreicht, verbraucht dein
Copilot-Kontingent. Nur im eigenen Netz betreiben oder hinter einen Reverse-Proxy mit
Authentifizierung stellen.

Selbst bauen: `docker build -t mise .`

### Veröffentlichen

Der Workflow [`docker.yml`](.github/workflows/docker.yml) baut bei jedem Pull Request
(ohne Push), pusht bei jedem Commit auf `main` als `latest` und bei Tags wie `v1.2.3`
zusätzlich als `1.2.3`, `1.2` und `1`. Benötigt im GitHub-Repository unter
**Settings → Secrets and variables → Actions**:

| Art      | Name                 | Wert                                                        |
| -------- | -------------------- | ----------------------------------------------------------- |
| Variable | `DOCKERHUB_USERNAME` | Your Docker Hub Username                                    |
| Secret   | `DOCKERHUB_TOKEN`    | Docker-Hub-Access-Token mit *Read & Write*                  |

Release: `git tag v0.1.0 && git push origin v0.1.0`.

## Tests

```powershell
uv run pytest
```

## Aufbau

| Datei              | Aufgabe                                                      |
| ------------------ | ------------------------------------------------------------ |
| `mise/models.py`   | Rezeptschema (auch Schema für die strukturierte LLM-Ausgabe) |
| `mise/llm.py`      | Copilot-SDK-Anbindung und System-Prompt                      |
| `mise/units.py`    | Metrische Umrechnung, Dichtetabelle, deutsche Formatierung   |
| `mise/layout.py`   | Graph reparieren, Tabellenraster berechnen, Zeiten           |
| `mise/render.py`   | HTML-Fragment / eigenständiges Dokument, Farbschemata        |
| `mise/storage.py`  | SQLite-Verlauf mit Versionen                                 |
| `mise/app.py`      | FastAPI-App                                                  |
| `mise/static/`     | Oberfläche, Fonts (Fontsource, OFL), html-to-image (MIT)     |

Tabellenlayout nach Michael Chu (Cooking for Engineers); Farbschemata nach tabularrecipe.com.

## Lizenz

[GNU AGPL v3 oder neuer](LICENSE). Mitgelieferte Fonts stehen unter der SIL Open Font
License, html-to-image unter MIT (siehe [`mise/static/vendor/`](mise/static/vendor/)).
