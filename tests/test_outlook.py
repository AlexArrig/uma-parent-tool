"""Trainee outlook (umatool/outlook.py) and the "veteran" ranking."""

from umatool import umamoe
from umatool.affinity import Affinity
from umatool.child import KIND_SKILL, PRIOR, CarryRates, lineage_expected
from umatool.outlook import MAX_SLOPE, OUTLOOK_WEIGHT, Outlook, UmaOutlook, build_outlook, g1_won
from umatool.planner import RANK_VETERAN, best_plans

from .test_api import upload
from .test_plan import CHARS, N, _rental, _vet
from .test_roster_and_scoring import api_item, sample_export

G1 = {10: 1, 11: 1, 12: 2, 13: 3, 14: 4}


def _run(vid, chara, n_whites, wins):
    return _vet(vid, chara, [2000001 + 100 * i for i in range(n_whites)], wins=wins)


def test_g1_won_counts_each_g1_once():
    assert g1_won(_run(1, 1001, 0, [10, 11, 12, 99]), G1) == 2


def test_outlook_from_g1_wins():
    runs = [
        _run(1, 1001, 16, [10, 12, 13, 14]),  # 4 G1s, 16 whites
        _run(2, 1001, 14, [10, 12, 13]),  # 3 G1s, 14 whites
        _run(3, 1002, 10, [10]),  # 1 G1, 10 whites
        _run(4, 1002, 12, [10, 12]),  # 2 G1s, 12 whites
    ]
    o = build_outlook(runs, G1, {1: 9.0, 2: 11.0})
    assert o.runs == 4 and o.mean_g1 == 2.5 and o.mean_whites == 13.0
    assert o.slope == MAX_SLOPE  # the fit says 2 whites per G1: capped
    strong = o.umas[1001]
    assert strong.runs == 2 and abs(strong.g1 - (7 + OUTLOOK_WEIGHT * 2.5) / (2 + OUTLOOK_WEIGHT)) < 1e-9
    assert abs(strong.whites - (13 + MAX_SLOPE * (strong.g1 - 2.5))) < 1e-9
    assert o.whites(1001) > o.whites(1002)
    assert o.whites(1999) == o.mean_whites  # no runs: the average
    assert o.lineage == 10.0


def test_outlook_with_no_runs_or_no_spread():
    assert build_outlook([], G1).runs == 0
    flat = build_outlook([_run(1, 1001, 10, [10]), _run(2, 1002, 14, [11])], G1)
    assert flat.slope == 0.0 and flat.whites(1001) == flat.whites(1002) == 12.0


def test_lineage_expected_sums_cases_by_rate():
    table = CarryRates().table()
    assert abs(lineage_expected([[KIND_SKILL, 1, 10, 3], [7, 1, 5, 0]], table) - 10 * PRIOR[KIND_SKILL][0]) < 1e-12


def test_veteran_ranking_picks_the_uma_that_wins_more_g1s():
    flat = Affinity(CHARS, [0] * N * N, [0] * N ** 3, G1)
    mine = _vet(1, 1001, [2000101])
    rental = _rental("A", 1002, [2000201])
    outlook = Outlook(runs=10, mean_whites=14.0, mean_g1=20.0, slope=0.5, lineage=0.0)
    outlook.umas = {1003: UmaOutlook(1003, 5, 18.0, 13.0), 1004: UmaOutlook(1004, 5, 24.0, 16.0)}
    plans, _ = best_plans([rental], [mine], flat, trainees=[1003, 1004], rank_by=RANK_VETERAN, outlook=outlook)
    assert plans[0].trainee == 1004
    assert abs(plans[0].veteran_expected - (16.0 + plans[0].child_expected)) < 1e-9
    # Without runs the ranking falls back to the lineage on the child.
    plans, _ = best_plans([rental], [mine], flat, trainees=[1003, 1004], rank_by=RANK_VETERAN)
    assert plans[0].veteran_expected is None


def test_plan_endpoint_veteran_ranking(client, monkeypatch):
    roster = upload(client, sample_export()).get_json()["roster"]
    monkeypatch.setattr(
        umamoe, "search_inheritance",
        lambda api_key, **kw: [api_item("B", 100701, [2000101, 2000901], [2000101, 2000901])],
    )
    res = client.post("/api/plan", json={"roster": roster, "rank_by": "veteran"}, headers={"X-Uma-Api-Key": "k"})
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["outlook"]["runs"] == len(roster)
    top = body["plans"][0]
    assert top["veteran_expected"] is not None
    assert top["trainee"]["runs"] >= 1 and "outlook_whites" in top["trainee"]
