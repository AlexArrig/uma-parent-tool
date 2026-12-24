"""Lineage whites on the child (umatool/child.py) and the "child" ranking."""

from umatool import umamoe
from umatool.child import (
    CARRY_WEIGHT,
    KIND_RACE,
    KIND_SCENARIO,
    KIND_SKILL,
    PRIOR,
    CarryRates,
    _monotone,
    carried,
    child_odds,
    lineage_counts,
    pair_score,
    side_score,
    white_kind,
)
from umatool.planner import RANK_CHILD, best_plans
from umatool.roster import from_compact, parse_export

from .conftest import make_export_veteran
from .test_api import upload
from .test_plan import CHARS, _rental, _vet, toy
from .test_roster_and_scoring import api_item, sample_export


def test_white_kind():
    assert white_kind(200010) == KIND_SKILL
    assert white_kind(100010) == KIND_RACE
    assert white_kind(300010) == KIND_SCENARIO
    assert white_kind(400010) == KIND_SKILL  # other whites (Carnival) count as skills


def test_carried_counts_each_white_by_how_many_ancestors_have_it():
    ancestors = [[2000101, 302], [2000102, 1000101], [2000201], [], [2000103], []]
    rows = carried([2000101, 1000102, 2000301], ancestors)
    # 200010 on three ancestors (hit), 100010 on one (hit), 200020 on one (miss); blues don't count.
    assert rows == [[KIND_SKILL, 1, 1, 0], [KIND_SKILL, 3, 1, 1], [KIND_RACE, 1, 1, 1]]


def test_rates_lean_on_the_prior_with_few_cases():
    none = CarryRates()
    assert none.rate(KIND_SKILL, 1) == PRIOR[KIND_SKILL][0]
    rates = CarryRates.from_rows([[KIND_SKILL, 1, 80, 40], [KIND_SKILL, 1, 20, 10], [9, 1, 5, 5], [KIND_SKILL, 7, 5, 1]])
    assert rates.cases == {(KIND_SKILL, 1): (100, 50)}  # unknown kind and n out of range dropped
    expected = (50 + CARRY_WEIGHT * PRIOR[KIND_SKILL][0]) / (100 + CARRY_WEIGHT)
    assert abs(rates.rate(KIND_SKILL, 1) - expected) < 1e-12
    # More ancestors with the spark never lower the chance.
    table = rates.table()[KIND_SKILL]
    assert all(a <= b for a, b in zip(table, table[1:]))


def test_monotone_pools_values_that_go_down():
    assert _monotone([0.2, 0.1, 0.3], [1, 1, 1]) == [0.15000000000000002, 0.15000000000000002, 0.3]
    assert _monotone([0.1, 0.2], [5, 5]) == [0.1, 0.2]


def test_child_odds_add_up_the_two_sides():
    rates = CarryRates()
    one = lineage_counts([[2000101], [2000102], [1000101]])  # 200010 twice, 100010 once
    two = lineage_counts([[2000103], [], [2000201]])  # 200010 once more, 200020 once
    odds = child_odds(one, two, rates)
    assert odds == {
        200010: PRIOR[KIND_SKILL][2],
        100010: PRIOR[KIND_RACE][0],
        200020: PRIOR[KIND_SKILL][0],
    }
    table = rates.table()
    assert abs(pair_score(side_score(one, table), side_score(two, table), table) - sum(odds.values())) < 1e-12


def test_parse_and_compact_keep_carried():
    raw = make_export_veteran(1, 100101, [2000101], parents=[(10, 100201, [2000101], 0), (20, 100301, [2000201], 0)])
    v = parse_export([raw])[0]
    # Parents and the grandparent at position 11 (2099901 in the helper) are the ancestors.
    assert v.carried == [[KIND_SKILL, 1, 3, 1]]
    assert from_compact([v.to_compact()])[0].carried == v.carried
    old = v.to_compact()
    del old["carried"]
    assert from_compact([old])[0].carried == []
    bad = v.to_compact()
    bad["carried"] = [[0, 1, -1, 0], "x", [1, 2]]
    assert from_compact([bad])[0].carried == []


def test_child_ranking_prefers_whites_the_ancestors_share():
    aff = toy()
    mine = _vet(1, 1001, [2000101, 2000201])
    mine.parents[:] = []
    shared = _rental("A", 1002, [2000101])  # repeats my white, and so do both its parents: n = 4
    shared.left_white_factors = shared.right_white_factors = [2000101]
    spread = _rental("B", 1003, [2000301, 2000401])  # two new whites at n = 1
    by_child, _ = best_plans([shared, spread], [mine], aff, trainees=CHARS, rank_by=RANK_CHILD)
    assert by_child[0].match.b is shared
    assert abs(by_child[0].child_expected - (PRIOR[KIND_SKILL][3] + PRIOR[KIND_SKILL][0])) < 1e-12
    by_whites, _ = best_plans([shared, spread], [mine], aff, trainees=CHARS, rank_by="whites")
    assert by_whites[0].match.b is spread


def test_plan_endpoint_child_ranking(client, monkeypatch):
    roster = upload(client, sample_export()).get_json()["roster"]
    monkeypatch.setattr(
        umamoe, "search_inheritance",
        lambda api_key, **kw: [api_item("B", 100701, [2000101, 2000901], [2000101, 2000901])],
    )
    res = client.post("/api/plan", json={"roster": roster, "rank_by": "child"}, headers={"X-Uma-Api-Key": "k"})
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["child_rates"]["veterans"] > 0
    top = body["plans"][0]
    assert top["child"] and abs(sum(w["chance"] for w in top["child"]) / 100 - top["child_expected"]) < 0.05
