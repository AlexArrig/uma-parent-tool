"""Roster parsing.

Input: the veteran list exported by UmaDump (``trained_chara_data.json``), which is a
JSON array of veterans in the game's API shape. The older UmaExtractor
``data.json`` (``{"trained_chara_array": [...]}``) is accepted too.

The parser turns it into a *compact roster*: only what scoring and display
need, with spark upgrades (``factor_extend_array``) already applied. The browser
keeps the compact roster and sends it back with every request, so the server
stores nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .child import carried
from .i18n import Translatable
from .gamedata import chara_id_of
from .sparks import (
    PARENT_POSITIONS,
    POSITION_SELF,
    WHITE,
    apply_factor_extends,
    merge_sparks,
    spark_kind,
    spark_stars,
    white_bases,
)

MAX_VETERANS = 3000
MAX_FACTORS = 64
MAX_WINS = 128
MAX_DECK = 6
MAX_CARRIED_ROWS = 18  # 3 kinds x n = 1..6
# The veteran's parents (10, 20) and their parents (11, 12, 21, 22).
ANCESTOR_POSITIONS = (10, 11, 12, 20, 21, 22)
STAT_KEYS = ("speed", "stamina", "power", "guts", "wiz")


class RosterError(Translatable, ValueError):
    """The uploaded or posted roster (or another request field) can't be used."""


@dataclass
class Parent:
    position: int
    card_id: int
    factors: list[int]
    borrowed: bool = False
    wins: list[int] = field(default_factory=list)  # win_saddle_id_array, for race affinity

    @property
    def chara_id(self) -> int:
        return chara_id_of(self.card_id)


@dataclass
class Veteran:
    id: int
    card_id: int
    rank_score: int = 0
    rank: int = 0
    stats: list[int] = field(default_factory=lambda: [0, 0, 0, 0, 0])
    scenario_id: int = 0
    locked: bool = False
    created: str = ""
    factors: list[int] = field(default_factory=list)
    parents: list[Parent] = field(default_factory=list)
    wins: list[int] = field(default_factory=list)  # win_saddle_id_array, for race affinity
    # support_card_list: (support card ID, limit break) in deck order; may include a friend's card.
    deck: list[tuple[int, int]] = field(default_factory=list)
    # Whites of its six ancestors and whether it got them: [kind, n, cases, hits] (child.carried).
    carried: list[list[int]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.lineage_factors: list[int] = list(self.factors)
        for p in self.parents:
            self.lineage_factors.extend(p.factors)
        self.main_white: frozenset[int] = frozenset(white_bases(self.factors))
        self.lineage_white: frozenset[int] = frozenset(white_bases(self.lineage_factors))
        self.lineage_merged: dict[int, int] = merge_sparks(self.lineage_factors)
        # Uncapped sum of white stars across the lineage: a tie-breaker, since
        # more stars on the same spark means better inheritance odds.
        self.white_stars: int = sum(
            spark_stars(f) for f in self.lineage_factors if spark_kind(f) == WHITE
        )
        self.main_white_stars: int = sum(
            spark_stars(f) for f in self.factors if spark_kind(f) == WHITE
        )

    @property
    def chara_id(self) -> int:
        return chara_id_of(self.card_id)

    def to_compact(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "card_id": self.card_id,
            "rank_score": self.rank_score,
            "rank": self.rank,
            "stats": self.stats,
            "scenario_id": self.scenario_id,
            "locked": self.locked,
            "created": self.created,
            "factors": self.factors,
            "wins": self.wins,
            "deck": [[card, lb] for card, lb in self.deck],
            "carried": self.carried,
            "parents": [
                {
                    "position": p.position,
                    "card_id": p.card_id,
                    "factors": p.factors,
                    "borrowed": p.borrowed,
                    "wins": p.wins,
                }
                for p in self.parents
            ],
        }


def parse_export(raw: Any) -> list[Veteran]:
    """Parse a UmaDump / UmaExtractor export into veterans."""
    items = _veteran_items(raw)
    by_trained_id = {
        _int(v.get("trained_chara_id")): v for v in items if _int(v.get("trained_chara_id"))
    }
    veterans = [_parse_veteran(v, by_trained_id) for v in items]
    veterans = [v for v in veterans if v is not None]
    if not veterans:
        raise RosterError("No veterans found in the file.")
    if len(veterans) > MAX_VETERANS:
        raise RosterError("Too many veterans ({n}); the limit is {max}.", n=len(veterans), max=MAX_VETERANS)
    return veterans


def from_compact(data: Any) -> list[Veteran]:
    """Rebuild veterans from a compact roster posted by the browser."""
    if not isinstance(data, list):
        raise RosterError("The roster must be a list.")
    if len(data) > MAX_VETERANS:
        raise RosterError("Too many veterans ({n}); the limit is {max}.", n=len(data), max=MAX_VETERANS)
    veterans = []
    for item in data:
        if not isinstance(item, dict):
            raise RosterError("Malformed roster entry.")
        parents = []
        for p in item.get("parents") or []:
            if not isinstance(p, dict):
                raise RosterError("Malformed parent entry.")
            parents.append(
                Parent(
                    position=_int(p.get("position")),
                    card_id=_int(p.get("card_id")),
                    factors=_factor_list(p.get("factors")),
                    borrowed=bool(p.get("borrowed")),
                    wins=_win_list(p.get("wins")),
                )
            )
        stats = item.get("stats")
        stats = [_int(s) for s in stats[:5]] if isinstance(stats, list) else []
        stats += [0] * (5 - len(stats))
        veterans.append(
            Veteran(
                id=_int(item.get("id")),
                card_id=_int(item.get("card_id")),
                rank_score=_int(item.get("rank_score")),
                rank=_int(item.get("rank")),
                stats=stats,
                scenario_id=_int(item.get("scenario_id")),
                locked=bool(item.get("locked")),
                created=str(item.get("created") or "")[:32],
                factors=_factor_list(item.get("factors")),
                parents=parents[:2],
                wins=_win_list(item.get("wins")),
                deck=_deck(item.get("deck")),
                carried=_carried(item.get("carried")),
            )
        )
    return veterans


def _veteran_items(raw: Any) -> list[dict]:
    if isinstance(raw, dict):
        for path in (("trained_chara_array",), ("data", "trained_chara_array"), ("data", "trained_chara")):
            node: Any = raw
            for key in path:
                node = node.get(key) if isinstance(node, dict) else None
            if isinstance(node, list):
                raw = node
                break
    if not isinstance(raw, list):
        raise RosterError(
            "Unrecognized file: expected the veteran list exported by UmaDump (trained_chara_data.json)."
        )
    return [v for v in raw if isinstance(v, dict) and v.get("card_id")]


def _parse_veteran(v: dict, by_trained_id: dict[int, dict]) -> Veteran | None:
    card_id = _int(v.get("card_id"))
    if not card_id:
        return None
    extends = v.get("factor_extend_array") or []

    factors = [
        apply_factor_extends(fid, POSITION_SELF, extends)
        for fid in _factor_ids(v.get("factor_info_array"))
    ]

    succession = {
        _int(s.get("position_id")): s
        for s in v.get("succession_chara_array") or []
        if isinstance(s, dict)
    }
    own_viewer = _int(v.get("viewer_id"))
    parents = []
    for idx, position in enumerate(PARENT_POSITIONS):
        entry = succession.get(position)
        if entry is None:
            # Older exports may link the parent by trained_chara_id instead.
            linked = by_trained_id.get(_int(v.get(f"succession_trained_chara_id_{idx + 1}")))
            if linked is None:
                continue
            entry = {
                "card_id": linked.get("card_id"),
                "factor_info_array": linked.get("factor_info_array"),
                "win_saddle_id_array": linked.get("win_saddle_id_array"),
            }
        entry_extends = list(extends) + list(entry.get("factor_extend_array") or [])
        owner = _int(entry.get("owner_viewer_id"))
        parents.append(
            Parent(
                position=position,
                card_id=_int(entry.get("card_id")),
                factors=[
                    apply_factor_extends(fid, position, entry_extends)
                    for fid in _factor_ids(entry.get("factor_info_array"))
                ],
                borrowed=owner != 0 and owner != own_viewer,
                wins=_win_list(entry.get("win_saddle_id_array")),
            )
        )

    return Veteran(
        id=_int(v.get("trained_chara_id")),
        card_id=card_id,
        rank_score=_int(v.get("rank_score")),
        rank=_int(v.get("rank")),
        stats=[_int(v.get(k)) for k in STAT_KEYS],
        scenario_id=_int(v.get("scenario_id")),
        locked=bool(v.get("is_locked")),
        created=str(v.get("create_time") or "")[:32],
        factors=factors,
        parents=parents,
        wins=_win_list(v.get("win_saddle_id_array")),
        carried=carried(
            _factor_ids(v.get("factor_info_array")),
            [_factor_ids(s.get("factor_info_array")) for pos, s in sorted(succession.items()) if pos in ANCESTOR_POSITIONS],
        ),
        deck=_deck(
            [
                [c.get("support_card_id"), c.get("limit_break_count")]
                for c in sorted(
                    (c for c in v.get("support_card_list") or [] if isinstance(c, dict)),
                    key=lambda c: _int(c.get("position")),
                )
            ]
        ),
    )


def _factor_ids(array: Any) -> list[int]:
    ids = []
    for f in array or []:
        fid = _int(f.get("factor_id")) if isinstance(f, dict) else _int(f)
        if fid > 0:
            ids.append(fid)
    return ids[:MAX_FACTORS]


def _factor_list(value: Any) -> list[int]:
    if not isinstance(value, list):
        return []
    return [f for f in (_int(x) for x in value[:MAX_FACTORS]) if f > 0]


def _deck(value: Any) -> list[tuple[int, int]]:
    if not isinstance(value, list):
        return []
    deck = []
    for entry in value[:MAX_DECK]:
        if isinstance(entry, (list, tuple)) and entry:
            card = _int(entry[0])
            lb = _int(entry[1]) if len(entry) > 1 else 0
            if card > 0:
                deck.append((card, max(0, min(lb, 4))))
    return deck


def _carried(value: Any) -> list[list[int]]:
    if not isinstance(value, list):
        return []
    rows = [[_int(x) for x in row] for row in value[:MAX_CARRIED_ROWS] if isinstance(row, list) and len(row) == 4]
    return [row for row in rows if all(x >= 0 for x in row)]


def _win_list(value: Any) -> list[int]:
    if not isinstance(value, list):
        return []
    return [w for w in (_int(x) for x in value[:MAX_WINS]) if w > 0]


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
