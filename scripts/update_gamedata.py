"""Refresh the game tables in data/ from uma.moe's public resources.

uma.moe publishes the Global game tables it extracts from the game's master
database, listed in https://uma.moe/resources/en/manifest.json. Run this when
the tool warns that sparks or characters are missing from the name tables, or
after a game update (new characters, G1 races or affinity values):

    .venv/bin/python scripts/update_gamedata.py

Then commit the JSON files in data/
"""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import requests

BASE = "https://uma.moe"
MANIFEST = f"{BASE}/resources/en/manifest.json"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
HEADERS = {"User-Agent": "uma-parent-tool (update_gamedata.py)"}


def fetch_json(url: str):
    res = requests.get(url, headers=HEADERS, timeout=60)
    res.raise_for_status()
    raw = res.content
    if raw[:2] == b"\x1f\x8b":  # still gzipped (no Content-Encoding header)
        raw = gzip.decompress(raw)
    return json.loads(raw)


def artifact_url(manifest: dict, name: str) -> str:
    for entry in manifest.get("artifacts") or []:
        if isinstance(entry, dict) and entry.get("name") == name:
            return BASE + entry["path"]
    raise SystemExit(f"{name} is not listed in the uma.moe manifest")


def write(path: Path, payload: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")


def main() -> int:
    manifest = fetch_json(MANIFEST)
    version = manifest.get("version", "unknown")

    factors = fetch_json(artifact_url(manifest, "factors.json"))
    sparks = {
        str(f["id"]): f["text"]
        for f in sorted(factors, key=lambda f: int(f["id"]))
        if str(f.get("id", "")).isdigit() and int(f["id"]) > 0 and f.get("text")
    }

    names = fetch_json(artifact_url(manifest, "character_names.json"))
    characters = {
        chara_id: {"name": info.get("name_en") or info["name"], "outfits": info.get("skins") or {}}
        for chara_id, info in sorted(names.items(), key=lambda kv: int(kv[0]))
        if chara_id.isdigit() and (info.get("name_en") or info.get("name"))
    }

    supports = fetch_json(artifact_url(manifest, "support-cards-db.json"))
    support_cards = {
        str(c["id"]): {
            "name": c.get("name_en") or c.get("character_name") or c.get("name"),
            "title": c.get("title_en") or "",
            "type": c.get("type") or "",
            "rarity": c.get("rarity") or 0,
        }
        for c in sorted(supports, key=lambda c: int(c["id"]))
        if str(c.get("id", "")).isdigit() and (c.get("name_en") or c.get("character_name") or c.get("name"))
    }

    affinity = fetch_json(artifact_url(manifest, "affinity.json"))
    size = len(affinity["chars"])
    if len(affinity["aff2"]) < size**2 or len(affinity["aff3"]) < size**3:
        raise SystemExit("affinity.json from uma.moe is incomplete")

    # Race affinity: +3 per G1 won by both umas. Saddle IDs of the same G1
    # (different years) share a group_id, which is what counts.
    races = fetch_json(artifact_url(manifest, "race_to_saddle_mapping.json"))
    g1_saddles = {}
    for race in races.get("races") or []:
        for saddle in race.get("win_saddles") or []:
            is_g1 = saddle.get("win_saddle_type") == 3 or str(saddle.get("win_saddle_type_label", "")).upper() == "G1"
            if is_g1 and isinstance(saddle.get("group_id"), int):
                g1_saddles[str(saddle["saddle_id"])] = saddle["group_id"]

    source = {"source": MANIFEST, "game_version": version}
    write(DATA_DIR / "g1_saddles.json", {**source, "g1_saddle_groups": dict(sorted(g1_saddles.items(), key=lambda kv: int(kv[0])))})
    write(DATA_DIR / "sparks.json", {**source, "sparks": sparks})
    write(DATA_DIR / "characters.json", {**source, "characters": characters})
    write(DATA_DIR / "support_cards.json", {**source, "support_cards": support_cards})
    # Large (76^3 triples): written compact, one line.
    with open(DATA_DIR / "affinity.json", "w", encoding="utf-8") as f:
        json.dump(
            {**source, "chars": affinity["chars"], "aff2": affinity["aff2"], "aff3": affinity["aff3"]},
            f,
            separators=(",", ":"),
        )
        f.write("\n")
    print(
        f"game data {version}: {len(sparks)} sparks, {len(characters)} characters, "
        f"{len(support_cards)} support cards, affinity for {size} characters"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
