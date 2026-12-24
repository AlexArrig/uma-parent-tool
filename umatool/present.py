"""Turn scoring objects into JSON for the browser (names, grouped sparks)."""

from __future__ import annotations

from typing import Iterable

from .gamedata import GameData
from .keep import KeepInfo
from .roster import Parent, Veteran
from .career import FEW_RUNS, CardStat, DeckStat, ScenarioStat
from .outlook import Outlook
from .planner import Plan
from .scoring import Match, PairNeed, Rental, combined_whites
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


def veteran(gd: GameData, v: Veteran, keep: KeepInfo | None = None) -> dict:
    out = {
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
    if keep is not None:
        out["keep"] = keep_info(gd, v, keep)
    return out


def keep_info(gd: GameData, v: Veteran, k: KeepInfo) -> dict:
    return {
        "keep": k.keep,
        "reasons": k.reasons,
        "value": round(k.value, 2),
        "trainee": gd.chara_name(k.trainee) if k.trainee else None,
        "place": k.place,
        "better_same": k.better_same,
        "best_sparks": [dict(spark(gd, fid), place=place) for fid, place in k.best_sparks],
        "unique": [dict(spark(gd, fid), base=fid // 10) for fid in k.unique],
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


def match(gd: GameData, m: Match) -> dict:
    """A pair: ``a`` is the user's veteran, ``b`` a veteran or a rental."""
    if isinstance(m.b, Rental):
        b = rental(gd, m.b)
        b_factors = m.b.main_white_factors
    else:
        b = veteran_brief(gd, m.b)
        b_factors = m.b.factors
    return {
        "a": veteran_brief(gd, m.a),
        "b": b,
        "white_count": len(m.white),
        "shared": m.shared,
        "white_stars": m.white_stars,
        "lineage_white_count": len(m.lineage_white),
        "whites": white_list(gd, combined_whites(m.a.factors + b_factors)),
    }


def plan(gd: GameData, p: Plan, needs: Iterable[PairNeed] = ()) -> dict:
    return {
        **match(gd, p.match),
        "needs": [
            {
                "name": gd.base_name(n.base),
                "stars": n.stars(p.match),
                "min_stars": n.min_stars,
                "scope": n.scope,
            }
            for n in needs
        ],
        "trainee": {"chara_id": p.trainee, "name": gd.chara_name(p.trainee), **_uma_outlook(p, p.trainee)},
        "veteran_expected": None if p.veteran_expected is None else round(p.veteran_expected, 2),
        "affinity": {
            "total": p.affinity.total,
            "parent_one": p.affinity.parent_one,
            "parent_two": p.affinity.parent_two,
            "parent_pair": p.affinity.parent_pair,
            "race": p.affinity.race,
            "source_one": p.affinity.source_one,
            "source_two": p.affinity.source_two,
        },
        "expected_whites": round(p.expected, 2),
        "odds": [
            {
                "base": base,
                "name": gd.base_name(base),
                "subtype": white_subtype(base * 10 + 1),
                "chance": round(chance * 100, 1),
                # Not on the two parents: only one of their own parents has it.
                "grandparent_only": base not in p.match.white,
            }
            for base, chance in sorted(p.odds.items(), key=lambda kv: kv[1], reverse=True)
        ],
        "child_expected": round(p.child_expected, 2),
        "child": [
            {
                "base": base,
                "name": gd.base_name(base),
                "subtype": white_subtype(base * 10 + 1),
                "chance": round(chance * 100, 1),
            }
            for base, chance in sorted(p.child.items(), key=lambda kv: (-kv[1], gd.base_name(kv[0])))
        ],
        "wishlist_expected": round(p.wish_expected, 2),
        "wishlist": [
            {
                "base": base,
                "name": gd.base_name(base),
                "chance": round(p.odds[base] * 100, 1) if base in p.odds else None,
            }
            for base in sorted(p.wishlist, key=lambda b: (-p.odds.get(b, -1), gd.base_name(b)))
        ],
        "alternatives": [
            {"chara_id": t, "name": gd.chara_name(t), "affinity": total, "expected_whites": round(e, 2), **_uma_outlook(p, t)}
            for t, total, e in p.alternatives
        ],
    }


def _uma_outlook(p: Plan, chara_id: int) -> dict:
    """The uma's runs, adjusted G1 wins and expected whites, when the user has runs with it."""
    uma = p.outlook.umas.get(chara_id) if p.outlook else None
    if uma is None:
        return {}
    return {"runs": uma.runs, "g1": round(uma.g1, 1), "outlook_whites": round(uma.whites, 1)}


def outlook(o: Outlook) -> dict:
    return {
        "runs": o.runs,
        "mean_whites": round(o.mean_whites, 1),
        "mean_g1": round(o.mean_g1, 1),
        "slope": round(o.slope, 2),
        "lineage": round(o.lineage, 1),
    }


def _group(gd: GameData, g) -> dict:
    best = g.best_run
    return {
        "runs": len(g.runs),
        "few_runs": len(g.runs) < FEW_RUNS,
        "average": round(g.average, 1),
        "adjusted": round(g.adjusted, 1),
        "best": len(best.main_white),
        "best_run": {"id": best.id, "name": gd.chara_name(best.card_id), "created": best.created[:10]},
        "last_used": g.last_used[:10],
    }


def scenario_stat(gd: GameData, s: ScenarioStat) -> dict:
    return {"scenario_id": s.scenario_id, "name": gd.scenario_name(s.scenario_id), **_group(gd, s)}


def _owned_lb(owned: dict[int, int] | None, card: int) -> int | None:
    """The user's limit break for a card; ``None`` if not owned or not known."""
    return None if owned is None else owned.get(card)


def deck_stat(gd: GameData, d: DeckStat, owned: dict[int, int] | None = None) -> dict:
    return {
        "cards": [
            {
                **gd.support_card(card),
                "limit_break": (d.limit_breaks or {}).get(card, 0),
                "owned_lb": _owned_lb(owned, card),
            }
            for card in d.cards
        ],
        "missing": len(d.missing),
        **_group(gd, d),
    }


def card_stat(gd: GameData, c: CardStat, owned: dict[int, int] | None = None) -> dict:
    return {
        **gd.support_card(c.card),
        "limit_break": c.limit_break,
        "owned_lb": _owned_lb(owned, c.card),
        "baseline": round(c.baseline, 1),
        "delta": round(c.adjusted - c.baseline, 1),
        **_group(gd, c),
    }


def trainee_stat(gd: GameData, chara_id: int, s: ScenarioStat, runs: int) -> dict:
    return {
        "chara_id": chara_id,
        "name": gd.chara_name(chara_id),
        "runs": runs,
        "best_scenario": {
            "scenario_id": s.scenario_id,
            "name": gd.scenario_name(s.scenario_id),
            "runs": len(s.runs),
            "average": round(s.average, 1),
            "adjusted": round(s.adjusted, 1),
        },
    }


def unknown_ids(gd: GameData, veterans: Iterable[Veteran]) -> dict[str, list[int]]:
    """IDs missing from the lookup tables: a sign that data/*.json needs an update."""
    cards: set[int] = set()
    factors: set[int] = set()
    for v in veterans:
        for card in [v.card_id] + [p.card_id for p in v.parents]:
            if card and not gd.knows_chara(card):
                cards.add(card)
        for fid in v.lineage_factors:
            if not gd.knows_spark(fid):
                factors.add(fid)
    return {"cards": sorted(cards), "sparks": sorted(factors)}
