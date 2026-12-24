"""Check the tool's inheritance odds against your own Independent Training runs.

UmaLadder Companion saves one JSON per IT run. Each file holds the trainee, its
two parents (sparks and G1 wins), the parents' own parents (positions 10 and
20) and the sparks gained at each inspiration event (Year 1, 2 and 3). Copy the
files into ``it_runs/`` in the project root (git-ignored: it's personal data)
and run:

    .venv/bin/python scripts/calibrate_odds.py [runs folder]

For every spark of the six sources (two parents, four grandparents) at every
event, the tool's chance ``base * (1 + affinity/100)`` is compared with what
happened: a gained spark is one source's spark that procced (the same spark
from two sources shows up twice). The tables print observed / expected procs,
then the tool's expected distinct whites per run (``odds.py``) against the
distinct whites the run really got.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from umatool.affinity import Affinity, Uma  # noqa: E402
from umatool.odds import INHERITANCE_EVENTS, odds_from_chances, spark_probability, white_chances, white_type  # noqa: E402
from umatool.sparks import BLUE, GREEN, PINK, WHITE, spark_kind, spark_stars  # noqa: E402

K = "k__BackingField"  # suffix of the game's auto-property names in Companion files
TYPE_NAMES = {0: "blue", 1: "pink", 5: "unique", 2: "race", 3: "skill", 4: "scenario"}
WHITE_TYPES = (2, 3, 4)


@dataclass
class Lineage:
    """One parent: its character, sparks, G1 wins, and the same for its parents."""

    chara_id: int
    factors: list[int]
    wins: list[int]
    parents: list["Lineage"] = field(default_factory=list)

    def uma(self) -> Uma:
        return Uma(
            self.chara_id,
            wins=self.wins,
            parents=[p.chara_id for p in self.parents],
            parent_wins=[p.wins for p in self.parents],
        )


@dataclass
class Run:
    name: str
    trainee: int
    parents: list[Lineage]
    events: dict[int, list[int]]  # year -> gained factor IDs


@dataclass
class Obs:
    """One source's spark at one event."""

    run: str
    year: int
    role: str  # "parent" or "grandparent"
    affinity: int
    factor_id: int
    hit: bool

    @property
    def type(self) -> int:
        return spark_type(self.factor_id)

    @property
    def chance(self) -> float:
        return spark_probability(self.type, spark_stars(self.factor_id), self.affinity)


def spark_type(factor_id: int) -> int:
    kind = spark_kind(factor_id)
    if kind == WHITE:
        return white_type(factor_id)
    return {BLUE: 0, PINK: 1, GREEN: 5}.get(kind, 3)


def _factors(node: dict) -> list[int]:
    return [f[f"<FactorId>{K}"] for f in node.get(f"<FactorDataArray>{K}") or [] if f]


def _lineage(parent: dict) -> Lineage:
    items = (parent.get(f"<SuccessionCharaList>{K}") or {}).get("_items") or []
    by_pos = {it["_positionId"]: it for it in items if it}
    return Lineage(
        parent["_cardId"] // 100,
        _factors(parent),
        list(parent.get("_winSaddleIdArray") or []),
        [
            Lineage(it[f"<CardId>{K}"] // 100, _factors(it), list(it.get("_winSaddleIdArray") or []))
            for pos in (10, 20)
            if (it := by_pos.get(pos))
        ],
    )


def load_run(name: str, raw: dict) -> Run | None:
    """A Companion IT run, or None if it lacks the two parents or the events."""
    chara = (raw.get("SingleModeChara") or [None])[0]
    parents = raw.get("Parents") or []
    if not chara or len(parents) != 2 or not raw.get("SuccessionFactorGainInfo"):
        return None
    by_id = {p.get("_id"): p for p in parents}
    order = [chara.get("succession_trained_chara_id_1"), chara.get("succession_trained_chara_id_2")]
    if all(i in by_id for i in order):
        parents = [by_id[i] for i in order]
    events = {
        e[f"<Year>{K}"]: [f[f"<FactorId>{K}"] for f in e.get(f"<GainFactorInfoArray>{K}") or [] if f]
        for e in raw["SuccessionFactorGainInfo"]
    }
    return Run(name, chara["card_id"] // 100, [_lineage(p) for p in parents], events)


def sources(run: Run, affinity: Affinity) -> list[tuple[str, int, list[int]]]:
    """``(role, affinity, factor IDs)`` for the two parents and their parents, as the planner sees them."""
    one, two = run.parents
    a = affinity.score(run.trainee, one.uma(), two.uma())
    out = []
    for parent, main, grand in ((one, a.source_one, a.grand_one), (two, a.source_two, a.grand_two)):
        out.append(("parent", main, parent.factors))
        out += [("grandparent", g, p.factors) for p, g in zip(parent.parents, grand)]
    return out


def observations(run: Run, srcs: list[tuple[str, int, list[int]]]) -> tuple[list[Obs], int]:
    """Every source spark at every event, and how many gained sparks matched no source."""
    obs, unmatched = [], 0
    offered = Counter(fid for _, _, factors in srcs for fid in factors)
    for year, gained in sorted(run.events.items()):
        left = Counter(gained)
        unmatched += sum(max(0, n - offered[fid]) for fid, n in left.items())
        for role, aff, factors in srcs:
            for fid in factors:
                hit = left[fid] > 0  # identical sparks of two sources are interchangeable
                left[fid] -= hit
                obs.append(Obs(run.name, year, role, aff, fid, hit))
    return obs, unmatched


def run_whites(run: Run, srcs: list[tuple[str, int, list[int]]]) -> tuple[float, int]:
    """The tool's expected distinct whites for this run, and the distinct whites it got."""
    odds = odds_from_chances([(white_chances(tuple(f)), a) for _, a, f in srcs], INHERITANCE_EVENTS)
    got = {fid // 10 for gained in run.events.values() for fid in gained if spark_kind(fid) == WHITE}
    return sum(odds.values()), len(got)


def table(obs: Iterable[Obs], key: Callable[[Obs], object], title: str) -> str:
    groups: dict[object, list[float]] = defaultdict(lambda: [0, 0, 0.0])
    for o in obs:
        g = groups[key(o)]
        g[0] += 1
        g[1] += o.hit
        g[2] += o.chance
    lines = [f"\n{title}", f"{'group':<28}{'n':>8}{'seen':>7}{'expected':>10}{'ratio':>8}   95% CI"]
    for k in sorted(groups, key=str):
        n, seen, exp = groups[k]
        if not exp:
            continue
        half = 1.96 * math.sqrt(max(seen, 1))
        lo, hi = max(0.0, seen - half) / exp, (seen + half) / exp
        lines.append(f"{str(k):<28}{n:>8}{seen:>7}{exp:>10.1f}{seen / exp:>8.2f}   {lo:.2f}-{hi:.2f}")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    folder = Path(argv[1]) if len(argv) > 1 else ROOT / "it_runs"
    files = sorted(folder.glob("*.json"))
    if not files:
        print(f"No run files in {folder}.")
        return 1
    affinity = Affinity.load(str(ROOT / "data"))
    obs: list[Obs] = []
    per_run: list[tuple[float, int]] = []
    unmatched = skipped = 0
    for path in files:
        run = load_run(path.name, json.loads(path.read_text(encoding="utf-8")))
        if run is None:
            skipped += 1
            continue
        srcs = sources(run, affinity)
        o, u = observations(run, srcs)
        obs += o
        unmatched += u
        per_run.append(run_whites(run, srcs))
    print(f"{len(per_run)} runs ({skipped} skipped); gained sparks that match no source: {unmatched}")
    name = lambda o: TYPE_NAMES[o.type]  # noqa: E731
    print(table(obs, lambda o: (name(o), o.year), "Every spark kind, by event (year)"))
    whites = [o for o in obs if o.type in WHITE_TYPES and o.year > 1]
    print(table(whites, name, "Whites, events after Year 1, by kind"))
    print(table(whites, lambda o: (name(o), spark_stars(o.factor_id)), "Whites by stars"))
    print(table(whites, lambda o: (o.role, name(o)), "Whites by source"))
    print(table(whites, lambda o: (o.role, f"affinity {o.affinity // 25 * 25}+"), "Whites by source and affinity"))
    if per_run:
        exp = sum(e for e, _ in per_run) / len(per_run)
        got = sum(g for _, g in per_run) / len(per_run)
        print(f"\nDistinct whites per run: the tool expects {exp:.2f}, the runs got {got:.2f}")
        bins: dict[int, list[float]] = defaultdict(lambda: [0, 0.0, 0.0])
        for e, g in per_run:
            b = bins[int(e // 2 * 2)]
            b[0] += 1
            b[1] += e
            b[2] += g
        for k in sorted(bins):
            n, e, g = bins[k]
            print(f"  expected {k}-{k + 2}: {n:>4} runs, expected {e / n:.2f}, got {g / n:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
