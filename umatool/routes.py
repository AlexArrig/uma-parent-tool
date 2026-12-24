"""HTTP routes: the page and a small JSON API. The server keeps no state."""

from __future__ import annotations

import json
import logging
import zlib
from collections import Counter

from flask import Blueprint, current_app, jsonify, render_template, request
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from . import present, umamoe
from .affinity import Affinity
from .child import CarryRates, lineage_expected
from .i18n import pick_lang, translate
from .keep import keep_report
from .outlook import Outlook, build_outlook
from .gamedata import GameData
from . import collection
from .career import (
    card_ranking,
    deck_ranking,
    scenario_priors,
    scenario_ranking,
    trainee_ranking,
    trainee_summary,
)
from .planner import RANK_EXPECTED, RANK_WISHLIST, RANKINGS, best_plans, owned_trainees
from .roster import RosterError, from_compact, parse_export
from .scoring import (
    SCOPE_LINEAGE,
    SCOPE_PARENTS,
    BlueFilter,
    PairNeed,
    Rental,
    filter_veterans,
    local_pairs,
    rental_matches,
)
from .sparks import BLUE, BLUE_STATS, PINK, WHITE, spark_kind

bp = Blueprint("main", __name__)
log = logging.getLogger(__name__)

MAX_RESULTS = 100


def _gd() -> GameData:
    return current_app.extensions["gamedata"]


MAX_WISHLIST = 40
MAX_NEEDS = 4


def _needs(value) -> tuple[PairNeed, ...]:
    """Blue/pink requirements on the pair: ``[{base, min_stars, scope}]``."""
    if value is None:
        return ()
    if not isinstance(value, list) or len(value) > MAX_NEEDS:
        raise RosterError("At most {n} spark requirements.", n=MAX_NEEDS)
    needs = []
    for item in value:
        if not isinstance(item, dict):
            raise RosterError("Malformed spark requirement.")
        base = _int(item.get("base"))
        scope = item.get("scope") or SCOPE_PARENTS
        if base <= 0 or spark_kind(base * 10 + 1) not in (BLUE, PINK):
            raise RosterError("Requirements can only be blue or pink sparks.")
        if scope not in (SCOPE_PARENTS, SCOPE_LINEAGE):
            raise RosterError("Unknown requirement scope.")
        needs.append(PairNeed(base, max(1, min(_int(item.get("min_stars")) or 1, 18)), scope))
    return tuple(needs)


def _wishlist(value) -> frozenset[int]:
    """White spark base IDs (factor ID // 10) the user wants."""
    if value is None:
        return frozenset()
    if not isinstance(value, list) or len(value) > MAX_WISHLIST:
        raise RosterError("The wishlist must be a list of at most {n} sparks.", n=MAX_WISHLIST)
    bases = frozenset(_int(b) for b in value)
    if any(b <= 0 or spark_kind(b * 10 + 1) != WHITE for b in bases):
        raise RosterError("The wishlist can only hold white sparks.")
    return bases


def _affinity() -> Affinity:
    return current_app.extensions["affinity"]


@bp.get("/")
def index():
    gd, aff = _gd(), _affinity()
    trainees = sorted(
        ({"chara_id": c, "name": gd.chara_name(c)} for c in aff.chars if gd.knows_chara(c)),
        key=lambda t: t["name"],
    )
    white_sparks = sorted(
        ({"base": b, "name": n} for b, n in gd.base_names.items() if spark_kind(b * 10 + 1) == WHITE),
        key=lambda s: s["name"].lower(),
    )
    stat_sparks = {
        kind: [{"base": b, "name": n} for b, n in sorted(gd.base_names.items()) if spark_kind(b * 10 + 1) == kind]
        for kind in (BLUE, PINK)
    }
    return render_template(
        "index.html",
        blue_stats=list(BLUE_STATS.values()),
        trainees=trainees,
        white_sparks=white_sparks,
        blue_sparks=stat_sparks[BLUE],
        pink_sparks=stat_sparks[PINK],
    )


@bp.get("/healthz")
def healthz():
    return {"ok": True}


@bp.post("/api/roster/parse")
def roster_parse():
    file = request.files.get("file")
    if file is None or not file.filename:
        raise RosterError("Choose a trained_chara_data.json file first.")
    veterans = parse_export(_json_file(file))
    gd = _gd()
    return jsonify(
        roster=[v.to_compact() for v in veterans],
        veterans=_veterans(gd, veterans),
        unknown=present.unknown_ids(gd, veterans),
    )


@bp.post("/api/roster/view")
def roster_view():
    veterans = from_compact(_body().get("roster"))
    gd = _gd()
    return jsonify(
        veterans=_veterans(gd, veterans),
        unknown=present.unknown_ids(gd, veterans),
    )


def _veterans(gd: GameData, veterans) -> list[dict]:
    """The roster for the page, each veteran with whether to keep it (``keep``)."""
    report = keep_report(veterans, _affinity())
    return [present.veteran(gd, v, report.get(v.id)) for v in veterans]


@bp.post("/api/pairs/local")
def pairs_local():
    body = _body()
    veterans = filter_veterans(from_compact(body.get("roster")), _blue_filter(body))
    anchor = _int(body.get("anchor_id")) or None
    pairs, total = local_pairs(veterans, limit=_limit(body), anchor_id=anchor)
    gd = _gd()
    return jsonify(
        pairs=[present.match(gd, p) for p in pairs],
        veterans_considered=len(veterans),
        pairs_considered=total,
    )


@bp.post("/api/pairs/rental")
def pairs_rental():
    body = _body()
    api_key = request.headers.get("X-Uma-Api-Key", "").strip()
    veterans = filter_veterans(from_compact(body.get("roster")), _blue_filter(body))
    if not veterans:
        raise RosterError("No veterans match the current filter.")
    rentals, cache = _rentals(
        body,
        api_key,
        pages=_int(body.get("pages")) or 2,
        min_main_white_count=_int(body.get("min_main_white_count")) or None,
    )
    matches = rental_matches(rentals, veterans, limit=_limit(body))
    gd = _gd()
    return jsonify(
        results=[present.match(gd, m) for m in matches],
        rentals_scanned=len(rentals),
        veterans_considered=len(veterans),
        **cache,
    )


def _rentals(body: dict, api_key: str, **search) -> tuple[list[Rental], dict]:
    """The rentals of an uma.moe search, and what to add to the answer.

    The page keeps the rentals of its last search for a few minutes and sends
    them back as ``rentals_cache`` (``{"search", "items"}``): when ``search`` is
    the search this request would make, they are used instead of asking uma.moe
    again (``rentals_cached`` is then true). Otherwise uma.moe is asked and the
    answer carries ``rentals_cache`` for the page to keep. Rentals are always
    sorted by the whites on the rental itself, so the scanned pool is the
    rentals with the most whites.
    """
    search = {
        "pages": max(1, min(int(search.get("pages") or 2), umamoe.MAX_PAGES)),
        "min_main_white_count": search.get("min_main_white_count") or None,
        "player_chara_id": search.get("player_chara_id") or None,
        "sort_by": "main_white_count",
    }
    cached = body.get("rentals_cache")
    if isinstance(cached, dict) and cached.get("search") == search:
        items = cached.get("items")
        if not isinstance(items, list) or len(items) > umamoe.PAGE_SIZE * umamoe.MAX_PAGES:
            raise RosterError("The saved rentals can't be used.")
        rentals = [r for r in (Rental.from_api(i) for i in items if isinstance(i, dict)) if r is not None]
        return rentals, {"rentals_cached": True}
    items = umamoe.search_inheritance(api_key, **search)
    rentals = [r for r in (Rental.from_api(i) for i in items) if r is not None]
    return rentals, {
        "rentals_cached": False,
        "rentals_cache": {"search": search, "items": [r.to_item() for r in rentals]},
    }


@bp.post("/api/career")
def career():
    """Best scenario, decks and cards for the most whites, from the user's own runs.

    With ``trainee`` (a character ID), only the runs of that uma; its decks and
    cards are compared with what it is expected to do in each scenario.
    """
    body = _body()
    roster = from_compact(body.get("roster"))
    owned = collection.from_compact(body.get("owned_cards"))
    trainee = _int(body.get("trainee"))
    gd = _gd()
    priors = scenario_priors(roster)
    if trainee:
        runs = [v for v in roster if v.chara_id == trainee]
        scenarios = trainee_ranking(runs, priors)
        baselines = {s.scenario_id: s.adjusted for s in scenarios}
    else:
        runs = roster
        scenarios = scenario_ranking(runs)
        baselines = {}  # each scenario's own mean
    summary = trainee_summary(roster, priors)
    counts = Counter(v.chara_id for v in roster if v.scenario_id)
    trainees = [
        present.trainee_stat(gd, chara, summary[chara], counts[chara])
        for chara in sorted(summary, key=lambda c: (-counts[c], gd.chara_name(c)))
    ]
    return jsonify(
        trainee=trainee or None,
        scenarios=[present.scenario_stat(gd, s) for s in scenarios],
        decks={
            str(s.scenario_id): [
                present.deck_stat(gd, d, owned)
                for d in deck_ranking(
                    runs, s.scenario_id, prior=baselines.get(s.scenario_id), owned=owned
                )
            ]
            for s in scenarios
        },
        cards={
            str(s.scenario_id): [
                present.card_stat(gd, c, owned)
                for c in card_ranking(runs, s.scenario_id, prior=baselines.get(s.scenario_id))
            ]
            for s in scenarios
        },
        trainees=trainees,
        has_decks=any(v.deck for v in roster),
        has_owned=owned is not None,
    )


@bp.post("/api/cards/parse")
def cards_parse():
    """The user's owned support cards, from UmaDump's support_card_data.json."""
    file = request.files.get("file")
    if file is None or not file.filename:
        raise RosterError("Choose a support_card_data.json file first.")
    owned = collection.parse_support_cards(_json_file(file))
    gd = _gd()
    return jsonify(
        cards=collection.to_compact(owned),
        unknown=sorted(card for card in owned if not gd.knows_support_card(card)),
    )


@bp.post("/api/plan")
def plan():
    """Best (my veteran, rental, trainee) combinations."""
    body = _body()
    api_key = request.headers.get("X-Uma-Api-Key", "").strip()
    roster = from_compact(body.get("roster"))
    veterans = filter_veterans(roster, _blue_filter(body))
    if not veterans:
        raise RosterError("No veterans match the current filter.")
    trainee = _int(body.get("trainee"))
    if trainee:
        if not _affinity().knows(trainee):
            raise RosterError("Unknown trainee.")
        trainees = [trainee]
    else:
        trainees = [c for c in owned_trainees(roster) if _affinity().knows(c)]
    rentals, cache = _rentals(
        body,
        api_key,
        pages=_int(body.get("pages")) or 2,
        min_main_white_count=_int(body.get("min_main_white_count")) or None,
        # With a fixed trainee uma.moe leaves out rentals of that character.
        player_chara_id=trainee or None,
    )
    rank_by = body.get("rank_by") or RANK_EXPECTED
    if rank_by not in RANKINGS:
        raise RosterError("Unknown ranking.")
    wishlist = _wishlist(body.get("wishlist"))
    needs = _needs(body.get("needs"))
    if rank_by == RANK_WISHLIST and not wishlist:
        raise RosterError("Add some sparks to the wishlist first.")
    # Rates and trainee outlook from all the user's veterans (not only the filtered ones).
    carry = CarryRates.from_rows(row for v in roster for row in v.carried)
    outlook = _outlook(roster, carry)
    plans, considered = best_plans(
        rentals, veterans, _affinity(), trainees, limit=_limit(body), rank_by=rank_by, wishlist=wishlist,
        needs=needs, carry=carry, outlook=outlook,
    )
    gd = _gd()
    return jsonify(
        plans=[present.plan(gd, p, needs) for p in plans],
        outlook=present.outlook(outlook),
        rentals_scanned=len(rentals),
        veterans_considered=len(veterans),
        pairs_considered=considered,
        trainees_considered=len(trainees),
        child_rates={
            "veterans": sum(1 for v in roster if v.carried),
            "cases": carry.total_cases,
        },
        **cache,
    )


def _outlook(roster, carry: CarryRates) -> Outlook:
    table = carry.table()
    lineage = {v.id: lineage_expected(v.carried, table) for v in roster if v.carried}
    return build_outlook(roster, _affinity().g1_groups, lineage)


def _lang() -> str:
    return pick_lang(request.headers.get("X-Lang"))


@bp.errorhandler(RosterError)
def roster_error(e: RosterError):
    return jsonify(error=e.message(_lang())), 400


@bp.errorhandler(umamoe.UmaMoeError)
def umamoe_error(e: umamoe.UmaMoeError):
    return jsonify(error=e.message(_lang())), e.status


@bp.errorhandler(HTTPException)
def http_error(e: HTTPException):
    if request.path.startswith("/api/"):
        message = translate("The file is too large.", lang=_lang()) if e.code == 413 else e.description
        return jsonify(error=message), e.code
    return e


GZIP_MAGIC = b"\x1f\x8b"


def _inflate(data: bytes) -> bytes:
    """Unpack a gzip body or file the page compressed before sending it, up to
    the upload limit (so a small upload can't unpack into gigabytes)."""
    limit = current_app.config["MAX_CONTENT_LENGTH"]
    unpack = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = unpack.decompress(data, limit + 1)
    if len(out) > limit or unpack.unconsumed_tail:
        raise RequestEntityTooLarge()
    return out


def _json_file(file) -> object:
    """An uploaded JSON file, sent as is or gzipped by the page."""
    data = file.read()
    try:
        return json.loads(_inflate(data) if data[:2] == GZIP_MAGIC else data)
    except (ValueError, UnicodeDecodeError, zlib.error) as e:
        raise RosterError("The file is not valid JSON.") from e


def _body() -> dict:
    if request.headers.get("Content-Encoding", "").lower() == "gzip":
        # The page gzips large bodies (the roster, the saved rentals).
        try:
            body = json.loads(_inflate(request.get_data()))
        except (ValueError, UnicodeDecodeError, zlib.error):
            body = None
    else:
        body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise RosterError("Expected a JSON body.")
    return body


def _blue_filter(body: dict) -> BlueFilter:
    stat = body.get("blue_stat") or None
    if stat is not None and stat not in BLUE_STATS.values():
        raise RosterError("Unknown blue stat: {stat}.", stat=stat)
    return BlueFilter(
        stat=stat,
        scope="main" if body.get("blue_scope") == "main" else "lineage",
        min_stars=_int(body.get("blue_min_stars")) or 1,
    )


def _limit(body: dict) -> int:
    return max(1, min(_int(body.get("limit")) or 30, MAX_RESULTS))


def _int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
