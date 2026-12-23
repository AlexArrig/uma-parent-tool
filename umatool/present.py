"""Turn scoring objects into JSON for the browser (names, grouped sparks)."""

from __future__ import annotations

from typing import Iterable

from .gamedata import GameData
from .roster import Parent, Veteran
from .scoring import LocalPair, Rental, RentalMatch, combined_whites
from .sparks import (
    BLUE,
    GREEN,
    PINK,
    WHITE,
    spark_kind,
    spark_stars,
    white_subtype,
)


def spark(gd: GameData, factor_id: int) -> dict:
    kind = spark_kind(factor_id)
    out = {
        "id": factor_id,
        "name": gd.spark_name(factor_id),
        "stars": spark_stars(factor_id),
        "kind": kind,
    }
    if kind == WHITE:
        out["subtype"] = white_subtype(factor_id)
    return out


def sparks_by_kind(gd: GameData, factor_ids: Iterable[int]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {BLUE: [], PINK: [], GREEN: [], WHITE: []}
    for fid in factor_ids:
        s = spark(gd, fid)
        groups[s["kind"]].append(s)
    groups[WHITE].sort(key=lambda s: (-s["stars"], s["name"]))
    return groups


def white_list(gd: GameData, merged: dict[int, int]) -> list[dict]:
    items = [
        {
            "name": gd.base_name(base),
            "stars": stars,
            "subtype": white_subtype(base * 10 + 1),
        }
        for base, stars in merged.items()
    ]
    items.sort(key=lambda s: (-s["stars"], s["name"]))
    return items


def parent(gd: GameData, p: Parent) -> dict:
    return {
        "position": p.position,
        "card_id": p.card_id,
        "name": gd.chara_name(p.card_id),
        "borrowed": p.borrowed,
        "sparks": sparks_by_kind(gd, p.factors),
    }


def veteran(gd: GameData, v: Veteran) -> dict:
    return {
        "id": v.id,
        "card_id": v.card_id,
        "name": gd.chara_name(v.card_id),
        "rank_score": v.rank_score,
        "rank": v.rank,
        "stats": v.stats,
        "scenario_id": v.scenario_id,
        "locked": v.locked,
        "created": v.created,
        "sparks": sparks_by_kind(gd, v.factors),
        "parents": [parent(gd, p) for p in v.parents],
        "main_white_count": len(v.main_white),
        "white_count": len(v.lineage_white),
        "white_stars": v.white_stars,
    }


def veteran_brief(gd: GameData, v: Veteran) -> dict:
    groups = sparks_by_kind(gd, v.factors)
    return {
        "id": v.id,
        "card_id": v.card_id,
        "name": gd.chara_name(v.card_id),
        "rank_score": v.rank_score,
        "main_white_count": len(v.main_white),
        "white_count": len(v.lineage_white),
        "blue": groups[BLUE],
        "pink": groups[PINK],
        "green": groups[GREEN],
        "parents": [gd.chara_name(p.card_id) for p in v.parents],
    }


def local_pair(gd: GameData, p: LocalPair) -> dict:
    return {
        "a": veteran_brief(gd, p.a),
        "b": veteran_brief(gd, p.b),
        "white_count": len(p.white),
        "main_white_count": len(p.main_white),
        "white_stars": p.white_stars,
        "shared": p.shared,
        "whites": white_list(gd, combined_whites(p.a.lineage_factors + p.b.lineage_factors)),
    }


def rental(gd: GameData, r: Rental) -> dict:
    blue = [spark(gd, r.main_blue)] if r.main_blue else []
    pink = [spark(gd, r.main_pink)] if r.main_pink else []
    green = [spark(gd, r.main_green)] if r.main_green else []
    return {
        "account_id": r.account_id,
        "trainer_name": r.trainer_name,
        "follower_num": r.follower_num,
        "card_id": r.card_id,
        "name": gd.chara_name(r.card_id),
        "parents": [gd.chara_name(i) for i in (r.parent_left_id, r.parent_right_id) if i],
        "parent_rank": r.parent_rank,
        "white_count": len(r.white),
        "main_white_count": len(r.main_white),
        "blue": blue,
        "pink": pink,
        "green": green,
    }


def rental_match(gd: GameData, m: RentalMatch) -> dict:
    return {
        "rental": rental(gd, m.rental),
        "veteran": veteran_brief(gd, m.veteran),
        "white_count": len(m.white),
        "main_white_count": len(m.main_white),
        "white_stars": m.white_stars,
        "shared": m.shared,
        "whites": white_list(
            gd, combined_whites(m.rental.white_sparks + m.veteran.lineage_factors)
        ),
    }


def unknown_ids(gd: GameData, veterans: Iterable[Veteran]) -> dict[str, list[int]]:
    """IDs missing from the lookup tables: a sign that data/*.json needs an update."""
    cards: set[int] = set()
    factors: set[int] = set()
    for v in veterans:
        for card in [v.card_id] + [p.card_id for p in v.parents]:
            if card and card not in gd.card_names and card // 100 not in gd.chara_names:
                cards.add(card)
        for fid in v.lineage_factors:
            if gd.spark_name(fid).startswith("Spark #"):
                factors.add(fid)
    return {"cards": sorted(cards), "sparks": sorted(factors)}
