# Uma Parent Tool

A small web app for *Uma Musume Pretty Derby* players: load your veteran list and find the parent pairs with the **most distinct white sparks between the two parents**. It covers pairs of your own veterans and pairs of one veteran plus a rental found on [uma.moe](https://uma.moe/).

Live: <https://uma-parent-tool.onrender.com>

## How to use it

1. Export your veterans with [UmaDump](https://github.com/Werseter/umadump). It writes `trained_chara_data.json`.
2. Pick the language (English or Italian) at the top right; game names (sparks, skills, characters, cards) stay as in the game. Open **Your data** and load that file, plus your uma.moe API key (create it from your uma.moe account) and, optionally, your support cards. Everything is kept **only in your browser** (localStorage); the server stores nothing.
3. **Best plan** (the main tab): one of your veterans + a rental + the uma to train. For each promising pair the tool picks the uma that is expected to inherit the most whites, among the umas you have trained (or the one you choose). Plans are ranked by those expected whites, by the distinct whites on the two parents, or by your **wishlist**: pick the white sparks you want (saved in your browser) and the tool ranks plans by how many of them the trainee is expected to inherit, choosing the trainee for them. Each plan card shows what to do (your veteran + the rental, the uma to train, the rental's trainer ID to copy) and its numbers in a row, with the one it is ranked by highlighted; "Details" has the sparks, the odds of each white and the trainee's runs. The plans found can be reordered (Order by) without searching again. The friends' umas found are kept in the page for 10 minutes: searching again with other rankings, filters or wishlist doesn't ask uma.moe again, and the very same search shows its results at once ("Refresh from uma.moe" asks again). Filters, the sparks the pair must carry and the wishlist are under "More options", which says how many are in use.
4. **Scenario & deck**: the scenario and deck that gave you the most whites, from your own runs (no API key needed), for all umas or one; "Scenario & deck for …" in a plan opens it for that plan's trainee.
5. **Roster**: your veterans, each with its value as a parent (the whites it would pass on by itself, with the uma you train that has the best affinity) and whether to keep it. "Show: Can go" lists the ones you can free up, the weakest parent first; locked veterans, the best parents, the best of each character, the best for each blue or pink spark, the highest rank score of each character and the only ones with a white in your wishlist are kept. **My pairs** (the best pairs among your veterans; "Best partners among my veterans" on a roster card keeps one parent fixed) and **Rental pairs** (the uma.moe rentals with the most whites on the rental itself, each with the veteran of yours that adds the most whites).

Filters: blue spark of your parent (stat, minimum stars, own or with its parents) and, for rentals, a minimum number of whites on the rental itself. In Best plan you can also ask for one blue and one pink spark the pair must carry, e.g. Stamina at least 9★ and Long at least 3★, with the stars summed over the two parents or over the parents and their own parents (the six umas the trainee inherits from).

## How whites are counted

It follows uma.moe's own rules (from its open-source backend):

- Whites are skill, race and scenario sparks. Green (unique skill), blue and pink sparks are not whites.
- A parent's lineage is the parent plus its own two parents. Its grandparents are not inherited.
- The same spark in several umas counts once; its stars add up (max 9★).
- Spark upgrades from the game (`factor_extend_array`) are applied.
- A pair's score is the number of distinct whites on the two parents themselves (uma.moe's "Main white count"): a spark both have counts once. Example: my parent 15 whites, the rental 22, all different = 37. Their own parents are only a tie-breaker.
- Two parents can't be the same character, even in different outfits.

## How affinity is computed (Best plan)

Like uma.moe, from the game's compatibility tables (`data/affinity.json`):

- the trainee with each parent, and with each parent and that parent's own parents;
- the two parents with each other;
- +3 for each G1 won by both a parent and its partner, or a parent and one of its own parents (the same G1 in different years counts once).

The trainee can't be the same character as either parent.

## Expected inherited whites (Best plan)

As uma.moe computes inheritance odds: at each of the two inheritance events of a career, each white on a parent procs with a base chance by kind and stars (skill and scenario 3/6/9%, race 1/2/3%), multiplied by `1 + affinity/100` of that parent. A parent's affinity here is the trainee with it and its parents, plus the two parents together, plus its G1 bonuses. The parents' own parents (the trainee's grandparents) pass on their whites too, with a smaller affinity of their own: the trainee with that parent and that grandparent, plus the G1s the two share. So whites found only on a grandparent count as well, with lower odds (shown in italics in a plan's odds). The expected whites are the sum, over each distinct white, of the chance it is inherited at least once. More stars and more affinity can beat one or two extra 1★ whites.

Checked against 128 real Independent Training runs (December 2026): the tool expected 17.4 distinct whites per run on average, the runs got 17.3. Those runs have three inspiration events, but the first one (Year 1) never passed a white, so two events is right for whites. To repeat the check on your own runs, copy the run files saved by UmaLadder Companion into `it_runs/` (git-ignored) and run `.venv/bin/python scripts/calibrate_odds.py`.

## Lineage whites on the child (Best plan)

Inheriting a white only gives skill hints. The veteran you get carries a white only if a roll at the end of the career makes it, for a skill it learned, a G1 it won or its scenario; guides put it at about 20% for a learned skill, a bit more for each ancestor that has the same spark. Whether the skill gets learned or the G1 won depends on you and the trainee, so the tool doesn't guess those steps: it measures the whole chain on your own veterans. For each white on a veteran's six ancestors (parents and grandparents) it notes how many of the six had it and whether the veteran got it, and turns that into a chance by kind (skill, race, scenario) and number of ancestors. Rank by "Lineage whites on the new veteran" to sort plans by the sum of those chances over the six ancestors of the trainee.

On one player's 258 veterans a white found on one ancestor ended up on the child 9% of the time, on all six 53%; those figures are the starting point, and your own veterans take over as they add up. Between good pairs the difference is small (about one white), and most of the variation between careers comes from the skills learned and the G1s won, so treat it as a tie-breaker between plans that are otherwise close.

## Whites on the veteran (Best plan)

The uma you train matters too. In your runs a uma wins about the same G1s every time (they follow from its aptitudes), and the runs that win more G1s end with more whites: each G1 is a chance of a race white, and those runs learn more skills too. The tool takes each uma's G1 wins from your runs (pulled towards your average when it has few runs) and the whites per G1 from your own runs (about 0.5 on the reference export), and expects that uma to end with your average whites plus that slope times its extra G1s. Rank by "Whites on the new veteran" and the trainee of each plan is the uma expected to end with the most whites; the plan's score is that, plus how much the pair's lineage beats your usual one (see above). Every plan shows the G1s the chosen uma usually wins and the whites that suggests.

Checked on the reference export: predicting a run's whites from the uma's average G1 wins in the other runs worked better than from its average whites (correlation 0.29 against 0.13 on the newer half of the runs). It is still a rough guide: the same uma's runs vary by a few whites.

## How the scenario and deck are chosen (Best plan)

Every veteran in the export records its scenario and its deck (six support cards with their limit break). The tool measures each run by the whites on the veteran it produced and ranks scenarios, and the decks used within a scenario (same six cards in any order = one deck), by their average. Scenarios and decks with few runs are pulled towards the overall average and marked "few runs", so a single lucky run doesn't win. Each support card is also ranked on its own, by the runs that used it, as whites above or below the scenario average: decks repeat little, cards a lot, so this is the steadier hint (it shows association, not cause).

Load also UmaDump's `support_card_data.json` (your support cards, optional; UmaDump writes it only while the game logs in) and the decks shown are the ones you can build: at most one card missing, to borrow from a friend. Cards you don't own, or own at a lower limit break than in the run, are marked.

You can narrow all of this to one uma: choose it in "Runs of", in "Uma to train", or with "Its decks" on a plan. Its expected whites in a scenario are your average there, plus how that uma does in general compared with your average, plus what its own runs there add, so a uma that is weak everywhere isn't sent to a scenario it ran only once.

Only cards you have used appear, and one of the six may have been a friend's card.

## Development

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python app.py          # http://localhost:5055
.venv/bin/python -m pytest       # tests
```

Production runs `gunicorn app:app` (see `Procfile`).

GitHub Actions runs the tests on every push to `main` and on pull requests (`.github/workflows/tests.yml`, Python 3.12 and 3.13). Render's Auto-Deploy is meant to be set to "After CI Checks Pass", so a push with failing tests is not deployed.

```text
app.py               entry point (exposes `app`)
umatool/
  sparks.py          spark kinds, merging and upgrades (uma.moe rules)
  gamedata.py        character and spark names from data/*.json
  roster.py          UmaDump export -> veterans (compact roster)
  scoring.py         filters, local pairs, rental matches
  affinity.py        affinity between trainee, parents and grandparents (uma.moe rules)
  planner.py         best plan: my veteran + rental + trainee
  pairscan.py        which pairs the best plan scores closely (all pairs at once, numpy)
  odds.py            inheritance odds and expected inherited whites (uma.moe rules)
  child.py           lineage whites expected on the child, from the user's veterans
  outlook.py         whites expected with each trainee, from the G1s it wins in the user's runs
  keep.py            which veterans to keep, and which can go
  career.py          best scenario and deck for whites, from the user's runs
  collection.py      the user's own support cards (support_card_data.json)
  umamoe.py          uma.moe /api/v3/search client
  present.py         JSON for the browser
  routes.py          page + JSON API
  i18n.py            server error messages in the page's language
templates/index.html page
static/              app.js, app.css, i18n.js (interface texts, English and Italian)
data/                characters.json, sparks.json, support_cards.json (name tables), affinity.json, g1_saddles.json
scripts/             update_gamedata.py (refreshes everything in data/), calibrate_odds.py (odds vs your IT runs)
tests/               pytest
```

The name tables come from uma.moe's public game resources. When the game adds characters or sparks, the tool keeps counting them correctly and shows them by ID; refresh everything in `data/` with:

```bash
.venv/bin/python scripts/update_gamedata.py
```

## Credits

Rental data and API by [uma.moe](https://uma.moe/). Veteran export by [UmaDump](https://github.com/Werseter/umadump).
