"""Server messages in the user's language.

Errors are raised with an English template and its params (``RosterError(
"Too many cards ({n}); at most {max}.", n=..., max=...)``); the handlers
translate them into the language the page sends in the ``X-Lang`` header.
Game names (sparks, characters, cards) are never translated. A template
missing here is sent in English.
"""

from __future__ import annotations

from typing import Mapping

LANGS = ("en", "it")
DEFAULT = "en"

MESSAGES: dict[str, dict[str, str]] = {
    "it": {
        # roster.py
        "No veterans found in the file.": "Nessun veterano trovato nel file.",
        "Too many veterans ({n}); the limit is {max}.": "Troppi veterani ({n}); il limite è {max}.",
        "The roster must be a list.": "L'elenco dei veterani non è valido.",
        "Malformed roster entry.": "I dati di un veterano non sono validi.",
        "Malformed parent entry.": "I dati di un genitore non sono validi.",
        "Unrecognized file: expected the veteran list exported by UmaDump (trained_chara_data.json).":
            "File non riconosciuto: serve l'elenco dei veterani esportato da UmaDump (trained_chara_data.json).",
        # collection.py
        "This is not a support_card_data.json file (expected a list of cards).":
            "Questo non è un file support_card_data.json (serve un elenco di carte).",
        "Too many cards ({n}); at most {max}.": "Troppe carte ({n}); al massimo {max}.",
        "This is the veteran list: load it above. Here goes support_card_data.json.":
            "Questo è l'elenco dei veterani: caricalo sopra. Qui va support_card_data.json.",
        "No support cards found in this file.": "Nessuna carta supporto trovata in questo file.",
        "Malformed list of owned support cards.": "Elenco delle carte supporto possedute non valido.",
        # routes.py
        "At most {n} spark requirements.": "Al massimo {n} spark richiesti.",
        "Malformed spark requirement.": "Spark richiesto non valido.",
        "Requirements can only be blue or pink sparks.": "Si possono richiedere solo spark blu o rosa.",
        "Unknown requirement scope.": "Non è chiaro dove contare le stelle dello spark richiesto.",
        "The wishlist must be a list of at most {n} sparks.": "La wishlist può contenere al massimo {n} skill bianche.",
        "The wishlist can only hold white sparks.": "La wishlist può contenere solo skill bianche.",
        "Choose a trained_chara_data.json file first.": "Scegli prima un file trained_chara_data.json.",
        "Choose a support_card_data.json file first.": "Scegli prima un file support_card_data.json.",
        "The file is not valid JSON.": "Il file non è un JSON valido.",
        "No veterans match the current filter.": "Nessun veterano passa il filtro attuale.",
        "Unknown trainee.": "Uma da allenare sconosciuta.",
        "Unknown ranking.": "Criterio di classifica sconosciuto.",
        "Add some sparks to the wishlist first.": "Aggiungi prima qualche skill bianca alla wishlist.",
        "Expected a JSON body.": "La richiesta deve contenere un JSON.",
        "Unknown blue stat: {stat}.": "Statistica dello spark blu sconosciuta: {stat}.",
        "The file is too large.": "Il file è troppo grande.",
        # umamoe.py
        "An uma.moe API key is required for rental search.": "Per cercare le uma degli amici serve una chiave API di uma.moe.",
        "Could not reach uma.moe: {error}.": "Impossibile raggiungere uma.moe: {error}.",
        "uma.moe refused the request: check your API key.": "uma.moe ha rifiutato la richiesta: controlla la tua chiave API.",
        "uma.moe rate limit reached: wait a bit and retry.": "Limite di richieste di uma.moe raggiunto: aspetta un po' e riprova.",
        "uma.moe answered with HTTP {code}.": "uma.moe ha risposto con HTTP {code}.",
        "uma.moe sent a response that is not JSON.": "uma.moe ha inviato una risposta che non è JSON.",
        "Unexpected response format from uma.moe.": "uma.moe ha risposto in un formato inatteso.",
        "The saved rentals can't be used.": "Le uma degli amici salvate non si possono usare.",
    },
}


def pick_lang(value: str | None) -> str:
    """The language from the X-Lang header (``it``, ``it-IT``...), English otherwise."""
    code = (value or "").strip().lower()[:2]
    return code if code in LANGS else DEFAULT


def translate(template: str, params: Mapping[str, object] | None = None, lang: str = DEFAULT) -> str:
    text = MESSAGES.get(lang, {}).get(template, template)
    return text.format(**params) if params else text


class Translatable(Exception):
    """An error whose message is a template: ``str(e)`` is the English text."""

    def __init__(self, template: str, **params: object):
        self.template = template
        self.params = params
        super().__init__(template.format(**params) if params else template)

    def message(self, lang: str) -> str:
        return translate(self.template, self.params, lang)
