"""Inheritance odds: how many of the parents' whites the trainee is expected to get.

Port of uma.moe's ``spark-probability.ts`` (umamoe-frontend,
``src/lib/inheritance/sparks/``). Each spark on a parent has, at every
inheritance event, a chance that depends on its kind and stars, raised by the
affinity of that parent:

    chance = min(100%, base[kind][stars] * (1 + affinity / 100))

Base chances in %, by stars 0..3 (uma.moe's spark types):
blue 70/80/90, pink 1/3/5, unique 5/10/15, race 1/2/3, skill and scenario 3/6/9
(and anything else like skill). A career has two inheritance events.

A parent's affinity, as uma.moe's lineage planner gives it for the sources P1/P2:
the trainee with that parent and its parents (``AffinityBreakdown.parent_one``),
plus the two parents together, plus the G1 bonus of the links that involve
that parent (parent-partner, parent-its own parents).

The expected number of distinct whites inherited in one career is the sum,
over each distinct white, of the chance it procs at least once from any
parent in either event.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Iterable, Sequence

import numpy as np

from .sparks import WHITE, spark_base, spark_kind, spark_stars, white_subtype

INHERITANCE_EVENTS = 2

# uma.moe spark types: 0 blue, 1 pink, 2 race, 3 skill, 4 scenario, 5 unique.
BASE_CHANCES = {
    0: (0, 70, 80, 90),
    1: (0, 1, 3, 5),
    5: (0, 5, 10, 15),
    2: (0, 1, 2, 3),
    3: (0, 3, 6, 9),
    4: (0, 3, 6, 9),
}
_WHITE_TYPES = {"race": 2, "skill": 3, "scenario": 4}


def spark_probability(spark_type: int, stars: int, affinity: int) -> float:
    """Chance (0..1) that one spark procs at one inheritance event."""
    chances = BASE_CHANCES.get(spark_type, BASE_CHANCES[3])
    base = chances[max(0, min(3, int(stars)))]
    return min(100.0, max(0.0, base * (1 + affinity / 100))) / 100


def white_type(factor_id: int) -> int:
    return _WHITE_TYPES.get(white_subtype(factor_id), 3)


@lru_cache(maxsize=16384)
def white_chances(factors: tuple[int, ...]) -> tuple[tuple[int, float], ...]:
    """``(white base, chance per event with no affinity)`` for one parent's sparks."""
    return tuple(
        (spark_base(fid), spark_probability(white_type(fid), spark_stars(fid), 0))
        for fid in factors
        if spark_kind(fid) == WHITE
    )


def odds_from_chances(
    sources: Iterable[tuple[Sequence[tuple[int, float]], int]],
    events: int = INHERITANCE_EVENTS,
) -> dict[int, float]:
    """Like ``white_odds``, from ``white_chances`` lists (fast path)."""
    none: dict[int, float] = {}
    for chances, affinity in sources:
        boost = 1 + affinity / 100
        for base, c in chances:
            p = c * boost
            q = 0.0 if p >= 1 else (1 - p) ** events
            none[base] = none.get(base, 1.0) * q
    return {base: 1 - q for base, q in none.items()}


def odds_rows(
    chances: Sequence[Sequence[tuple[int, float]]],
    affinities: Sequence[Sequence[int]],
    events: int = INHERITANCE_EVENTS,
) -> tuple[list[int], np.ndarray]:
    """``odds_from_chances`` for many sets of affinities at once (one row each,
    one affinity per source of ``chances``): the white bases, in the order
    ``odds_from_chances`` gives them (first seen), and each row's odds of each.

    The arithmetic is the same, in the same order, so the numbers are equal:
    a source without a white multiplies its chance of missing by exactly 1.
    """
    bases: dict[int, int] = {}
    for source in chances:
        for base, _ in source:
            bases.setdefault(base, len(bases))
    table = np.zeros((len(chances), len(bases)))  # source x base: chance per event, no affinity
    for s, source in enumerate(chances):
        for base, chance in source:
            table[s, bases[base]] = chance
    boost = 1 + np.asarray(affinities, dtype=float).reshape(len(affinities), len(chances)) / 100
    p = table[None, :, :] * boost[:, :, None]
    miss = np.where(p >= 1, 0.0, (1 - p) ** events)
    none = np.ones((len(boost), len(bases)))
    for s in range(len(chances)):  # source by source, as odds_from_chances multiplies
        none = none * miss[:, s, :]
    return list(bases), 1 - none


def row_sums(values: np.ndarray) -> np.ndarray:
    """Each row's sum, added left to right like ``sum`` (numpy's own sum pairs terms)."""
    return np.cumsum(values, axis=1)[:, -1] if values.shape[1] else np.zeros(len(values))


def white_odds(
    sources: Iterable[tuple[Iterable[int], int]],
    events: int = INHERITANCE_EVENTS,
) -> dict[int, float]:
    """``{white base: chance it is inherited at least once in a career}``.

    ``sources`` is ``(factor IDs of one parent, that parent's affinity)``.
    The same white on both parents gets two independent chances.
    """
    return odds_from_chances(
        ((white_chances(tuple(factors)), affinity) for factors, affinity in sources), events
    )


def expected_whites(sources: Iterable[tuple[Iterable[int], int]]) -> float:
    return sum(white_odds(sources).values())
