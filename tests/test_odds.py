import pytest

from umatool.affinity import AffinityBreakdown
from umatool.odds import expected_whites, spark_probability, white_odds, white_type

SKILL_3 = 2000103   # skill white 3*
SKILL_1 = 2000101
RACE_2 = 1000102    # race white 2*
SCEN_1 = 3000101    # scenario white 1*
CARNIVAL_2 = 4000102  # "other" white: uma.moe falls back to skill odds
BLUE_3 = 103


def test_base_chances_match_uma_moe():
    # Same cases as uma.moe's spark-probability.test.ts.
    assert spark_probability(0, 3, 83) == 1.0
    assert spark_probability(0, 0, 0) == 0
    assert spark_probability(-1, 2, 83) == pytest.approx(0.1098)
    none = (1 - spark_probability(1, 3, 0)) ** 2
    assert round((1 - none) * 100, 2) == 9.75
    # Whites: race 1/2/3 %, skill and scenario 3/6/9 % per star.
    assert spark_probability(white_type(RACE_2), 2, 0) == 0.02
    assert spark_probability(white_type(SKILL_3), 3, 0) == 0.09
    assert spark_probability(white_type(SCEN_1), 1, 0) == 0.03
    assert spark_probability(white_type(CARNIVAL_2), 2, 0) == 0.06
    assert spark_probability(3, 3, 1500) == 1.0  # capped


def test_white_odds_two_events_and_independent_parents():
    odds = white_odds([([SKILL_3, BLUE_3], 100)])
    p = 0.09 * 2
    assert set(odds) == {SKILL_3 // 10}  # blues are not whites
    assert odds[SKILL_3 // 10] == pytest.approx(1 - (1 - p) ** 2)
    both = white_odds([([SKILL_3], 100), ([SKILL_1], 0)])
    assert both[SKILL_3 // 10] == pytest.approx(1 - (1 - p) ** 2 * (1 - 0.03) ** 2)
    assert expected_whites([([SKILL_3, RACE_2], 0)]) == pytest.approx(
        1 - 0.91 ** 2 + 1 - 0.98 ** 2
    )


def test_source_affinity_per_parent():
    a = AffinityBreakdown(parent_one=50, parent_two=40, parent_pair=20, race_pair=6, race_one=9, race_two=3)
    assert a.race == 18 and a.total == 128
    assert a.source_one == 50 + 20 + 6 + 9
    assert a.source_two == 40 + 20 + 6 + 3
