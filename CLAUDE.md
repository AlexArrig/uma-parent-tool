# CLAUDE.md

Uma Parent Tool: a Flask app for *Uma Musume* players. The user loads the veteran list exported by UmaDump (`trained_chara_data.json`) and the tool ranks parent pairs by **distinct white sparks on the two parents themselves**: pairs of the user's own veterans (local) and pairs of one veteran plus a rental from the uma.moe API (the user provides their own API key). Deployed on Render (uma-parent-tool.onrender.com), which redeploys on every push to `main`.

## Run and test

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python app.py          # dev server on http://localhost:5000
.venv/bin/python -m pytest       # unit + API tests (no network)
```

Production: `gunicorn app:app`. CI: `.github/workflows/tests.yml` runs pytest on push to `main` and on PRs (3.12 and 3.13, no API key and no personal export, so live and real-data tests skip); Render should deploy only after CI passes. Check CI runs through the public GitHub API (`api.github.com/repos/AlexArrig/uma-parent-tool/actions/runs`), not `gh`. Keep `app.py` exposing `app`, since Render's start command depends on it.

A real export may sit in the project root as `trained_chara_data.json` for manual testing. It is personal data: it is git-ignored and must never be committed or copied into `static/`, `data/` or `tests/`.

## Architecture

- **Stateless server.** `/api/roster/parse` turns the uploaded export into a *compact roster* (veterans with factor IDs, upgrades applied, and their two parents). The browser keeps it in localStorage (`upt.roster.v2`) and posts it back to every endpoint. Nothing is written to disk and there are no sessions.
- `umatool/sparks.py`: spark rules. `gamedata.py`: names (from `data/*.json`). `roster.py`: parsing and the compact format. `scoring.py`: filters and ranking. `affinity.py`: trainee/parent affinity. `planner.py`: best plan (my veteran + rental + trainee). `career.py`: best scenario and deck from the user's runs. `collection.py`: the user's owned support cards. `odds.py`: inheritance odds. `umamoe.py`: API client. `present.py`: JSON for the UI. `routes.py`: endpoints.
- Endpoints: `GET /`, `GET /healthz`, `POST /api/roster/parse` (multipart `file`), `POST /api/roster/view`, `POST /api/pairs/local`, `POST /api/career` (no key; optional `trainee`, `owned_cards`), `POST /api/cards/parse` (multipart `file`), `POST /api/pairs/rental` and `POST /api/plan` (uma.moe key in the `X-Uma-Api-Key` header, never in the URL or the logs).
- Frontend: `templates/index.html` + `static/app.js` (vanilla JS, builds the DOM with `textContent` only: trainer names from uma.moe are untrusted) + `static/app.css`. Tailwind comes from the Play CDN, so component classes live in plain CSS (no `@apply`). Dark slate/purple/pink style. UI text in English.

## Domain rules (mirror uma.moe's backend; don't "fix" them without checking it)

uma.moe's backend is open source: github.com/uma-moe/umamoe-backend (`src/extended_factors.rs`). API spec: https://uma.moe/api/docs (`/api/docs/openapi.yaml`).

- Factor ID: `base = id // 10`, `stars = id % 10`. Kind by digit count: 3 = blue, 4 = pink, 8 = green (unique), anything else = white. First digit of a white: 1 race, 2 skill, 3 scenario, 4 other (Carnival).
- The lineage of a parent is the veteran itself plus `succession_chara_array` positions 10 and 20. Positions 11/12/21/22 are grandparents and are not inherited.
- Merging: the same base counts once and the stars add up, capped at 9. The white count is the number of distinct white bases.
- `factor_extend_array` (on the veteran, or on a succession entry) upgrades a spark; it is applied per `position_id` (1 = the veteran itself).
- **A pair's score is the distinct whites on the two parents themselves** (veteran's own `factor_info_array` and the rental's `main_white_factors`, i.e. uma.moe's "Main white count"); a spark both have counts once. This is what the user wants: e.g. mine 15 + rental 22, all different = 37. Lineage whites (the parents' own parents) are not the score; they are only the last tie-breaker, after the summed white stars of the two parents (they do count in the expected inherited whites, see below). Two parents can't share a character: `chara_id = card_id // 100`.
- Affinity (Best plan), ported from uma.moe's frontend (`src/lib/veterans/affinity/affinity-engine.ts`, `src/lib/lineage/planner.ts`): for trainee T, parents P1/P2 and their parents, `aff2(T,P) + aff3(T,P,G)` for each parent and grandparent, `+ aff2(P1,P2)`, `+ 3` per G1 group won by both P1-P2, P1-its parents, P2-its parents (win saddles: `win_saddle_id_array` in the export, `main/left/right_win_saddles` from uma.moe). It equals uma.moe's `affinity_score` (checked by a live test). The trainee is never the same character as a parent; by default the candidates are the characters the user has trained.
- Expected inherited whites (Best plan default ranking; `rank_by=whites` ranks by distinct whites instead), ported from uma.moe (`src/lib/inheritance/sparks/spark-probability.ts`, per-source affinity from `plannerNodeAffinity` in `src/lib/lineage/planner.ts`): per event `min(1, base[type][stars] * (1 + affinity/100))`, base % by stars: blue 70/80/90, pink 1/3/5, unique 5/10/15, race 1/2/3, skill and scenario (and unknown) 3/6/9; 2 events per career. Parent 1's sparks use `AffinityBreakdown.source_one` = trainee relation with P1 (pair + triples) + `aff2(P1,P2)` + G1 bonus P1-P2 + P1-its parents. The four grandparents (each parent's positions 10/20; the rental's `left/right_white_factors`) are sources too, as in uma.moe's `plannerAffinityBreakdown` for `p1-1` etc.: affinity `grand_one[i]` = `aff3(T,P1,G)` + G1 bonus P1-G, no pair or parent-parent term. Expected = sum over distinct whites (parents and grandparents) of P(at least one proc). The planner picks, per pair, the trainee with the most expected whites; only trainees on the Pareto frontier of the six source affinities can win, which keeps it fast and exact.
- Wishlist: white spark base IDs the user wants, kept in localStorage `upt.wishlist` and sent as `wishlist` (max 40, whites only). `rank_by=wishlist` ranks by the expected inherited wishlist whites, then all expected whites, and picks the trainee for the wishlist; the pool of pairs gets a third slice (best base wishlist odds) so pairs with wanted sparks aren't missed. With a fixed trainee the search passes `player_chara_id`, so uma.moe drops rentals of that character.
- Pair requirements (Best plan, `needs`): up to one blue and one pink spark (base ID, `min_stars` up to 18, `scope` `parents` or `lineage`); stars are summed over the two parents (veteran's own factors, rental's `main_blue/pink_factors`) or also their parents (veteran's lineage, rental's `left/right_blue/pink_factors`). Pairs that miss them are dropped before ranking; the UI keeps them in localStorage `upt.needs`.
- Scenario and deck (`career.py`): the user's goal is the most whites, so each run is measured by the distinct whites on the veteran it produced. Scenarios, and decks within a scenario (sorted card IDs = one deck), rank by an adjusted mean `(sum + K*prior)/(n + K)` (K=5 towards the overall mean for scenarios, K=3 towards the scenario mean for decks). Cards are ranked one by one too (runs that used the card, K=5 towards the scenario mean). For one trainee (`trainee` in `/api/career`): expected = scenario prior (the adjusted scenario mean, all umas) + the trainee's offset (sum of its residuals over all its runs / (n + 3)) + its own residuals in that scenario / (n_s + 3); its decks and cards are compared with that expected value. Decks come from `support_card_list` (`[card, limit break]` in the compact roster); a friend's card can't be told apart. Scenario names are a table in `gamedata.py` copied from uma.moe's frontend (`src/lib/game-data/scenarios.ts`): they are not in its resources.
- Owned support cards: UmaDump's `support_card_data.json` is a top-level array of `{support_card_id, limit_break_count, exp, ...}` (written only at game login). It is parsed to `[[card, lb]]`, kept in localStorage `upt.cards.v1` and sent to `/api/career` as `owned_cards`; decks then keep at most one card the user doesn't own (`BORROWABLE`: a career can borrow one friend card), and cards carry `owned_lb`.
- Compact roster fields added over time (`wins`, `deck`) are optional: a roster saved by an older version still loads, and the UI asks to load the file again.
- Rental search always asks uma.moe for `sort_by=main_white_count`, so the scanned pool is the rentals with the most whites on themselves.
- uma.moe `Inheritance`: `white_sparks` is the already merged lineage (main + left + right); `main_white_factors` is the main parent only. `main_parent_id` is a card ID. Search: `GET /api/v3/search`, `limit` ≤ 100, `search_type=inheritance`, `sort_by=white_count|main_white_count`, `max_follower_num=999` (999 = still accepts friend requests).

## UmaDump export quirks

- `trained_chara_data.json` is a top-level array. `succession_trained_chara_id_1/2` are always 0, so parents come only from `succession_chara_array`.
- In a succession entry, `owner_viewer_id` = 0 means one of the user's own veterans; any other value means a borrowed parent.
- Name tables: `data/sparks.json` (keyed by spark base ID = factor ID // 10), `data/characters.json` (keyed by character ID = card ID // 100) and `data/support_cards.json` (keyed by support card ID, from `support-cards-db`). With `data/affinity.json` (uma.moe's `affinity` resource: `chars`, `aff2` n*n, `aff3` n*n*n) and `data/g1_saddles.json` (G1 saddle ID -> group ID, from `race_to_saddle_mapping`), all are generated by `scripts/update_gamedata.py` from uma.moe's public Global resources (`/resources/en/manifest.json`); never edit them by hand. When the UI warns about missing names, run the script and commit the files. Missing IDs still count correctly (classification uses the ID, not the table).

## Git

- This is a personal repository on GitHub account **AlexArrig**. The remote is `git@github-personal:AlexArrig/uma-parent-tool.git`, which uses the SSH alias with the personal key. The commit identity comes from `~/.gitconfig-personal`, loaded through `includeIf "gitdir:~/personal/"`.
- Do not use `gh` here: it is logged in to the work account. Do not switch the remote to HTTPS for the same reason.
- Work happens directly on `main`. Pushing deploys to Render, so push only when the user asks.
