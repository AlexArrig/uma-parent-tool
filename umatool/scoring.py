"""Pair scoring: which two parents carry the most distinct whites between them.

The score of a pair is the number of distinct white sparks (skill, race,
scenario) on the two parents themselves, as uma.moe's "Main white count" counts
them: a spark both parents have counts once. Their own parents (the trainee's
grandparents) are not part of the score; their whites are only a tie-breaker.

Example: my parent has 15 whites, the rental 22, and 2 are the same: 35.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from itertools import combinations
from typing import Iterable

from .gamedata import chara_id_of
from .roster import Veteran
from .sparks import BLUE, PINK, WHITE, blue_stat, merge_sparks, spark_kind, spark_stars, white_bases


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
    left_white_factors: list[int] = field(default_factory=list)  # the rental's own parents
    right_white_factors: list[int] = field(default_factory=list)
    left_blue: int = 0
    right_blue: int = 0
    left_pink: int = 0
    right_pink: int = 0
    main_wins: list[int] = field(default_factory=list)
    left_wins: list[int] = field(default_factory=list)
    right_wins: list[int] = field(default_factory=list)
    white: frozenset[int] = field(init=False)
    main_white: frozenset[int] = field(init=False)
    main_white_stars: int = field(init=False)

    def __post_init__(self) -> None:
        self.white = frozenset(white_bases(self.white_sparks))
        self.main_white = frozenset(white_bases(self.main_white_factors))
        self.main_white_stars = sum(
            spark_stars(f) for f in self.main_white_factors if spark_kind(f) == WHITE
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
            # The lineage's whites; a kept rental (to_item) has only the three parents' ones.
            white_sparks=_int_list(inh.get("white_sparks"))
            or _int_list(inh.get("main_white_factors"))
            + _int_list(inh.get("left_white_factors"))
            + _int_list(inh.get("right_white_factors")),
            main_white_factors=_int_list(inh.get("main_white_factors")),
            main_blue=_int(inh.get("main_blue_factors")),
            main_pink=_int(inh.get("main_pink_factors")),
            main_green=_int(inh.get("main_green_factors")),
            left_white_factors=_int_list(inh.get("left_white_factors")),
            right_white_factors=_int_list(inh.get("right_white_factors")),
            left_blue=_int(inh.get("left_blue_factors")),
            right_blue=_int(inh.get("right_blue_factors")),
            left_pink=_int(inh.get("left_pink_factors")),
            right_pink=_int(inh.get("right_pink_factors")),
            main_wins=_int_list(inh.get("main_win_saddles"))[:128],
            left_wins=_int_list(inh.get("left_win_saddles"))[:128],
            right_wins=_int_list(inh.get("right_win_saddles"))[:128],
        )

    def to_item(self) -> dict:
        """The fields of an uma.moe search item that ``from_api`` reads, so the
        page can keep the rentals of a search and send them back."""
        inh = {
            "main_parent_id": self.card_id,
            "parent_left_id": self.parent_left_id,
            "parent_right_id": self.parent_right_id,
            "parent_rank": self.parent_rank,
            "main_white_factors": self.main_white_factors,
            "main_blue_factors": self.main_blue,
            "main_pink_factors": self.main_pink,
            "main_green_factors": self.main_green,
            "left_white_factors": self.left_white_factors,
            "right_white_factors": self.right_white_factors,
            "left_blue_factors": self.left_blue,
            "right_blue_factors": self.right_blue,
            "left_pink_factors": self.left_pink,
            "right_pink_factors": self.right_pink,
            "main_win_saddles": self.main_wins,
            "left_win_saddles": self.left_wins,
            "right_win_saddles": self.right_wins,
        }
        # white_sparks is left out when its whites are the three parents' ones (as
        # uma.moe sends them), and so are empty fields: they read back the same.
        lineage = self.main_white_factors + self.left_white_factors + self.right_white_factors
        if frozenset(white_bases(lineage)) != self.white:
            inh["white_sparks"] = self.white_sparks
        return {
            "account_id": self.account_id,
            "trainer_name": self.trainer_name,
            "follower_num": self.follower_num,
            "inheritance": {k: v for k, v in inh.items() if v},
        }


SCOPE_PARENTS = "parents"
SCOPE_LINEAGE = "lineage"


def stat_factors(uma: "Veteran | Rental", scope: str = SCOPE_PARENTS) -> list[int]:
    """Blue and pink factor IDs of a parent; with ``lineage``, also of its own parents."""
    if isinstance(uma, Veteran):
        source = uma.lineage_factors if scope == SCOPE_LINEAGE else uma.factors
        return [f for f in source if spark_kind(f) in (BLUE, PINK)]
    ids = [uma.main_blue, uma.main_pink]
    if scope == SCOPE_LINEAGE:
        ids += [uma.left_blue, uma.left_pink, uma.right_blue, uma.right_pink]
    return [f for f in ids if f > 0]


@dataclass(frozen=True)
class PairNeed:
    """A blue or pink spark the pair must carry: at least ``min_stars`` stars of
    ``base`` summed over the two parents (``parents``) or over the parents and
    their own parents (``lineage``, the six umas the trainee inherits from)."""

    base: int  # factor ID // 10, e.g. 10 Speed, 340 Long
    min_stars: int = 1
    scope: str = SCOPE_PARENTS

    def side_stars(self, uma: "Veteran | Rental") -> int:
        """Stars of ``base`` on one parent (and its own parents with ``lineage``)."""
        return sum(spark_stars(f) for f in stat_factors(uma, self.scope) if f // 10 == self.base)

    def stars(self, m: "Match") -> int:
        return self.side_stars(m.a) + self.side_stars(m.b)

    def matches(self, m: "Match") -> bool:
        return self.stars(m) >= self.min_stars


@dataclass
class Match:
    """Two parents: ``a`` is always one of the user's veterans; ``b`` is another
    veteran (local pair) or a rental from uma.moe."""

    a: Veteran
    b: "Veteran | Rental"

    def __post_init__(self) -> None:
        self.white: frozenset[int] = self.a.main_white | self.b.main_white
        self.shared: int = len(self.a.main_white & self.b.main_white)
        self.white_stars: int = self.a.main_white_stars + self.b.main_white_stars
        b_lineage = self.b.lineage_white if isinstance(self.b, Veteran) else self.b.white
        self.lineage_white: frozenset[int] = self.a.lineage_white | b_lineage

    @property
    def key(self) -> tuple[int, int, int]:
        # Distinct whites on the two parents, then their stars, then whites
        # carried by the grandparents.
        return (len(self.white), self.white_stars, len(self.lineage_white))


def local_pairs(
    veterans: list[Veteran],
    limit: int = 30,
    anchor_id: int | None = None,
) -> tuple[list[Match], int]:
    """Best pairs among ``veterans``; returns (top pairs, number of valid pairs).

    Two parents can't be the same character, even in different outfits.
    With ``anchor_id`` only pairs that include that veteran are considered.
    """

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
            if a.chara_id != b.chara_id:
                yield Match(a, b)

    counter = _Counter()
    top = heapq.nlargest(limit, counter.wrap(pairs()), key=lambda m: m.key)
    return top, counter.n


def rental_matches(rentals: list[Rental], veterans: list[Veteran], limit: int = 30) -> list[Match]:
    """For each rental, the veteran that adds the most whites; best rentals first."""
    seen: set[tuple[str, int]] = set()
    matches = []
    for r in rentals:
        ident = (r.account_id, r.card_id)
        if ident in seen:
            continue
        seen.add(ident)
        candidates = (Match(v, r) for v in veterans if v.chara_id != r.chara_id)
        best = max(candidates, key=lambda m: m.key, default=None)
        if best is not None:
            matches.append(best)
    matches.sort(key=lambda m: m.key, reverse=True)
    return matches[:limit]


def combined_whites(factor_ids: Iterable[int]) -> dict[int, int]:
    """``{white base: merged stars}``, uma.moe-style (stars add up, max 9)."""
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
