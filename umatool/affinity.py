"""Affinity (compatibility) between the trainee, its parents and grandparents.

Port of uma.moe's affinity engine and lineage planner (umamoe-frontend,
``src/lib/veterans/affinity/affinity-engine.ts`` and
``src/lib/lineage/planner.ts``). ``data/affinity.json`` holds two tables
indexed by character: ``aff2`` (pairs, n*n) and ``aff3`` (triples, n*n*n).
For a trainee T with parents P1, P2 and grandparents G1a, G1b, G2a, G2b:

    relation = aff2(T,P1) + aff3(T,P1,G1a) + aff3(T,P1,G1b)
             + aff2(T,P2) + aff3(T,P2,G2a) + aff3(T,P2,G2b)
             + aff2(P1,P2)
    race     = 3 x G1 races won by both, for P1-P2, P1-G1a, P1-G1b, P2-G2a, P2-G2b
    total    = relation + race

G1 wins are compared by ``group_id`` (``data/g1_saddles.json``), so the same
G1 won in different years counts once. Race affinity doesn't depend on the
trainee. Higher affinity raises the chance that sparks are inherited.

Each grandparent's own sparks are inherited too, with a smaller affinity of
their own (uma.moe's ``plannerAffinityBreakdown`` for ``p1-1`` etc.): the
triple aff3(T, parent, grandparent) plus the G1 bonus of that parent with that
grandparent; no pair term and no parent-parent term.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

RACE_POINTS = 3


@dataclass(frozen=True)
class AffinityBreakdown:
    parent_one: int  # trainee-parent 1 plus the two triples through its parents
    parent_two: int
    parent_pair: int  # parent 1 - parent 2
    race_pair: int = 0  # G1 bonus, parent 1 - parent 2
    race_one: int = 0  # G1 bonus, parent 1 - its own parents
    race_two: int = 0
    grand_one: tuple[int, ...] = ()  # affinity of each of parent 1's parents' own sparks
    grand_two: tuple[int, ...] = ()

    @property
    def race(self) -> int:
        return self.race_pair + self.race_one + self.race_two

    @property
    def total(self) -> int:
        return self.parent_one + self.parent_two + self.parent_pair + self.race

    @property
    def source_one(self) -> int:
        """Affinity that raises the odds of parent 1's own sparks (uma.moe's P1 source)."""
        return self.parent_one + self.parent_pair + self.race_pair + self.race_one

    @property
    def source_two(self) -> int:
        return self.parent_two + self.parent_pair + self.race_pair + self.race_two


@dataclass(frozen=True)
class Uma:
    """A parent for affinity purposes: its character and its parents (both
    as character IDs) and the win saddles of it and of its parents."""

    chara_id: int
    wins: Sequence[int] = ()
    parents: Sequence[int] = ()  # character IDs, up to 2
    parent_wins: Sequence[Sequence[int]] = ()  # aligned with parents


class Affinity:
    def __init__(
        self,
        chars: Sequence[int],
        aff2: Sequence[int],
        aff3: Sequence[int],
        g1_groups: dict[int, int] | None = None,
    ):
        self.chars = list(chars)
        self.size = len(self.chars)
        self.index = {c: i for i, c in enumerate(self.chars)}
        self.aff2 = aff2
        self.aff3 = aff3
        self.g1_groups = g1_groups or {}

    @classmethod
    def load(cls, data_dir: str | Path) -> "Affinity":
        data_dir = Path(data_dir)
        with open(data_dir / "affinity.json", encoding="utf-8") as f:
            data = json.load(f)
        groups = {}
        saddles = data_dir / "g1_saddles.json"
        if saddles.exists():
            with open(saddles, encoding="utf-8") as f:
                groups = {int(k): int(v) for k, v in json.load(f)["g1_saddle_groups"].items()}
        return cls(data["chars"], data["aff2"], data["aff3"], groups)

    def knows(self, chara_id: int) -> bool:
        return chara_id in self.index

    def pair(self, a: int, b: int) -> int:
        i, j = self.index.get(a), self.index.get(b)
        if i is None or j is None:
            return 0
        return self.aff2[i * self.size + j]

    def triple(self, a: int, b: int, c: int) -> int:
        i, j, k = self.index.get(a), self.index.get(b), self.index.get(c)
        if i is None or j is None or k is None:
            return 0
        return self.aff3[(i * self.size + j) * self.size + k]

    def g1(self, wins: Sequence[int]) -> set[int]:
        return {self.g1_groups[w] for w in wins if w in self.g1_groups}

    def shared_wins(self, a: Sequence[int], b: Sequence[int]) -> int:
        return RACE_POINTS * len(self.g1(a) & self.g1(b))

    def race_parts(self, one: Uma, two: Uma) -> tuple[int, int, int]:
        """G1 bonus of a pair as (parent-parent, parent 1-its parents,
        parent 2-its parents). Doesn't depend on the trainee."""
        own = [sum(self.shared_wins(u.wins, w) for w in u.parent_wins[:2]) for u in (one, two)]
        return self.shared_wins(one.wins, two.wins), own[0], own[1]

    def race(self, one: Uma, two: Uma) -> int:
        return sum(self.race_parts(one, two))

    def grand_race(self, uma: Uma) -> tuple[int, ...]:
        """G1 bonus of ``uma`` with each of its parents (doesn't depend on the trainee)."""
        return tuple(
            self.shared_wins(uma.wins, uma.parent_wins[i]) if i < len(uma.parent_wins) else 0
            for i in range(len(uma.parents[:2]))
        )

    def grand_sources(
        self, trainee: int, uma: Uma, race: tuple[int, ...] | None = None
    ) -> tuple[int, ...]:
        """Affinity of each of ``uma``'s parents as a source of its own sparks."""
        race = self.grand_race(uma) if race is None else race
        return tuple(self.triple(trainee, uma.chara_id, g) + r for g, r in zip(uma.parents[:2], race))

    def relation(self, trainee: int, uma: Uma) -> int:
        return self.pair(trainee, uma.chara_id) + sum(
            self.triple(trainee, uma.chara_id, g) for g in uma.parents[:2]
        )

    def score(
        self,
        trainee: int,
        one: Uma,
        two: Uma,
        race: tuple[int, int, int] | None = None,
        grand_race: tuple[tuple[int, ...], tuple[int, ...]] | None = None,
    ) -> AffinityBreakdown:
        """``race`` (from ``race_parts``) and ``grand_race`` (``grand_race`` of
        each parent) can be passed in when scoring many trainees for one pair."""
        race_pair, race_one, race_two = self.race_parts(one, two) if race is None else race
        if grand_race is None:
            grand_race = (self.grand_race(one), self.grand_race(two))
        return AffinityBreakdown(
            parent_one=self.relation(trainee, one),
            parent_two=self.relation(trainee, two),
            parent_pair=self.pair(one.chara_id, two.chara_id),
            race_pair=race_pair,
            race_one=race_one,
            race_two=race_two,
            grand_one=self.grand_sources(trainee, one, grand_race[0]),
            grand_two=self.grand_sources(trainee, two, grand_race[1]),
        )
