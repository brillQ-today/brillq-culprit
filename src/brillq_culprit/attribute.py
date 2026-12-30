"""Turn evidence into a verdict: the decisive step, the responsible agent, and the ranked alternatives."""

from __future__ import annotations

import re
import textwrap
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from .signals import Signal, find
from .trace import Trace

CONTROL = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b\[[0-?]*[ -/]*[@-~]|[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def printable(text: str) -> str:
    """Text from a log without the control codes that would steer the terminal it is shown on."""
    return CONTROL.sub("", text)


def where(trace: Trace | None, step: int) -> str:
    """" (message 7 of the log)" when tool calls make step numbers differ from message numbers."""
    message = trace.steps[step].meta.get("message", step) if trace is not None and 0 <= step < len(trace) else step
    return "" if message == step else f" (message {message} of the log)"


@dataclass
class Candidate:
    step: int
    agent: str
    score: float
    signals: list[Signal] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"step": self.step, "agent": self.agent, "score": round(self.score, 2),
                "signals": [{"kind": s.kind, "weight": s.weight, "reason": s.reason, "evidence": s.evidence}
                            for s in self.signals]}


@dataclass
class Attribution:
    agent: str | None
    step: int | None
    reason: str
    method: str
    candidates: list[Candidate] = field(default_factory=list)
    agent_shares: dict[str, float] = field(default_factory=dict)

    @property
    def label(self) -> str:
        """"Best guess" when nothing in the log shows a mistake, else "Decisive step"."""
        return "Best guess" if self.method == "fallback" else "Decisive step"

    def to_dict(self) -> dict[str, Any]:
        return {"agent": self.agent, "step": self.step, "reason": self.reason, "method": self.method,
                "agent_shares": {k: round(v, 3) for k, v in self.agent_shares.items()},
                "candidates": [c.to_dict() for c in self.candidates]}

    def to_text(self, trace: Trace | None = None, limit: int = 5) -> str:
        if self.step is None:
            return "No responsible step found."
        lines = [f"{self.label}: {self.step} ({self.agent})"]
        lines += textwrap.wrap(f"Why: {self.reason}", 92, subsequent_indent="     ")
        if trace is not None and 0 <= self.step < len(trace):
            excerpt = " ".join(printable(trace.steps[self.step].content).split())[:240]
            lines += textwrap.wrap(f"Step {self.step}{where(trace, self.step)}: {excerpt}", 92, subsequent_indent="     ")
        if self.candidates:
            lines.append("")
            lines.append("Candidates:")
            for c in self.candidates[:limit]:
                kinds = ", ".join(sorted({s.kind for s in c.signals}))
                lines.append(f"  step {c.step:>3}  {c.agent:<24} score {c.score:>4.1f}  {kinds}")
        if self.agent_shares:
            shares = ", ".join(f"{a} {v:.0%}" for a, v in sorted(self.agent_shares.items(), key=lambda x: -x[1]))
            lines.append(f"Share of evidence by agent: {shares}")
        return printable("\n".join(lines))


def candidates(trace: Trace, signals: list[Signal]) -> list[Candidate]:
    by_step: dict[int, Candidate] = {}
    for signal in signals:
        if not 0 <= signal.step < len(trace):
            continue
        candidate = by_step.setdefault(signal.step, Candidate(signal.step, trace.steps[signal.step].agent, 0.0))
        candidate.score += signal.weight
        candidate.signals.append(signal)
    return sorted(by_step.values(), key=lambda c: (-c.score, c.step))


def _fallback(trace: Trace) -> tuple[int | None, str]:
    """With no evidence: the first action of the most active acting agent, the usual place a run goes wrong."""
    counts = Counter(s.agent for s in trace.steps if trace.acts(s))
    if not counts:
        return None, ""
    agent = counts.most_common(1)[0][0]
    return next((s.index for s in trace.steps if s.agent == agent and s.index > 0), None), agent


def attribute(trace: Trace, ground_truth: str | None = None, *, threshold: float = 2.0) -> Attribution:
    """The earliest step whose evidence reaches ``threshold`` is the decisive one: a run that fails
    usually goes wrong once and then carries the mistake forward. Below the threshold everywhere,
    the step with the most evidence is chosen."""
    signals = find(trace, ground_truth)
    ranked = candidates(trace, signals)
    shares: dict[str, float] = {}
    for c in ranked:
        shares[c.agent] = shares.get(c.agent, 0.0) + c.score
    total = sum(shares.values())
    agent_shares = {a: v / total for a, v in shares.items()} if total else {}
    if not ranked:
        step, agent = _fallback(trace)
        return Attribution(agent or None, step, "no evidence of failure in the trace; first action of the most "
                           "active agent", "fallback", [], {})
    strong = [c for c in ranked if c.score >= threshold]
    chosen = min(strong, key=lambda c: c.step) if strong else ranked[0]
    reason = "; ".join(s.reason for s in chosen.signals)
    if all(s.kind == "first-contribution" for s in signals):  # a prior, not evidence
        return Attribution(chosen.agent, chosen.step, f"no evidence of failure in the trace; {reason}", "fallback", ranked)
    return Attribution(chosen.agent, chosen.step, reason, "signals", ranked, agent_shares)
