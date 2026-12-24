"""Best plan: which of my veterans, which rental and which trainee to use.

1. Every valid (my veteran, rental) pair is a candidate (see ``scoring.Match``).
2. The most promising pairs get a trainee: for each candidate trainee the
   tool computes the affinity with the two parents and their parents, and
   from it the expected number of distinct whites the trainee inherits in a
   career (``odds.py``) from the six sources: the two parents and their four
   parents, each with its own affinity. The trainee with the most expected whites wins
   (then the highest affinity). A trainee can't be the same character as
   either parent.
3. Plans are ranked by expected inherited whites (default), by distinct
   whites on the two parents, by the expected inherited whites of the
   user's wishlist (then all expected whites), or by the lineage whites
   expected on the child (``child.py``: measured on the user's veterans, it
   favours whites several of the six ancestors share); one plan per rental.
   With the wishlist ranking the trainee is the one that inherits the most
   wishlist whites.
4. Ranked by whites on the veteran (``outlook.py``), the trainee is the uma
   expected to end with the most whites from the user's runs (it wins more
   G1s), and the plan's score adds how much the pair's lineage beats the
   user's usual one.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Iterable

from .affinity import Affinity, AffinityBreakdown, Uma
from .child import CarryRates, ChildScore, child_odds, lineage_counts, pair_score, side_score
from .outlook import Outlook
from .gamedata import chara_id_of
from .odds import INHERITANCE_EVENTS, odds_from_chances, white_chances
from .roster import Veteran
from .scoring import Match, PairNeed, Rental

POOL = 400  # pairs that get a trainee assigned, per ranking criterion
ALTERNATIVES = 3  # runner-up trainees shown with each plan
RANK_EXPECTED = "expected"
RANK_WHITES = "whites"
RANK_WISHLIST = "wishlist"
RANK_CHILD = "child"
RANK_VETERAN = "veteran"
RANKINGS = (RANK_EXPECTED, RANK_WHITES, RANK_WISHLIST, RANK_CHILD, RANK_VETERAN)


@dataclass
class Plan:
    match: Match
    trainee: int  # character ID
    affinity: AffinityBreakdown
    odds: dict[int, float]  # white base -> chance it is inherited in a career
    alternatives: list[tuple[int, int, float]] = field(default_factory=list)  # (trainee, affinity, expected)
    wishlist: frozenset[int] = frozenset()
    child: dict[int, float] = field(default_factory=dict)  # lineage white base -> chance it is on the child
    outlook: Outlook | None = None

    @property
    def child_expected(self) -> float:
        return sum(self.child.values())

    @property
    def veteran_expected(self) -> float | None:
        """Whites expected on the veteran: the trainee's usual, plus this lineage over the user's usual one."""
        if self.outlook is None or not self.outlook.runs:
            return None
        return self.outlook.whites(self.trainee) + self.child_expected - self.outlook.lineage

    @property
    def expected(self) -> float:
        return sum(self.odds.values())

    @property
    def wish_expected(self) -> float:
        return sum(self.odds.get(b, 0.0) for b in self.wishlist)

    def key(self, rank_by: str = RANK_EXPECTED) -> tuple:
        m = self.match
        if rank_by == RANK_WHITES:
            return (len(m.white), self.expected, self.affinity.total, m.white_stars)
        if rank_by == RANK_WISHLIST:
            return (round(self.wish_expected, 6), round(self.expected, 6), len(m.white), self.affinity.total)
        if rank_by == RANK_CHILD:
            return (round(self.child_expected, 6), round(self.expected, 6), len(m.white), self.affinity.total)
        if rank_by == RANK_VETERAN:
            return (round(self.veteran_expected or 0.0, 6), round(self.expected, 6), len(m.white), self.affinity.total)
        return (round(self.expected, 6), len(m.white), self.affinity.total, m.white_stars)


def veteran_uma(v: Veteran) -> Uma:
    return Uma(
        chara_id=v.chara_id,
        wins=v.wins,
        parents=[p.chara_id for p in v.parents],
        parent_wins=[p.wins for p in v.parents],
    )


def rental_uma(r: Rental) -> Uma:
    return Uma(
        chara_id=r.chara_id,
        wins=r.main_wins,
        parents=[chara_id_of(r.parent_left_id), chara_id_of(r.parent_right_id)],
        parent_wins=[r.left_wins, r.right_wins],
    )


def owned_trainees(veterans: Iterable[Veteran]) -> list[int]:
    """Characters the user has trained at least once, so they own them."""
    return sorted({v.chara_id for v in veterans if v.chara_id})


Chances = tuple[tuple[int, float], ...]


def _lineage_chances(uma: Veteran | Rental) -> list[Chances]:
    """The parent's white chances, then each of its own parents' (in the
    order of ``veteran_uma`` / ``rental_uma`` parents)."""
    if isinstance(uma, Veteran):
        return [white_chances(tuple(uma.factors))] + [
            white_chances(tuple(p.factors)) for p in uma.parents[:2]
        ]
    return [
        white_chances(tuple(uma.main_white_factors)),
        white_chances(tuple(uma.left_white_factors)),
        white_chances(tuple(uma.right_white_factors)),
    ]


def _sources(one: list[Chances], two: list[Chances], a: AffinityBreakdown):
    """``(chances, affinity)`` for odds_from_chances: parents, then grandparents."""
    sources = [(one[0], a.source_one), (two[0], a.source_two)]
    sources += list(zip(one[1:], a.grand_one))
    sources += list(zip(two[1:], a.grand_two))
    return sources


def _side_counts(uma: Veteran | Rental):
    """How many of a parent and its own parents carry each white."""
    if isinstance(uma, Veteran):
        return lineage_counts([uma.factors] + [p.factors for p in uma.parents[:2]])
    return lineage_counts([uma.main_white_factors, uma.left_white_factors, uma.right_white_factors])


def _affinities(a: AffinityBreakdown) -> tuple[int, ...]:
    return (a.source_one, a.source_two, *a.grand_one, *a.grand_two)


@dataclass
class _NoBonus:
    """Per parent, with no affinity: ``{base: chance of not inheriting it}`` and
    the expected whites. Pairs combine them without recomputing every spark."""

    miss: dict[int, float]
    expected: float


def _no_bonus(lineage: list[Chances]) -> _NoBonus:
    """A parent and its own parents, with no affinity bonus."""
    odds = odds_from_chances([(chances, 0) for chances in lineage])
    return _NoBonus({b: 1 - p for b, p in odds.items()}, sum(odds.values()))


def _frontier(scores: dict[int, tuple[int, ...]]) -> list[int]:
    """Trainees whose source affinities (parents and grandparents) no other
    trainee matches or beats on every source: only they can give the most
    expected whites, which grow with each source's affinity."""
    items = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best: list[tuple[int, tuple[int, ...]]] = []
    for t, s in items:
        if not any(all(x >= y for x, y in zip(b, s)) for _, b in best):
            best.append((t, s))
    return [t for t, _ in best]


def best_plans(
    rentals: list[Rental],
    veterans: list[Veteran],
    affinity: Affinity,
    trainees: list[int],
    limit: int = 20,
    rank_by: str = RANK_EXPECTED,
    wishlist: frozenset[int] = frozenset(),
    needs: tuple[PairNeed, ...] = (),
    carry: CarryRates | None = None,
    outlook: Outlook | None = None,
) -> tuple[list[Plan], int]:
    """Returns (best plans, number of valid parent pairs considered).

    ``needs``: blue/pink sparks the pair must carry; pairs without them are dropped.
    ``carry``: the user's rates of lineage whites ending up on the child
    (``PRIOR`` alone when not given).
    ``outlook``: the whites expected with each trainee, from the user's runs.
    """
    if rank_by == RANK_VETERAN and (outlook is None or not outlook.runs):
        rank_by = RANK_CHILD
    carry = carry or CarryRates()
    table = carry.table()
    seen: set[tuple[str, int]] = set()
    unique_rentals = []
    for r in rentals:
        ident = (r.account_id, r.card_id)
        if ident not in seen:
            seen.add(ident)
            unique_rentals.append(r)

    pairs = [
        m
        for m in (Match(v, r) for r in unique_rentals for v in veterans if v.chara_id != r.chara_id)
        if all(n.matches(m) for n in needs)
    ]
    # Pools, so no ranking misses its best pairs: most whites, and
    # most expected whites before affinity (where stars count).
    by_whites = heapq.nlargest(POOL, pairs, key=lambda m: (len(m.white), m.white_stars))
    no_bonus: dict[int, _NoBonus] = {}
    lineages: dict[int, list[Chances]] = {}

    def lineage(uma: Veteran | Rental) -> list[Chances]:
        if id(uma) not in lineages:
            lineages[id(uma)] = _lineage_chances(uma)
        return lineages[id(uma)]

    def base_expected(m: Match) -> float:
        # Expected whites with no affinity bonus, from each side's figures
        # (a parent and its own parents): a white both sides have counts once.
        parts = []
        for uma in (m.a, m.b):
            if id(uma) not in no_bonus:
                no_bonus[id(uma)] = _no_bonus(lineage(uma))
            parts.append(no_bonus[id(uma)])
        x, y = sorted(parts, key=lambda p: len(p.miss))
        other = y.miss
        overlap = 0.0
        for b, miss in x.miss.items():
            if b in other:
                overlap += (1 - miss) * (1 - other[b])
        return x.expected + y.expected - overlap

    by_odds = heapq.nlargest(POOL, pairs, key=base_expected)
    by_wish: list[Match] = []
    if wishlist:

        def base_wish(m: Match) -> tuple[float, float]:
            base_expected(m)  # fills no_bonus for both parents
            x, y = no_bonus[id(m.a)], no_bonus[id(m.b)]
            wish = sum(1 - x.miss.get(b, 1.0) * y.miss.get(b, 1.0) for b in wishlist)
            return wish, x.expected + y.expected

        by_wish = heapq.nlargest(POOL, pairs, key=base_wish)
    sides: dict[int, ChildScore] = {}

    def side(uma: Veteran | Rental) -> ChildScore:
        if id(uma) not in sides:
            sides[id(uma)] = side_score(_side_counts(uma), table)
        return sides[id(uma)]

    by_child: list[Match] = []
    if rank_by in (RANK_CHILD, RANK_VETERAN):
        by_child = heapq.nlargest(POOL, pairs, key=lambda m: pair_score(side(m.a), side(m.b), table))
    pool = list({id(m): m for m in by_whites + by_odds + by_wish + by_child}.values())

    plans = []
    for m in pool:
        one, two = veteran_uma(m.a), rental_uma(m.b)  # type: ignore[arg-type]
        race = affinity.race_parts(one, two)
        grand_race = (affinity.grand_race(one), affinity.grand_race(two))
        chances_one, chances_two = lineage(m.a), lineage(m.b)
        breakdowns = {
            t: affinity.score(t, one, two, race, grand_race)
            for t in trainees
            # The trainee can't be the same character as either parent.
            if t not in (one.chara_id, two.chara_id)
        }
        if not breakdowns:
            continue
        if rank_by == RANK_VETERAN:
            # The trainee is the uma expected to end with the most whites; odds
            # only for it and the runner-ups.
            assert outlook is not None
            candidates = set(
                sorted(breakdowns, key=lambda t: (outlook.whites(t), breakdowns[t].total, -t), reverse=True)[
                    : ALTERNATIVES + 1
                ]
            )
        else:
            # Exact odds for every trainee that could win, plus the next few by
            # affinity for the runner-up list.
            candidates = set(_frontier({t: _affinities(a) for t, a in breakdowns.items()}))
            candidates |= set(
                sorted(breakdowns, key=lambda t: breakdowns[t].source_one + breakdowns[t].source_two, reverse=True)[
                    : ALTERNATIVES * 2
                ]
            )
        scored = []
        for t in candidates:
            a = breakdowns[t]
            odds = odds_from_chances(_sources(chances_one, chances_two, a), INHERITANCE_EVENTS)
            total = sum(odds.values())
            # With the wishlist ranking the trainee is chosen for the wishlist first.
            if rank_by == RANK_WISHLIST:
                goal = sum(odds.get(b, 0.0) for b in wishlist)
            elif rank_by == RANK_VETERAN:
                goal = outlook.whites(t)  # type: ignore[union-attr]
            else:
                goal = total
            scored.append((goal, total, a.total, -t, t, a, odds))
        scored.sort(key=lambda s: s[:4], reverse=True)
        _, _, _, _, trainee, best, odds = scored[0]
        alternatives = [(t, a.total, e) for _, e, _, _, t, a, _ in scored[1 : ALTERNATIVES + 1]]
        child = child_odds(side(m.a).counts, side(m.b).counts, carry)
        plans.append(Plan(m, trainee, best, odds, alternatives, wishlist, child, outlook))

    plans.sort(key=lambda p: p.key(rank_by), reverse=True)
    result, used = [], set()
    for p in plans:
        rental = p.match.b
        ident = (rental.account_id, rental.card_id)  # type: ignore[union-attr]
        if ident in used:
            continue
        used.add(ident)
        result.append(p)
        if len(result) >= limit:
            break
    return result, len(pairs)
