from umatool import ROOT
from umatool.gamedata import GameData

from .conftest import FEBRUARY_S_1, RIGHT_HANDED_2, SPEED_3, TURF_2, UNIQUE_1, URA_FINALE_1

gd = GameData(ROOT / "data")


def test_spark_names_by_base_for_every_kind():
    assert gd.spark_name(SPEED_3) == "Speed"
    assert gd.spark_name(TURF_2) == "Turf"
    assert gd.spark_name(RIGHT_HANDED_2) == "Right-Handed ○"
    assert gd.spark_name(FEBRUARY_S_1) == "February S."
    assert gd.spark_name(URA_FINALE_1) == "URA Finale"
    assert gd.spark_name(UNIQUE_1) == "Shooting Star"


def test_unknown_ids_fall_back_and_are_reported():
    assert gd.spark_name(9999901) == "Spark #999990"
    assert not gd.knows_spark(9999901)
    assert gd.chara_name(999901) == "Character #999901"
    assert not gd.knows_chara(999901)


def test_character_names_from_card_or_chara_id():
    assert gd.chara_name(100101) == gd.chara_name(1001) == "Special Week"
    assert gd.knows_chara(100102)  # another outfit of the same character
    assert gd.version != "unknown"
