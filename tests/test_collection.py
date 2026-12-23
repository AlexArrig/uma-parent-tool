import io
import json

import pytest

from umatool import collection
from umatool.career import deck_ranking
from umatool.roster import RosterError

from .conftest import make_export_veteran
from .test_api import upload
from .test_career import DECK_A, DECK_B, run


def card(card_id, lb, **extra):
    """One entry as UmaDump writes it in support_card_data.json."""
    return {
        "viewer_id": 1,
        "support_card_id": card_id,
        "exp": 0,
        "limit_break_count": lb,
        "favorite_flag": 0,
        "stock": 0,
        "extra_data": {"level": 30, "max_level": 50, "best_training": None},
        **extra,
    }


def post_cards(client, payload, name="support_card_data.json"):
    data = {"file": (io.BytesIO(json.dumps(payload).encode()), name)}
    return client.post("/api/cards/parse", data=data, content_type="multipart/form-data")


def test_parse_keeps_the_highest_limit_break():
    owned = collection.parse_support_cards([card(30026, 2), card(30026, 4), card(30003, 9), card("x", 1), "junk"])
    assert owned == {30026: 4, 30003: 4}
    assert collection.parse_support_cards({"cards": [card(30003, 1)]}) == {30003: 1}


def test_parse_rejects_other_files():
    with pytest.raises(RosterError, match="veteran list"):
        collection.parse_support_cards([make_export_veteran(1, 100101, [2000101])])
    with pytest.raises(RosterError, match="No support cards"):
        collection.parse_support_cards([])
    with pytest.raises(RosterError):
        collection.parse_support_cards("x")


def test_compact_round_trip_and_validation():
    owned = {30026: 4, 30003: 1}
    assert collection.from_compact(collection.to_compact(owned)) == owned
    assert collection.from_compact(None) is None
    assert collection.from_compact([[1, 9], ["x", 1], [0, 1], [2]]) == {1: 4}
    with pytest.raises(RosterError):
        collection.from_compact("x")


def test_decks_are_limited_to_the_ones_you_can_build():
    vets = [run(1, 3, 20, DECK_A), run(2, 3, 12, DECK_B)]
    all_but_two = {c: 4 for c, _ in DECK_A[2:]}  # DECK_A misses 2 cards, DECK_B misses 2 + 30061
    assert deck_ranking(vets, 3, owned=all_but_two) == []
    all_but_one = {c: 4 for c, _ in DECK_A[1:]}
    decks = deck_ranking(vets, 3, owned=all_but_one)
    assert len(decks) == 1 and decks[0].missing == (DECK_A[0][0],)
    everything = {c: 4 for c, _ in DECK_A + DECK_B}
    decks = deck_ranking(vets, 3, owned=everything)
    assert [len(d.missing) for d in decks] == [0, 0]
    assert len(deck_ranking(vets, 3)) == 2  # cards unknown: every deck


def test_cards_endpoint(client):
    res = post_cards(client, [card(30026, 4), card(30003, 2), card(99999, 1)])
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["cards"] == [[30003, 2], [30026, 4], [99999, 1]]
    assert body["unknown"] == [99999]
    wrong = post_cards(client, [make_export_veteran(1, 100101, [2000101])])
    assert wrong.status_code == 400 and "veteran list" in wrong.get_json()["error"]
    bad = client.post("/api/cards/parse", data={"file": (io.BytesIO(b"{oops"), "x.json")},
                      content_type="multipart/form-data")
    assert bad.status_code == 400


def test_career_marks_owned_cards(client):
    raws = []
    for i, deck in enumerate([DECK_A, DECK_B]):
        raw = make_export_veteran(i + 1, 100101, [2000101 + 100 * w for w in range(3 - i)])
        raw["scenario_id"] = 2
        raw["support_card_list"] = [
            {"position": p + 1, "support_card_id": c, "limit_break_count": lb} for p, (c, lb) in enumerate(deck)
        ]
        raws.append(raw)
    roster = upload(client, raws).get_json()["roster"]
    owned = [[c, 1] for c, _ in DECK_A[1:]]  # all of DECK_A but its first card, at LB1
    body = client.post("/api/career", json={"roster": roster, "owned_cards": owned}).get_json()
    assert body["has_owned"]
    decks = body["decks"]["2"]
    assert len(decks) == 1 and decks[0]["missing"] == 1  # DECK_B misses two cards
    by_id = {c["id"]: c for c in decks[0]["cards"]}
    assert by_id[DECK_A[0][0]]["owned_lb"] is None and by_id[DECK_A[1][0]]["owned_lb"] == 1
    assert any(c["owned_lb"] is None for c in body["cards"]["2"])
    plain = client.post("/api/career", json={"roster": roster}).get_json()
    assert not plain["has_owned"] and len(plain["decks"]["2"]) == 2
    assert client.post("/api/career", json={"roster": roster, "owned_cards": "x"}).status_code == 400
