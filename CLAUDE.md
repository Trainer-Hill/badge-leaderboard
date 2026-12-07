# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the app (development mode, auto-detected by absence of FLASK_ENV=production)
python src/app.py

# Run with Docker
docker compose up --build

# Export badge data to CSV time series
PYTHONPATH=src python -m util.export_time_series out.csv --cumulative
PYTHONPATH=src python -m util.export_time_series out.csv --group-by deck --season 2025
```

There is no test suite currently.

## Work tracking — Trainer Hill Roadmap

- All work is tracked as GitHub issues on the org project "Trainer Hill Roadmap" (`gh project list --owner Trainer-Hill` for its number; always pass `--owner Trainer-Hill`).
- Status columns (exact spelling): Backlog → Ready → In progress → Done. Ready is Brad's priority call; never move items into it.
- Issues are FEATURE-LEVEL: a shippable capability, not a task. Details go in the issue body as a checklist. A new or empty repo should usually have 1–3 issues total.
- Small TODOs or follow-ups found mid-work: add them as checklist items on the related existing issue. Only propose a new issue if it's a genuinely separate feature.
- Before starting work, find the matching issue (`gh issue list`); move it to In progress when you start.
- PRs reference the issue ("Closes #N", or "Part of #N" if the feature isn't finished) so merged work moves to Done.
- Never create issues without Brad's approval. Propose them (title + one-line summary + checklist) at a natural stopping point.

## Architecture

This is a [Plotly Dash](https://dash.plotly.com/) multi-page web application for tracking Pokemon TCG tournament badges. The entry point is `src/app.py`, which initializes the Dash app with `dash.use_pages=True` and registers pages automatically from `src/pages/`.

**Data layer** (`src/util/data.py`): Badges are stored in a newline-delimited JSON file (`src/*.jsonl`). The active file is controlled by the `TH_BL_FILE` env var (defaults to `example.jsonl` for demo mode). Reads are file-mtime cached. All writes append a new JSON line. Records are never deleted: removal sets `removed: true` (+ `removed_by`, `removed_at`) on the line, and `util.normalize` / `util.seasons.read_events` skip removed records — any new raw read that feeds the UI must skip them too (`util.data.is_removed`).

**Badge record schema** (one JSON object per line):
```json
{
  "trainer": "Name",
  "pronouns": "their",
  "deck": {"id": "deck_id", "name": "Deck Name", "icons": ["pokemon-name"]},
  "store": "Store Name",
  "date": "2025-07-05",
  "color": "#4A90A4",
  "background": "Dragon",
  "tier": "regionals",
  "format": "standard"
}
```

**Tier weights** (defined in `src/util/badges.py` and duplicated in `src/pages/home.py`): Locals/Online=1pt, League Challenge=2pt, League Cup=3pt, Regionals/Internationals/Worlds=5pt. Used to break leaderboard ties.

**Pages** (`src/pages/`):
- `home.py` — leaderboard homepage; season/quarter/month tabs with trainer and deck tables, season awards, and recent badges
- `badges.py` — gallery of all badges grouped by month
- `players.py` — per-player badge view with dropdown
- `decks.py` — per-deck badge view with dropdown
- `admin.py` — protected badge entry form (requires `admin` role)
- `admin_reports.py` — `/admin/reports`: pick a period + sections, edit the generated draft, post the recap to Discord via `TH_BL_DISCORD_WEBHOOK` (`util.discord.post_report`)
- `admin_remove.py` — `/admin/remove`: soft-delete (and restore) an event or badge via `util.removal`
- `rules.py` — static rules page
- `race.py` — race/chart view (in progress)

**Auth**: `dash_auth.BasicAuth` wraps the app. Public routes are explicitly whitelisted. The admin page uses `@components.layout_access_control.enforce_roles(['admin'])` on its `layout()` function and `@dash_auth.protected_callback` on its callbacks. All configured accounts are admins (`get_user_groups`). Accounts are loaded by `load_admins()` in `src/app.py` from two sources, merged (expect <5 accounts): `TH_BL_USERS`, a JSON object `{"username": "<hash>"}`, and the legacy single-account pair `TH_BL_USER` + `TH_BL_PASSWORD_HASH`. Generate each hash with `hash_password()` in `src/app.py` (PBKDF2-SHA256). The logged-in user is stamped as `author` on events/badges they create — `util.auth.current_username()` reads `flask.request.authorization` (Basic Auth resends creds every request); `author` is an event-level field so `util.normalize` carries it onto derived badges. `author` is internal-only (for provenance) and is not displayed in the UI.

**Components** (`src/components/`):
- `badge.py` — `create_badge_component()` renders a single badge card
- `deck_label.py` — renders a deck name with Pokemon sprite icons
- `CustomRadioInputAIO.py` — All-in-One component for a radio+dropdown input
- `layout_access_control.py` — `enforce_roles()` decorator for page layouts

**Utilities** (`src/util/`):
- `data.py` — file read/write with mtime caching
- `badges.py` — `TIER_WEIGHTS`, `season_start()`, `season_bounds()`, `tier_points()`
- `grouping.py` — generic `group_badges()` / `sort_group_items()` / `dropdown_options()` helpers used by players and decks pages
- `reports.py` — recap report data (`build_report`) and Discord text rendering (`render_messages`); also owns the award helpers shared with `home.py`
- `report_image.py` — renders a report's leaderboards to PNG via Playwright (run as a subprocess, like `discord_image.py`)
- `export_time_series.py` — CLI module for exporting cumulative or long-form time-series CSV from the JSONL data

**External package**: `th-helpers` (PyPI) provides Pokemon sprite utilities (`th_helpers.utils.pokemon`, `th_helpers.components.deck_label`) and a help icon component used in the nav. Deck icons are Pokemon names resolved to sprite URLs.

**Production**: Served via Gunicorn + gevent workers (`src/gunicorn.conf.py`). Gevent monkey-patching is applied at startup when `FLASK_ENV=production`. Docker Compose mounts `badges.jsonl` from the host into `/app/src/badges.jsonl`. A Caddy reverse proxy label is configured for `badges.areazerotcg.com`.

**Assets** (`src/assets/`): Energy type SVG backgrounds (`energy_types/*.svg`) and clientside JS callbacks in `assets/clientside.js` (toggle collapse, download badge as image, page fluidity).
