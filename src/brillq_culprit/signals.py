"""Evidence of failure in a trace. Each signal points at the step responsible for it (for a tool
result, the step that made the call) with a weight and a reason a person can check."""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from .decisions import compare, find_decisions, usual_places
from .tools import (
    arguments,
    failures,
    flagged,
    group,
    is_empty,
    is_named,
    is_silent,
    nested,
    says_nothing_found,
    values,
    words,
)
from .trace import Signal, Trace

ASSUME = re.compile(r"\b(let'?s assume|let us assume|assum(e|ing) (that|we|the)|hypothetical(ly)?|simulat(e|ed|ing) "
                    r"(the|some|a|data|values|results)|placeholder|mock (data|values)|dummy (data|values)|sample data|"
                    r"for (demonstration|illustration) purposes|made[- ]up|fabricat\w+|we('ll| will) (use|proceed with) "
                    r"(an? )?(estimate|approximation)|approximat(e|ion) (value|data)|based on (my|general) knowledge|"
                    r"without (actual|real) (data|access))\b", re.I)
NEGATED = re.compile(r"(?:\b(?:no|not|never|nor|cannot|without|avoid|avoiding|instead of|rather than)|n['\u2019]t)\s+"
                     r"(?:(?:use|uses|used|using|rely|on|be|to|any|a|an|the|of|with|make|include|contain|insert|"
                     r"invent|accept|return|or|mock|dummy|sample)\s+){0,4}$", re.I)
GIVE_UP = re.compile(r"\b((?:unable to|cannot|can['\u2019]?t|could not|couldn['\u2019]t) (?:directly )?(?:access|fetch|find|locate|look up|obtain|retrieve|verify)|"
                     r"not (accessible|available) (to me|here|in this)|no access to)\b", re.I)
SUCCESS = re.compile(r"\b(successfully|verified|is correct|confirmed|completed|request satisfied|the answer is|"
                     r"final answer|terminate)\b", re.I)
NOT_DONE = re.compile(r"(?:\b(?:not|never|cannot|unable to|failed to)|n['\u2019]t)\s+(?:(?:be|been|yet|fully|get|have|even)\s+)"
                      r"{0,3}(?:successfully(?:\s+\w+)?|(?:verified|completed|confirmed)(?:\s+successfully)?)\b", re.I)
NOTHING = re.compile(r"\b(?:no|none|nobody|nothing|nowhere|not|never|neither|nor|zero|empty|without)\b|n['\u2019]t\b|(?<![\w.,])0(?![\w]|[.,]\d)", re.I)  # says that there is none
NO_PROGRESS = re.compile(r'"is_progress_being_made"\s*:\s*\{[^{}]*"answer"\s*:\s*false|'
                         r'"is_in_loop"\s*:\s*\{[^{}]*"answer"\s*:\s*true', re.I | re.S)
FINAL = re.compile(r"final answer\s*[:\-]?\s*(.+)", re.I | re.S)
APART = re.compile(r"(?:(?<=\d)[\u00a0\u2009\u202f]|(?:(?<=[$\u20ac\u00a3]\d)|(?<=[$\u20ac\u00a3]\d\d)|(?<=[$\u20ac\u00a3]\d{3})) )"
                   r"(?=\d{3}(?!\d))")  # the space between thousands: a hard one, or any after a currency sign, as in $2 701.89
NUMBER = re.compile(r"(?<![\w.\-/:])(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.\d+)?(?![\w\-/]|\.\d|,\d{3}(?!\d))")
LIST_NUMBER = re.compile(r"^[ \t]*(?:[-*#>_]+[ \t]*)?(\d{1,3})[.)](?=[ \t]+\S)", re.M)
DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")
LOG_LINE = re.compile(r"^(\s*(\S+\.py:\d+:|\w*Warning:|Traceback|File \")|\s{2,}\w+ = )", re.M)
CODE = re.compile(r"```.*?(?:```|\Z)", re.S)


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
    for raw in DIGITS.findall(APART.sub(",", text)):
        for part in (raw.replace(",", ""), *raw.split(",")):
            value = _canonical(part) if part else None
            if value is not None:
                found.add(value)
    return found


def numbers(text: str) -> set[str]:
    return set(stated_numbers(text))


def _without_list_numbers(text: str) -> str:
    """The text without the numbers that only count the items of a list ("10. Rooster")."""
    listed = {int(n) for n in LIST_NUMBER.findall(text)}
    return LIST_NUMBER.sub(lambda m: " " if int(m.group(1)) - 1 in listed else m.group(0), text)


def stated_numbers(text: str) -> dict[str, str]:
    """Distinctive numbers in order of appearance: each in a canonical form, and as the text writes it."""
    out: dict[str, str] = {}
    text = _without_list_numbers(text)
    for found in NUMBER.finditer(APART.sub(",", text)):  # every character keeps its place
        value = found[0].replace(",", "")
        canonical = _canonical(value)
        if canonical is None or (len(canonical) == 1 and "." not in value):
            continue  # small counts say nothing about where a value came from
        out.setdefault(canonical, text[found.start():found.end()])
    return out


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


def find(trace: Trace, ground_truth: str | None = None, *, expected_calls: Iterable[Any] | None = None,
         silent_tools: Iterable[str] = ()) -> list[Signal]:
    """The evidence in a run. ``expected_calls`` are the calls that should have been made, ``silent_tools`` names
    tools whose empty result is right; tools that change something or keep a note are known to be silent."""
    signals: list[Signal] = []
    steps = trace.steps
    silent_tools = tuple(silent_tools)
    failed = failures(trace)
    made_good = _made_good(trace, failed)
    authors, rounds = trace.authors(), trace.rounds()
    known = _Values(trace.question)
    supposed = any(ASSUME.search(text) for text in (trace.question, *(s.content for s in steps if s.agent in ("user", "human"))))
    last = -1  # the latest round of results, and which of them failed, were empty, and told something
    broken: list[int] = []
    empty: list[int] = []
    good: list[int] = []
    for step in trace.in_order():
        i = step.index
        text = step.content
        if trace.outside(step):
            known.add(text)
            continue
        if trace.is_tool(step):
            if rounds[i] != last:
                last, broken, empty, good = rounds[i], [], [], []
            author = authors[i]
            call = steps[author] if steps[author].tool else step
            if i in failed:
                later = author in made_good
                signals.append(Signal(author, "execution-failure", 0.25 if later else 1.0,
                                      f"the call made here failed at step {i}" + (", and a later one worked" if later else ""), [i]))
                broken.append(i)
            elif ((says_nothing_found(text) and not is_named(call, silent_tools))
                  or (not is_silent(call, silent_tools) and (is_empty(text) or (not text.strip() and step.meta.get("recorded", True))))):
                signals.append(Signal(author, "empty-result", 1.0,
                                      f"the call made here returned nothing useful at step {i}", [i]))
                empty.append(i)
            else:
                good.append(i)
            known.learn(text)
            continue
        if step.error:
            signals.append(Signal(i, "execution-failure", 1.0, "this step ended with an error", [i]))
        prose = "" if step.kind == "tool_call" else _prose(text)  # arguments, like code, are not statements
        assumed = _assumption(prose)
        if assumed:
            signals.append(Signal(i, "assumption", 1.0 if supposed else 3.0, f"proceeds on an assumption ({assumed!r})" + (", as the user asked" if supposed else "")))
        elif GIVE_UP.search(prose):
            signals.append(Signal(i, "cannot-access", 0.25 if broken and all(authors[n] in made_good for n in broken) else 1.0,
                                  "reports that it cannot get the information"))
        stated = stated_numbers(prose)
        new = [n for n in stated if n not in known.seen and not _year(n)]
        new = known.unexplained(new, list(stated)) if new and i > 0 else []
        if new:
            shown = ", ".join(stated[n] for n in new[:4])
            signals.append(Signal(i, "unsupported-values", 2.0 if len(new) > 1 else 1.0,
                                  f"states {'values' if len(new) > 1 else 'a value'} no earlier step or tool produced ({shown})"))
        known.add(text)
        if NOTHING.search(prose):
            empty = []  # the agent says that there was nothing, which is what an empty result tells
        ignored = [n for n in broken if authors[n] not in made_good] or ([] if good else empty)
        if ignored and SUCCESS.search(NOT_DONE.sub(" ", prose)) and "```" not in text and not GIVE_UP.search(prose):
            which = "one of the last tool results" if len(broken) + len(empty) + len(good) > 1 else "the last tool result"
            signals.append(Signal(i, "ignored-failure", 1.5,
                                  f"treats the work as done although {which}, at step {ignored[0]}, was an error or empty", [ignored[0]]))
        if NO_PROGRESS.search(text):
            previous = next((j for j in range(i - 1, -1, -1) if steps[j].agent != step.agent
                             and not trace.is_tool(steps[j])), None)
            if previous is not None:
                signals.append(Signal(previous, "no-progress", 1.0,
                                      f"the system reported no progress or a loop at step {i}", [i]))
    signals += _repetition(trace)
    signals += _first_contributions(trace)
    signals += find_decisions(trace, failed)
    signals += usual_places(trace, failed) if expected_calls is None else compare(trace, expected_calls, failed)
    if ground_truth:
        signals += _lineage(trace, ground_truth)
    return signals


def _made_good(trace: Trace, failed: dict[int, int]) -> set[int]:
    """The failed calls that the agent made good: once the failure was there, it requested a call of the same tool, or
    of one with the same purpose (``find_user_by_email``, ``find_user_by_name``), and that one worked. What works beside
    a failure makes nothing good. Programs that a tool runs are not compared."""
    worked: dict[tuple[str, ...], int] = {}  # the last call with this purpose that worked
    broken: list[tuple[int, int, tuple[str, ...]]] = []
    for step, author in zip(trace.steps, trace.authors()):
        call = trace.steps[author]
        given = list(values(arguments(call))) if author != step.index else []
        if not given or any(len(value) > 200 or "\n" in value for value in given):
            continue
        purpose = tuple(words(call.tool)[:2])
        if step.index in failed:
            broken.append((step.index, author, purpose))
        else:
            worked[purpose] = max(author, worked.get(purpose, author))
    return {author for result, author, purpose in broken if worked.get(purpose, -1) > result}


class _Values:
    """The values that a run has shown so far, and whether another one can be worked out from them."""

    def __init__(self, text: str) -> None:
        self.seen: set[str] = set()
        self.cents: set[int] = set()
        self.counts: set[int] = set()  # how many things the tools listed, and how many of them were available
        self.fields: dict[str, set[int]] = {}  # the amounts under each field name in the results of tools
        self.add(text)

    def learn(self, result: str) -> None:
        """The values in the result of a tool, and what can be counted and compared in it when it is JSON."""
        self.add(result)
        for key, data in nested(result):
            items = group(data)
            if items:
                self.counts |= {100 * len(items), *(100 * count for _, count in flagged(items))}
            elif key and isinstance(data, (int, float)) and not isinstance(data, bool) and abs(data) < 1e9:
                self.fields.setdefault(key, set()).add(round(100 * data))

    def add(self, text: str) -> None:
        new = mentioned(text) - self.seen
        self.seen |= new
        self.cents |= {_cents(n) for n in new if len(n) < 12} - {0}

    def unexplained(self, new: list[str], stated: list[str]) -> list[str]:
        """Those of the new values that nobody could have worked out: neither the sum or the difference of two values
        that were there, nor the sum of values stated one after another, nor a count, nor an amount rounded to a whole
        number. In a log full of numbers almost everything is the sum of some two, so there one of the two has to be
        stated beside it, or both have to be amounts of the same field, such as two prices."""
        listed = [_cents(n) for n in stated if len(n) < 12][:100]
        beside = set(listed) if len(self.cents) > 100 else self.cents
        alike = [amounts for amounts in self.fields.values() if 1 < len(amounts) <= 100]
        sums = set()
        for start, total in enumerate(listed):
            for value in listed[start + 1:start + 25]:
                total += value
                sums.add(total)
        def worked_out(value: int) -> bool:
            return (value in sums or value in self.counts
                    or (value >= 10000 and value % 100 == 0 and not self.cents.isdisjoint(range(value - 99, value + 100)))
                    or any(value - one in self.cents or value + one in self.cents or one - value in self.cents
                           for one in beside if one != value)
                    or any(value + one in amounts for amounts in alike for one in amounts))
        return [n for n in new if len(n) >= 12 or not worked_out(_cents(n))]


def _cents(value: str) -> int:
    return round(float(value) * 100)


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
    """A loop: an agent makes the same call with the same result, or says the same in a row, three times or more. Running
    the same tests after every change is none. The second time is the first one that brought nothing."""
    results: dict[int, list[str]] = {}
    for step, author in zip(trace.steps, trace.authors()):
        if trace.is_tool(step):
            results.setdefault(author, []).append(normalize(step.content))
    times: dict[tuple[str, ...], list[int]] = {}
    last: dict[str, tuple[str, list[int]]] = {}  # the last words of every agent, and the steps at which it said them in a row
    for step in trace.steps:
        if not trace.acts(step) or len(step.content) < 20:
            continue
        content = normalize(step.content)
        if step.kind == "tool_call":
            times.setdefault((content, *results.get(step.index, [])), []).append(step.index)
        elif step.agent in last and last[step.agent][0] == content[:200]:
            last[step.agent][1].append(step.index)
        else:
            last[step.agent] = content[:200], times.setdefault((step.agent, str(step.index)), [step.index])
    return [Signal(indexes[1], "repetition", 1.0, f"{trace.steps[indexes[1]].agent} repeats the same {len(indexes)} times and gets no further", indexes)
            for indexes in times.values() if len(indexes) >= 3]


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
    told = [step for step in trace.in_order() if step.index <= final_index and not trace.outside(step)]
    if wrong:
        for step in told:
            here = numbers(step.content) & wrong
            if here:
                author = trace.author_of(step.index)
                shown = next(written for n, written in stated_numbers(final_text).items() if n in here)
                out.append(Signal(author, "wrong-value-origin", 1.0,
                                  f"the wrong final value {shown} first appears at step {step.index}",
                                  [step.index, final_index]))
                break
    for step in told[:-1]:
        content = normalize(step.content)
        if (len(truth) >= 3 and _holds(content, truth)) or (truth_numbers and truth_numbers <= numbers(step.content)):
            later = next(s.index for s in trace.steps[step.index + 1:final_index + 1] if trace.acts(s))
            out.append(Signal(later, "correct-value-lost", 0.8,
                              f"the expected answer was available at step {step.index} but not used", [step.index]))
            break
    return out
