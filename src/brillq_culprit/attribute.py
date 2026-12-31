"""Turn evidence into a verdict: the decisive step, the responsible agent, how sure that is, and the ranked alternatives."""

from __future__ import annotations

import re
import textwrap
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from .signals import find
from .trace import Signal, Trace

CONTROL = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b\[[0-?]*[ -/]*[@-~]|[\x00-\x08\x0b-\x1f\x7f-\x9f]")
THRESHOLD = 2.0
PRIORS = frozenset({"first-contribution", "first-change", "hand-over"})  # usual places of a mistake, not evidence of one
PROOF = frozenset({  # shown by a record, by what followed or by the expected calls, not by the wording of a step
    "already-so", "locked-out", "miscount", "objection", "unexpected-call"})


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

    @property
    def evidence(self) -> float:
        """The score without the priors: what the log itself shows."""
        return sum(s.weight for s in self.signals if s.kind not in PRIORS)

    def confidence(self, threshold: float = THRESHOLD) -> str:
        """"high" when two kinds of evidence agree on this step, or one that a record or what followed proves;
        "medium" when one kind alone reaches the threshold; "low" below it."""
        kinds = {s.kind for s in self.signals} - PRIORS
        if self.evidence < threshold:
            return "low"
        return "high" if len(kinds) > 1 or kinds & PROOF else "medium"

    def to_dict(self) -> dict[str, Any]:
        return {"step": self.step, "agent": self.agent, "score": round(self.score, 2), "evidence": round(self.evidence, 2),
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
    confidence: str = "low"

    @property
    def label(self) -> str:
        """"Possible cause" as long as the evidence stays below the threshold, else "Decisive step"."""
        return "Possible cause" if self.confidence == "low" else "Decisive step"

    def to_dict(self) -> dict[str, Any]:
        return {"agent": self.agent, "step": self.step, "label": self.label, "confidence": self.confidence,
                "reason": self.reason, "method": self.method,
                "agent_shares": {k: round(v, 3) for k, v in self.agent_shares.items()},
                "candidates": [c.to_dict() for c in self.candidates]}

    def to_text(self, trace: Trace | None = None, limit: int = 5) -> str:
        if self.step is None:
            return "No responsible step found."
        lines = [f"{self.label}: {self.step} ({self.agent})", f"Confidence: {self.confidence}, {self.why_so_sure()}"]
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

    def why_so_sure(self) -> str:
        """The confidence in words."""
        if self.method == "confirmed":
            return "the task succeeded when this step was corrected"
        chosen = next((c for c in self.candidates if c.step == self.step), None)
        kinds = {s.kind for s in chosen.signals} - PRIORS if chosen else set()
        if not kinds:
            return "nothing in the log shows a mistake here"
        if self.confidence == "low":
            return "the evidence stays below the threshold"
        if self.method != "signals":
            return f"a model named this step, and the log has {'strong' if self.confidence == 'high' else 'some'} evidence for it"
        if self.confidence == "medium":
            return "one kind of evidence, and nothing else confirms it"
        return f"{len(kinds)} kinds of evidence agree" if len(kinds) > 1 else "the log itself proves it"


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


def attribute(trace: Trace, ground_truth: str | None = None, *, threshold: float = THRESHOLD,
              expected_calls: Iterable[Any] | None = None, silent_tools: Iterable[str] = ()) -> Attribution:
    """The decisive step is the earliest one where the evidence reaches ``threshold``, and one where two kinds of
    evidence agree or the log proves the mistake comes before the others: a run that fails usually goes wrong once and
    then carries the mistake forward. Below the threshold the step with the highest score is a possible cause.

    ``expected_calls`` are the calls that should have been made, each as ``{"name": ..., "arguments": {...}}``.
    ``silent_tools`` are tools that return nothing when all is well; ``*`` stands for any characters."""
    signals = find(trace, ground_truth, expected_calls=expected_calls, silent_tools=silent_tools)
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
    levels = {c.step: c.confidence(threshold) for c in ranked}
    chosen = next((min(found, key=lambda c: c.step) for level in ("high", "medium")
                   if (found := [c for c in ranked if levels[c.step] == level])), ranked[0])
    reason = "; ".join(s.reason for s in chosen.signals)
    if all(s.kind in PRIORS for s in signals):
        return Attribution(chosen.agent, chosen.step, f"no evidence of failure in the trace; {reason}", "fallback", ranked)
    return Attribution(chosen.agent, chosen.step, reason, "signals", ranked, agent_shares, levels[chosen.step])
