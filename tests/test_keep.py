"""Which veterans to keep (umatool/keep.py) and the keep field of the roster view."""

from umatool.affinity import Affinity
from umatool.keep import (
    BEST_CHARA,
    BEST_RANK,
    BEST_SPARK,
    LOCKED,
    TOP_VALUE,
    keep_report,
    parent_value,
)

from .test_api import upload
from .test_plan import CHARS, N, _vet, toy
from .test_roster_and_scoring import sample_export

FLAT = Affinity(CHARS, [0] * N * N, [0] * N ** 3)


def _whites(n, start=0):
    return [2000001 + 100 * (start + i) for i in range(n)]  # 1★ skill whites


def test_parent_value_is_the_whites_passed_alone():
    v = _vet(1, 1001, [2000001])
    value, trainee = parent_value(v, FLAT, [1001, 1002])
    assert abs(value - (1 - 0.97 ** 2)) < 1e-9  # 3% at each of the two events
    assert trainee == 1002  # never its own character
    assert parent_value(v, FLAT, [1001]) == (0.0, None)


def test_parent_value_counts_the_grandparents_and_takes_the_best_trainee():
    v = _vet(1, 1001, [2000001], parents=(1002, 1003))
    v.parents[0].factors = [2000101]
    alone, _ = parent_value(_vet(2, 1001, [2000001]), FLAT, [1004])
    with_parents, _ = parent_value(v, FLAT, [1004])
    assert with_parents > alone
    _, trainee = parent_value(v, toy(), [1002, 1003, 1004])
    best = max((1002, 1003, 1004), key=lambda t: parent_value(v, toy(), [t])[0])
    assert trainee == best


def test_keep_report_reasons():
    roster = [_vet(i, 1001, _whites(i)) for i in range(1, 9)]  # values grow with i
    roster.append(_vet(20, 1002, _whites(1, 50)))  # the only 1002
    weak_locked = _vet(21, 1001, [])
    weak_locked.locked = True
    roster.append(weak_locked)
    blue = _vet(22, 1001, [103, *_whites(1, 60)])  # the only blue spark
    roster.append(blue)
    racer = _vet(23, 1001, [])  # a weak parent, but the best runner of its character
    racer.rank_score = 25000
    roster.append(racer)
    report = keep_report(roster, FLAT)

    assert report[8].reasons == [TOP_VALUE, BEST_CHARA]
    assert report[7].reasons == [TOP_VALUE] and report[7].better_same == 1
    assert report[6].reasons == [TOP_VALUE]  # ceil(12 * 0.2) = 3 places
    assert report[20].reasons == [BEST_CHARA, BEST_RANK]  # the only 1002
    assert report[23].reasons == [BEST_RANK]
    assert report[21].reasons == [LOCKED]
    assert report[22].reasons == [BEST_SPARK] and report[22].best_sparks == [(103, 1)]
    assert not report[1].keep and report[1].better_same > 0
    assert report[8].place == 1 and sorted(i.place for i in report.values()) == list(range(1, 13))
    # 2005001 (start 50) is only on veteran 20; the whites of 1..8 repeat.
    assert report[20].unique == [2005001] and report[1].unique == []


def test_roster_view_says_whether_to_keep(client):
    res = upload(client, sample_export())
    vets = res.get_json()["veterans"]
    assert all({"keep", "reasons", "value", "place", "better_same", "unique"} <= set(v["keep"]) for v in vets)
    roster = res.get_json()["roster"]
    view = client.post("/api/roster/view", json={"roster": roster}).get_json()["veterans"]
    assert [v["keep"] for v in view] == [v["keep"] for v in vets]
