from umatool.sparks import (
    BLUE, GREEN, PINK, WHITE,
    apply_factor_extends, blue_stat, merge_sparks, spark_kind, white_bases, white_subtype,
)

from .conftest import (
    FEBRUARY_S_1, LEFT_HANDED_1, RIGHT_HANDED_1, RIGHT_HANDED_2, SPEED_3, TURF_2,
    UNIQUE_1, URA_FINALE_1, WIT_2,
)


def test_kind_follows_digit_count():
    assert spark_kind(SPEED_3) == BLUE
    assert spark_kind(TURF_2) == PINK
    assert spark_kind(UNIQUE_1) == GREEN
    for fid in (RIGHT_HANDED_1, FEBRUARY_S_1, URA_FINALE_1):
        assert spark_kind(fid) == WHITE


def test_white_subtypes():
    assert white_subtype(RIGHT_HANDED_1) == "skill"
    assert white_subtype(FEBRUARY_S_1) == "race"
    assert white_subtype(URA_FINALE_1) == "scenario"


def test_blue_stat():
    assert blue_stat(SPEED_3) == "Speed"
    assert blue_stat(WIT_2) == "Wit"
    assert blue_stat(TURF_2) is None


def test_merge_adds_stars_per_base_capped_at_nine():
    merged = merge_sparks([RIGHT_HANDED_1, RIGHT_HANDED_2, LEFT_HANDED_1])
    assert merged == {RIGHT_HANDED_1 // 10: 3, LEFT_HANDED_1 // 10: 1}
    assert merge_sparks([2000103] * 4) == {200010: 9}


def test_white_bases_dedupe_and_skip_other_kinds():
    ids = [RIGHT_HANDED_1, RIGHT_HANDED_2, UNIQUE_1, SPEED_3, FEBRUARY_S_1]
    assert white_bases(ids) == {RIGHT_HANDED_1 // 10, FEBRUARY_S_1 // 10}


def test_factor_extends_upgrade_matching_position_only():
    extends = [{"position_id": 10, "base_factor_id": 2000101, "factor_id": 2000103}]
    assert apply_factor_extends(2000101, 10, extends) == 2000103
    assert apply_factor_extends(2000101, 20, extends) == 2000101
    # Without position_id an extend applies to the veteran itself only.
    own = [{"base_factor_id": 102, "factor_id": 103}]
    assert apply_factor_extends(102, 1, own) == 103
    assert apply_factor_extends(102, 10, own) == 102
    # Never downgrades.
    assert apply_factor_extends(103, 1, [{"factor_id": 102}]) == 103
