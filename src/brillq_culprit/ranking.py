"""How likely it is that the run was lost at a step: a small statistical model beside the rules.

A run is cut into turns: one message of an agent with the calls it asks for, or one span of a model. Ten features of
every turn are read from the log, the evidence that the rules found there among them. Their weighted sum becomes a
probability, and over the run these add up to one. The weights in ``assets/ranking.json`` were learned from failed runs
with a marked step, most of them marked by people; ``validation/train.py`` works them out again."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib import resources
from typing import Any

from .tools import alters, arguments, deed, failures, is_quiet
from .trace import Signal, Step, Trace

THRESHOLD = 2.0  # from this weight on, the evidence at a turn counts as strong
FLOOR = 0.05  # one run in twenty is lost where nothing points at, so no step of several gets more than about 95%
PRIORS = frozenset({"first-contribution", "first-change", "hand-over"})  # usual places of a mistake, not evidence of one
PROOF = frozenset({  # shown by a record, by what followed or by the expected calls, not by the wording of a step
    "already-so", "locked-out", "not-executed", "objection", "other-record", "unexpected-call"})
WEIGHTS: dict[str, float] = json.loads(resources.files(__package__).joinpath("assets", "ranking.json").read_text("utf-8"))["weights"]


@dataclass
class Candidate:
    """A turn of an agent as the possible cause: ``step`` is the one in it that the evidence points at."""

    step: int
    agent: str
    signals: list[Signal] = field(default_factory=list)
    probability: float = 0.0
    place: str = ""  # what makes it a usual place of a mistake, in words
    turn: list[int] = field(default_factory=list)  # all steps of the turn

    @property
    def score(self) -> float:
        """The weight of all signals, the usual places included."""
        return sum(_by_kind(self.signals).values())

    @property
    def evidence(self) -> float:
        """The weight of what the log itself shows."""
        return sum(_by_kind(s for s in self.signals if s.kind not in PRIORS).values())

    @property
    def strength(self) -> int:
        """0 when no kind of evidence here reaches the threshold, and several weak ones do not reach it together. 1 when
        one does and stands alone. 2 when another kind agrees with it, or when a record or what followed proves it."""
        kinds = _by_kind(s for s in self.signals if s.kind not in PRIORS)
        if max(kinds.values(), default=0.0) < THRESHOLD:
            return 0
        return 2 if kinds.keys() & PROOF or sum(weight >= 1 for weight in kinds.values()) > 1 else 1

    @property
    def why(self) -> str:
        """The evidence in plain words, or else what makes this a place where runs often go wrong."""
        places = [*(s.reason for s in self.signals), self.place] if self.place else [s.reason for s in self.signals]
        return ("; ".join(dict.fromkeys(s.reason for s in self.signals if s.kind not in PRIORS))
                or "no evidence in the log" + (f", but a usual place of mistakes: {', '.join(places)}" if places else ""))

    def to_dict(self) -> dict[str, Any]:
        return {"step": self.step, "agent": self.agent, "probability": round(self.probability, 3), "why": self.why,
                "score": round(self.score, 2), "evidence": round(self.evidence, 2),
                "signals": [{"kind": s.kind, "weight": s.weight, "reason": s.reason, "evidence": s.evidence} for s in self.signals]}


def _by_kind(signals: Iterable[Signal]) -> dict[str, float]:
    """The kinds of signals, each with the weight of the strongest one: eight failed calls in a turn do not say eight
    times as much as one."""
    return {s.kind: s.weight for s in sorted(signals, key=lambda s: s.weight)}


def turns(trace: Trace, signals: list[Signal]) -> list[tuple[list[Step], list[Signal]]]:
    """What the agents did, turn by turn, each with its signals. A step outside of them, such as the result of a call
    that the log does not hold, stands for itself when a signal points at it."""
    found: dict[int, list[Signal]] = {}
    for signal in signals:
        found.setdefault(signal.step, []).append(signal)
    out: dict[Any, list[Step]] = {}
    for step in trace.steps:
        if trace.acts(step):
            out.setdefault(step.turn, []).append(step)
        elif step.index in found:
            out["alone", step.index] = [step]
    return [(steps, [s for step in steps for s in found.get(step.index, [])]) for steps in out.values()]


def _sizes(cut: list[tuple[list[Step], list[Signal]]]) -> list[int]:
    """How long every turn is, without what it only notes. Where the log leaves the words out, a turn counts as long as
    the others are on average."""
    untold = [all(s.untold for s in steps) for steps, _ in cut]
    sizes = [sum(len(s.content) for s in steps if s.kind != "tool_call" or not is_quiet(deed(s.tool, arguments(s)))) for steps, _ in cut]
    told = [math.log1p(size) for size, missing in zip(sizes, untold) if not missing]
    usual = round(math.expm1(sum(told) / len(told))) if told else 0
    return [usual if missing else size for size, missing in zip(sizes, untold)]


def features(trace: Trace, cut: list[tuple[list[Step], list[Signal]]]) -> list[dict[str, float]]:
    """The ten features of every turn. None of them depends on the name of an agent, a framework or a benchmark."""
    failed, rounds = failures(trace), trace.rounds()
    idle = {*failed.values(), *(step.index for step in trace.steps if step.never_ran)}  # calls that did nothing
    found = [Candidate(steps[0].index, "", signals) for steps, signals in cut]
    strongest = max(((c.strength, 0.0 if c.strength else c.score) for c in found), default=(0, 0.0))
    choice = next((c.step for c in found if any(strongest) and (c.strength, 0.0 if c.strength else c.score) == strongest), None)
    team = len(trace.agents()) > 1
    out: list[dict[str, float]] = []
    before = 0
    for size, (steps, signals), candidate in zip(_sizes(cut), cut, found):
        length = math.log1p(size) / 8
        out.append({
            "length": length,
            "length in a team": length * team,
            "long": float(size > 400),
            "longer than the one before": min(3.0, math.log1p(size / (1 + before))) / 3,
            "opens the run": float(not out),
            "changes something": float(not team and any(alters(s) and s.index not in idle for s in steps)),  # not learned for teams
            "follows a failure": float(any(n in failed for n in range(rounds[max(0, steps[0].index - 1)], steps[0].index))),
            "evidence": min(candidate.evidence, 6.0) / 3,
            "proof": float(any(s.kind in PROOF and s.weight >= THRESHOLD for s in signals)),
            "choice of the rules": float(candidate.step == choice),
        })
        before = size
    return out


def candidates(trace: Trace, signals: list[Signal]) -> list[Candidate]:
    """Every turn of the run as a possible cause, the most probable first."""
    cut = turns(trace, signals)
    lines = features(trace, cut)
    sums = [sum(WEIGHTS[name] * value for name, value in line.items()) for line in lines]
    top = max(sums, default=0.0)
    odds = [math.exp(value - top) for value in sums]
    total = sum(odds)
    longest = max((line["length"] for line in lines), default=0.0)
    whole = not any(s.untold for steps, _ in cut for s in steps)  # only then it is known which one is long
    out = []
    for (steps, found), line, chance in zip(cut, lines, odds):
        weights = dict.fromkeys((s.index for s in steps), 0.0)
        for x in found:
            if x.kind not in PRIORS and x.step in weights:
                weights[x.step] += x.weight
        at = max(steps, key=lambda s: (weights[s.index], alters(s), -s.index))
        said = any(x.kind == "first-change" for x in found)
        place = ("the longest contribution of the run" if whole and line["length"] == longest and len(cut) > 2
                 else "a call that changes something" if line["changes something"] and not said else "a long contribution" if whole and line["long"] else "")
        out.append(Candidate(at.index, at.agent, found, (1 - FLOOR) * chance / total + FLOOR / len(cut), place, [s.index for s in steps]))
    return sorted(out, key=lambda c: (-c.probability, c.step))
