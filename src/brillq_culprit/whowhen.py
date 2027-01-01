"""The Who&When benchmark (Zhang et al., ICML 2025): failure logs of multi-agent systems with the
responsible agent and decisive step annotated by people. Download it from
https://github.com/mingyin1/Agents_Failure_Attribution and point ``load`` at its Who&When folder."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .attribute import Attribution
from .trace import Trace, from_messages

SUBSETS = ("Hand-Crafted", "Algorithm-Generated")


@dataclass
class Case:
    id: str
    subset: str
    trace: Trace
    ground_truth: str
    agent: str
    step: int
    reason: str

    @property
    def split(self) -> str:
        """A fixed half of the cases ("dev") for designing methods, the other half ("test") for reporting."""
        return "dev" if int(hashlib.sha256(self.id.encode()).hexdigest(), 16) % 2 == 0 else "test"


def load(folder: str | Path, subsets: tuple[str, ...] = SUBSETS) -> list[Case]:
    cases = []
    for subset in subsets:
        files = sorted(Path(folder, subset).glob("*.json"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
        for path in files:
            data = json.loads(path.read_text(encoding="utf-8"))
            trace = from_messages(data["history"], question=str(data.get("question", "")))
            cases.append(Case(f"{subset}/{path.stem}", subset, trace, str(data.get("ground_truth", "")),
                              str(data["mistake_agent"]), int(data["mistake_step"]), str(data.get("mistake_reason", ""))))
    if not cases:
        raise ValueError(f"no cases in {folder}: expected the folders {' and '.join(subsets)} with JSON files")
    return cases


def agent_match(predicted: str | None, expected: str) -> bool:
    if not predicted:
        return False
    a = re.sub(r"[\W_]", "", predicted.casefold())
    b = re.sub(r"[\W_]", "", expected.casefold())
    return a == b


def evaluate(cases: list[Case], method: Callable[[Case], Attribution], tolerance: int = 0) -> dict[str, Any]:
    """Agent-level and step-level accuracy, the measures of the Who&When paper, and how often the marked step is among
    the three most probable causes."""
    agent_hits = step_hits = three_hits = 0
    rows = []
    for case in cases:
        result = method(case)
        agent_ok = agent_match(result.agent, case.agent)
        step_ok = result.step is not None and abs(result.step - case.step) <= tolerance
        agent_hits += agent_ok
        step_hits += step_ok
        three_ok = step_ok or any(abs(step - case.step) <= tolerance for cause in result.causes for step in cause.turn)
        three_hits += three_ok
        rows.append({"id": case.id, "agent": result.agent, "step": result.step, "expected_agent": case.agent,
                     "expected_step": case.step, "agent_ok": agent_ok, "step_ok": step_ok, "three_ok": three_ok, "method": result.method})
    n = len(cases) or 1
    return {"cases": len(cases), "agent_accuracy": agent_hits / n, "step_accuracy": step_hits / n, "first_three_accuracy": three_hits / n, "rows": rows}


def random_baseline(cases: list[Case]) -> dict[str, float]:
    """Expected accuracy of guessing uniformly among acting agents and among steps."""
    agent = sum(1 / max(1, len(c.trace.agents())) for c in cases) / max(1, len(cases))
    step = sum(1 / max(1, len(c.trace)) for c in cases) / max(1, len(cases))
    return {"agent_accuracy": agent, "step_accuracy": step}


def _at(trace: Trace, step: int | None, name: str) -> Attribution:
    if step is None or not 0 <= step < len(trace):
        return Attribution(None, None, name, name)
    return Attribution(trace.steps[step].agent, step, name, name)


def first_acting_step(case: Case) -> Attribution:
    """Baseline: the first step after the opening one taken by an acting agent."""
    t = case.trace
    step = next((s.index for s in t.steps[1:] if t.acts(s)), None)
    return _at(t, step, "first-acting-step")


def second_agent_first_step(case: Case) -> Attribution:
    """Baseline: the first step of the second acting agent to speak."""
    t = case.trace
    seen: list[str] = []
    for s in t.steps:
        if not t.acts(s):
            continue
        if s.agent not in seen:
            seen.append(s.agent)
            if len(seen) == 2:
                return _at(t, s.index, "second-agent-first-step")
    return _at(t, None, "second-agent-first-step")


BASELINES = {"first-acting-step": first_acting_step, "second-agent-first-step": second_agent_first_step}
