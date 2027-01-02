"""Turn evidence into a verdict: the three most probable causes, the responsible agent, and how sure that is."""

from __future__ import annotations

import re
import textwrap
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from ._console import one_line
from .ranking import Candidate, candidates
from .signals import find
from .trace import Trace

CONTROL = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b\[[0-?]*[ -/]*[@-~]|[\x00-\x08\x0b-\x1f\x7f-\x9f]")
CAUSES = 3
HIGH, MEDIUM = 0.5, 0.25  # from these probabilities on, the confidence is high, if the log has strong evidence too, or medium


def printable(text: str) -> str:
    """Text from a log without the control codes that would steer the terminal it is shown on."""
    return CONTROL.sub("", text)


def _flat(text: str) -> str:
    """Text from a log without its line breaks, so that none of it stands on a line of its own."""
    return " ".join(printable(text).split())


def where(trace: Trace | None, step: int) -> str:
    """" (message 7 of the log)" when tool calls make step numbers differ from message numbers, " (span 53995c3f)" in
    a log of spans."""
    meta = trace.steps[step].meta if trace is not None and 0 <= step < len(trace) else {}
    if meta.get("span"):
        return f" (span {one_line(meta['span'])})"
    return "" if meta.get("message", step) == step else f" (message {meta['message']} of the log)"


@dataclass
class Attribution:
    """The verdict on a failed run. ``candidates`` holds every turn of the run, the most probable cause first. ``note``
    says what a reader has to know about the verdict, as when a judge was asked and gave no answer."""

    agent: str | None
    step: int | None
    reason: str
    method: str
    candidates: list[Candidate] = field(default_factory=list)
    agent_shares: dict[str, float] = field(default_factory=dict)  # how likely it is that the run was lost by an agent
    confidence: str = "low"
    note: str = ""

    @property
    def causes(self) -> list[Candidate]:
        """The three most probable causes, the named step first."""
        return sorted(self.candidates, key=lambda c: self.step not in c.turn)[:CAUSES]

    @property
    def label(self) -> str:
        """"Decisive step" when it is more likely than not that the run was lost there and the log has strong evidence of
        it: a proof, or two kinds of evidence that agree (confidence "high"). Else "Possible cause"."""
        return "Decisive step" if self.confidence == "high" else "Possible cause"

    @property
    def probability(self) -> float:
        """How likely it is, by the log alone, that the run was lost at the named step."""
        return next((c.probability for c in self.candidates if self.step in c.turn), 0.0)

    def to_dict(self) -> dict[str, Any]:
        return {"agent": self.agent, "step": self.step, "label": self.label, "confidence": self.confidence,
                "probability": round(self.probability, 3), "probability_of_causes": round(sum(c.probability for c in self.causes), 3),
                "reason": self.reason, "method": self.method, "note": self.note,
                "causes": [{"rank": n, **c.to_dict()} for n, c in enumerate(self.causes, 1)],
                "agent_shares": {k: round(v, 3) for k, v in self.agent_shares.items()},
                "candidates": [c.to_dict() for c in self.candidates if c.signals]}

    def to_text(self, trace: Trace | None = None, limit: int = CAUSES) -> str:
        if self.step is None:
            return "No responsible step found."
        lines = [f"{self.label}: {self.step} ({one_line(self.agent)})", f"Confidence: {self.confidence}, {self.why_so_sure()}"]
        if self.note:
            lines += textwrap.wrap(f"Note: {_flat(self.note)}", 92, subsequent_indent="      ")
        lines += textwrap.wrap(f"Why: {_flat(self.reason)}", 92, subsequent_indent="     ")
        if trace is not None and 0 <= self.step < len(trace):
            excerpt = _flat(trace.steps[self.step].content)[:240]
            lines += textwrap.wrap(f"Step {self.step}{where(trace, self.step)}: {excerpt}", 92, subsequent_indent="     ")
        if self.candidates:
            lines += ["", "Most probable causes:"]
            causes = self.causes
            for n, c in enumerate([*causes, *(c for c in self.candidates if c not in causes)][:limit], 1):
                lines.append(f"  {n}. step {c.step}{where(trace, c.step)}, {one_line(c.agent)}: {c.probability:.0%}")
                lines += textwrap.wrap(_flat(c.why), 92, initial_indent="     ", subsequent_indent="     ")
        if len(self.agent_shares) > 1:
            shares = ", ".join(f"{one_line(a)} {v:.0%}" for a, v in sorted(self.agent_shares.items(), key=lambda x: -x[1]))
            lines += textwrap.wrap(f"By agent: {shares}", 92, subsequent_indent="  ")
        return printable("\n".join(lines))

    def why_so_sure(self) -> str:
        """The confidence in words."""
        if self.method == "confirmed":
            return "the task succeeded when this step was corrected"
        if self.method not in ("signals", "fallback", "without texts"):
            shown = {"high": "strong", "medium": "some", "low": "no"}[self.confidence]
            return f"a model named this step, and the log has {shown} evidence for it"
        if len(self.candidates) == 1:
            return "it is the only step of an agent in the log"
        if self.method == "without texts":
            return "the log leaves out what the agents wrote, so the chances say little"
        words = f"{self.probability:.0%} that the run was lost here"
        return words if len(self.candidates) <= CAUSES else f"{words}, {sum(c.probability for c in self.causes):.0%} that it was at one of the three steps below"


def attribute(trace: Trace, ground_truth: str | None = None, *, expected_calls: Iterable[Any] | None = None,
              silent_tools: Iterable[str] = ()) -> Attribution:
    """The most probable cause of a failed run, and the ranking of all others. Rules collect the evidence; a small
    statistical model weighs it together with how long the step is, where it stands and what it does. It takes for
    granted that the run failed. When the log leaves out most of what the agents wrote, the confidence stays low.

    ``expected_calls`` are the calls that should have been made, each as ``{"name": ..., "arguments": {...}}``.
    ``silent_tools`` are tools that return nothing when all is well; ``*`` stands for any characters."""
    ranked = candidates(trace, find(trace, ground_truth, expected_calls=expected_calls, silent_tools=silent_tools))
    if not ranked:
        return Attribution(None, None, "no step of an agent in the log", "fallback")
    shares: dict[str, float] = {}
    for c in ranked:
        shares[c.agent] = shares.get(c.agent, 0.0) + c.probability
    first = ranked[0]
    untold = sum(all(trace.steps[i].untold for i in c.turn) for c in ranked)
    method = "without texts" if 2 * untold >= len(ranked) else "signals" if any(c.evidence for c in ranked) else "fallback"
    return Attribution(first.agent, first.step, first.why, method, ranked, shares,
                       "low" if method == "without texts" or first.probability < MEDIUM else
                       "high" if first.probability >= HIGH and first.strength == 2 else "medium")
