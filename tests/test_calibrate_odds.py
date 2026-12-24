"""scripts/calibrate_odds.py on a synthetic UmaLadder Companion run (no personal data)."""

import importlib.util
import sys
from pathlib import Path

from umatool.affinity import Affinity

from .test_plan import CHARS, N

_spec = importlib.util.spec_from_file_location(
    "calibrate_odds", Path(__file__).resolve().parent.parent / "scripts" / "calibrate_odds.py"
)
cal = importlib.util.module_from_spec(_spec)
sys.modules["calibrate_odds"] = cal  # dataclasses look the module up
_spec.loader.exec_module(cal)
K = cal.K


def _factors(ids):
    return [{f"<FactorId>{K}": i, f"<FactorLv>{K}": 0} for i in ids]


def _parent(pid, card, factors, wins, grand):
    return {
        "_id": pid,
        "_cardId": card,
        "_winSaddleIdArray": wins,
        f"<FactorDataArray>{K}": _factors(factors),
        f"<SuccessionCharaList>{K}": {
            "_items": [
                {"_positionId": pos, f"<CardId>{K}": c, "_winSaddleIdArray": w, f"<FactorDataArray>{K}": _factors(f)}
                for pos, c, f, w in grand
            ] + [None],
        },
    }


def companion_run():
    return {
        "capture_meta": {"tool": "companion", "version": "0.8.3"},
        "SingleModeChara": [{"card_id": 100401, "succession_trained_chara_id_1": 7, "succession_trained_chara_id_2": 8}],
        # Listed in the other order: the run's succession IDs decide who is parent 1.
        "Parents": [
            _parent(8, 100201, [2000201, 2000101], [], [(10, 100101, [2000301], [])]),
            _parent(7, 100101, [2000101, 302], [12], [(10, 100301, [1000101], [12]), (20, 100201, [], []), (11, 100401, [2009991], [])]),
        ],
        "SuccessionFactorGainInfo": [
            {f"<Year>{K}": 1, f"<GainFactorInfoArray>{K}": [{f"<FactorId>{K}": 302}]},
            # Both parents have 2000101: it procced from both.
            {f"<Year>{K}": 2, f"<GainFactorInfoArray>{K}": [{f"<FactorId>{K}": 2000101}, {f"<FactorId>{K}": 2000101}, {f"<FactorId>{K}": 1000101}]},
            {f"<Year>{K}": 3, f"<GainFactorInfoArray>{K}": [{f"<FactorId>{K}": 2000301}, {f"<FactorId>{K}": 2005551}]},
        ],
    }


def test_load_run_reads_parents_in_succession_order_and_their_parents():
    run = cal.load_run("r", companion_run())
    assert run.trainee == 1004
    one, two = run.parents
    assert (one.chara_id, two.chara_id) == (1001, 1002)
    assert one.factors == [2000101, 302] and one.wins == [12]
    # Only positions 10 and 20 are its parents; 11 is a grandparent's parent.
    assert [p.chara_id for p in one.parents] == [1003, 1002]
    assert one.parents[0].wins == [12]
    assert sorted(run.events) == [1, 2, 3]


def test_load_run_skips_files_without_two_parents():
    raw = companion_run()
    raw["Parents"] = raw["Parents"][:1]
    assert cal.load_run("r", raw) is None


def test_observations_assign_each_gained_spark_to_one_source():
    run = cal.load_run("r", companion_run())
    flat = Affinity(CHARS, [0] * N * N, [0] * N ** 3)
    srcs = cal.sources(run, flat)
    assert [(role, f) for role, _, f in srcs] == [
        ("parent", [2000101, 302]), ("grandparent", [1000101]), ("grandparent", []),
        ("parent", [2000201, 2000101]), ("grandparent", [2000301]),
    ]
    obs, unmatched = cal.observations(run, srcs)
    assert unmatched == 1  # 2005551 is on no source
    hits = {(o.year, o.role, o.factor_id) for o in obs if o.hit}
    assert hits == {(1, "parent", 302), (2, "parent", 2000101), (2, "grandparent", 1000101), (3, "grandparent", 2000301)}
    assert sum(o.hit for o in obs if o.year == 2 and o.factor_id == 2000101) == 2
    skill = next(o for o in obs if o.factor_id == 2000101)
    assert skill.type == 3 and abs(skill.chance - 0.03) < 1e-9  # 1★ skill, no affinity
    expected, got = cal.run_whites(run, srcs)
    assert got == 4  # 200010, 100010, 200030, 200555
    assert 0 < expected < 4


def test_main_reports_on_a_folder(tmp_path, capsys):
    import json

    (tmp_path / "run.json").write_text(json.dumps(companion_run()))
    assert cal.main(["calibrate_odds.py", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "1 runs (0 skipped)" in out and "Distinct whites per run" in out
    assert cal.main(["calibrate_odds.py", str(tmp_path / "empty")]) == 1
