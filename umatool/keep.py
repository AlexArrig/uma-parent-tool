"""Which veterans to keep, and which can go to free up space.

A veteran's worth here is its worth as a parent. Its *value* is the whites it
would pass on alone: the expected distinct whites inherited from it and its
two parents (as grandparent sources) in one career, with the trainee among the
characters the user trains that has the best affinity with it. The partner's
side is left out, since it isn't known; the odds and affinities are the same
as the Best plan's (``odds``, ``affinity``).

A veteran is kept when any of these holds:

- ``locked``: locked in the game (the user's own sign that it matters; the
  game doesn't let it go anyway);
- ``top_value``: its value is in the top ``TOP_SHARE`` of the roster;
- ``best_chara``: no other veteran of the same character has a higher value,
  so every character the user has stays available as a parent;
- ``best_spark``: it is one of the ``SPARK_PLACES`` best for a blue or pink
  spark (stars on itself, then with its parents);
- ``best_rank``: it has the highest rank score of its character, so it may be
  the one the user races with (Team Trials, Champions Meeting), which this
  module can't see; a weak parent can be a strong runner.

The others can go, the weakest first. Whites that only one veteran carries on
itself are listed too: the page keeps a veteran whose only-white is in the
user's wishlist (the server doesn't see the wishlist here).
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable

from .affinity import Affinity
from .odds import odds_from_chances, white_chances
from .planner import owned_trainees, veteran_uma
from .roster import Veteran
from .sparks import BLUE, PINK, spark_base, spark_kind, spark_stars

TOP_SHARE = 0.2
SPARK_PLACES = 2

LOCKED = "locked"
TOP_VALUE = "top_value"
BEST_CHARA = "best_chara"
BEST_SPARK = "best_spark"
BEST_RANK = "best_rank"


@dataclass
class KeepInfo:
    value: float = 0.0
    trainee: int | None = None
    place: int = 0  # 1 = the highest value in the roster
    better_same: int = 0  # veterans of the same character with a higher value
    reasons: list[str] = field(default_factory=list)
    best_sparks: list[tuple[int, int]] = field(default_factory=list)  # (factor ID, place)
    unique: list[int] = field(default_factory=list)  # white factor IDs no other veteran has on itself

    @property
    def keep(self) -> bool:
        return bool(self.reasons)


def parent_value(v: Veteran, affinity: Affinity, trainees: Iterable[int]) -> tuple[float, int | None]:
    """Expected whites passed on by ``v`` and its parents, with the best trainee."""
    uma = veteran_uma(v)
    own = white_chances(tuple(v.factors))
    grand = [white_chances(tuple(p.factors)) for p in v.parents[:2]]
    race = affinity.grand_race(uma)
    race_own = sum(race)
    best, best_trainee = 0.0, None
    for t in trainees:
        if t == v.chara_id:
            continue
        sources = [(own, affinity.relation(t, uma) + race_own)]
        sources += list(zip(grand, affinity.grand_sources(t, uma, race)))
        expected = sum(odds_from_chances(sources).values())
        if expected > best:
            best, best_trainee = expected, t
    return best, best_trainee


def keep_report(veterans: list[Veteran], affinity: Affinity) -> dict[int, KeepInfo]:
    """``{veteran id: KeepInfo}`` for the whole roster."""
    trainees = [c for c in owned_trainees(veterans) if affinity.knows(c)]
    info: dict[int, KeepInfo] = {}
    for v in veterans:
        value, trainee = parent_value(v, affinity, trainees)
        info[v.id] = KeepInfo(value=round(value, 4), trainee=trainee)

    ranked = sorted(veterans, key=lambda v: (-info[v.id].value, -len(v.main_white), v.id))
    top = math.ceil(len(veterans) * TOP_SHARE)
    by_chara: dict[int, list[Veteran]] = defaultdict(list)
    for place, v in enumerate(ranked, 1):
        info[v.id].place = place
        by_chara[v.chara_id].append(v)
    for same in by_chara.values():
        for i, v in enumerate(same):  # already in value order
            info[v.id].better_same = i

    # The best veterans for each blue or pink spark.
    holders: dict[int, list[tuple[tuple[int, int, float], Veteran, int]]] = defaultdict(list)
    for v in veterans:
        for fid in v.factors:
            if spark_kind(fid) in (BLUE, PINK):
                base = spark_base(fid)
                order = (spark_stars(fid), v.lineage_merged.get(base, 0), info[v.id].value)
                holders[base].append((order, v, fid))
    for entries in holders.values():
        entries.sort(key=lambda e: e[0], reverse=True)
        for place, (_, v, fid) in enumerate(entries[:SPARK_PLACES], 1):
            info[v.id].best_sparks.append((fid, place))

    # Whites that only one veteran carries on itself.
    carriers = Counter(base for v in veterans for base in v.main_white)
    for v in veterans:
        info[v.id].unique = sorted(
            (fid for fid in v.factors if spark_base(fid) in v.main_white and carriers[spark_base(fid)] == 1),
            key=lambda fid: (-spark_stars(fid), fid),
        )

    top_rank: dict[int, Veteran] = {}
    for v in veterans:
        best = top_rank.get(v.chara_id)
        if best is None or (v.rank_score, v.id) > (best.rank_score, best.id):
            top_rank[v.chara_id] = v

    for v in veterans:
        i = info[v.id]
        if v.locked:
            i.reasons.append(LOCKED)
        if i.place <= top:
            i.reasons.append(TOP_VALUE)
        if i.better_same == 0:
            i.reasons.append(BEST_CHARA)
        if i.best_sparks:
            i.reasons.append(BEST_SPARK)
        if top_rank[v.chara_id] is v:
            i.reasons.append(BEST_RANK)
    return info
