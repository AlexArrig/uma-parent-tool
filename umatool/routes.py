"""HTTP routes: the page and a small JSON API. The server keeps no state."""

from __future__ import annotations

import json
import logging

from flask import Blueprint, current_app, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from . import present, umamoe
from .gamedata import GameData
from .roster import RosterError, from_compact, parse_export
from .scoring import (
    SORT_LINEAGE,
    SORT_MAIN,
    BlueFilter,
    Rental,
    filter_veterans,
    local_pairs,
    rental_matches,
)
from .sparks import BLUE_STATS

bp = Blueprint("main", __name__)
log = logging.getLogger(__name__)

MAX_RESULTS = 100


def _gd() -> GameData:
    return current_app.extensions["gamedata"]


@bp.get("/")
def index():
    return render_template("index.html", blue_stats=list(BLUE_STATS.values()))


@bp.get("/healthz")
def healthz():
    return {"ok": True}


@bp.post("/api/roster/parse")
def roster_parse():
    file = request.files.get("file")
    if file is None or not file.filename:
        raise RosterError("Choose a trained_chara_data.json file first.")
    try:
        raw = json.load(file.stream)
    except (ValueError, UnicodeDecodeError) as e:
        raise RosterError("The file is not valid JSON.") from e
    veterans = parse_export(raw)
    gd = _gd()
    return jsonify(
        roster=[v.to_compact() for v in veterans],
        veterans=[present.veteran(gd, v) for v in veterans],
        unknown=present.unknown_ids(gd, veterans),
    )


@bp.post("/api/roster/view")
def roster_view():
    veterans = from_compact(_body().get("roster"))
    gd = _gd()
    return jsonify(
        veterans=[present.veteran(gd, v) for v in veterans],
        unknown=present.unknown_ids(gd, veterans),
    )


@bp.post("/api/pairs/local")
def pairs_local():
    body = _body()
    veterans = filter_veterans(from_compact(body.get("roster")), _blue_filter(body))
    anchor = _int(body.get("anchor_id")) or None
    pairs, total = local_pairs(
        veterans,
        sort=_sort(body),
        limit=_limit(body),
        anchor_id=anchor,
    )
    gd = _gd()
    return jsonify(
        pairs=[present.local_pair(gd, p) for p in pairs],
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
    items = umamoe.search_inheritance(
        api_key,
        pages=_int(body.get("pages")) or 2,
        min_white_count=_int(body.get("min_white_count")) or None,
        min_main_white_count=_int(body.get("min_main_white_count")) or None,
        sort_by="main_white_count" if _sort(body) == SORT_MAIN else "white_count",
    )
    rentals = [r for r in (Rental.from_api(i) for i in items) if r is not None]
    matches = rental_matches(rentals, veterans, sort=_sort(body), limit=_limit(body))
    gd = _gd()
    return jsonify(
        results=[present.rental_match(gd, m) for m in matches],
        rentals_scanned=len(rentals),
        veterans_considered=len(veterans),
    )


@bp.errorhandler(RosterError)
def roster_error(e: RosterError):
    return jsonify(error=str(e)), 400


@bp.errorhandler(umamoe.UmaMoeError)
def umamoe_error(e: umamoe.UmaMoeError):
    return jsonify(error=str(e)), e.status


@bp.errorhandler(HTTPException)
def http_error(e: HTTPException):
    if request.path.startswith("/api/"):
        message = "The file is too large." if e.code == 413 else e.description
        return jsonify(error=message), e.code
    return e


def _body() -> dict:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise RosterError("Expected a JSON body.")
    return body


def _blue_filter(body: dict) -> BlueFilter:
    stat = body.get("blue_stat") or None
    if stat is not None and stat not in BLUE_STATS.values():
        raise RosterError(f"Unknown blue stat: {stat}.")
    return BlueFilter(
        stat=stat,
        scope="main" if body.get("blue_scope") == "main" else "lineage",
        min_stars=_int(body.get("blue_min_stars")) or 1,
    )


def _sort(body: dict) -> str:
    return SORT_MAIN if body.get("sort") == SORT_MAIN else SORT_LINEAGE


def _limit(body: dict) -> int:
    return max(1, min(_int(body.get("limit")) or 30, MAX_RESULTS))


def _int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
