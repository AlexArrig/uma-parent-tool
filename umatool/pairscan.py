"""Which (my veteran, rental) pairs the Best plan looks at closely, for all pairs at once.

Every valid pair is scored on a few cheap figures, and the best ``POOL`` pairs
by each of them make the pool that ``planner.best_plans`` then scores exactly
(affinity with every trainee, odds of every white). Each figure adds one
number per parent and a sum over the whites both parents share, so for all
pairs it is a matrix product: rentals x whites times whites x veterans.

The figures and their order are those of the pair-by-pair version they
replace (``planner`` before 2026-12):

- distinct whites on the two parents, then their white stars;
- expected whites inherited with no affinity bonus (each side: a parent and
  its own parents);
- with a wishlist: expected wishlist whites with no bonus, then the two
  sides' expected whites;
- for the child and veteran rankings: lineage whites expected on the child
  (``child.pair_score``).

Ties keep the order of the pairs (rentals, then veterans), like ``heapq.nlargest``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

import numpy as np

from .child import ANCESTORS, ChildScore, white_kind
from .roster import Veteran
from .scoring import PairNeed, Rental


@dataclass
class Side:
    """What the pair figures need from one parent."""

    main_white: frozenset[int]
    main_white_stars: int
    chance: dict[int, float]  # white base -> chance it is inherited with no affinity bonus
    expected: float
    child: ChildScore | None = None


def _top(keys: Sequence[np.ndarray], valid: np.ndarray, n: int) -> list[int]:
    """Flat indices of the ``n`` best valid pairs by ``keys`` (most important
    first, all descending), ties in pair order."""
    idx = np.flatnonzero(valid)
    if not len(idx):
        return []
    order = np.lexsort((idx, *(-k.ravel()[idx] for k in reversed(keys))))
    return idx[order[:n]].tolist()


def pool_pairs(
    veterans: list[Veteran],
    rentals: list[Rental],
    side: Callable[[Veteran | Rental], Side],
    pool: int,
    needs: Sequence[PairNeed] = (),
    wishlist: frozenset[int] = frozenset(),
    child_table: dict[int, list[float]] | None = None,
) -> tuple[list[tuple[Rental, Veteran]], int]:
    """The pool of pairs, as (rental, veteran), and the number of valid pairs.

    ``child_table`` (the carry rates) adds the child figure; ``side`` gives each
    parent's figures (``child`` filled when ``child_table`` is given).
    """
    n_r, n_v = len(rentals), len(veterans)
    if not n_r or not n_v:
        return [], 0
    rs = [side(r) for r in rentals]
    vs = [side(v) for v in veterans]

    # Valid pairs: not the same character, and the sparks the pair must carry.
    valid = np.array([r.chara_id for r in rentals])[:, None] != np.array([v.chara_id for v in veterans])[None, :]
    for need in needs:
        r_stars = np.array([need.side_stars(r) for r in rentals])
        v_stars = np.array([need.side_stars(v) for v in veterans])
        valid &= (r_stars[:, None] + v_stars[None, :]) >= need.min_stars
    count = int(valid.sum())
    if not count:
        return [], 0

    bases: dict[int, int] = {}
    for s in rs + vs:
        for b in s.main_white:
            bases.setdefault(b, len(bases))
        for b in s.chance:
            bases.setdefault(b, len(bases))
        if s.child is not None:
            for b in s.child.counts:
                bases.setdefault(b, len(bases))
    width = len(bases)

    def matrix(sides: list[Side], values: Callable[[Side], dict[int, float]]) -> np.ndarray:
        m = np.zeros((len(sides), width))
        for i, s in enumerate(sides):
            for b, x in values(s).items():
                m[i, bases[b]] = x
        return m

    # Distinct whites on the two parents and their stars.
    main_r = matrix(rs, lambda s: dict.fromkeys(s.main_white, 1.0))
    main_v = matrix(vs, lambda s: dict.fromkeys(s.main_white, 1.0))
    distinct = main_r.sum(1)[:, None] + main_v.sum(1)[None, :] - main_r @ main_v.T
    stars = np.array([s.main_white_stars for s in rs])[:, None] + np.array([s.main_white_stars for s in vs])[None, :]
    picks = [_top([np.rint(distinct), stars], valid, pool)]

    # Expected whites with no affinity bonus: a white both sides have counts once.
    p_r = matrix(rs, lambda s: s.chance)
    p_v = matrix(vs, lambda s: s.chance)
    e_r = np.array([s.expected for s in rs])[:, None]
    e_v = np.array([s.expected for s in vs])[None, :]
    picks.append(_top([e_r + e_v - p_r @ p_v.T], valid, pool))

    if wishlist:
        cols = [bases[b] for b in wishlist if b in bases]
        w_r, w_v = p_r[:, cols], p_v[:, cols]
        wish = w_r.sum(1)[:, None] + w_v.sum(1)[None, :] - w_r @ w_v.T
        picks.append(_top([wish, e_r + e_v], valid, pool))

    if child_table is not None:
        alone = np.array([s.child.alone for s in rs])[:, None] + np.array([s.child.alone for s in vs])[None, :]
        kinds = [0] * width
        for b, i in bases.items():
            kinds[i] = white_kind(b)
        rates = [child_table[k] for k in kinds]
        levels = range(1, ANCESTORS + 1)
        by_count_r = {k: matrix(rs, lambda s, k=k: {b: 1.0 for b, n in s.child.counts.items() if n == k}) for k in levels}
        by_count_v = {k: matrix(vs, lambda s, k=k: {b: 1.0 for b, n in s.child.counts.items() if n == k}) for k in levels}
        shared = np.zeros_like(alone)
        for a in levels:
            if not by_count_r[a].any():
                continue
            for c in levels:
                if not by_count_v[c].any():
                    continue
                # A white on a of one side's umas and c of the other's.
                delta = np.array([r[min(a + c, ANCESTORS) - 1] - r[a - 1] - r[c - 1] for r in rates])
                shared += (by_count_r[a] * delta) @ by_count_v[c].T
        picks.append(_top([alone + shared], valid, pool))

    chosen: dict[int, None] = {}
    for pick in picks:
        chosen.update(dict.fromkeys(pick))
    return [(rentals[i // n_v], veterans[i % n_v]) for i in chosen], count
