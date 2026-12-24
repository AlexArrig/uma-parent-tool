"""Whites on the child: how many of the lineage's whites the trained uma will carry.

Inheriting a white only gives skill hints. The veteran that comes out of a
career has a white spark only if a roll at the end of the career makes it:
for a skill it learned, a G1 it won, or its scenario. Public guides put that
roll at 20% (○), 25% (◎) or 40% (gold) for a learned skill, times about 1.1
for each of the six ancestors (two parents, four grandparents) that has the
same spark (uma.moe's lineage planner shows the same numbers). Whether the
skill gets learned, or the G1 won, depends on the player and the trainee, so
the tool doesn't model those steps: it measures the whole chain on the user's
own veterans instead.

For every veteran in the export, each white on its six ancestors is a case:
``n`` is how many of the six carry it, and it's a hit if the veteran has it
too. The chance that a white carried by ``n`` of the six ends up on the child
is the user's hit rate for that kind and ``n``, pulled towards ``PRIOR`` when
the user has few cases (``(hits + K * prior) / (cases + K)``).

``PRIOR`` was measured on one player's 258 veterans (December 2026, mostly
Independent Training): a white on one ancestor ended up on the child 9% of
the time, on all six 53%. Stars made little difference once ``n`` is known.
"""

from __future__ import annotations

from collections import Counter
from functools import lru_cache
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .sparks import WHITE, WHITE_RACE, WHITE_SCENARIO, spark_base, spark_kind, white_subtype

ANCESTORS = 6
CARRY_WEIGHT = 20  # K: cases of prior per (kind, n)

KIND_SKILL, KIND_RACE, KIND_SCENARIO = 0, 1, 2
KIND_NAMES = {KIND_SKILL: "skill", KIND_RACE: "race", KIND_SCENARIO: "scenario"}

# Chance (0..1) that a white carried by n = 1..6 of the six ancestors ends up on the child.
PRIOR: dict[int, tuple[float, ...]] = {
    KIND_SKILL: (0.09, 0.14, 0.19, 0.32, 0.37, 0.53),
    KIND_RACE: (0.14, 0.22, 0.26, 0.31, 0.35, 0.40),
    KIND_SCENARIO: (0.20, 0.22, 0.24, 0.26, 0.28, 0.30),
}


@lru_cache(maxsize=None)
def white_kind(base: int) -> int:
    """Skill (and any other white), race or scenario, from a white spark base."""
    sub = white_subtype(base * 10 + 1)
    if sub == WHITE_RACE:
        return KIND_RACE
    if sub == WHITE_SCENARIO:
        return KIND_SCENARIO
    return KIND_SKILL


def white_set(factors: Iterable[int]) -> frozenset[int]:
    return frozenset(spark_base(f) for f in factors if spark_kind(f) == WHITE)


def lineage_counts(umas: Sequence[Iterable[int]]) -> Counter[int]:
    """How many of these umas (a parent and its own parents) carry each white base."""
    counts: Counter[int] = Counter()
    for factors in umas:
        counts.update(white_set(factors))
    return counts


def carried(child: Iterable[int], ancestors: Sequence[Iterable[int]]) -> list[list[int]]:
    """One veteran's cases, summed: ``[kind, n, cases, hits]`` rows."""
    own = white_set(child)
    rows: Counter[tuple[int, int]] = Counter()
    hits: Counter[tuple[int, int]] = Counter()
    for base, n in lineage_counts(ancestors).items():
        key = (white_kind(base), min(n, ANCESTORS))
        rows[key] += 1
        hits[key] += base in own
    return [[kind, n, rows[(kind, n)], hits[(kind, n)]] for kind, n in sorted(rows)]


@dataclass
class CarryRates:
    """Chance per (kind, n), from the user's veterans with ``PRIOR`` as the anchor."""

    cases: dict[tuple[int, int], tuple[int, int]] = field(default_factory=dict)  # (kind, n) -> (cases, hits)

    @classmethod
    def from_rows(cls, rows: Iterable[Sequence[int]]) -> "CarryRates":
        cases: dict[tuple[int, int], list[int]] = {}
        for row in rows:
            if len(row) != 4:
                continue
            kind, n, count, hit = (int(x) for x in row)
            if kind not in PRIOR or not 1 <= n <= ANCESTORS or count < 0 or not 0 <= hit <= count:
                continue
            c = cases.setdefault((kind, n), [0, 0])
            c[0] += count
            c[1] += hit
        return cls({k: (c, h) for k, (c, h) in cases.items()})

    @property
    def total_cases(self) -> int:
        return sum(c for c, _ in self.cases.values())

    def rate(self, kind: int, n: int) -> float:
        n = max(1, min(n, ANCESTORS))
        prior = PRIOR.get(kind, PRIOR[KIND_SKILL])[n - 1]
        count, hits = self.cases.get((kind, n), (0, 0))
        return (hits + CARRY_WEIGHT * prior) / (count + CARRY_WEIGHT)

    def table(self) -> dict[int, list[float]]:
        """Rates by n = 1..6 per kind, made non-decreasing in n (one more
        ancestor with the spark never lowers the chance; small samples can)."""
        out = {}
        for kind in PRIOR:
            weights = [self.cases.get((kind, n), (0, 0))[0] + CARRY_WEIGHT for n in range(1, ANCESTORS + 1)]
            out[kind] = _monotone([self.rate(kind, n) for n in range(1, ANCESTORS + 1)], weights)
        return out


def _monotone(values: list[float], weights: list[int]) -> list[float]:
    """Weighted pool-adjacent-violators: the closest non-decreasing sequence."""
    blocks: list[list[float]] = []  # [mean, weight, length]
    for v, w in zip(values, weights):
        blocks.append([v, float(w), 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            (m1, w1, l1), (m2, w2, l2) = blocks[-2], blocks.pop()
            blocks[-1] = [(m1 * w1 + m2 * w2) / (w1 + w2), w1 + w2, l1 + l2]
    return [m for m, _, length in blocks for _ in range(length)]


def lineage_expected(rows: Iterable[Sequence[int]], table: dict[int, list[float]]) -> float:
    """Expected lineage whites on a veteran, from its ``carried`` rows."""
    return sum(count * table[kind][min(max(n, 1), ANCESTORS) - 1] for kind, n, count, _ in rows if kind in table)


def child_odds(
    one: Counter[int], two: Counter[int], rates: CarryRates, table: dict[int, list[float]] | None = None
) -> dict[int, float]:
    """For each white on the six ancestors: chance it ends up on the child.
    ``table`` is ``rates.table()``, when the caller already has it."""
    table = table or rates.table()
    out = {}
    for base in one.keys() | two.keys():
        n = min(one.get(base, 0) + two.get(base, 0), ANCESTORS)
        out[base] = table[white_kind(base)][n - 1]
    return out


@dataclass
class ChildScore:
    """Per side (a parent and its own parents): its counts and its score alone,
    so pairs only need to look at the whites both sides share."""

    counts: Counter[int]
    alone: float


def side_score(counts: Counter[int], table: dict[int, list[float]]) -> ChildScore:
    return ChildScore(counts, sum(table[white_kind(b)][min(n, ANCESTORS) - 1] for b, n in counts.items()))


def pair_score(x: ChildScore, y: ChildScore, table: dict[int, list[float]]) -> float:
    """Expected lineage whites on the child for the pair (same as summing ``child_odds``)."""
    if len(x.counts) > len(y.counts):
        x, y = y, x
    total = x.alone + y.alone
    for b, a in x.counts.items():
        c = y.counts.get(b)
        if c:
            rates = table[white_kind(b)]
            total += rates[min(a + c, ANCESTORS) - 1] - rates[a - 1] - rates[c - 1]
    return total
