from umatool import umamoe
from umatool.affinity import Affinity, Uma
from umatool.planner import best_plans, owned_trainees, rental_uma, veteran_uma
from umatool.roster import Parent, Veteran, from_compact, parse_export
from umatool.scoring import Rental

from .conftest import make_export_veteran
from .test_api import upload
from .test_roster_and_scoring import api_item, sample_export

# Toy tables for 4 characters: aff2[i][j] = 10*(i+1) + (j+1) off the diagonal,
# aff3[i][j][k] = 100*(i+1) + 10*(j+1) + (k+1) when all three differ.
CHARS = [1001, 1002, 1003, 1004]
N = len(CHARS)
AFF2 = [0 if i == j else 10 * (i + 1) + (j + 1) for i in range(N) for j in range(N)]
AFF3 = [
    0 if len({i, j, k}) < 3 else 100 * (i + 1) + 10 * (j + 1) + (k + 1)
    for i in range(N) for j in range(N) for k in range(N)
]
# Saddles 10 and 11 are the same G1 in different years; 12 is another G1; 99 is not a G1.
G1 = {10: 1, 11: 1, 12: 2}


def toy() -> Affinity:
    return Affinity(CHARS, AFF2, AFF3, G1)


def test_pair_and_triple_lookups():
    aff = toy()
    assert aff.pair(1001, 1002) == 12 and aff.pair(1002, 1001) == 21
    assert aff.triple(1001, 1002, 1003) == 123
    assert aff.pair(1001, 9999) == 0 and aff.triple(1001, 1002, 9999) == 0


def test_race_affinity_counts_each_g1_once_per_link():
    aff = toy()
    # Same G1 in different years (10, 11) counts once; 99 is not a G1.
    assert aff.shared_wins([10, 12, 99], [11, 12, 99]) == 6
    one = Uma(1002, wins=[10, 12], parents=[1003, 1004], parent_wins=[[11], []])
    two = Uma(1003, wins=[12], parents=[1002], parent_wins=[[12, 10]])
    # P1-P2: G1 #2 -> 3; P1-its parent 1: G1 #1 -> 3; P2-its parent: G1 #2 -> 3.
    assert aff.race(one, two) == 9


def test_score_formula():
    aff = toy()
    one = Uma(1002, wins=[10], parents=[1003, 1004], parent_wins=[[10], []])
    two = Uma(1003, wins=[], parents=[1004, 1002], parent_wins=[[], []])
    s = aff.score(1001, one, two)
    assert s.parent_one == 12 + 123 + 124
    assert s.parent_two == 13 + 134 + 132
    assert s.parent_pair == 23
    assert s.race == 3
    assert s.total == s.parent_one + s.parent_two + s.parent_pair + s.race


def test_real_affinity_table_loads():
    aff = Affinity.load("data")
    assert aff.size >= 70 and aff.knows(1001)
    assert aff.pair(1001, 1001) == 0
    assert aff.pair(1001, 1002) == aff.pair(1002, 1001) > 0
    assert len(aff.g1_groups) > 20


def test_parse_and_compact_keep_win_saddles():
    raw = make_export_veteran(1, 100101, [2000101], parents=[(10, 100201, [], 0)])
    raw["win_saddle_id_array"] = [10, 12]
    raw["succession_chara_array"][0]["win_saddle_id_array"] = [11]
    v = parse_export([raw])[0]
    assert v.wins == [10, 12] and v.parents[0].wins == [11]
    again = from_compact([v.to_compact()])[0]
    assert again.wins == [10, 12] and again.parents[0].wins == [11]
    # Rosters saved by earlier versions have no wins: race affinity is just 0.
    old = v.to_compact()
    del old["wins"]
    assert from_compact([old])[0].wins == []


def _vet(vid, chara, whites, parents=(), wins=()):
    return Veteran(
        id=vid,
        card_id=chara * 100 + 1,
        factors=list(whites),
        parents=[Parent(10 + 10 * i, c * 100 + 1, []) for i, c in enumerate(parents)],
        wins=list(wins),
    )


def _rental(account, chara, whites, left=1004, right=1004):
    item = api_item(account, chara * 100 + 1, list(whites), list(whites))
    item["inheritance"]["parent_left_id"] = left * 100 + 1
    item["inheritance"]["parent_right_id"] = right * 100 + 1
    return Rental.from_api(item)


def test_best_plan_picks_trainee_by_affinity_and_never_a_parent():
    aff = toy()
    mine = _vet(1, 1002, [2000101, 2000201], parents=[1003])
    rental = _rental("A", 1003, [2000301])
    plans, considered = best_plans([rental], [mine], aff, trainees=CHARS)
    assert considered == 1
    p = plans[0]
    # 1002 and 1003 are the parents, so only 1001 and 1004 can be trained.
    assert p.trainee in (1001, 1004)
    other = 1004 if p.trainee == 1001 else 1001
    one, two = veteran_uma(mine), rental_uma(rental)
    assert p.affinity.total == aff.score(p.trainee, one, two).total
    alt_trainee, alt_affinity, alt_expected = p.alternatives[0]
    assert len(p.alternatives) == 1
    assert (alt_trainee, alt_affinity) == (other, aff.score(other, one, two).total)
    assert alt_expected <= p.expected


def test_best_plan_ranks_by_whites_when_asked_one_plan_per_rental():
    aff = toy()
    vets = [
        _vet(1, 1002, [2000101, 2000201, 2000301]),  # 3 whites
        _vet(2, 1001, [2000101]),                    # 1 white
    ]
    rentals = [
        _rental("A", 1004, [2000401]),                # with vet 1: 4 whites
        _rental("B", 1003, [2000501, 2000601]),       # with vet 1: 5 whites
        _rental("B", 1003, [2000501, 2000601]),       # duplicate
    ]
    plans, considered = best_plans(rentals, vets, aff, trainees=CHARS, rank_by="whites")
    assert considered == 4
    assert [(p.match.b.account_id, len(p.match.white)) for p in plans] == [("B", 5), ("A", 4)]
    assert all(p.match.a.id == 1 for p in plans)


def test_owned_trainees_are_the_trained_characters():
    vets = parse_export(sample_export())
    assert owned_trainees(vets) == [1001, 1004]


def test_plan_endpoint(client, monkeypatch):
    roster = upload(client, sample_export()).get_json()["roster"]
    seen = {}

    def fake_search(api_key, **kwargs):
        seen["key"] = api_key
        seen.update(kwargs)
        return [api_item("B", 100701, [2000101, 2000901], [2000101, 2000901])]

    monkeypatch.setattr(umamoe, "search_inheritance", fake_search)
    res = client.post("/api/plan", json={"roster": roster, "pages": 1}, headers={"X-Uma-Api-Key": "k"})
    body = res.get_json()
    assert res.status_code == 200, body
    assert seen["key"] == "k" and seen["sort_by"] == "main_white_count"
    assert body["trainees_considered"] == 2
    top = body["plans"][0]
    parents = {top["a"]["card_id"] // 100, top["b"]["card_id"] // 100}
    assert top["trainee"]["chara_id"] in {1001, 1004} - parents
    assert top["trainee"]["name"] and top["affinity"]["total"] > 0
    assert top["white_count"] == len(top["whites"])
    on_parents = [o for o in top["odds"] if not o["grandparent_only"]]
    assert len(on_parents) == top["white_count"]
    assert {o["name"] for o in top["odds"] if o["grandparent_only"]}  # the grandparents' whites count too
    assert 0 < top["expected_whites"] <= top["white_count"]
    assert all(0 < o["chance"] <= 100 for o in top["odds"])
    assert top["affinity"]["source_one"] > 0

    res = client.post(
        "/api/plan", json={"roster": roster, "trainee": 1010}, headers={"X-Uma-Api-Key": "k"}
    )
    body = res.get_json()
    assert res.status_code == 200 and body["trainees_considered"] == 1
    assert all(p["trainee"]["chara_id"] == 1010 for p in body["plans"])

    res = client.post("/api/plan", json={"roster": roster, "trainee": 4242}, headers={"X-Uma-Api-Key": "k"})
    assert res.status_code == 400
    res = client.post("/api/plan", json={"roster": roster, "rank_by": "nope"}, headers={"X-Uma-Api-Key": "k"})
    assert res.status_code == 400


def test_index_lists_trainees(client):
    res = client.get("/")
    assert b'id="plan-trainee"' in res.data and b"Special Week" in res.data


def test_best_plan_trainee_maximizes_expected_whites():
    from umatool.odds import white_odds

    aff = toy()
    mine = _vet(1, 1002, [2000103, 2000202, 1000101], parents=[1003])
    rental = _rental("A", 1003, [2000303, 2000103])
    plans, _ = best_plans([rental], [mine], aff, trainees=CHARS)
    p = plans[0]
    one, two = veteran_uma(mine), rental_uma(rental)

    def expected(t):
        a = aff.score(t, one, two)
        return sum(white_odds([(mine.factors, a.source_one), (rental.main_white_factors, a.source_two)]).values())

    assert p.expected == max(expected(t) for t in (1001, 1004))
    assert set(p.odds) == {200010, 200020, 100010, 200030}


def test_expected_ranking_prefers_stars_over_one_more_white():
    aff = Affinity(CHARS, [0] * N * N, [0] * N ** 3)  # no affinity: stars decide
    vets = [_vet(1, 1001, [2000103, 2000203, 2000303])]  # three 3-star whites
    rentals = [
        _rental("A", 1002, [2000403, 2000503]),            # 5 whites, all 3-star
        _rental("B", 1003, [2000401, 2000501, 2000601]),   # 6 whites, three 1-star
    ]
    plans, _ = best_plans(rentals, vets, aff, trainees=[1004])
    assert [p.match.b.account_id for p in plans] == ["A", "B"]
    plans, _ = best_plans(rentals, vets, aff, trainees=[1004], rank_by="whites")
    assert [p.match.b.account_id for p in plans] == ["B", "A"]


def test_wishlist_ranking_puts_wanted_sparks_first():
    aff = Affinity(CHARS, [0] * N * N, [0] * N ** 3)
    vets = [_vet(1, 1001, [2000103])]
    rentals = [
        _rental("A", 1002, [2000403, 2000503, 2000603]),  # more whites
        _rental("B", 1003, [2000701]),                    # has the wanted spark
    ]
    wanted = frozenset({200070})
    plans, _ = best_plans(rentals, vets, aff, trainees=[1004], wishlist=wanted)
    assert [p.match.b.account_id for p in plans] == ["A", "B"]
    plans, _ = best_plans(rentals, vets, aff, trainees=[1004], rank_by="wishlist", wishlist=wanted)
    assert [p.match.b.account_id for p in plans] == ["B", "A"]
    assert plans[0].wish_expected > 0 and plans[1].wish_expected == 0


def test_wishlist_ranking_picks_the_trainee_for_the_wishlist():
    # Trainee 1004 boosts parent 1 (has the wanted spark); 1003 boosts parent 2 more overall.
    aff2 = [0] * N * N
    idx = {c: i for i, c in enumerate(CHARS)}
    aff2[idx[1004] * N + idx[1001]] = 100   # 1004 with parent 1
    aff2[idx[1003] * N + idx[1002]] = 300   # 1003 with parent 2
    aff = Affinity(CHARS, aff2, [0] * N ** 3)
    mine = _vet(1, 1001, [2000703])
    rental = _rental("A", 1002, [2000103, 2000203, 2000303])
    by_total, _ = best_plans([rental], [mine], aff, trainees=[1003, 1004])
    by_wish, _ = best_plans([rental], [mine], aff, trainees=[1003, 1004], rank_by="wishlist",
                            wishlist=frozenset({200070}))
    assert by_total[0].trainee == 1003
    assert by_wish[0].trainee == 1004


def test_plan_endpoint_wishlist(client, monkeypatch):
    roster = upload(client, sample_export()).get_json()["roster"]
    monkeypatch.setattr(
        umamoe, "search_inheritance",
        lambda api_key, **kw: [api_item("B", 100701, [2000101, 2000901], [2000101, 2000901])],
    )
    headers = {"X-Uma-Api-Key": "k"}
    res = client.post("/api/plan", json={"roster": roster, "rank_by": "wishlist", "wishlist": [200090, 200555]},
                      headers=headers)
    body = res.get_json()
    assert res.status_code == 200, body
    top = body["plans"][0]
    wl = {w["base"]: w for w in top["wishlist"]}
    assert wl[200090]["chance"] > 0 and wl[200555]["chance"] is None
    assert top["wishlist_expected"] > 0
    for bad in ({"rank_by": "wishlist"}, {"wishlist": [10]}, {"wishlist": "x"}, {"wishlist": list(range(200001, 200050))}):
        res = client.post("/api/plan", json={"roster": roster, **bad}, headers=headers)
        assert res.status_code == 400, bad


def test_index_lists_white_sparks_for_the_wishlist(client):
    res = client.get("/")
    assert b'id="white-spark-list"' in res.data and b"Right-Handed" in res.data


def _rental_bp(account, chara, whites, main_blue=0, main_pink=0, left_blue=0, left_pink=0):
    r = _rental(account, chara, whites)
    r.main_blue, r.main_pink, r.left_blue, r.left_pink = main_blue, main_pink, left_blue, left_pink
    return r


def test_pair_needs_count_stars_on_parents_or_lineage():
    from umatool.scoring import Match, PairNeed

    mine = Veteran(id=1, card_id=100101, factors=[103, 3402, 2000101],             # Speed 3, Long 2
                   parents=[Parent(10, 100201, [102, 3401])])                      # its parent: Speed 2, Long 1
    rental = _rental_bp("A", 1002, [2000201], main_blue=101, left_blue=103, main_pink=1103)
    m = Match(mine, rental)
    assert PairNeed(10, 1, "parents").stars(m) == 3 + 1
    assert PairNeed(10, 1, "lineage").stars(m) == 3 + 2 + 1 + 3
    assert PairNeed(340, 1, "parents").stars(m) == 2
    assert PairNeed(340, 1, "lineage").stars(m) == 3
    assert PairNeed(110, 3).matches(m) and not PairNeed(110, 4).matches(m)
    assert PairNeed(20, 1).stars(m) == 0


def test_best_plan_drops_pairs_without_the_needed_sparks():
    from umatool.scoring import PairNeed

    aff = toy()
    vets = [_vet(1, 1001, [2000101, 2000201])]
    rentals = [
        _rental_bp("A", 1002, [2000301, 2000401, 2000501]),        # more whites, no Long
        _rental_bp("B", 1003, [2000601], main_pink=3403),          # Long 3
    ]
    plans, _ = best_plans(rentals, vets, aff, trainees=[1004])
    assert [p.match.b.account_id for p in plans][0] == "A"
    plans, considered = best_plans(rentals, vets, aff, trainees=[1004], needs=(PairNeed(340, 3),))
    assert [p.match.b.account_id for p in plans] == ["B"] and considered == 1


def test_plan_endpoint_needs(client, monkeypatch):
    roster = upload(client, sample_export()).get_json()["roster"]
    item = api_item("B", 100701, [2000101, 2000901], [2000101, 2000901])
    item["inheritance"].update(main_blue_factors=203, left_blue_factors=202, main_pink_factors=3402)
    monkeypatch.setattr(umamoe, "search_inheritance", lambda api_key, **kw: [item])
    headers = {"X-Uma-Api-Key": "k"}
    ok = client.post("/api/plan", headers=headers, json={
        "roster": roster, "needs": [{"base": 20, "min_stars": 5, "scope": "lineage"}, {"base": 340, "min_stars": 2}]})
    body = ok.get_json()
    assert ok.status_code == 200, body
    assert body["plans"] and body["plans"][0]["needs"][0]["name"] == "Stamina"
    assert body["plans"][0]["needs"][0]["stars"] >= 5
    none = client.post("/api/plan", headers=headers, json={"roster": roster, "needs": [{"base": 20, "min_stars": 18}]})
    assert none.status_code == 200 and none.get_json()["plans"] == []
    for bad in ([{"base": 200010}], [{"base": 20, "scope": "x"}], "x", [{"base": 20}] * 5):
        assert client.post("/api/plan", headers=headers, json={"roster": roster, "needs": bad}).status_code == 400, bad


def test_rental_reads_parents_blue_and_pink():
    item = api_item("A", 100101, [2000101], [2000101])
    item["inheritance"].update(left_blue_factors=402, right_pink_factors=3202)
    r = Rental.from_api(item)
    assert r.left_blue == 402 and r.right_pink == 3202


def test_grandparent_affinity_is_their_triple_plus_their_g1_bonus():
    aff = toy()
    one = Uma(1002, wins=[10], parents=[1003, 1004], parent_wins=[[11], []])
    two = Uma(1003, wins=[], parents=[1004], parent_wins=[[]])
    s = aff.score(1001, one, two)
    assert s.grand_one == (123 + 3, 124)  # G1 #1 shared with its first parent
    assert s.grand_two == (134,)
    # uma.moe's affinity total doesn't include them twice.
    assert s.total == s.parent_one + s.parent_two + s.parent_pair + s.race


def test_whites_only_on_a_grandparent_are_inherited_at_their_affinity():
    flat = Affinity(CHARS, [0] * N * N, [0] * N ** 3)
    mine = _vet(1, 1001, [2000101])
    mine.parents[:] = [Parent(10, 100201, [2000501])]  # its parent has a 1★ skill white
    rental = _rental("A", 1003, [2000201])
    rental.left_white_factors = [2000603]  # the rental's parent: a 3★ skill white
    plans, _ = best_plans([rental], [mine], flat, trainees=[1004])
    odds = plans[0].odds
    assert abs(odds[200050] - (1 - 0.97 ** 2)) < 1e-9  # 3% per event, no affinity
    assert abs(odds[200060] - (1 - 0.91 ** 2)) < 1e-9  # 9% per event
    assert set(odds) == {200010, 200020, 200050, 200060}
    # With affinity through that grandparent its chance grows.
    aff3 = [0] * N ** 3
    idx = {c: i for i, c in enumerate(CHARS)}
    aff3[(idx[1004] * N + idx[1001]) * N + idx[1002]] = 100  # trainee 1004, parent 1001, grandparent 1002
    boosted, _ = best_plans([rental], [mine], Affinity(CHARS, [0] * N * N, aff3), trainees=[1004])
    assert abs(boosted[0].odds[200050] - (1 - 0.94 ** 2)) < 1e-9


def test_frontier_keeps_trainees_not_beaten_on_every_source():
    from umatool.planner import _frontier

    assert sorted(_frontier({1: (5, 5, 1), 2: (5, 5, 2), 3: (6, 1, 0), 4: (5, 5, 2)})) == [2, 3]


def test_rental_reads_its_parents_whites():
    item = api_item("A", 100101, [2000101], [2000101])
    item["inheritance"].update(left_white_factors=[2000201, 1000101], right_white_factors=[2000301])
    r = Rental.from_api(item)
    assert r.left_white_factors == [2000201, 1000101] and r.right_white_factors == [2000301]


def test_frontier_matches_the_pairwise_check():
    import random

    from umatool.planner import _frontier

    def slow(scores):
        items = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        best = []
        for t, s in items:
            if not any(all(x >= y for x, y in zip(b, s)) for _, b in best):
                best.append((t, s))
        return [t for t, _ in best]

    rng = random.Random(7)
    for _ in range(300):
        n = rng.randint(0, 30)
        scores = {1000 + i: tuple(rng.randint(0, 6) for _ in range(rng.choice((2, 4, 6)))) for i in range(n)}
        width = {len(s) for s in scores.values()}
        if len(width) > 1:
            continue
        assert _frontier(scores) == slow(scores)


def test_odds_rows_equal_odds_from_chances():
    from umatool.odds import odds_from_chances, odds_rows

    sources = [((101, 0.03), (102, 0.06)), ((102, 0.09), (103, 0.01)), (), ((101, 0.06),)]
    rows = [(0, 0, 0, 0), (40, 25, 12, 90), (300, 0, 5, 1000)]
    bases, odds = odds_rows(sources, rows)
    for row, values in zip(rows, odds.tolist()):
        expected = odds_from_chances(list(zip(sources, row)))
        assert list(expected) == bases and list(expected.values()) == values
