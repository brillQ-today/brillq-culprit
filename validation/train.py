"""Learn the weights with which Culprit ranks the turns of a failed run: src/brillq_culprit/assets/ranking.json.

    python validation/train.py            learn, print how well it goes on runs that were left out, write the weights
    python validation/train.py --check    learn again and exit 1 when a weight differs from the file

The model is a conditional logit: every turn of a run gets a weighted sum of its ten features, and the sums of one run
become probabilities that add up to one. The weights are the ones that make the marked turns most probable, with a
ridge that keeps them small. Nothing is drawn by chance, except how the runs are divided for the test, which has a
fixed seed. Only runs of the part "work" are used (see marked.py), and the blind runs are not even opened.

Where people marked a run, the mark is often on the words in which the agent settles on the wrong thing. Where the mark
follows from the benchmark, it is on the wrong change itself, a turn or more later. Both are right, and no ranking can put
both first. The marks of people lead: a run of the other kind counts a tenth.

Two tests show what to expect of other runs. In "folds", the runs on a tenth of the problems are left out in turn.
In "left out", a whole collection is, and with it every other run on one of its problems.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from itertools import pairwise
from pathlib import Path

import numpy as np
from marked import Marked, load, service_runs
from run import HERE, SOURCES, fetch

from brillq_culprit import find
from brillq_culprit.ranking import FLOOR, WEIGHTS, features, turns

RIDGE = 10.0
SHARE = 0.1  # how much a run counts when its mark does not come from people
TARGET = HERE.parent / "src" / "brillq_culprit" / "assets" / "ranking.json"


class Table:
    """The features of every turn of every run, once for everything that may be known about the run."""

    def __init__(self, runs: list[Marked]) -> None:
        sizes, lines = Counter(run.collection for run in runs), []
        self.runs, self.start, self.marked, weight = [], [0], [], []
        for run in runs:
            for known in run.known:
                signals = find(run.trace, **known)
                cut = turns(run.trace, signals)
                places = [steps[0].turn for steps, _ in cut]
                self.runs.append((run, known))
                self.marked.append(self.start[-1] + places.index(run.step) if run.step in places else -1)
                lines += features(run.trace, cut)
                self.start.append(len(lines))
                weight.append((1 if run.by_people else SHARE) / len(run.known) / sizes[run.collection] ** 0.5)  # large collections count more, but not in full
        self.names = list(lines[0])
        self.lines, self.of = np.array([list(line.values()) for line in lines]), np.repeat(np.arange(len(self.runs)), np.diff(self.start))
        people = np.array([run.by_people for run, _ in self.runs])
        self.weight = np.array(weight) * people.sum() / np.array(weight)[people].sum()

    def chances(self, weights: np.ndarray) -> np.ndarray:
        """The probability of every turn inside its run."""
        sums = self.lines @ weights
        top = np.maximum.reduceat(sums, self.start[:-1])
        odds = np.exp(sums - top[self.of])
        return odds / np.add.reduceat(odds, self.start[:-1])[self.of]


def learn(table: Table, use: np.ndarray) -> np.ndarray:
    """The weights from the runs in ``use``, by Newton's method. A run whose mark is on no turn of an agent teaches nothing."""
    use = use & (np.array(table.marked) >= 0)
    rows = use[table.of]
    lines, of = table.lines[rows], table.of[rows]
    count = np.maximum(np.bincount(of, minlength=len(use)), 1)[:, None]
    def inside(values: np.ndarray) -> np.ndarray:  # sums within every run
        out = np.zeros((len(use), lines.shape[1]))
        np.add.at(out, of, values)
        return out
    scale = np.sqrt(((lines - (inside(lines) / count)[of]) ** 2).mean(0))
    scale[scale < 1e-9] = 1.0
    unit, worth = table.lines / scale, np.where(use, table.weight, 0.0)
    marked = np.array(table.marked)[use]
    target = (worth[use, None] * unit[marked]).sum(0)

    def value(weights: np.ndarray) -> float:
        return float((worth[use] * np.log(table.chances(weights / scale)[marked] + 1e-300)).sum() - RIDGE * weights @ weights / 2)

    weights = np.zeros(len(scale))
    for _ in range(50):
        p = table.chances(weights / scale)[rows]
        mean = inside(p[:, None] * unit[rows])
        slope = target - (worth[:, None] * mean).sum(0) - RIDGE * weights
        curve = (unit[rows] * (p * worth[of])[:, None]).T @ unit[rows] - (mean * worth[:, None]).T @ mean + RIDGE * np.eye(len(scale))
        step = np.linalg.solve(curve, slope)
        while value(weights + step) < value(weights) and np.abs(step).max() > 1e-9:
            step = step / 2
        weights = weights + step
        if np.abs(step).max() < 1e-9:
            break
    return np.round(weights / scale, 3)


def held_out(table: Table, parts: np.ndarray) -> np.ndarray:
    """The probability of every turn by weights learned without the part that its run belongs to, and without the problems in it."""
    out, problems = np.zeros(len(table.lines)), np.array([run.problem for run, _ in table.runs])
    for part in np.unique(parts):
        here = parts == part
        rows = here[table.of]
        out[rows] = table.chances(learn(table, ~np.isin(problems, problems[here])))[rows]
    return out


def ranks(table: Table, chances: np.ndarray) -> list[tuple[int, float, float]]:
    """For every run the rank of the marked turn (0: it is on no turn), and how likely the first one and the first
    three were said to be."""
    out = []
    for a, b, marked in zip(table.start, table.start[1:], table.marked):
        said = (1 - FLOOR) * chances[a:b] + FLOOR / (b - a)
        order = np.argsort(-said, kind="stable")
        out.append((1 + int(np.flatnonzero(order == marked - a)[0]) if marked >= 0 else 0, float(said[order[0]]), float(said[order[:3]].sum())))
    return out


def show(table: Table, name: str, found: list[tuple[int, float, float]]) -> None:
    print(f"\n{name:<38}runs  turns  first  first three  mean reciprocal rank")
    rows = [(run.collection, size, *result, run.by_people) for (run, known), size, result in zip(table.runs, np.diff(table.start), found) if not known]
    groups = {collection: [row for row in rows if row[0] == collection] for collection in dict.fromkeys(row[0] for row in rows)}
    groups["all that people marked"] = rows = [row for row in rows if row[-1]]
    for collection, some in groups.items():
        print(f"  {collection:<36}{len(some):>4}  {np.median([r[1] for r in some]):>5.0f}  {np.mean([r[2] == 1 for r in some]):>5.1%}  {np.mean([1 <= r[2] <= 3 for r in some]):>11.1%}"
              f"  {np.mean([1 / r[2] if r[2] else 0 for r in some]):>20.3f}")
    for what, said, right, cuts in (("first", 3, 1, (0, 0.25, 0.5, 1.01)), ("first three", 4, 3, (0, 0.5, 0.75, 1.01))):
        cells = []
        for low, high in ((0, 1.01), *pairwise(cuts)):
            some = [r for r in rows if low <= r[said] < high]
            cells.append(f"{np.mean([r[said] for r in some]):.0%} said, {np.mean([1 <= r[2] <= right for r in some]):.0%} true (n = {len(some)})")
        print(f"  {what}: {'; '.join(cells)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Learn the weights of the ranking from runs marked by other people.")
    parser.add_argument("--check", action="store_true", help="compare with the weights of the library instead of writing them")
    parser.add_argument("--cache", type=Path, default=HERE / ".cache", help="folder for the downloaded data")
    args = parser.parse_args()
    runs = load(*(fetch(key, args.cache) for key in ("whowhen", "agentrx", "trajdebug")), "work")
    runs += [run for key in ("taubench_shop", "tau2bench_shop") for run, _, _ in service_runs(fetch(key, args.cache)) if run.step >= 0]
    table = Table(runs)
    for seed in range(3):
        tenth = {run.problem: int(hashlib.sha256(f"{seed}:{run.problem}".encode()).hexdigest(), 16) % 10 for run in runs}
        show(table, f"folds, seed {seed}", ranks(table, held_out(table, np.array([tenth[run.problem] for run, _ in table.runs]))))
    show(table, "left out", ranks(table, held_out(table, np.array([run.collection for run, _ in table.runs]))))
    weights = dict(zip(table.names, map(float, learn(table, np.ones(len(table.runs), dtype=bool)))))
    print("\n" + "\n".join(f"  {value:>7.3f}  {name}" for name, value in weights.items()))
    if args.check:
        same = weights.keys() == WEIGHTS.keys() and all(abs(weights[name] - WEIGHTS[name]) < 0.002 for name in weights)
        print("The weights are those of the library." if same else "The weights differ from those of the library.")
        return int(not same)
    key = {"Who&When": "whowhen", "TrajErrBench": "trajdebug", "tau-bench": "taubench_shop", "tau2-bench": "tau2bench_shop"}
    sources = {name: SOURCES[key[name.split(",")[0]]] for name in dict.fromkeys(run.collection for run in runs)}
    text = {"about": "The weights of the features in ranking.py, learned by validation/train.py.",
            "learned_from": {name: f"{sum(run.collection == name for run in runs)} runs of {source['url']} at {source['commit'][:12]}" for name, source in sources.items()},
            "weights": weights}
    TARGET.write_text(json.dumps(text, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
