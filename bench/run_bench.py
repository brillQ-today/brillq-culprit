"""Evaluate brillQ Culprit without a language model on the Who&When benchmark.

Usage: python bench/run_bench.py "PATH/TO/Agents_Failure_Attribution/Who&When" [--split dev|test|all]

The cases are split in two halves by a hash of their id. The rules were written and the weights were learned on
the "dev" half only; the "test" half is the held-out result."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from brillq_culprit.attribute import attribute
from brillq_culprit.whowhen import evaluate, load, random_baseline


def wilson(hits: float, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = hits / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--split", choices=["dev", "test", "all"], default="test")
    parser.add_argument("--out", default=str(Path(__file__).with_name("results.json")))
    args = parser.parse_args()
    cases = load(args.folder)
    if args.split != "all":
        cases = [c for c in cases if c.split == args.split]
    results = {}
    for subset in ("Algorithm-Generated", "Hand-Crafted"):
        sub = [c for c in cases if c.subset == subset]
        base = random_baseline(sub)
        for with_truth in (True, False):
            r = evaluate(sub, lambda c, w=with_truth: attribute(c.trace, c.ground_truth if w else None))
            r1 = evaluate(sub, lambda c, w=with_truth: attribute(c.trace, c.ground_truth if w else None), tolerance=1)
            n = r["cases"]
            key = f"{subset} {'with' if with_truth else 'without'} ground truth"
            results[key] = {
                "cases": n,
                "agent_accuracy": round(r["agent_accuracy"], 6),
                "agent_ci95": [round(x, 6) for x in wilson(r["agent_accuracy"] * n, n)],
                "step_accuracy": round(r["step_accuracy"], 6),
                "step_ci95": [round(x, 6) for x in wilson(r["step_accuracy"] * n, n)],
                "step_accuracy_within_1": round(r1["step_accuracy"], 6),
                "first_three_accuracy": round(r["first_three_accuracy"], 6),
                "random_agent": round(base["agent_accuracy"], 6),
                "random_step": round(base["step_accuracy"], 6),
            }
            line = results[key]
            agent, step = (f"[{low:.0%}, {high:.0%}]" for low, high in (line["agent_ci95"], line["step_ci95"]))
            print(f"{key:52} n={n:3}  agent {line['agent_accuracy']:.1%} {agent}  "
                  f"step {line['step_accuracy']:.1%} {step}  step+-1 {line['step_accuracy_within_1']:.1%}  among three {line['first_three_accuracy']:.1%}  "
                  f"random agent {line['random_agent']:.1%} step {line['random_step']:.1%}")
    Path(args.out).write_text(json.dumps({"split": args.split, "results": results}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
