"""Evidence of failure in a trace. Each signal points at the step responsible for it (for a tool
result, the step that made the call) with a weight and a reason a person can check."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .trace import Trace

FAILED = re.compile(r"(exitcode:\s*[1-9]\d*|exit code:?\s*[1-9]\d*|traceback \(most recent call last\)|"
                    r"\b\w*error:|\bexception\b|execution failed|\b(4\d\d|5\d\d) (client|server) error|"
                    r"command not found|no such file or directory|timed out|timeout\b|permission denied)", re.I)
EMPTY = re.compile(r"(code output:\s*(\[\]|\{\}|none|null|nan)?\s*$|^\s*(\[\]|\{\}|none|null)\s*$|no results? found|"
                   r"not found\.?\s*$|returned no (data|results)|0 results|nothing was found|empty result)", re.I | re.M)
ASSUME = re.compile(r"\b(let'?s assume|let us assume|assum(e|ing) (that|we|the)|hypothetical(ly)?|simulat(e|ed|ing) "
                    r"(the|some|a|data|values|results)|placeholder|mock (data|values)|dummy (data|values)|sample data|"
                    r"for (demonstration|illustration) purposes|made[- ]up|fabricat\w+|we('ll| will) (use|proceed with) "
                    r"(an? )?(estimate|approximation)|approximat(e|ion) (value|data)|based on (my|general) knowledge|"
                    r"without (actual|real) (data|access))\b", re.I)
GIVE_UP = re.compile(r"\b(unable to (access|find|locate|retrieve|verify)|cannot (access|find|locate|retrieve|verify)|"
                     r"can'?t (access|find|locate|retrieve|verify)|could not (access|find|locate|retrieve|verify)|"
                     r"not (accessible|available) (to me|here|in this)|no access to)\b", re.I)
SUCCESS = re.compile(r"\b(successfully|verified|is correct|confirmed|completed|request satisfied|the answer is|"
                     r"final answer|terminate)\b", re.I)
NO_PROGRESS = re.compile(r'"is_progress_being_made"\s*:\s*\{[^{}]*"answer"\s*:\s*false|'
                         r'"is_in_loop"\s*:\s*\{[^{}]*"answer"\s*:\s*true', re.I | re.S)
FINAL = re.compile(r"final answer\s*[:\-]?\s*(.+)", re.I | re.S)
NUMBER = re.compile(r"(?<![\w.\-/:])\d[\d,]*(?:\.\d+)?(?![\w\-/])")
LOG_LINE = re.compile(r"^\s*(\S+\.py:\d+:|\w*Warning:|Traceback|File \"|\s{2,}\w+ = )", re.M)
CODE = re.compile(r"```.*?```", re.S)


@dataclass
class Signal:
    step: int
    kind: str
    weight: float
    reason: str
    evidence: list[int] = field(default_factory=list)  # steps that show it


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.sub(r"[^\w.%$-]+", " ", text).split())


def numbers(text: str) -> set[str]:
    return set(ordered_numbers(text))


def ordered_numbers(text: str) -> list[str]:
    """Distinctive numbers in order of appearance, in a canonical form."""
    out: list[str] = []
    for raw in NUMBER.findall(text):
        value = raw.replace(",", "")
        try:
            number = float(value)
        except ValueError:
            continue
        if abs(number) < 10 and "." not in value:
            continue  # small counts and list markers say nothing about where a value came from
        canonical = str(int(number)) if number == int(number) else repr(number)
        if canonical not in out:
            out.append(canonical)
    return out


def _year(value: str) -> bool:
    return value.isdigit() and 1900 <= int(value) <= 2100


def final_answer(trace: Trace) -> tuple[int, str] | None:
    """The step that gives the final answer and the answer text."""
    for step in reversed(trace.steps):
        if trace.is_tool(step):
            continue
        match = FINAL.search(step.content)
        if match:
            return step.index, match.group(1).strip()[:500]
    for step in reversed(trace.steps):
        text = re.sub(r"\bTERMINATE\b", "", step.content).strip()
        if not trace.is_tool(step) and len(text) > 1:
            return step.index, text[-800:]
    return None


OBSERVED = re.compile(r"(code output:|here is a screenshot|the following text is visible|viewport position:|"
                      r"exitcode:|search results?:|page content:|the page (says|shows|reads))", re.I)
JSON_LINE = re.compile(r'^\s*("[^"]+"\s*:|[{}\[\]],?\s*$)', re.M)


def split_observed(text: str) -> tuple[str, str]:
    """(the agent's own words, what it reports having observed: tool output, page text)."""
    match = OBSERVED.search(text)
    own, observed = (text[:match.start()], text[match.start():]) if match else (text, "")
    own = CODE.sub(" ", own)
    own = "\n".join(line for line in own.splitlines()
                    if not JSON_LINE.match(line) and not LOG_LINE.match(line) and ".py:" not in line)
    return own, observed


def _prose(text: str) -> str:
    return split_observed(text)[0]


def find(trace: Trace, ground_truth: str | None = None) -> list[Signal]:
    signals: list[Signal] = []
    steps = trace.steps
    seen_numbers = numbers(trace.question)
    last_failure: int | None = None
    for step in steps:
        i = step.index
        text = step.content
        if trace.is_tool(step):
            author = trace.author_of(i)
            if step.error or FAILED.search(text):
                signals.append(Signal(author, "execution-failure", 1.0,
                                      f"the call made here failed at step {i}", [i]))
                last_failure = i
            elif EMPTY.search(text[-300:]):
                signals.append(Signal(author, "empty-result", 1.0,
                                      f"the call made here returned nothing useful at step {i}", [i]))
                last_failure = i
            else:
                last_failure = None
            seen_numbers |= numbers(text)
            continue
        if step.agent in ("human", "user"):
            seen_numbers |= numbers(text)
            continue
        prose = _prose(text)
        if ASSUME.search(prose):
            match = ASSUME.search(prose)
            signals.append(Signal(i, "assumption", 3.0, f"proceeds on an assumption ({match.group(0)!r})"
                                  if match else "proceeds on an assumption"))
        elif GIVE_UP.search(prose):
            signals.append(Signal(i, "cannot-access", 1.0, "reports that it cannot get the information"))
        new = [n for n in ordered_numbers(prose) if n not in seen_numbers and not _year(n)]
        if len(new) >= 2 and i > 0:
            shown = ", ".join(new[:4])
            signals.append(Signal(i, "unsupported-values", 2.0,
                                  f"states values no earlier step or tool produced ({shown})"))
        seen_numbers |= numbers(text)
        if last_failure is not None and SUCCESS.search(prose) and not re.search(r"```", text):
            signals.append(Signal(i, "ignored-failure", 1.5,
                                  f"treats the work as done right after the failure at step {last_failure}",
                                  [last_failure]))
        if NO_PROGRESS.search(text):
            previous = next((j for j in range(i - 1, -1, -1) if steps[j].agent != step.agent
                             and not trace.is_tool(steps[j])), None)
            if previous is not None:
                signals.append(Signal(previous, "no-progress", 1.0,
                                      f"the system reported no progress or a loop at step {i}", [i]))
    signals += _repetition(trace)
    signals += _first_contributions(trace)
    if ground_truth:
        signals += _lineage(trace, ground_truth)
    return signals


def _first_contributions(trace: Trace) -> list[Signal]:
    """A weak prior, not evidence: an agent's first contribution is where it brings in an approach or an
    assumption the others then build on."""
    out = []
    seen = set()
    for step in trace.steps[1:]:
        if trace.is_tool(step) or step.agent in ("human", "user") or step.agent in seen:
            continue
        seen.add(step.agent)
        out.append(Signal(step.index, "first-contribution", 0.5, f"first contribution of {step.agent}"))
    return out


def _repetition(trace: Trace) -> list[Signal]:
    out = []
    seen: dict[tuple[str, str], list[int]] = {}
    for step in trace.steps:
        if trace.is_tool(step) or len(step.content) < 20:
            continue
        key = (step.agent, normalize(step.content)[:200])
        seen.setdefault(key, []).append(step.index)
    for (agent, _), indexes in seen.items():
        if len(indexes) >= 3:
            out.append(Signal(indexes[1], "repetition", 1.0,
                              f"{agent} repeats the same action {len(indexes)} times", indexes))
    return out


def _lineage(trace: Trace, ground_truth: str) -> list[Signal]:
    """With the expected answer: where the wrong final value first appeared, and where a correct value was lost."""
    out: list[Signal] = []
    answer = final_answer(trace)
    truth = normalize(ground_truth)
    truth_numbers = numbers(ground_truth)
    if not answer or not truth:
        return out
    final_index, final_text = answer
    final_norm = normalize(final_text)
    if truth in final_norm or (truth_numbers and truth_numbers <= numbers(final_text)):
        return out  # the final answer contains the expected one; nothing to trace
    given = numbers(trace.question) | (numbers(trace.steps[0].content) if trace.steps else set())
    wrong = numbers(final_text) - truth_numbers - given
    if wrong:
        for step in trace.steps[:final_index + 1]:
            if numbers(step.content) & wrong and step.agent not in ("human", "user"):
                author = trace.author_of(step.index)
                shown = next(n for n in ordered_numbers(final_text) if n in wrong)
                out.append(Signal(author, "wrong-value-origin", 1.0,
                                  f"the wrong final value {shown} first appears at step {step.index}",
                                  [step.index, final_index]))
                break
    for step in trace.steps[:final_index]:
        if step.agent in ("human", "user"):
            continue
        content = normalize(step.content)
        if (len(truth) >= 3 and truth in content) or (truth_numbers and truth_numbers <= numbers(step.content)):
            later = next((s.index for s in trace.steps[step.index + 1:final_index + 1]
                          if not trace.is_tool(s) and s.agent not in ("human", "user")), None)
            if later is not None:
                out.append(Signal(later, "correct-value-lost", 0.8,
                                  f"the expected answer was available at step {step.index} but not used",
                                  [step.index]))
            break
    return out
