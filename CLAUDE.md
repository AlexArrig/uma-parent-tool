# CLAUDE.md

Uma Parent Tool: a Flask app for *Uma Musume* players. The user loads the veteran list exported by UmaDump (`trained_chara_data.json`) and the tool ranks parent pairs by **distinct white sparks**: pairs of the user's own veterans (local) and pairs of one veteran plus a rental from the uma.moe API (the user provides their own API key). Deployed on Render (uma-parent-tool.onrender.com), which redeploys on every push to `main`.

## Run and test

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python app.py          # dev server on http://localhost:5000
.venv/bin/python -m pytest       # unit + API tests (no network)
```

Production: `gunicorn app:app`. Keep `app.py` exposing `app`, since Render's start command depends on it.

A real export may sit in the project root as `trained_chara_data.json` for manual testing. It is personal data: it is git-ignored and must never be committed or copied into `static/`, `data/` or `tests/`.

## Architecture

- **Stateless server.** `/api/roster/parse` turns the uploaded export into a *compact roster* (veterans with factor IDs, upgrades applied, and their two parents). The browser keeps it in localStorage (`upt.roster.v2`) and posts it back to every endpoint. Nothing is written to disk and there are no sessions.
- `umatool/sparks.py`: spark rules. `gamedata.py`: names. `roster.py`: parsing and the compact format. `scoring.py`: filters and ranking. `umamoe.py`: API client. `present.py`: JSON for the UI. `routes.py`: endpoints.
- Endpoints: `GET /`, `GET /healthz`, `POST /api/roster/parse` (multipart `file`), `POST /api/roster/view`, `POST /api/pairs/local`, `POST /api/pairs/rental` (uma.moe key in the `X-Uma-Api-Key` header, never in the URL or the logs).
- Frontend: `templates/index.html` + `static/app.js` (vanilla JS, builds the DOM with `textContent` only: trainer names from uma.moe are untrusted) + `static/app.css`. Tailwind comes from the Play CDN, so component classes live in plain CSS (no `@apply`). Dark slate/purple/pink style. UI text in English.

## Domain rules (mirror uma.moe's backend; don't "fix" them without checking it)

uma.moe's backend is open source: github.com/uma-moe/umamoe-backend (`src/extended_factors.rs`). API spec: https://uma.moe/api/docs (`/api/docs/openapi.yaml`).

- Factor ID: `base = id // 10`, `stars = id % 10`. Kind by digit count: 3 = blue, 4 = pink, 8 = green (unique), anything else = white. First digit of a white: 1 race, 2 skill, 3 scenario, 4 other (Carnival).
- The lineage of a parent is the veteran itself plus `succession_chara_array` positions 10 and 20. Positions 11/12/21/22 are grandparents and are not inherited.
- Merging: the same base counts once and the stars add up, capped at 9. The white count is the number of distinct white bases.
- `factor_extend_array` (on the veteran, or on a succession entry) upgrades a spark; it is applied per `position_id` (1 = the veteran itself).
- A pair's score is the distinct whites across both lineages. Tie-breakers: whites of the two parents only, then the summed white stars. Two parents can't share a character: `chara_id = card_id // 100`.
- uma.moe `Inheritance`: `white_sparks` is the already merged lineage (main + left + right); `main_white_factors` is the main parent only. `main_parent_id` is a card ID. Search: `GET /api/v3/search`, `limit` ≤ 100, `search_type=inheritance`, `sort_by=white_count|main_white_count`, `max_follower_num=999` (999 = still accepts friend requests).

## UmaDump export quirks

- `trained_chara_data.json` is a top-level array. `succession_trained_chara_id_1/2` are always 0, so parents come only from `succession_chara_array`.
- In a succession entry, `owner_viewer_id` = 0 means one of the user's own veterans; any other value means a borrowed parent.
- `data/factors.json` and `data/characters.json` lag behind the game. Missing IDs still count correctly (classification uses the ID, not the table); they are only shown by ID, and the UI warns about them.

## Git

- This is a personal repository on GitHub account **AlexArrig**. The remote is `git@github-personal:AlexArrig/uma-parent-tool.git`, which uses the SSH alias with the personal key. The commit identity comes from `~/.gitconfig-personal`, loaded through `includeIf "gitdir:~/personal/"`.
- Do not use `gh` here: it is logged in to the work account. Do not switch the remote to HTTPS for the same reason.
- Work happens directly on `main`. Pushing deploys to Render, so push only when the user asks.
