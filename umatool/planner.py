"""Best plan: which of my veterans, which rental and which trainee to use.

1. Every valid (my veteran, rental) pair is scored by the distinct whites on the
   two parents (see ``scoring.Match``).
2. For the best pairs, each candidate trainee is scored by affinity with the
   two parents and their parents; the trainee with the highest affinity wins.
   A trainee can't be the same character as either parent.
3. Plans are ranked by whites, then affinity; one plan per rental.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Iterable

from .affinity import Affinity, AffinityBreakdown, Uma
from .gamedata import chara_id_of
from .roster import Veteran
from .scoring import Match, Rental

POOL = 400  # best pairs by whites that get a trainee assigned
ALTERNATIVES = 3  # runner-up trainees shown with each plan


@dataclass
class Plan:
    match: Match
    trainee: int  # character ID
    affinity: AffinityBreakdown
    alternatives: list[tuple[int, int]] = field(default_factory=list)  # next best (trainee, affinity)

    @property
    def key(self) -> tuple[int, int, int, int]:
        m = self.match
        return (len(m.white), self.affinity.total, m.white_stars, len(m.lineage_white))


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


def best_plans(
    rentals: list[Rental],
    veterans: list[Veteran],
    affinity: Affinity,
    trainees: list[int],
    limit: int = 20,
) -> tuple[list[Plan], int]:
    """Returns (best plans, number of valid parent pairs considered)."""
    seen: set[tuple[str, int]] = set()
    unique_rentals = []
    for r in rentals:
        ident = (r.account_id, r.card_id)
        if ident not in seen:
            seen.add(ident)
            unique_rentals.append(r)

    pairs = [Match(v, r) for r in unique_rentals for v in veterans if v.chara_id != r.chara_id]
    pool = heapq.nlargest(POOL, pairs, key=lambda m: (len(m.white), m.white_stars))

    plans = []
    for m in pool:
        one, two = veteran_uma(m.a), rental_uma(m.b)  # type: ignore[arg-type]
        race = affinity.race(one, two)
        # The trainee can't be the same character as either parent.
        scored = sorted(
            (
                (affinity.score(t, one, two, race), t)
                for t in trainees
                if t not in (one.chara_id, two.chara_id)
            ),
            key=lambda s: s[0].total,
            reverse=True,
        )
        if scored:
            best, trainee = scored[0]
            plans.append(Plan(m, trainee, best, [(t, a.total) for a, t in scored[1:ALTERNATIVES + 1]]))

    plans.sort(key=lambda p: p.key, reverse=True)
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
