"""What the uma you train adds: the whites it is expected to end with.

Measured on the owner's 258 veterans (December 2026):

- the G1s a uma wins are steady from one of its runs to the next (each run
  against the average of the same uma's other runs: correlation 0.63), since
  they follow from its aptitudes;
- G1 wins go with whites on the veteran (0.54 on the newer half of the runs):
  each G1 is a chance of a race white, and the runs that win more also learn
  more skills; about half a white per G1;
- predicting a run's whites from the uma's average G1 wins worked better than
  from its average whites (0.29 against 0.13 on the newer half): whites are
  noisier, G1 wins show what the uma can do.

So a uma's expected whites are the user's average whites plus
``slope * (its G1 wins - the user's average G1 wins)``, where its G1 wins are
an adjusted mean (``(sum + K * mean) / (n + K)``) and ``slope`` comes from
the user's own runs. With a pair, the plan adds how much better the pair's
lineage is than the user's usual one (``child.py``): the expected whites on
the veteran.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .roster import Veteran

OUTLOOK_WEIGHT = 3  # K: runs' worth of pull towards the user's average G1 wins
MAX_SLOPE = 1.5  # whites per G1: a cap against a fit on very few runs


@dataclass
class UmaOutlook:
    chara_id: int
    runs: int
    g1: float  # adjusted mean of distinct G1s won
    whites: float  # expected distinct whites on the veteran


@dataclass
class Outlook:
    runs: int = 0
    mean_whites: float = 0.0
    mean_g1: float = 0.0
    slope: float = 0.0  # whites per G1 won, from the user's runs
    lineage: float = 0.0  # the user's usual lineage whites on the child (child.py)
    umas: dict[int, UmaOutlook] = field(default_factory=dict)

    def whites(self, chara_id: int) -> float:
        """Expected whites with this uma; the user's average if it has no runs."""
        uma = self.umas.get(chara_id)
        return uma.whites if uma else self.mean_whites


def g1_won(v: Veteran, g1_groups: dict[int, int]) -> int:
    """Distinct G1 races won (the same G1 in different years counts once)."""
    return len({g1_groups[w] for w in v.wins if w in g1_groups})


def build_outlook(
    veterans: Iterable[Veteran], g1_groups: dict[int, int], lineage: dict[int, float] | None = None
) -> Outlook:
    """``lineage``: veteran ID -> expected lineage whites on it (``child.py``), for the usual level."""
    runs = [v for v in veterans if v.chara_id]
    if not runs:
        return Outlook()
    wins = {v.id: g1_won(v, g1_groups) for v in runs}
    mean_g1 = sum(wins.values()) / len(runs)
    mean_whites = sum(len(v.main_white) for v in runs) / len(runs)
    var = sum((wins[v.id] - mean_g1) ** 2 for v in runs)
    cov = sum((wins[v.id] - mean_g1) * (len(v.main_white) - mean_whites) for v in runs)
    slope = max(0.0, min(MAX_SLOPE, cov / var)) if var else 0.0
    by_uma: dict[int, list[int]] = {}
    for v in runs:
        by_uma.setdefault(v.chara_id, []).append(wins[v.id])
    umas = {}
    for chara, ws in by_uma.items():
        g1 = (sum(ws) + OUTLOOK_WEIGHT * mean_g1) / (len(ws) + OUTLOOK_WEIGHT)
        umas[chara] = UmaOutlook(chara, len(ws), g1, mean_whites + slope * (g1 - mean_g1))
    known = [x for x in (lineage or {}).values()]
    return Outlook(
        runs=len(runs),
        mean_whites=mean_whites,
        mean_g1=mean_g1,
        slope=slope,
        lineage=sum(known) / len(known) if known else 0.0,
        umas=umas,
    )
