"""Server messages in the page's language (umatool/i18n.py)."""

from umatool.i18n import MESSAGES, pick_lang, translate
from umatool.roster import RosterError


def test_pick_lang():
    assert pick_lang("it") == "it" and pick_lang("it-IT") == "it"
    assert pick_lang(None) == "en" and pick_lang("fr") == "en" and pick_lang("") == "en"


def test_translate_with_params():
    e = RosterError("Too many cards ({n}); at most {max}.", n=900, max=800)
    assert str(e) == "Too many cards (900); at most 800."
    assert e.message("it") == "Troppe carte (900); al massimo 800."
    assert translate("Not in the catalog.", lang="it") == "Not in the catalog."


def test_catalog_params_match():
    import re

    for template, text in MESSAGES["it"].items():
        assert sorted(re.findall(r"\{\w+\}", template)) == sorted(re.findall(r"\{\w+\}", text)), template


def test_error_in_the_page_language(client):
    en = client.post("/api/pairs/local", data="x", content_type="application/json")
    it = client.post("/api/pairs/local", data="x", content_type="application/json", headers={"X-Lang": "it"})
    assert en.status_code == it.status_code == 400
    assert en.get_json()["error"] == "Expected a JSON body."
    assert it.get_json()["error"] == "La richiesta deve contenere un JSON."


def test_page_loads_the_translations(client):
    page = client.get("/").get_data(as_text=True)
    assert "i18n.js" in page and 'id="lang"' in page and 'data-i18n="tab.plan"' in page
