"""The user's own support cards, from UmaDump's ``support_card_data.json``.

The export is a top-level array of the cards the account owns, one entry per
card: ``support_card_id`` and ``limit_break_count`` (0-4) are all the tool
needs. UmaDump captures it only while the game logs in.

The compact form kept in the browser and posted back is ``[[card, lb], ...]``.
"""

from __future__ import annotations

from typing import Any

from .roster import RosterError

MAX_CARDS = 3000
MAX_LIMIT_BREAK = 4


def _lb(value: Any) -> int:
    try:
        return max(0, min(int(value), MAX_LIMIT_BREAK))
    except (TypeError, ValueError):
        return 0


def parse_support_cards(raw: Any) -> dict[int, int]:
    """``{support card ID: limit break}`` from the export (highest LB if a card repeats)."""
    if isinstance(raw, dict):  # tolerate a wrapper object holding the list
        raw = next((v for v in raw.values() if isinstance(v, list)), None)
    if not isinstance(raw, list):
        raise RosterError("This is not a support_card_data.json file (expected a list of cards).")
    if len(raw) > MAX_CARDS:
        raise RosterError("Too many cards ({n}); at most {max}.", n=len(raw), max=MAX_CARDS)
    owned: dict[int, int] = {}
    for entry in raw:
        if not isinstance(entry, dict) or "support_card_id" not in entry:
            continue
        try:
            card = int(entry["support_card_id"])
        except (TypeError, ValueError):
            continue
        if card > 0:
            owned[card] = max(owned.get(card, 0), _lb(entry.get("limit_break_count")))
    if not owned:
        if raw and isinstance(raw[0], dict) and "factor_info_array" in raw[0]:
            raise RosterError("This is the veteran list: load it above. Here goes support_card_data.json.")
        raise RosterError("No support cards found in this file.")
    return owned


def to_compact(owned: dict[int, int]) -> list[list[int]]:
    return [[card, lb] for card, lb in sorted(owned.items())]


def from_compact(value: Any) -> dict[int, int] | None:
    """The owned cards posted back by the browser; ``None`` when not loaded."""
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > MAX_CARDS:
        raise RosterError("Malformed list of owned support cards.")
    owned: dict[int, int] = {}
    for item in value:
        if isinstance(item, (list, tuple)) and len(item) == 2:
            try:
                card = int(item[0])
            except (TypeError, ValueError):
                continue
            if card > 0:
                owned[card] = max(owned.get(card, 0), _lb(item[1]))
    return owned
