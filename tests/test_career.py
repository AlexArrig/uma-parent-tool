from umatool.career import deck_ranking, scenario_ranking
from umatool.roster import Veteran, from_compact, parse_export

from .conftest import make_export_veteran
from .test_api import upload


def run(vid, scenario, whites, deck=(), created="2026-01-01"):
    """A veteran with ``whites`` distinct white sparks on itself."""
    return Veteran(
        id=vid,
        card_id=100101,
        scenario_id=scenario,
        created=created,
        factors=[2000001 + 100 * i for i in range(whites)],
        deck=list(deck),
    )


DECK_A = [(30026, 4), (30003, 2), (20014, 3), (30025, 3), (30029, 0), (30028, 4)]
DECK_A_SHUFFLED = [(30028, 4), (30029, 1), (30025, 3), (20014, 3), (30003, 2), (30026, 4)]
DECK_B = [(30026, 4), (30003, 2), (20014, 3), (30025, 3), (30029, 0), (30061, 4)]


def test_parse_keeps_the_deck_in_order():
    raw = make_export_veteran(1, 100101, [2000101])
    raw["support_card_list"] = [
        {"position": 2, "support_card_id": 30003, "limit_break_count": 2},
        {"position": 1, "support_card_id": 30026, "limit_break_count": 0},
    ]
    v = parse_export([raw])[0]
    assert v.deck == [(30026, 0), (30003, 2)]
    assert from_compact([v.to_compact()])[0].deck == [(30026, 0), (30003, 2)]
    old = v.to_compact()
    del old["deck"]
    assert from_compact([old])[0].deck == []


def test_compact_deck_is_validated():
    v = from_compact([{"id": 1, "card_id": 100101, "deck": [[1, 9], "x", [0, 1], [2]] + [[3, 0]] * 10}])[0]
    assert v.deck[:2] == [(1, 4), (2, 0)] and len(v.deck) <= 6


def test_one_lucky_run_does_not_beat_a_consistent_scenario():
    vets = [run(i, 2, 16) for i in range(20)] + [run(100, 4, 20)] + [run(200 + i, 3, 12) for i in range(20)]
    ranking = scenario_ranking(vets)
    assert [s.scenario_id for s in ranking] == [2, 4, 3]
    lucky = ranking[1]
    assert lucky.average == 20 and lucky.adjusted < 16


def test_decks_are_grouped_regardless_of_order_and_ranked_by_whites():
    vets = [
        run(1, 3, 18, DECK_A, "2026-02-01"),
        run(2, 3, 20, DECK_A_SHUFFLED, "2026-03-01"),
        run(3, 3, 12, DECK_B),
        run(4, 3, 13, DECK_B),
        run(5, 2, 25, DECK_B),  # other scenario: ignored
    ]
    decks = deck_ranking(vets, 3)
    assert len(decks) == 2
    best = decks[0]
    assert len(best.runs) == 2 and best.average == 19 and best.best_run.id == 2
    assert best.limit_breaks[30029] == 1  # highest limit break seen
    assert best.last_used == "2026-03-01"
    assert decks[1].average == 12.5


def test_career_endpoint(client):
    raws = []
    for i, (scenario, whites) in enumerate([(2, 3), (2, 3), (3, 1)]):
        raw = make_export_veteran(i + 1, 100101, [2000101 + 100 * w for w in range(whites)])
        raw["scenario_id"] = scenario
        raw["support_card_list"] = [
            {"position": p + 1, "support_card_id": c, "limit_break_count": lb} for p, (c, lb) in enumerate(DECK_A)
        ]
        raws.append(raw)
    roster = upload(client, raws).get_json()["roster"]
    res = client.post("/api/career", json={"roster": roster})
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["has_decks"]
    top = body["scenarios"][0]
    assert top["scenario_id"] == 2 and top["name"] == "Unity Cup" and top["runs"] == 2
    deck = body["decks"]["2"][0]
    assert len(deck["cards"]) == 6
    assert all(c["name"] and not c["name"].startswith("Support card #") for c in deck["cards"])
    assert {c["rarity"] for c in deck["cards"]} <= {"R", "SR", "SSR"}
    assert client.post("/api/career", json={"roster": "x"}).status_code == 400
