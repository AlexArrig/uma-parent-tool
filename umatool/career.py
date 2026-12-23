"""Best scenario and deck for the most white sparks, from the user's own runs.

Every veteran in the export records the scenario it was trained in and its
deck (``support_card_list``: six support cards with their limit break). The
outcome measured is the number of distinct whites on the veteran itself, the
same number pairs are ranked by.

Scenarios and decks with few runs are pulled towards the average (an adjusted
mean: ``(sum + K * prior) / (n + K)``), so one lucky run doesn't beat a long
consistent record. Decks are compared within one scenario; the same six cards
in any order are one deck.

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
FEW_RUNS = 5         # fewer runs than this is flagged as little data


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


def deck_ranking(veterans: list[Veteran], scenario_id: int, limit: int = 5) -> list[DeckStat]:
    runs = [v for v in veterans if v.scenario_id == scenario_id and v.deck]
    if not runs:
        return []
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
        decks.append(
            DeckStat(
                runs=vs,
                adjusted=_adjusted([len(v.main_white) for v in vs], prior, DECK_WEIGHT),
                cards=cards,
                limit_breaks=limit_breaks,
            )
        )
    decks.sort(key=lambda d: (d.adjusted, len(d.runs), d.last_used), reverse=True)
    return decks[:limit]
