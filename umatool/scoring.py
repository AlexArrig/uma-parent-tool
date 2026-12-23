"""Pair scoring: which two parents give a new trainee the most distinct whites.

A trainee inherits from two parents and, through them, from the four
grandparents. So the whites on offer from a pair are the union of the two
parents' lineages (parent + its own two parents). That union's size is the
score, as uma.moe counts it: distinct white sparks (skill, race, scenario).
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from itertools import combinations
from typing import Iterable

from .gamedata import chara_id_of
from .roster import Veteran
from .sparks import (
    WHITE,
    blue_stat,
    merge_sparks,
    spark_kind,
    spark_stars,
    white_bases,
)

SORT_LINEAGE = "lineage"
SORT_MAIN = "main"


@dataclass
class BlueFilter:
    """Keep veterans with a blue spark of ``stat`` with at least ``min_stars``.

    ``scope="main"`` looks at the veteran's own sparks only; ``"lineage"``
    merges the veteran and its two parents, as the game does.
    """

    stat: str | None = None
    scope: str = "lineage"
    min_stars: int = 1

    def matches(self, v: Veteran) -> bool:
        if not self.stat:
            return True
        source = v.factors if self.scope == "main" else v.lineage_factors
        stars = sum(spark_stars(f) for f in source if blue_stat(f) == self.stat)
        return stars >= max(1, self.min_stars)


def filter_veterans(veterans: Iterable[Veteran], blue: BlueFilter) -> list[Veteran]:
    return [v for v in veterans if blue.matches(v)]


@dataclass
class LocalPair:
    a: Veteran
    b: Veteran
    white: frozenset[int]
    main_white: frozenset[int]
    white_stars: int

    @property
    def shared(self) -> int:
        return len(self.a.lineage_white & self.b.lineage_white)


def local_pairs(
    veterans: list[Veteran],
    sort: str = SORT_LINEAGE,
    limit: int = 30,
    anchor_id: int | None = None,
) -> tuple[list[LocalPair], int]:
    """Best pairs among ``veterans``; returns (top pairs, number of valid pairs).

    Two parents can't be the same character, even in different outfits.
    With ``anchor_id`` only pairs that include that veteran are considered.
    """

    def key(p: LocalPair):
        if sort == SORT_MAIN:
            return (len(p.main_white), len(p.white), p.white_stars)
        return (len(p.white), len(p.main_white), p.white_stars)

    def candidates():
        if anchor_id:
            anchor = next((v for v in veterans if v.id == anchor_id), None)
            if anchor is None:
                return
            for other in veterans:
                if other is not anchor:
                    yield anchor, other
        else:
            yield from combinations(veterans, 2)

    def pairs():
        for a, b in candidates():
            if a.chara_id == b.chara_id:
                continue
            yield LocalPair(
                a=a,
                b=b,
                white=a.lineage_white | b.lineage_white,
                main_white=a.main_white | b.main_white,
                white_stars=a.white_stars + b.white_stars,
            )

    counter = _Counter()
    top = heapq.nlargest(limit, counter.wrap(pairs()), key=key)
    return top, counter.n


@dataclass
class Rental:
    account_id: str
    trainer_name: str
    follower_num: int | None
    card_id: int
    parent_left_id: int
    parent_right_id: int
    parent_rank: int
    white_sparks: list[int]
    main_white_factors: list[int]
    main_blue: int
    main_pink: int
    main_green: int
    blue_sparks: list[int]
    pink_sparks: list[int]
    api_white_count: int
    white: frozenset[int] = field(init=False)
    main_white: frozenset[int] = field(init=False)
    white_stars: int = field(init=False)

    def __post_init__(self) -> None:
        self.white = frozenset(white_bases(self.white_sparks))
        self.main_white = frozenset(white_bases(self.main_white_factors))
        self.white_stars = sum(
            spark_stars(f) for f in self.white_sparks if spark_kind(f) == WHITE
        )

    @property
    def chara_id(self) -> int:
        return chara_id_of(self.card_id)

    @classmethod
    def from_api(cls, item: dict) -> "Rental | None":
        inh = item.get("inheritance")
        if not isinstance(inh, dict) or not inh.get("main_parent_id"):
            return None
        return cls(
            account_id=str(item.get("account_id") or inh.get("account_id") or ""),
            trainer_name=str(item.get("trainer_name") or "Unknown trainer"),
            follower_num=_int_or_none(item.get("follower_num")),
            card_id=_int(inh.get("main_parent_id")),
            parent_left_id=_int(inh.get("parent_left_id")),
            parent_right_id=_int(inh.get("parent_right_id")),
            parent_rank=_int(inh.get("parent_rank")),
            white_sparks=_int_list(inh.get("white_sparks")),
            main_white_factors=_int_list(inh.get("main_white_factors")),
            main_blue=_int(inh.get("main_blue_factors")),
            main_pink=_int(inh.get("main_pink_factors")),
            main_green=_int(inh.get("main_green_factors")),
            blue_sparks=_int_list(inh.get("blue_sparks")),
            pink_sparks=_int_list(inh.get("pink_sparks")),
            api_white_count=_int(inh.get("white_count")),
        )


@dataclass
class RentalMatch:
    rental: Rental
    veteran: Veteran
    white: frozenset[int]
    main_white: frozenset[int]
    white_stars: int

    @property
    def shared(self) -> int:
        return len(self.rental.white & self.veteran.lineage_white)


def rental_matches(
    rentals: list[Rental],
    veterans: list[Veteran],
    sort: str = SORT_LINEAGE,
    limit: int = 30,
) -> list[RentalMatch]:
    """For each rental, the veteran that adds the most whites; best rentals first."""

    def key(m: RentalMatch):
        if sort == SORT_MAIN:
            return (len(m.main_white), len(m.white), m.white_stars)
        return (len(m.white), len(m.main_white), m.white_stars)

    seen: set[tuple[str, int]] = set()
    matches = []
    for r in rentals:
        ident = (r.account_id, r.card_id)
        if ident in seen:
            continue
        seen.add(ident)
        best = None
        for v in veterans:
            if v.chara_id == r.chara_id:
                continue
            m = RentalMatch(
                rental=r,
                veteran=v,
                white=r.white | v.lineage_white,
                main_white=r.main_white | v.main_white,
                white_stars=r.white_stars + v.white_stars,
            )
            if best is None or key(m) > key(best):
                best = m
        if best is not None:
            matches.append(best)
    matches.sort(key=key, reverse=True)
    return matches[:limit]


def combined_whites(factor_ids: Iterable[int]) -> dict[int, int]:
    """``{white base: merged stars}`` for a set of lineages, uma.moe-style."""
    return {b: s for b, s in merge_sparks(factor_ids).items() if spark_kind(b * 10 + 1) == WHITE}


class _Counter:
    def __init__(self) -> None:
        self.n = 0

    def wrap(self, iterable):
        for item in iterable:
            self.n += 1
            yield item


def _int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _int_or_none(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _int_list(value) -> list[int]:
    if not isinstance(value, list):
        return []
    return [i for i in (_int(x) for x in value) if i > 0]
