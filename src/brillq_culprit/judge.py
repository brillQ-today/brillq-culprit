"""Model-judged attribution. A judge is any function that takes a prompt and returns the model's text,
so any provider or local model can be used. Four protocols:

- ``all_at_once``: the whole trace in one prompt (one call);
- ``step_by_step``: one prompt per step until the judge names a mistake (up to one call per step);
- ``binary_search``: halve the range of steps that holds the mistake (about log2(steps) calls);
- ``shortlist``: the judge chooses among the steps the evidence points at, with their context
  (one call, two when it rejects them all).

The first three follow the protocols of the Who&When paper (Zhang et al., ICML 2025)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable

from .attribute import Attribution, attribute
from .trace import Trace

Judge = Callable[[str], str]

INTRO = ("A multi-agent system tried to solve a task and failed. Find the decisive mistake: the earliest step "
         "after which the task could no longer be solved correctly, and the agent responsible for it.")


def render(trace: Trace, start: int = 0, end: int | None = None, max_chars: int = 1500) -> str:
    end = len(trace) if end is None else end
    lines = []
    for step in trace.steps[start:end]:
        text = " ".join(step.content.split())
        if len(text) > max_chars:
            text = text[:max_chars] + " [...]"
        role = "tool output" if trace.is_tool(step) else "agent"
        lines.append(f"Step {step.index} ({role} {step.agent}): {text}")
    return "\n".join(lines)


def _header(trace: Trace, ground_truth: str | None) -> str:
    parts = [INTRO, f"Task: {trace.question or '(see the first step)'}"]
    if ground_truth:
        parts.append(f"The correct answer is: {ground_truth}")
    return "\n\n".join(parts)


def _parse(answer: str, trace: Trace) -> tuple[str | None, int | None, str]:
    match = re.search(r"\{.*\}", answer, re.S)
    if match:
        try:
            data = json.loads(match.group(0))
            step = data.get("step")
            step = int(step) if step is not None and str(step).strip().lstrip("-").isdigit() else None
            return data.get("agent"), step, str(data.get("reason", ""))
        except (ValueError, TypeError):
            pass
    step_match = re.search(r"step\D{0,12}(\d+)", answer, re.I)
    step = int(step_match.group(1)) if step_match else None
    agent = next((a for a in sorted(trace.agents(), key=len, reverse=True) if a.lower() in answer.lower()), None)
    return agent, step, answer.strip()[:300]


def _result(trace: Trace, agent: str | None, step: int | None, reason: str, method: str) -> Attribution:
    if step is not None and 0 <= step < len(trace):
        author = trace.author_of(step)
        if agent is None or author != step or agent in trace.tool_agents:
            agent = trace.steps[author].agent  # a tool output is blamed on the agent that called the tool
        step = author
    else:
        step = None
    return Attribution(agent, step, reason, method)


def all_at_once(trace: Trace, judge: Judge, ground_truth: str | None = None, max_chars: int = 1500) -> Attribution:
    prompt = (f"{_header(trace, ground_truth)}\n\nConversation:\n{render(trace, max_chars=max_chars)}\n\n"
              'Answer with JSON only: {"agent": "<agent name>", "step": <step number>, "reason": "<one sentence>"}')
    agent, step, reason = _parse(judge(prompt), trace)
    return _result(trace, agent, step, reason, "all-at-once")


def step_by_step(trace: Trace, judge: Judge, ground_truth: str | None = None, max_chars: int = 1500) -> Attribution:
    for step in trace.steps[1:]:
        if trace.is_tool(step):
            continue
        prompt = (f"{_header(trace, ground_truth)}\n\nConversation so far:\n"
                  f"{render(trace, 0, step.index + 1, max_chars)}\n\n"
                  f"Is step {step.index} ({step.agent}) the decisive mistake? Answer YES or NO, then one sentence.")
        answer = judge(prompt)
        if re.match(r"\s*\**\s*yes\b", answer, re.I):
            return _result(trace, step.agent, step.index, answer.strip()[:300], "step-by-step")
    return Attribution(None, None, "the judge found no decisive step", "step-by-step")


def binary_search(trace: Trace, judge: Judge, ground_truth: str | None = None, max_chars: int = 1500) -> Attribution:
    low, high = 0, len(trace) - 1
    while low < high:
        middle = (low + high) // 2
        prompt = (f"{_header(trace, ground_truth)}\n\nSteps {low} to {high}:\n"
                  f"{render(trace, low, high + 1, max_chars)}\n\n"
                  f"Is the decisive mistake in steps {low} to {middle} (answer UPPER) or in steps {middle + 1} to "
                  f"{high} (answer LOWER)? Answer UPPER or LOWER, then one sentence.")
        answer = judge(prompt)
        if re.search(r"\blower\b", answer, re.I) and not re.search(r"\bupper\b", answer[:20], re.I):
            low = middle + 1
        else:
            high = middle
    return _result(trace, None, low, f"binary search settled on step {low}", "binary-search")


def shortlist(trace: Trace, judge: Judge, ground_truth: str | None = None, k: int = 5, window: int = 2,
              max_chars: int = 1200) -> Attribution:
    """Let the evidence narrow the search and the judge decide; falls back to ``all_at_once``."""
    evidence = attribute(trace, ground_truth)
    picks = [c.step for c in evidence.candidates[:k]]
    if not picks:
        return all_at_once(trace, judge, ground_truth, max_chars)
    blocks = []
    for step in sorted(picks):
        candidate = next(c for c in evidence.candidates if c.step == step)
        signals = "; ".join(s.reason for s in candidate.signals)
        blocks.append(f"Candidate step {step} ({candidate.agent}). Evidence: {signals}\n"
                      f"{render(trace, max(0, step - window), min(len(trace), step + window + 1), max_chars)}")
    prompt = (f"{_header(trace, ground_truth)}\n\nAn analysis of the log points at these steps:\n\n"
              + "\n\n".join(blocks)
              + "\n\nWhich candidate is the decisive mistake? If none is, answer with step null. Answer with JSON only: "
              '{"agent": "<agent name>", "step": <step number or null>, "reason": "<one sentence>"}')
    agent, step, reason = _parse(judge(prompt), trace)
    if step is None or step not in picks:
        result = all_at_once(trace, judge, ground_truth, max_chars)
        result.method = "shortlist+all-at-once"
        return result
    result = _result(trace, agent, step, reason, "shortlist")
    result.candidates = evidence.candidates
    return result


PROTOCOLS = {"all-at-once": all_at_once, "step-by-step": step_by_step, "binary-search": binary_search,
             "shortlist": shortlist}


def confirm(trace: Trace, attribution: Attribution, rerun: Callable[[int], bool], limit: int = 5) -> Attribution:
    """Counterfactual check: ``rerun(step)`` replays the run with that step corrected and reports success.
    The first candidate whose correction makes the task succeed is confirmed."""
    order = [attribution.step] if attribution.step is not None else []
    order += [c.step for c in attribution.candidates if c.step not in order]
    for step in order[:limit]:
        if rerun(step):
            return Attribution(trace.steps[step].agent, step, f"correcting step {step} makes the task succeed",
                               "confirmed", attribution.candidates, attribution.agent_shares)
    return attribution
