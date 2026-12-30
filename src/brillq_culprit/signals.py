"""Evidence of failure in a trace. Each signal points at the step responsible for it (for a tool
result, the step that made the call) with a weight and a reason a person can check."""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field

from .trace import OUTSIDE, Trace

FAILED = re.compile(r"(exitcode:\s*[1-9]\d*|exit code:?\s*[1-9]\d*|traceback \(most recent call last\)|"
                    r"\b\w*error:(?!\s*(?:none|null|false|no|0)\b)|\bexception\b(?! (?:of|to|for)\b)|"
                    r"[\"']error[\"']\s*:(?!\s*(?:null|none|false|0\b|\"\"|''|\{\s*\}|\[\s*\]))|execution failed|\b(4\d\d|5\d\d) (client|server) error|"
                    r"command not found|no such file or directory|timed out|timeout\b|permission denied)", re.I)
MEASURE = re.compile(r"\b(?:mean|squared|absolute|standard|relative|percentage|rounding|sampling|estimation|"
                     r"prediction|average|maximum)[ _-]error:\s*[-+]?[\d.]", re.I)
EMPTY = re.compile(r"(no results? found|not found\.?\s*$|returned no (data|results)|(?<![\d.,])0 results|"
                   r"nothing was found|empty result)", re.I | re.M)
EMPTY_VALUE = re.compile(r"\[\]|\{\}|none|null|nan", re.I)
OUTPUT_LABEL = re.compile(r"\bcode output:", re.I)
FRAME = re.compile(r"exit ?code:?\s*0\b.*|.*:", re.I)  # a status line or a label, not output
ASSUME = re.compile(r"\b(let'?s assume|let us assume|assum(e|ing) (that|we|the)|hypothetical(ly)?|simulat(e|ed|ing) "
                    r"(the|some|a|data|values|results)|placeholder|mock (data|values)|dummy (data|values)|sample data|"
                    r"for (demonstration|illustration) purposes|made[- ]up|fabricat\w+|we('ll| will) (use|proceed with) "
                    r"(an? )?(estimate|approximation)|approximat(e|ion) (value|data)|based on (my|general) knowledge|"
                    r"without (actual|real) (data|access))\b", re.I)
NEGATED = re.compile(r"(?:\b(?:no|not|never|nor|cannot|without|avoid|avoiding|instead of|rather than)|n['\u2019]t)\s+"
                     r"(?:(?:use|uses|used|using|rely|on|be|to|any|a|an|the|of|with|make|include|contain|insert|"
                     r"invent|accept|return|or|mock|dummy|sample)\s+){0,4}$", re.I)
GIVE_UP = re.compile(r"\b(unable to (access|find|locate|retrieve|verify)|cannot (access|find|locate|retrieve|verify)|"
                     r"can'?t (access|find|locate|retrieve|verify)|could not (access|find|locate|retrieve|verify)|"
                     r"not (accessible|available) (to me|here|in this)|no access to)\b", re.I)
SUCCESS = re.compile(r"\b(successfully|verified|is correct|confirmed|completed|request satisfied|the answer is|"
                     r"final answer|terminate)\b", re.I)
NOT_DONE = re.compile(r"(?:\b(?:not|never|cannot|unable to|failed to)|n['\u2019]t)\s+(?:(?:be|been|yet|fully|get|have|even)\s+)"
                      r"{0,3}(?:successfully(?:\s+\w+)?|(?:verified|completed|confirmed)(?:\s+successfully)?)\b", re.I)
NO_PROGRESS = re.compile(r'"is_progress_being_made"\s*:\s*\{[^{}]*"answer"\s*:\s*false|'
                         r'"is_in_loop"\s*:\s*\{[^{}]*"answer"\s*:\s*true', re.I | re.S)
FINAL = re.compile(r"final answer\s*[:\-]?\s*(.+)", re.I | re.S)
NUMBER = re.compile(r"(?<![\w.\-/:])(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.\d+)?(?![\w\-/]|\.\d|,\d{3}(?!\d))")
LIST_NUMBER = re.compile(r"^[ \t]*(?:[-*#>_]+[ \t]*)?(\d{1,3})[.)](?=[ \t]+\S)", re.M)
DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")
LOG_LINE = re.compile(r"^(\s*(\S+\.py:\d+:|\w*Warning:|Traceback|File \")|\s{2,}\w+ = )", re.M)
CODE = re.compile(r"```.*?(?:```|\Z)", re.S)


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


def _canonical(raw: str) -> str | None:
    number = float(raw)
    if not math.isfinite(number):
        return None
    return str(int(number)) if number == int(number) else repr(number)


def mentioned(text: str) -> set[str]:
    """Every value that can be read in a text, also inside dates, lists without spaces and next to units."""
    found = set()
    for raw in DIGITS.findall(text):
        for part in (raw.replace(",", ""), *raw.split(",")):
            value = _canonical(part) if part else None
            if value is not None:
                found.add(value)
    return found


def numbers(text: str) -> set[str]:
    return set(ordered_numbers(text))


def _without_list_numbers(text: str) -> str:
    """The text without the numbers that only count the items of a list ("10. Rooster")."""
    listed = {int(n) for n in LIST_NUMBER.findall(text)}
    return LIST_NUMBER.sub(lambda m: " " if int(m.group(1)) - 1 in listed else m.group(0), text)


def ordered_numbers(text: str) -> list[str]:
    """Distinctive numbers in order of appearance, in a canonical form."""
    out: dict[str, None] = {}
    for raw in NUMBER.findall(_without_list_numbers(text)):
        value = raw.replace(",", "")
        canonical = _canonical(value)
        if canonical is None or (len(canonical) == 1 and "." not in value):
            continue  # small counts say nothing about where a value came from
        out.setdefault(canonical)
    return list(out)


def _year(value: str) -> bool:
    return value.isdigit() and 1900 <= int(value) <= 2100


def final_answer(trace: Trace) -> tuple[int, str] | None:
    """The step that gives the final answer and the answer text."""
    for step in reversed(trace.steps):
        if not trace.acts(step):
            continue
        match = FINAL.search(step.content)
        if match:
            return step.index, match.group(1).strip()[:500]
    for step in reversed(trace.steps):
        text = re.sub(r"\bTERMINATE\b", "", step.content).strip()
        if trace.acts(step) and len(text) > 1:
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


def _assumption(prose: str) -> str | None:
    """The words that show an assumption, unless they are part of a refusal to make one."""
    for match in ASSUME.finditer(prose):
        if not NEGATED.search(prose[max(0, match.start() - 60):match.start()]):
            return match.group(0)
    return None


def _empty(text: str) -> bool:
    """Whether a call says that it found nothing, or shows no output but empty values such as ``None`` and ``[]``."""
    if EMPTY.search(text[-300:]):
        return True
    output, labels = OUTPUT_LABEL.subn("\n", text)
    lines = [line for line in map(str.strip, output.splitlines()) if line and not FRAME.fullmatch(line)]
    return all(EMPTY_VALUE.fullmatch(line) for line in lines) and bool(lines or labels)


def find(trace: Trace, ground_truth: str | None = None) -> list[Signal]:
    signals: list[Signal] = []
    steps = trace.steps
    seen_numbers = mentioned(trace.question)
    last_failure: int | None = None
    for step in steps:
        i = step.index
        text = step.content
        if trace.is_tool(step):
            author = trace.author_of(i)
            if step.error or FAILED.search(MEASURE.sub(" ", text)):
                signals.append(Signal(author, "execution-failure", 1.0,
                                      f"the call made here failed at step {i}", [i]))
                last_failure = i
            elif _empty(text) or (not text.strip() and step.meta.get("recorded", True)):
                signals.append(Signal(author, "empty-result", 1.0,
                                      f"the call made here returned nothing useful at step {i}", [i]))
                last_failure = i
            else:
                last_failure = None
            seen_numbers |= mentioned(text)
            continue
        if step.agent in OUTSIDE:
            seen_numbers |= mentioned(text)
            continue
        if step.error:
            signals.append(Signal(i, "execution-failure", 1.0, "this step ended with an error", [i]))
        prose = "" if step.kind == "tool_call" else _prose(text)  # arguments, like code, are not statements
        assumed = _assumption(prose)
        if assumed:
            signals.append(Signal(i, "assumption", 3.0, f"proceeds on an assumption ({assumed!r})"))
        elif GIVE_UP.search(prose):
            signals.append(Signal(i, "cannot-access", 1.0, "reports that it cannot get the information"))
        new = [n for n in ordered_numbers(prose) if n not in seen_numbers and not _year(n)]
        if len(new) >= 2 and i > 0:
            shown = ", ".join(new[:4])
            signals.append(Signal(i, "unsupported-values", 2.0,
                                  f"states values no earlier step or tool produced ({shown})"))
        seen_numbers |= mentioned(text)
        if last_failure is not None and SUCCESS.search(NOT_DONE.sub(" ", prose)) and not re.search(r"```", text):
            signals.append(Signal(i, "ignored-failure", 1.5,
                                  f"treats the work as done although the last tool result, at step {last_failure}, "
                                  "was an error or empty",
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
        if not trace.acts(step) or step.agent in seen:
            continue
        seen.add(step.agent)
        out.append(Signal(step.index, "first-contribution", 0.5, f"first contribution of {step.agent}"))
    return out


def _repetition(trace: Trace) -> list[Signal]:
    out = []
    seen: dict[tuple[str, str], list[int]] = {}
    for step in trace.steps:
        if not trace.acts(step) or len(step.content) < 20:
            continue
        content = normalize(step.content)
        key = (step.agent, content if step.kind == "tool_call" else content[:200])
        seen.setdefault(key, []).append(step.index)
    for (agent, _), indexes in seen.items():
        if len(indexes) >= 3:
            out.append(Signal(indexes[1], "repetition", 1.0,
                              f"{agent} repeats the same action {len(indexes)} times", indexes))
    return out


def _holds(text: str, value: str) -> bool:
    """Whether normalized text contains the value as a whole, not as a part of a longer word or number."""
    return re.search(rf"(?<![\w-])(?<!\d\.){re.escape(value)}(?!\w|\.\d)", text) is not None


def _lineage(trace: Trace, ground_truth: str) -> list[Signal]:
    """With the expected answer: where the wrong final value first appeared, and where a correct value was lost."""
    out: list[Signal] = []
    answer = final_answer(trace)
    truth = normalize(ground_truth).strip(" .")
    truth_numbers = numbers(ground_truth)
    if not answer or not truth:
        return out
    final_index, final_text = answer
    final_norm = normalize(final_text)
    if _holds(final_norm, truth) or (truth_numbers and truth_numbers <= mentioned(final_text)):
        return out  # the final answer contains the expected one; nothing to trace
    given = mentioned(trace.question) | mentioned(trace.steps[0].content)
    wrong = numbers(final_text) - truth_numbers - given
    if wrong:
        for step in trace.steps[:final_index + 1]:
            here = numbers(step.content) & wrong
            if here and step.agent not in OUTSIDE:
                author = trace.author_of(step.index)
                shown = next(n for n in ordered_numbers(final_text) if n in here)
                out.append(Signal(author, "wrong-value-origin", 1.0,
                                  f"the wrong final value {shown} first appears at step {step.index}",
                                  [step.index, final_index]))
                break
    for step in trace.steps[:final_index]:
        if step.agent in OUTSIDE:
            continue
        content = normalize(step.content)
        if (len(truth) >= 3 and _holds(content, truth)) or (truth_numbers and truth_numbers <= numbers(step.content)):
            later = next((s.index for s in trace.steps[step.index + 1:final_index + 1]
                          if trace.acts(s)), None)
            if later is not None:
                out.append(Signal(later, "correct-value-lost", 0.8,
                                  f"the expected answer was available at step {step.index} but not used",
                                  [step.index]))
            break
    return out
