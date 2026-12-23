"""Best plan: which of my veterans, which rental and which trainee to use.

1. Every valid (my veteran, rental) pair is a candidate (see ``scoring.Match``).
2. The most promising pairs get a trainee: for each candidate trainee the
   tool computes the affinity with the two parents and their parents, and
   from it the expected number of distinct whites the trainee inherits in a
   career (``odds.py``). The trainee with the most expected whites wins
   (then the highest affinity). A trainee can't be the same character as
   either parent.
3. Plans are ranked by expected inherited whites (default), by distinct
   whites on the two parents, or by the expected inherited whites of the
   user's wishlist (then all expected whites); one plan per rental. With the
   wishlist ranking the trainee is the one that inherits the most wishlist
   whites.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Iterable

from .affinity import Affinity, AffinityBreakdown, Uma
from .gamedata import chara_id_of
from .odds import INHERITANCE_EVENTS, odds_from_chances, white_chances
from .roster import Veteran
from .scoring import Match, PairNeed, Rental

POOL = 400  # pairs that get a trainee assigned, per ranking criterion
ALTERNATIVES = 3  # runner-up trainees shown with each plan
RANK_EXPECTED = "expected"
RANK_WHITES = "whites"
RANK_WISHLIST = "wishlist"
RANKINGS = (RANK_EXPECTED, RANK_WHITES, RANK_WISHLIST)


@dataclass
class Plan:
    match: Match
    trainee: int  # character ID
    affinity: AffinityBreakdown
    odds: dict[int, float]  # white base -> chance it is inherited in a career
    alternatives: list[tuple[int, int, float]] = field(default_factory=list)  # (trainee, affinity, expected)
    wishlist: frozenset[int] = frozenset()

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


def _chances(m: Match):
    rental: Rental = m.b  # type: ignore[assignment]
    return white_chances(tuple(m.a.factors)), white_chances(tuple(rental.main_white_factors))


@dataclass
class _NoBonus:
    """Per parent, with no affinity: ``{base: chance of not inheriting it}`` and
    the expected whites. Pairs combine them without recomputing every spark."""

    miss: dict[int, float]
    expected: float


def _no_bonus(chances) -> _NoBonus:
    odds = odds_from_chances([(chances, 0)])
    return _NoBonus({b: 1 - p for b, p in odds.items()}, sum(odds.values()))


def _frontier(scores: list[tuple[int, int, int]]) -> list[tuple[int, int, int]]:
    """Trainees ``(trainee, affinity of parent 1's sparks, of parent 2's)`` not
    beaten on both: only they can give the most expected whites, which grow
    with each parent's affinity."""
    best: list[tuple[int, int, int]] = []
    for t in sorted(scores, key=lambda s: (s[1], s[2]), reverse=True):
        if not best or t[2] > max(b[2] for b in best):
            best.append(t)
    return best


def best_plans(
    rentals: list[Rental],
    veterans: list[Veteran],
    affinity: Affinity,
    trainees: list[int],
    limit: int = 20,
    rank_by: str = RANK_EXPECTED,
    wishlist: frozenset[int] = frozenset(),
    needs: tuple[PairNeed, ...] = (),
) -> tuple[list[Plan], int]:
    """Returns (best plans, number of valid parent pairs considered).

    ``needs``: blue/pink sparks the pair must carry; pairs without them are dropped.
    """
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

    def base_expected(m: Match) -> float:
        # Expected whites with no affinity bonus, from the two parents' own
        # figures: a white both have is counted once.
        parts = []
        for key, chances in zip((id(m.a), id(m.b)), _chances(m)):
            if key not in no_bonus:
                no_bonus[key] = _no_bonus(chances)
            parts.append(no_bonus[key])
        x, y = parts
        overlap = sum((1 - x.miss[b]) * (1 - y.miss[b]) for b in x.miss.keys() & y.miss.keys())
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
    pool = list({id(m): m for m in by_whites + by_odds + by_wish}.values())

    plans = []
    for m in pool:
        one, two = veteran_uma(m.a), rental_uma(m.b)  # type: ignore[arg-type]
        race = affinity.race_parts(one, two)
        chances_one, chances_two = _chances(m)
        breakdowns = {
            t: affinity.score(t, one, two, race)
            for t in trainees
            # The trainee can't be the same character as either parent.
            if t not in (one.chara_id, two.chara_id)
        }
        if not breakdowns:
            continue
        sources = [(t, a.source_one, a.source_two) for t, a in breakdowns.items()]
        # Exact odds for every trainee that could win, plus the next few by
        # affinity for the runner-up list.
        candidates = {t for t, _, _ in _frontier(sources)}
        candidates |= {
            t for t, _, _ in sorted(sources, key=lambda s: s[1] + s[2], reverse=True)[: ALTERNATIVES * 2]
        }
        scored = []
        for t in candidates:
            a = breakdowns[t]
            odds = odds_from_chances(
                [(chances_one, a.source_one), (chances_two, a.source_two)], INHERITANCE_EVENTS
            )
            total = sum(odds.values())
            # With the wishlist ranking the trainee is chosen for the wishlist first.
            goal = sum(odds.get(b, 0.0) for b in wishlist) if rank_by == RANK_WISHLIST else total
            scored.append((goal, total, a.total, -t, t, a, odds))
        scored.sort(key=lambda s: s[:4], reverse=True)
        _, _, _, _, trainee, best, odds = scored[0]
        alternatives = [(t, a.total, e) for _, e, _, _, t, a, _ in scored[1 : ALTERNATIVES + 1]]
        plans.append(Plan(m, trainee, best, odds, alternatives, wishlist))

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
