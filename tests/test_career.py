from umatool.career import (
    card_ranking,
    deck_ranking,
    scenario_priors,
    scenario_ranking,
    trainee_ranking,
    trainee_summary,
)
from umatool.roster import Veteran, from_compact, parse_export

from .conftest import make_export_veteran
from .test_api import upload


def run(vid, scenario, whites, deck=(), created="2026-01-01", card_id=100101):
    """A veteran with ``whites`` distinct white sparks on itself."""
    return Veteran(
        id=vid,
        card_id=card_id,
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


def test_cards_are_ranked_by_the_runs_that_used_them():
    vets = [run(1, 3, 20, DECK_A), run(2, 3, 18, DECK_A), run(3, 3, 10, DECK_B), run(4, 3, 12, DECK_B)]
    cards = card_ranking(vets, 3, limit=20)
    by_id = {c.card: c for c in cards}
    assert len(by_id[30026].runs) == 4  # in both decks
    assert len(by_id[30028].runs) == 2 and by_id[30061].average == 11
    assert cards[0].card == 30028 and cards[-1].card == 30061
    assert by_id[30028].baseline == 15 and by_id[30028].adjusted > 15 > by_id[30061].adjusted
    assert by_id[30029].limit_break == 0
    shuffled = card_ranking([run(5, 3, 20, DECK_A), run(6, 3, 20, DECK_A_SHUFFLED)], 3, limit=20)
    assert {c.card: c.limit_break for c in shuffled}[30029] == 1


def test_one_uma_is_ranked_with_its_general_offset():
    base = (
        [run(i, 2, 15) for i in range(15)] + [run(20 + i, 2, 14) for i in range(15)]  # Unity Cup: 14.5
        + [run(100 + i, 3, 14) for i in range(30)]                                  # Grand Concert: 14
    )
    # A weak uma (like Grass Wonder): 8 runs in Grand Concert at 11, one run in Unity Cup at 8.
    weak = [run(200 + i, 3, 11, card_id=101101) for i in range(8)] + [run(300, 2, 8, card_id=101101)]
    vets = base + weak
    priors = scenario_priors(vets)
    ranking = trainee_ranking(weak, priors)
    # Pulled towards the plain scenario average, the single Unity Cup run would
    # win ((8 + 3 * 14.5) / 4 = 12.9 against 11.8); the uma's offset prevents it.
    assert [s.scenario_id for s in ranking] == [3, 2]
    assert ranking[0].adjusted < priors[3]
    assert trainee_summary(vets, priors)[1011].scenario_id == 3
    # A strong uma: its one Grand Concert run is helped by how it does elsewhere.
    strong = [run(400 + i, 2, 19, card_id=101401) for i in range(4)] + [run(410, 3, 15, card_id=101401)]
    vets = base + strong
    priors = scenario_priors(vets)
    ranking = trainee_ranking(strong, priors)
    assert ranking[0].scenario_id == 2 and ranking[0].adjusted > priors[2]
    assert ranking[1].adjusted > (15 + 3 * priors[3]) / 4
    assert trainee_summary(vets, priors)[1014].scenario_id == 2


def test_career_endpoint_for_one_trainee(client):
    raws = []
    for i, (card, scenario, whites) in enumerate([(100101, 2, 3), (100101, 3, 1), (101401, 3, 4), (101401, 3, 2)]):
        raw = make_export_veteran(i + 1, card, [2000101 + 100 * w for w in range(whites)])
        raw["scenario_id"] = scenario
        raw["support_card_list"] = [
            {"position": p + 1, "support_card_id": c, "limit_break_count": lb} for p, (c, lb) in enumerate(DECK_A)
        ]
        raws.append(raw)
    roster = upload(client, raws).get_json()["roster"]
    every = client.post("/api/career", json={"roster": roster}).get_json()
    assert every["trainee"] is None
    assert sorted(t["chara_id"] for t in every["trainees"]) == [1001, 1014]
    el = next(t for t in every["trainees"] if t["chara_id"] == 1014)
    assert el["runs"] == 2 and el["best_scenario"]["name"] == "Grand Concert"
    card = every["cards"]["3"][0]
    assert card["name"] and "delta" in card and card["runs"] == 3
    one = client.post("/api/career", json={"roster": roster, "trainee": 1014}).get_json()
    assert one["trainee"] == 1014 and [s["scenario_id"] for s in one["scenarios"]] == [3]
    assert one["scenarios"][0]["runs"] == 2 and one["decks"]["3"][0]["runs"] == 2
    none = client.post("/api/career", json={"roster": roster, "trainee": 1099}).get_json()
    assert none["scenarios"] == [] and none["trainees"] == every["trainees"]
