"""Best plan: which of my veterans, which rental and which trainee to use.

1. Every valid (my veteran, rental) pair is a candidate (see ``scoring.Match``).
   ``pairscan.py`` scores them all at once with matrices and keeps the best
   ``POOL`` by each cheap figure (whites, expected whites with no bonus,
   wishlist, child).
2. The pairs of that pool get a trainee: for each candidate trainee the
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

from dataclasses import dataclass, field
from functools import cached_property
from typing import Iterable

import numpy as np

from .affinity import RACE_POINTS, Affinity, AffinityBreakdown, Uma
from .child import CarryRates, ChildScore, child_odds, lineage_counts, side_score
from .outlook import Outlook
from .gamedata import chara_id_of
from .odds import odds_from_chances, odds_rows, row_sums, white_chances
from .pairscan import Side, pool_pairs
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

    @cached_property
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


def _side_counts(uma: Veteran | Rental):
    """How many of a parent and its own parents carry each white."""
    if isinstance(uma, Veteran):
        return lineage_counts([uma.factors] + [p.factors for p in uma.parents[:2]])
    return lineage_counts([uma.main_white_factors, uma.left_white_factors, uma.right_white_factors])


def _frontier(scores: dict[int, tuple[int, ...]]) -> list[int]:
    """Trainees whose source affinities (parents and grandparents) no other
    trainee matches or beats on every source: only they can give the most
    expected whites, which grow with each source's affinity."""
    items = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    if len(items) < 2:
        return [t for t, _ in items]
    # In that order a trainee is kept unless an earlier one matches or beats it
    # everywhere (an earlier one that was dropped has a kept one above it).
    v = np.array([s for _, s in items])
    beaten = np.triu((v[:, None, :] >= v[None, :, :]).all(axis=2), 1).any(axis=0)
    return [t for (t, _), out in zip(items, beaten.tolist()) if not out]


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

    lineages: dict[int, list[Chances]] = {}

    def lineage(uma: Veteran | Rental) -> list[Chances]:
        if id(uma) not in lineages:
            lineages[id(uma)] = _lineage_chances(uma)
        return lineages[id(uma)]

    sides: dict[int, ChildScore] = {}

    def side(uma: Veteran | Rental) -> ChildScore:
        if id(uma) not in sides:
            sides[id(uma)] = side_score(_side_counts(uma), table)
        return sides[id(uma)]

    need_child = rank_by in (RANK_CHILD, RANK_VETERAN)

    def figures(uma: Veteran | Rental) -> Side:
        # Odds of a parent's and its own parents' whites with no affinity bonus.
        chance = odds_from_chances([(chances, 0) for chances in lineage(uma)])
        return Side(
            main_white=uma.main_white,
            main_white_stars=uma.main_white_stars,
            chance=chance,
            expected=sum(chance.values()),
            child=side(uma) if need_child else None,
        )

    # Pools, so no ranking misses its best pairs: most whites, most expected
    # whites before affinity (where stars count), the wishlist, the child.
    pooled, considered = pool_pairs(
        veterans, unique_rentals, figures, POOL, needs, wishlist, table if need_child else None
    )
    pool = [Match(v, r) for r, v in pooled]

    umas: dict[int, Uma] = {}
    grand_races: dict[int, tuple[int, ...]] = {}
    terms: dict[int, dict[int, tuple[int, tuple[int, ...]]]] = {}

    def uma_of(x: Veteran | Rental) -> Uma:
        if id(x) not in umas:
            umas[id(x)] = veteran_uma(x) if isinstance(x, Veteran) else rental_uma(x)
        return umas[id(x)]

    def grand_race(x: Veteran | Rental) -> tuple[int, ...]:
        if id(x) not in grand_races:
            grand_races[id(x)] = affinity.grand_race(uma_of(x))
        return grand_races[id(x)]

    def side_terms(x: Veteran | Rental) -> dict[int, tuple[int, tuple[int, ...]]]:
        """Per trainee, the parts of ``affinity.score`` that depend on one parent
        only: its relation with the trainee and its own parents' source
        affinities. Worked out once per parent, not once per pair."""
        if id(x) not in terms:
            u, g = uma_of(x), grand_race(x)
            terms[id(x)] = {t: (affinity.relation(t, u), affinity.grand_sources(t, u, g)) for t in trainees}
        return terms[id(x)]

    g1s: dict[int, set[int]] = {}

    def g1_of(x: Veteran | Rental) -> set[int]:
        if id(x) not in g1s:
            g1s[id(x)] = affinity.g1(uma_of(x).wins)
        return g1s[id(x)]

    plans = []
    for m in pool:
        one, two = uma_of(m.a), uma_of(m.b)
        # affinity.race_parts, from each parent's G1s and its bonus with its own parents.
        race_pair = RACE_POINTS * len(g1_of(m.a) & g1_of(m.b))
        race_one, race_two = sum(grand_race(m.a)), sum(grand_race(m.b))
        parent_pair = affinity.pair(one.chara_id, two.chara_id)
        chances_one, chances_two = lineage(m.a), lineage(m.b)
        terms_one, terms_two = side_terms(m.a), side_terms(m.b)
        # Each trainee's source affinities (source_one, source_two, grand_one,
        # grand_two of its breakdown: the order of the odds' sources) and total affinity. The trainee can't be the same character as either parent.
        vectors: dict[int, tuple[int, ...]] = {}
        totals_aff: dict[int, int] = {}
        for t in trainees:
            if t in (one.chara_id, two.chara_id):
                continue
            p1, g1 = terms_one[t]
            p2, g2 = terms_two[t]
            vectors[t] = (p1 + parent_pair + race_pair + race_one, p2 + parent_pair + race_pair + race_two, *g1, *g2)
            totals_aff[t] = p1 + p2 + parent_pair + race_pair + race_one + race_two
        if not vectors:
            continue
        if rank_by == RANK_VETERAN:
            # The trainee is the uma expected to end with the most whites; odds
            # only for it and the runner-ups.
            assert outlook is not None
            candidates = set(
                sorted(vectors, key=lambda t: (outlook.whites(t), totals_aff[t], -t), reverse=True)[: ALTERNATIVES + 1]
            )
        else:
            # Exact odds for every trainee that could win, plus the next few by
            # affinity for the runner-up list.
            candidates = set(_frontier(vectors))
            candidates |= set(sorted(vectors, key=lambda t: vectors[t][0] + vectors[t][1], reverse=True)[: ALTERNATIVES * 2])
        breakdowns = {
            t: AffinityBreakdown(
                parent_one=terms_one[t][0],
                parent_two=terms_two[t][0],
                parent_pair=parent_pair,
                race_pair=race_pair,
                race_one=race_one,
                race_two=race_two,
                grand_one=terms_one[t][1],
                grand_two=terms_two[t][1],
            )
            for t in candidates
        }
        # The odds of every white for all the candidates at once (same numbers
        # as odds_from_chances on each).
        cand = list(candidates)
        sources = [chances_one[0], chances_two[0], *chances_one[1:], *chances_two[1:]]
        rows = [vectors[t] for t in cand]
        bases, odds_by_row = odds_rows(sources, rows)
        totals = row_sums(odds_by_row).tolist()
        if rank_by == RANK_WISHLIST:
            # With the wishlist ranking the trainee is chosen for the wishlist first.
            column = {b: i for i, b in enumerate(bases)}
            goals: list = [0] * len(cand)
            for b in wishlist:
                if b in column:
                    goals = [g + x for g, x in zip(goals, odds_by_row[:, column[b]].tolist())]
                else:
                    goals = [g + 0.0 for g in goals]
        elif rank_by == RANK_VETERAN:
            goals = [outlook.whites(t) for t in cand]  # type: ignore[union-attr]
        else:
            goals = totals
        scored = [
            (goals[i], totals[i], breakdowns[t].total, -t, t, breakdowns[t], i) for i, t in enumerate(cand)
        ]
        scored.sort(key=lambda s: s[:4], reverse=True)
        _, _, _, _, trainee, best, row = scored[0]
        odds = dict(zip(bases, odds_by_row[row].tolist()))
        alternatives = [(t, a.total, e) for _, e, _, _, t, a, _ in scored[1 : ALTERNATIVES + 1]]
        plan = Plan(m, trainee, best, odds, alternatives, wishlist, outlook=outlook)
        if need_child:  # ranked by it; otherwise only the plans shown need it
            plan.child = child_odds(side(m.a).counts, side(m.b).counts, carry, table)
        plans.append(plan)

    plans.sort(key=lambda p: p.key(rank_by), reverse=True)
    result, used = [], set()
    for p in plans:
        rental = p.match.b
        ident = (rental.account_id, rental.card_id)  # type: ignore[union-attr]
        if ident in used:
            continue
        used.add(ident)
        if not need_child:
            p.child = child_odds(side(p.match.a).counts, side(p.match.b).counts, carry, table)
        result.append(p)
        if len(result) >= limit:
            break
    return result, considered
