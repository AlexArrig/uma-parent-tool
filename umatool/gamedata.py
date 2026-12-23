"""Lookup tables for character and spark names (data/*.json)."""

from __future__ import annotations

import json
from pathlib import Path

from .sparks import spark_base


class GameData:
    def __init__(self, data_dir: str | Path):
        data_dir = Path(data_dir)
        characters = _load(data_dir / "characters.json")
        factors = _load(data_dir / "factors.json")

        self.card_names: dict[int, str] = {}
        self.chara_names: dict[int, str] = {}
        for card_id, info in characters.items():
            name = info.get("name")
            if not name:
                continue
            self.card_names[int(card_id)] = name
            chara_id = info.get("chara_id") or int(card_id) // 100
            self.chara_names.setdefault(int(chara_id), name)

        self.factor_names: dict[int, str] = {}
        self.base_names: dict[int, str] = {}
        for factor_id, info in factors.items():
            name = info.get("name")
            if not name:
                continue
            self.factor_names[int(factor_id)] = name
            self.base_names.setdefault(spark_base(int(factor_id)), name)

    def chara_name(self, card_or_chara_id: int | None) -> str:
        """Name for a card ID (6 digits) or a character ID (4 digits)."""
        if not card_or_chara_id:
            return "Unknown"
        value = int(card_or_chara_id)
        if value >= 10000:
            if value in self.card_names:
                return self.card_names[value]
            value //= 100
        return self.chara_names.get(value, f"Character #{card_or_chara_id}")

    def spark_name(self, factor_id: int) -> str:
        factor_id = int(factor_id)
        if factor_id in self.factor_names:
            return self.factor_names[factor_id]
        return self.base_names.get(spark_base(factor_id), f"Spark #{factor_id}")

    def base_name(self, base: int) -> str:
        return self.base_names.get(int(base), f"Spark #{base}")


def chara_id_of(card_or_chara_id: int | None) -> int:
    """Character ID from a card ID (``100101`` -> ``1001``); 4-digit IDs pass through."""
    if not card_or_chara_id:
        return 0
    value = int(card_or_chara_id)
    return value // 100 if value >= 10000 else value


def _load(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)
