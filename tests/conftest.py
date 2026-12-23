import pytest

from umatool import create_app

# Real factor IDs (names in data/sparks.json).
SPEED_3 = 103            # blue, Speed 3*
WIT_2 = 502              # blue, Wit 2*
TURF_2 = 1102            # pink
UNIQUE_1 = 10010101      # green (unique skill): never a white
RIGHT_HANDED_1 = 2000101  # white skill
RIGHT_HANDED_2 = 2000102
LEFT_HANDED_1 = 2000201  # white skill
FEBRUARY_S_1 = 1000101   # white race
URA_FINALE_1 = 3000101   # white scenario


def make_export_veteran(trained_id, card_id, factors, parents=(), extends=(), viewer_id=1):
    """A veteran in the shape of UmaDump's trained_chara_data.json."""
    succession = []
    for position, p_card, p_factors, owner in parents:
        succession.append({
            "position_id": position,
            "card_id": p_card,
            "factor_info_array": [{"factor_id": f, "level": 0} for f in p_factors],
            "owner_viewer_id": owner,
        })
    # Grandparents are present in real exports and must be ignored.
    succession.append({
        "position_id": 11,
        "card_id": 100201,
        "factor_info_array": [{"factor_id": 2099901, "level": 0}],
        "owner_viewer_id": 0,
    })
    return {
        "trained_chara_id": trained_id,
        "card_id": card_id,
        "viewer_id": viewer_id,
        "rank_score": 10000 + trained_id,
        "rank": 12,
        "speed": 1200, "stamina": 800, "power": 1000, "guts": 400, "wiz": 600,
        "scenario_id": 1,
        "is_locked": 1,
        "create_time": "2026-01-01 00:00:00",
        "succession_trained_chara_id_1": 0,
        "succession_trained_chara_id_2": 0,
        "factor_info_array": [{"factor_id": f, "level": 0} for f in factors],
        "factor_extend_array": list(extends),
        "succession_chara_array": succession,
    }


@pytest.fixture
def app():
    app = create_app()
    app.config["TESTING"] = True
    return app


@pytest.fixture
def client(app):
    return app.test_client()
