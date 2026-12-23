"""Refresh data/sparks.json and data/characters.json from uma.moe's public resources.

uma.moe publishes the Global game tables it extracts from the game's master
database, listed in https://uma.moe/resources/en/manifest.json. Run this when
the tool warns that sparks or characters are missing from the name tables:

    .venv/bin/python scripts/update_gamedata.py

Then commit the two JSON files.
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

    source = {"source": MANIFEST, "game_version": version}
    write(DATA_DIR / "sparks.json", {**source, "sparks": sparks})
    write(DATA_DIR / "characters.json", {**source, "characters": characters})
    print(f"game data {version}: {len(sparks)} sparks, {len(characters)} characters")
    return 0


if __name__ == "__main__":
    sys.exit(main())
