"""Best scenario and deck for the most white sparks, from the user's own runs.

Every veteran in the export records the scenario it was trained in and its
deck (``support_card_list``: six support cards with their limit break). The
outcome measured is the number of distinct whites on the veteran itself, the
same number pairs are ranked by.

Scenarios and decks with few runs are pulled towards the average (an adjusted
mean: ``(sum + K * prior) / (n + K)``), so one lucky run doesn't beat a long
consistent record. Decks are compared within one scenario; the same six cards
in any order are one deck.

The same can be narrowed to the runs of one uma (the trainee). Its expected
whites in a scenario are the user's adjusted average there, plus how that uma
does in general compared with the average (its offset, over all its runs),
plus what its own runs in that scenario add; offset and per-scenario part
are both pulled towards zero. So a uma that is weak everywhere isn't sent to
a scenario it ran once, and its decks and cards are compared with what that
uma is expected to do in the scenario.

Cards are also ranked one by one within a scenario: the runs that used a card,
by the same adjusted mean. Decks repeat little, cards a lot, so this is the
steadier signal; it still shows association, not cause.

With the user's owned cards (UmaDump's ``support_card_data.json``) the decks
shown are the ones they can build: at most ``BORROWABLE`` card missing, since
a career can borrow one card from a friend (and one of the six in a past run
often was a friend's).

This describes what worked in the user's history; it can't know cards the
user owns but never used, nor which card of a deck was a friend's.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import mean

from .roster import Veteran

SCENARIO_WEIGHT = 5  # K for scenarios: runs' worth of pull towards the overall mean
DECK_WEIGHT = 3      # K for decks: pull towards the scenario mean
CARD_WEIGHT = 5      # K for single cards (single-run cards are noisy)
TRAINEE_WEIGHT = 3   # K for one uma's offset and per-scenario part
FEW_RUNS = 5         # fewer runs than this is flagged as little data
BORROWABLE = 1       # cards of a deck that can come from a friend


@dataclass
class Group:
    runs: list[Veteran]
    adjusted: float

    @property
    def whites(self) -> list[int]:
        return [len(v.main_white) for v in self.runs]

    @property
    def average(self) -> float:
        return mean(self.whites)

    @property
    def best_run(self) -> Veteran:
        return max(self.runs, key=lambda v: (len(v.main_white), v.created))

    @property
    def last_used(self) -> str:
        return max(v.created for v in self.runs)


@dataclass
class ScenarioStat(Group):
    scenario_id: int = 0


@dataclass
class DeckStat(Group):
    cards: tuple[int, ...] = ()  # sorted support card IDs
    limit_breaks: dict[int, int] | None = None  # highest limit break seen per card
    missing: tuple[int, ...] = ()  # cards of the deck the user doesn't own (owned cards known)


@dataclass
class CardStat(Group):
    card: int = 0
    limit_break: int = 0  # highest limit break seen
    baseline: float = 0.0  # the scenario average it is compared with


def _adjusted(values: list[int], prior: float, weight: int) -> float:
    return (sum(values) + weight * prior) / (len(values) + weight)


def scenario_ranking(veterans: list[Veteran]) -> list[ScenarioStat]:
    runs = [v for v in veterans if v.scenario_id]
    if not runs:
        return []
    prior = mean(len(v.main_white) for v in runs)
    by_scenario: dict[int, list[Veteran]] = defaultdict(list)
    for v in runs:
        by_scenario[v.scenario_id].append(v)
    stats = [
        ScenarioStat(
            runs=vs,
            adjusted=_adjusted([len(v.main_white) for v in vs], prior, SCENARIO_WEIGHT),
            scenario_id=sid,
        )
        for sid, vs in by_scenario.items()
    ]
    stats.sort(key=lambda s: (s.adjusted, len(s.runs)), reverse=True)
    return stats


def scenario_priors(veterans: list[Veteran]) -> dict[int, float]:
    """The user's adjusted average whites per scenario, all umas together."""
    return {s.scenario_id: s.adjusted for s in scenario_ranking(veterans)}


def trainee_ranking(
    runs: list[Veteran], priors: dict[int, float], weight: int = TRAINEE_WEIGHT
) -> list[ScenarioStat]:
    """Scenarios for one uma's runs: ``prior + offset + own part`` (see the module doc)."""
    runs = [v for v in runs if v.scenario_id in priors]
    if not runs:
        return []
    offset = sum(len(v.main_white) - priors[v.scenario_id] for v in runs) / (len(runs) + weight)
    by_scenario: dict[int, list[Veteran]] = defaultdict(list)
    for v in runs:
        by_scenario[v.scenario_id].append(v)
    stats = []
    for sid, vs in by_scenario.items():
        expected = priors[sid] + offset
        own = sum(len(v.main_white) - expected for v in vs) / (len(vs) + weight)
        stats.append(ScenarioStat(runs=vs, adjusted=expected + own, scenario_id=sid))
    stats.sort(key=lambda s: (s.adjusted, len(s.runs)), reverse=True)
    return stats


def _scenario_runs(veterans: list[Veteran], scenario_id: int) -> list[Veteran]:
    return [v for v in veterans if v.scenario_id == scenario_id and v.deck]


def deck_ranking(
    veterans: list[Veteran],
    scenario_id: int,
    limit: int = 5,
    prior: float | None = None,
    owned: dict[int, int] | None = None,
) -> list[DeckStat]:
    """Decks used in a scenario, pulled towards ``prior`` (default: the mean of these runs).

    With ``owned`` (card -> limit break), only decks missing at most
    ``BORROWABLE`` cards are kept, and each records which cards are missing.
    """
    runs = _scenario_runs(veterans, scenario_id)
    if not runs:
        return []
    if prior is None:
        prior = mean(len(v.main_white) for v in runs)
    by_deck: dict[tuple[int, ...], list[Veteran]] = defaultdict(list)
    for v in runs:
        by_deck[tuple(sorted(card for card, _ in v.deck))].append(v)
    decks = []
    for cards, vs in by_deck.items():
        limit_breaks: dict[int, int] = {}
        for v in vs:
            for card, lb in v.deck:
                limit_breaks[card] = max(lb, limit_breaks.get(card, 0))
        missing = tuple(c for c in cards if owned is not None and c not in owned)
        if len(missing) > BORROWABLE:
            continue
        decks.append(
            DeckStat(
                runs=vs,
                adjusted=_adjusted([len(v.main_white) for v in vs], prior, DECK_WEIGHT),
                cards=cards,
                limit_breaks=limit_breaks,
                missing=missing,
            )
        )
    decks.sort(key=lambda d: (d.adjusted, len(d.runs), d.last_used), reverse=True)
    return decks[:limit]


def card_ranking(
    veterans: list[Veteran], scenario_id: int, limit: int = 8, prior: float | None = None
) -> list[CardStat]:
    """Support cards used in a scenario, each by the runs that had it in the deck."""
    runs = _scenario_runs(veterans, scenario_id)
    if not runs:
        return []
    if prior is None:
        prior = mean(len(v.main_white) for v in runs)
    by_card: dict[int, list[Veteran]] = defaultdict(list)
    limit_breaks: dict[int, int] = {}
    for v in runs:
        for card in {card for card, _ in v.deck}:
            by_card[card].append(v)
        for card, lb in v.deck:
            limit_breaks[card] = max(lb, limit_breaks.get(card, 0))
    cards = [
        CardStat(
            runs=vs,
            adjusted=_adjusted([len(v.main_white) for v in vs], prior, CARD_WEIGHT),
            card=card,
            limit_break=limit_breaks[card],
            baseline=prior,
        )
        for card, vs in by_card.items()
    ]
    cards.sort(key=lambda c: (c.adjusted, len(c.runs)), reverse=True)
    return cards[:limit]


def trainee_summary(veterans: list[Veteran], priors: dict[int, float]) -> dict[int, ScenarioStat]:
    """For each trained uma, its best scenario by ``trainee_ranking``."""
    by_chara: dict[int, list[Veteran]] = defaultdict(list)
    for v in veterans:
        if v.scenario_id in priors:
            by_chara[v.chara_id].append(v)
    return {chara: trainee_ranking(vs, priors)[0] for chara, vs in by_chara.items()}
