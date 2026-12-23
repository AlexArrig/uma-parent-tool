import pytest

from umatool.roster import RosterError, from_compact, parse_export
from umatool.scoring import BlueFilter, Rental, filter_veterans, local_pairs, rental_matches

from .conftest import (
    FEBRUARY_S_1, LEFT_HANDED_1, RIGHT_HANDED_1, RIGHT_HANDED_2, SPEED_3, TURF_2,
    UNIQUE_1, URA_FINALE_1, WIT_2, make_export_veteran,
)


def sample_export():
    return [
        # Special Week: own whites RH + Feb S.; parents add LH and URA (borrowed).
        make_export_veteran(
            1, 100101, [SPEED_3, TURF_2, UNIQUE_1, RIGHT_HANDED_1, FEBRUARY_S_1],
            parents=[(10, 100201, [LEFT_HANDED_1], 0), (20, 100301, [URA_FINALE_1, RIGHT_HANDED_2], 99)],
        ),
        # Same character, other outfit: can't pair with veteran 1.
        make_export_veteran(2, 100102, [WIT_2, 2000301], parents=[(10, 100401, [2000401], 0)]),
        # Different character with one new white.
        make_export_veteran(3, 100401, [WIT_2, 2000501], parents=[]),
    ]


def test_parse_lineage_ignores_grandparents_and_greens():
    v1 = parse_export(sample_export())[0]
    assert v1.main_white == {RIGHT_HANDED_1 // 10, FEBRUARY_S_1 // 10}
    assert v1.lineage_white == {
        RIGHT_HANDED_1 // 10, FEBRUARY_S_1 // 10, LEFT_HANDED_1 // 10, URA_FINALE_1 // 10,
    }
    assert 2099901 // 10 not in v1.lineage_white  # grandparent spark
    assert [p.borrowed for p in v1.parents] == [False, True]


def test_parse_applies_factor_extends():
    raw = sample_export()
    raw[0]["factor_extend_array"] = [{"position_id": 10, "base_factor_id": LEFT_HANDED_1, "factor_id": 2000203}]
    v1 = parse_export(raw)[0]
    assert v1.parents[0].factors == [2000203]


def test_parse_accepts_legacy_wrapper_and_rejects_garbage():
    assert len(parse_export({"trained_chara_array": sample_export()})) == 3
    with pytest.raises(RosterError):
        parse_export({"foo": 1})
    with pytest.raises(RosterError):
        parse_export([])


def test_compact_round_trip():
    vets = parse_export(sample_export())
    again = from_compact([v.to_compact() for v in vets])
    assert [v.lineage_white for v in again] == [v.lineage_white for v in vets]


def test_local_pairs_skip_same_character():
    vets = parse_export(sample_export())
    pairs, total = local_pairs(vets)
    assert total == 2  # (1,3) and (2,3); (1,2) share character 1001
    assert {(p.a.id, p.b.id) for p in pairs} == {(1, 3), (2, 3)}
    best = pairs[0]
    assert (best.a.id, best.b.id) == (1, 3)
    # Only the two parents' own whites count: 2 + 1, nothing in common.
    assert len(best.white) == 3 and best.shared == 0
    assert len(best.lineage_white) == 5  # tie-breaker only


def test_local_pairs_anchor():
    vets = parse_export(sample_export())
    pairs, total = local_pairs(vets, anchor_id=2)
    assert total == 1 and (pairs[0].a.id, pairs[0].b.id) == (2, 3)


def test_blue_filter_scope_and_stars():
    vets = parse_export(sample_export())
    assert [v.id for v in filter_veterans(vets, BlueFilter("Wit", "main", 2))] == [2, 3]
    assert filter_veterans(vets, BlueFilter("Wit", "main", 3)) == []
    assert [v.id for v in filter_veterans(vets, BlueFilter("Speed", "lineage", 3))] == [1]


def api_item(account, card_id, white_sparks, main_whites):
    return {
        "account_id": account,
        "trainer_name": f"T{account}",
        "follower_num": 10,
        "inheritance": {
            "main_parent_id": card_id,
            "parent_left_id": 100501,
            "parent_right_id": 100601,
            "white_sparks": white_sparks,
            "main_white_factors": main_whites,
            "main_blue_factors": 203,
            "white_count": len(white_sparks),
        },
    }


def test_rental_matches_pick_best_veteran_and_skip_same_character():
    vets = parse_export(sample_export())
    rentals = [
        Rental.from_api(api_item("A", 100401, [2000901, 2001001], [2000901])),  # same chara as vet 3
        Rental.from_api(api_item("B", 100701, [RIGHT_HANDED_1], [RIGHT_HANDED_1])),
    ]
    matches = rental_matches(rentals, vets)
    by_account = {m.b.account_id: m for m in matches}
    assert by_account["A"].a.id != 3  # same character as the rental
    assert by_account["A"].a.id == 1
    # Main whites only: rental 1 + mine 2; the rental's parents don't count.
    assert len(by_account["A"].white) == 3
    assert by_account["B"].shared == 1
    assert matches[0].b.account_id == "A"


def test_score_example_from_the_user():
    """My parent has 15 whites, the rental 22, all different: 37."""
    mine = [2000001 + 100 * i for i in range(15)]
    theirs = [2100001 + 100 * i for i in range(22)]
    raw = [make_export_veteran(1, 100101, mine, parents=[(10, 100201, [2099001], 0)])]
    rental = Rental.from_api(api_item("R", 100701, theirs + [2098001], theirs))
    (m,) = rental_matches([rental], parse_export(raw))
    assert len(m.white) == 37 and m.shared == 0


def test_rental_from_api_rejects_items_without_inheritance():
    assert Rental.from_api({"support_card": {}}) is None
