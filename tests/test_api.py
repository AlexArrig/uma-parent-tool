import io
import json

from umatool import umamoe
from umatool.scoring import Rental

from .conftest import RIGHT_HANDED_1, make_export_veteran
from .test_roster_and_scoring import api_item, sample_export


def upload(client, payload, name="trained_chara_data.json"):
    data = {"file": (io.BytesIO(json.dumps(payload).encode()), name)}
    return client.post("/api/roster/parse", data=data, content_type="multipart/form-data")


def test_index_renders(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"Uma Parent Tool" in res.data


def test_parse_and_view(client):
    res = upload(client, sample_export())
    assert res.status_code == 200
    body = res.get_json()
    assert len(body["roster"]) == 3
    v1 = body["veterans"][0]
    assert v1["name"] == "Special Week"
    assert v1["white_count"] == 4 and v1["main_white_count"] == 2
    assert {s["kind"] for s in v1["sparks"]["green"]} == {"green"}

    res = client.post("/api/roster/view", json={"roster": body["roster"]})
    assert res.status_code == 200
    assert res.get_json()["veterans"][0]["white_count"] == 4


def test_parse_errors(client):
    res = client.post(
        "/api/roster/parse",
        data={"file": (io.BytesIO(b"not json"), "x.json")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 400 and "JSON" in res.get_json()["error"]
    assert client.post("/api/roster/view", json={"roster": "nope"}).status_code == 400
    assert client.post("/api/pairs/local", data="x").status_code == 400


def test_local_pairs_endpoint(client):
    roster = upload(client, sample_export()).get_json()["roster"]
    res = client.post("/api/pairs/local", json={"roster": roster})
    body = res.get_json()
    assert res.status_code == 200
    assert body["pairs_considered"] == 2
    assert body["pairs"][0]["white_count"] == 3
    assert client.post("/api/pairs/local", json={"roster": roster, "blue_stat": "Wisdom"}).status_code == 400


def test_rental_endpoint_needs_key(client):
    roster = upload(client, sample_export()).get_json()["roster"]
    res = client.post("/api/pairs/rental", json={"roster": roster})
    assert res.status_code == 400


def test_rental_endpoint(client, monkeypatch):
    roster = upload(client, sample_export()).get_json()["roster"]
    seen = {}

    def fake_search(api_key, **kwargs):
        seen["key"] = api_key
        seen.update(kwargs)
        return [api_item("B", 100701, [RIGHT_HANDED_1, 2000901], [RIGHT_HANDED_1])]

    monkeypatch.setattr(umamoe, "search_inheritance", fake_search)
    res = client.post(
        "/api/pairs/rental",
        json={"roster": roster, "pages": 3, "min_main_white_count": 20},
        headers={"X-Uma-Api-Key": "k"},
    )
    body = res.get_json()
    assert res.status_code == 200, body
    assert seen["key"] == "k" and seen["pages"] == 3 and seen["sort_by"] == "main_white_count"
    assert seen["min_main_white_count"] == 20 and "min_white_count" not in seen
    top = body["results"][0]
    assert top["b"]["name"] and top["b"]["trainer_name"] == "TB"
    # Rental main RH + my best veteran's own whites (RH + Feb. S): 2 distinct.
    assert top["white_count"] == 2 and top["shared"] == 1
    assert len(top["whites"]) == 2
    assert body["rentals_cached"] is False and body["rentals_cache"]["search"]["pages"] == 3


def test_rental_round_trips_through_to_item():
    r = Rental.from_api(api_item("B", 100701, [RIGHT_HANDED_1, 2000901], [RIGHT_HANDED_1]))
    back = Rental.from_api(r.to_item())
    assert back.white == r.white and back.main_white == r.main_white
    assert (back.account_id, back.card_id, back.main_wins) == (r.account_id, r.card_id, r.main_wins)
    consistent = Rental.from_api(api_item("C", 100701, [RIGHT_HANDED_1], [RIGHT_HANDED_1]))
    assert "white_sparks" not in consistent.to_item()["inheritance"]
    assert Rental.from_api(consistent.to_item()).white == consistent.white


def test_rentals_of_the_same_search_are_reused(client, monkeypatch):
    roster = upload(client, sample_export()).get_json()["roster"]
    calls = []

    def fake_search(api_key, **kwargs):
        calls.append(kwargs)
        return [api_item("B", 100701, [RIGHT_HANDED_1, 2000901], [RIGHT_HANDED_1])]

    monkeypatch.setattr(umamoe, "search_inheritance", fake_search)
    key = {"X-Uma-Api-Key": "k"}
    first = client.post("/api/pairs/rental", json={"roster": roster, "pages": 2}, headers=key).get_json()
    cache = first["rentals_cache"]
    again = client.post(
        "/api/pairs/rental", json={"roster": roster, "pages": 2, "rentals_cache": cache}, headers=key
    ).get_json()
    assert len(calls) == 1 and again["rentals_cached"] is True and "rentals_cache" not in again
    assert again["results"] == first["results"]
    # The Best plan with the same search (no trainee) uses them too.
    plan = client.post("/api/plan", json={"roster": roster, "pages": 2, "rentals_cache": cache}, headers=key)
    assert plan.status_code == 200 and plan.get_json()["rentals_cached"] is True and len(calls) == 1
    # Another search asks uma.moe again.
    other = client.post(
        "/api/pairs/rental", json={"roster": roster, "pages": 3, "rentals_cache": cache}, headers=key
    ).get_json()
    assert len(calls) == 2 and other["rentals_cached"] is False
    # Saved rentals that aren't a list are refused.
    bad = dict(cache, items="nope")
    res = client.post("/api/pairs/rental", json={"roster": roster, "pages": 2, "rentals_cache": bad}, headers=key)
    assert res.status_code == 400


def test_umamoe_error_is_reported(client, monkeypatch):
    roster = upload(client, sample_export()).get_json()["roster"]

    def failing(api_key, **kwargs):
        raise umamoe.UmaMoeError("uma.moe refused the request: check your API key.", 401)

    monkeypatch.setattr(umamoe, "search_inheritance", failing)
    res = client.post("/api/pairs/rental", json={"roster": roster}, headers={"X-Uma-Api-Key": "bad"})
    assert res.status_code == 401
    assert "API key" in res.get_json()["error"]


class FakeResponse:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((params, headers))
        return self.responses.pop(0)


def test_search_inheritance_paginates_and_sends_key_in_header():
    full = {"items": [{"inheritance": {"main_parent_id": 1}}] * umamoe.PAGE_SIZE, "total_pages": 9}
    last = {"items": [{"inheritance": {"main_parent_id": 2}}], "total_pages": 9}
    session = FakeSession([FakeResponse(200, full), FakeResponse(200, last)])
    items = umamoe.search_inheritance("secret", pages=5, session=session)
    assert len(items) == umamoe.PAGE_SIZE + 1
    assert len(session.calls) == 2
    params, headers = session.calls[0]
    assert headers["X-API-Key"] == "secret"
    assert "api_key" not in params
    assert params["search_type"] == "inheritance" and params["sort_by"] == "white_count"


def test_search_inheritance_maps_auth_errors():
    session = FakeSession([FakeResponse(403, {"error": "browser_proof_required"})])
    try:
        umamoe.search_inheritance("k", session=session)
    except umamoe.UmaMoeError as e:
        assert e.status == 401
    else:
        raise AssertionError("expected UmaMoeError")


def test_gzipped_upload_and_body_give_the_same_answers(client):
    import gzip

    plain = upload(client, sample_export()).get_json()
    packed = gzip.compress(json.dumps(sample_export()).encode())
    res = client.post(
        "/api/roster/parse",
        data={"file": (io.BytesIO(packed), "trained_chara_data.json")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 200 and res.get_json() == plain

    view = client.post("/api/roster/view", json={"roster": plain["roster"]}).get_json()
    res = client.post(
        "/api/roster/view",
        data=gzip.compress(json.dumps({"roster": plain["roster"]}).encode()),
        headers={"Content-Type": "application/json", "Content-Encoding": "gzip"},
    )
    assert res.status_code == 200 and res.get_json() == view


def test_gzip_that_unpacks_too_large_or_broken_is_refused(app, client):
    import gzip

    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
    bomb = gzip.compress(b"[" + b" " * (2 * 1024 * 1024) + b"]")
    assert len(bomb) < 64 * 1024
    res = client.post(
        "/api/roster/parse", data={"file": (io.BytesIO(bomb), "x.json")}, content_type="multipart/form-data"
    )
    assert res.status_code == 413
    res = client.post(
        "/api/roster/view", data=bomb, headers={"Content-Type": "application/json", "Content-Encoding": "gzip"}
    )
    assert res.status_code == 413
    res = client.post(
        "/api/roster/view",
        data=b"\x1f\x8bnot gzip",
        headers={"Content-Type": "application/json", "Content-Encoding": "gzip"},
    )
    assert res.status_code == 400
    res = client.post(
        "/api/roster/parse",
        data={"file": (io.BytesIO(b"\x1f\x8bnot gzip"), "x.json")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 400
