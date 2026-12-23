"""Spark (factor) rules, following uma.moe's backend.

A factor ID encodes its spark and its star level: ``base = id // 10`` and
``stars = id % 10``. The spark kind comes from the number of digits:

* 3 digits: blue (stats), e.g. ``103`` = Speed 3*
* 4 digits: pink (aptitudes), e.g. ``3402``
* 8 digits: green (unique skill), e.g. ``10450102``
* anything else: white. In practice these have 7 digits, and the first digit
  says which white: 1 = race, 2 = skill, 3 = scenario, 4 = other (e.g. Carnival).

A lineage (one parent plus its own two parents) merges sparks that share a base:
the stars add up, capped at 9. The white count of a lineage is the number of
distinct white bases in it.
"""

from __future__ import annotations

from typing import Iterable, Mapping

BLUE = "blue"
PINK = "pink"
GREEN = "green"
WHITE = "white"

WHITE_RACE = "race"
WHITE_SKILL = "skill"
WHITE_SCENARIO = "scenario"
WHITE_OTHER = "other"

MAX_MERGED_STARS = 9

# Blue sparks: the hundreds digit of the factor ID names the stat.
BLUE_STATS = {1: "Speed", 2: "Stamina", 3: "Power", 4: "Guts", 5: "Wit"}

# Position IDs in succession_chara_array: 10/20 are the parents, 11/12 and
# 21/22 the grandparents. Position 1 is the veteran itself in factor extends.
POSITION_SELF = 1
PARENT_POSITIONS = (10, 20)


def spark_kind(factor_id: int) -> str:
    digits = len(str(abs(int(factor_id))))
    if digits == 3:
        return BLUE
    if digits == 4:
        return PINK
    if digits == 8:
        return GREEN
    return WHITE


def white_subtype(factor_id: int) -> str:
    first = str(abs(int(factor_id)))[0]
    return {"1": WHITE_RACE, "2": WHITE_SKILL, "3": WHITE_SCENARIO}.get(first, WHITE_OTHER)


def spark_base(factor_id: int) -> int:
    return int(factor_id) // 10


def spark_stars(factor_id: int) -> int:
    return int(factor_id) % 10


def blue_stat(factor_id: int) -> str | None:
    if spark_kind(factor_id) != BLUE:
        return None
    return BLUE_STATS.get(int(factor_id) // 100)


def merge_sparks(factor_ids: Iterable[int]) -> dict[int, int]:
    """Merge factor IDs into ``{base: stars}``, adding stars per base up to 9."""
    merged: dict[int, int] = {}
    for fid in factor_ids:
        fid = int(fid)
        if fid <= 0:
            continue
        base = spark_base(fid)
        merged[base] = min(merged.get(base, 0) + spark_stars(fid), MAX_MERGED_STARS)
    return merged


def white_bases(factor_ids: Iterable[int]) -> set[int]:
    return {spark_base(f) for f in factor_ids if int(f) > 0 and spark_kind(f) == WHITE}


def apply_factor_extends(
    factor_id: int, position_id: int, extends: Iterable[Mapping] | None
) -> int:
    """Return the upgraded factor ID after the game's ``factor_extend_array``.

    Port of uma.moe's ``apply_raw_factor_extends``. An entry applies when its
    ``position_id`` matches (an entry without one applies to the veteran
    itself only) and it upgrades the same spark base to more stars.
    """
    if factor_id <= 0 or not extends:
        return factor_id
    resolved = factor_id
    target_base = factor_id // 10
    for entry in extends:
        if not isinstance(entry, Mapping):
            continue
        entry_pos = entry.get("position_id")
        if entry_pos is not None:
            if int(entry_pos) > 0 and int(entry_pos) != position_id:
                continue
        elif position_id != POSITION_SELF:
            continue
        next_id = int(entry.get("factor_id") or 0)
        if next_id <= 0:
            continue
        entry_base = int(entry.get("base_factor_id") or 0)
        if entry_base == resolved or (
            next_id // 10 == target_base and (entry_base == 0 or entry_base // 10 == target_base)
        ):
            resolved = max(resolved, next_id)
    return resolved
