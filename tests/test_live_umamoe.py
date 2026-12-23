"""Live checks against the real uma.moe API.

Skipped unless an API key is available, from the UMAMOE_API_KEY environment
variable or from a git-ignored `.umamoe_key` file in the project root:

    .venv/bin/python -m pytest tests/test_live_umamoe.py -v

They make about 8 requests. The key is never printed.
"""

import json
import os
from pathlib import Path

import pytest

from umatool import create_app, umamoe
from umatool.gamedata import chara_id_of
from umatool.roster import parse_export
from umatool.scoring import Rental
from umatool.sparks import WHITE, spark_kind, white_bases

ROOT = Path(__file__).resolve().parent.parent
KEY_FILE = ROOT / ".umamoe_key"
ROSTER_FILE = ROOT / "trained_chara_data.json"


def _key() -> str:
    key = os.environ.get("UMAMOE_API_KEY", "").strip()
    if not key and KEY_FILE.exists():
        key = KEY_FILE.read_text(encoding="utf-8").strip()
    return key


API_KEY = _key()
pytestmark = pytest.mark.skipif(not API_KEY, reason="no uma.moe API key (UMAMOE_API_KEY or .umamoe_key)")


@pytest.fixture(scope="module")
def page_by_white():
    return umamoe.search_inheritance(API_KEY, pages=1)


def test_response_has_the_fields_we_read(page_by_white):
    assert len(page_by_white) == umamoe.PAGE_SIZE
    for item in page_by_white:
        inh = item["inheritance"]
        assert isinstance(item.get("account_id"), str) and item["account_id"]
        assert isinstance(inh["main_parent_id"], int)
        for key in ("white_sparks", "main_white_factors", "blue_sparks", "pink_sparks"):
            assert isinstance(inh[key], list), key
            assert all(isinstance(x, int) for x in inh[key]), key
        for key in ("white_count", "main_white_count", "parent_left_id", "parent_right_id"):
            assert isinstance(inh[key], int), key


def test_main_parent_is_a_card_id_we_can_name(page_by_white):
    gd = create_app().extensions["gamedata"]
    unnamed = set()
    for item in page_by_white:
        card = item["inheritance"]["main_parent_id"]
        assert card >= 100000, f"main_parent_id {card} is not a card ID"
        if gd.chara_name(card).startswith("Character #"):
            unnamed.add(card)
    # A few brand-new characters may be missing from data/characters.json.
    assert len(unnamed) <= 5, f"unnamed characters: {sorted(unnamed)}"


def test_our_white_rules_match_uma_moe_counts(page_by_white):
    for item in page_by_white:
        inh = item["inheritance"]
        assert all(spark_kind(f) == WHITE for f in inh["white_sparks"])
        assert all(spark_kind(f) == WHITE for f in inh["main_white_factors"])
        assert len(white_bases(inh["white_sparks"])) == inh["white_count"]
        assert len(white_bases(inh["main_white_factors"])) == inh["main_white_count"]
        rental = Rental.from_api(item)
        assert len(rental.white) == inh["white_count"]
        assert rental.main_white <= rental.white


def test_results_are_sorted_by_white_count(page_by_white):
    counts = [i["inheritance"]["white_count"] for i in page_by_white]
    assert counts == sorted(counts, reverse=True)


def test_pagination_returns_new_records():
    items = umamoe.search_inheritance(API_KEY, pages=2)
    assert len(items) == 2 * umamoe.PAGE_SIZE
    ids = {i["inheritance"].get("inheritance_id") or (i["account_id"], i["inheritance"]["main_parent_id"]) for i in items}
    assert len(ids) > umamoe.PAGE_SIZE * 1.9


def test_min_white_count_and_main_sort():
    items = umamoe.search_inheritance(API_KEY, pages=1, min_white_count=40)
    assert items and all(i["inheritance"]["white_count"] >= 40 for i in items)
    items = umamoe.search_inheritance(API_KEY, pages=1, min_main_white_count=20)
    assert items and all(i["inheritance"]["main_white_count"] >= 20 for i in items)
    items = umamoe.search_inheritance(API_KEY, pages=1, sort_by="main_white_count")
    counts = [i["inheritance"]["main_white_count"] for i in items]
    assert counts == sorted(counts, reverse=True)


def test_invalid_key_is_reported():
    with pytest.raises(umamoe.UmaMoeError) as e:
        umamoe.search_inheritance("not-a-real-key", pages=1)
    assert e.value.status == 401


@pytest.mark.skipif(not ROSTER_FILE.exists(), reason="no trained_chara_data.json in the project root")
def test_rental_endpoint_end_to_end():
    app = create_app()
    client = app.test_client()
    roster = [v.to_compact() for v in parse_export(json.loads(ROSTER_FILE.read_text(encoding="utf-8")))]
    res = client.post(
        "/api/pairs/rental",
        json={"roster": roster, "pages": 1},
        headers={"X-Uma-Api-Key": API_KEY},
    )
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["rentals_scanned"] > 0 and body["results"]
    vets = {v["id"]: v for v in roster}
    previous = None
    for r in body["results"]:
        mine, rental = r["a"], r["b"]
        assert r["white_count"] == mine["main_white_count"] + rental["main_white_count"] - r["shared"]
        assert r["white_count"] == len(r["whites"])
        assert chara_id_of(rental["card_id"]) != chara_id_of(vets[mine["id"]]["card_id"])
        if previous is not None:
            assert r["white_count"] <= previous
        previous = r["white_count"]


def test_our_affinity_matches_uma_moe_affinity_score():
    """uma.moe's affinity_score for a trainee = trainee with the rental and its
    parents + G1 wins shared between the rental and its parents."""
    from umatool.affinity import Affinity
    from umatool.planner import rental_uma

    aff = Affinity.load(ROOT / "data")
    trainee = 1001
    items = umamoe.search_inheritance(API_KEY, pages=1, sort_by="main_white_count", player_chara_id=trainee)
    checked = 0
    for item in items:
        u = rental_uma(Rental.from_api(item))
        if u.chara_id == trainee:
            continue
        ours = aff.relation(trainee, u) + sum(aff.shared_wins(u.wins, w) for w in u.parent_wins)
        assert ours == item["inheritance"]["affinity_score"], item["inheritance"]["main_parent_id"]
        checked += 1
    assert checked > 50
