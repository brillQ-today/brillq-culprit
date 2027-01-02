"""Evidence of wrong decisions that work: every call succeeds, and the task is lost all the same.

It needs tool calls with their names and arguments, as OpenAI, Anthropic and OpenTelemetry logs hold them. What the
agent does and says is compared with the records that its tools returned, with what the user says next, and, when they
are known, with the calls that should have been made."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from .tools import (
    FINISH,
    FLAGS,
    NAMES,
    READ,
    Records,
    alters,
    arguments,
    as_object,
    changes,
    deed,
    hands_over,
    is_quiet,
    nested,
    values,
    verb,
    words,
)
from .trace import OUTSIDE, Signal, Step, Trace

STATE = re.compile(r"\b(?:already|no longer|non-\w+|not (?:pending|open|active|editable|modifiable|eligible|allowed)|status|state|locked|closed|"
                   r"finali[sz]ed|expired|conflict|cannot be \w+|can(?:not|'t) (?:cancel|change|edit|exchange|modify|refund|return|update))\b", re.I)
OBJECTION = re.compile(r"\bi (?:only|just) (?:wanted|meant|needed)\b(?! to (?:ask|check|confirm|find out|know|let you|make sure|say|see|thank|understand|verify))|"
                       r"\b(?:i )?(?:did ?n[o'\u2019]t|never) (?:actually )?(?:ask(?:ed)?|want(?:ed)?|mean(?:t)?|sa(?:y|id)|request(?:ed)?|agree(?:d)?|mention(?:ed)?|approve(?:d)?)\b|"
                       r"\b(?:that|this|it)(?:'s| is| was) (?:not (?:right|correct|what)|wrong|incorrect|a mistake)\b|\bnot what i\b|"
                       r"\bwhy (?:did|would|have) you\b|\b(?:undo|revert|reverse) (?:that|this|it)\b|\byou (?:were not|weren'?t) supposed to\b|\byou should(?: not|n'?t) have\b", re.I)
CLAIM = re.compile(r"\bI(?:['\u2019]ve| have) (?:(?:\w+ly|now|also|just|already) )*(?:booked|cancel+ed|changed|created|deleted|exchanged|modified|paid|"
                   r"purchased|refunded|removed|rescheduled|returned|sent|submitted|transferred|updated)\b", re.I)
EXISTING = re.compile(r"(?:^|_|(?<=[a-z]))(?:id|ID|Id|uuid|sku|ref|reference|(?:account|booking|flight|invoice|order|reservation|ticket|tracking)"
                      r"_?[nN]umber)s?$")  # an argument that names a thing which has to be there
BRINGS_IN = frozenset(["add", "book", "create", "generate", "insert", "open", "put", "register", "save", "schedule", "upload", "write"])  # may name a thing first
NUMBERS = {word: n for n, word in enumerate(["two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"], 2)}
COUNTED = re.compile(rf"(?<![\w$\u20ac\u00a3.,-])(\d{{1,4}}|{'|'.join(NUMBERS)})[ ]+(?:[\w'-]+[ ]+){{0,2}}?({'|'.join(FLAGS).replace('_', ' ')})\b", re.I)


@dataclass
class Call:
    """A call that changes something, and what came of it."""

    step: int
    tool: str
    arguments: dict[str, Any]
    answer: int | None = None  # the step with its result
    at: int = 0  # the place of this result among the steps, when those of a round stand in the order of their calls
    failed: bool = False

    def things(self) -> set[str]:
        """The names of the things the call is about: the values of arguments such as ``order_id``."""
        return {str(v) for k, v in self.arguments.items() if NAMES.search(k) and isinstance(v, (str, int))}


def find_decisions(trace: Trace, failed: dict[int, int]) -> list[Signal]:
    """Wrong decisions that show in the log although no call failed because of them. ``failed`` holds the results that
    say so, each with its call."""
    out: list[Signal] = []
    records = Records()
    made: dict[int, Call] = {}  # calls that change something and wait for their result
    done: dict[str, list[Call]] = {}  # those that worked, by the things they were about
    last: Call | None = None  # the last one that worked since the user spoke
    spoken = False
    authors = trace.authors()
    for at, step in enumerate(trace.in_order()):
        i = step.index
        if trace.is_tool(step):
            call = made.pop(authors[i], None)
            if call is not None:
                call.answer, call.at = i, at
                if i not in failed:
                    last = call
                    for name in call.things():
                        done.setdefault(name, []).append(call)
                elif STATE.search(step.content[:400]):
                    out += _locked_out(call, done, records)
            records.learn(at, step.content)
        elif step.agent in OUTSIDE:
            if step.agent in ("user", "human"):
                if spoken and last is not None and OBJECTION.search(step.content):
                    out.append(Signal(last.step, "objection", 2.5, f"the user objects at step {i} to what was done here", [i]))
                spoken, last = True, None
        elif step.kind == "tool_call":
            if changes(deed(step.tool, arguments(step))):
                call = made[i] = Call(i, step.tool or "", arguments(step))
                out += _against_the_record(call, records)
        else:
            out += _miscounted(step, records)
    calls = set(failed.values())
    return [*out, *_never_ran(trace), *_claimed(trace, calls), *_from_nowhere(trace, calls), *_of_another_thing(trace), *_handed_back(trace)]


def _locked_out(refused: Call, done: dict[str, list[Call]], records: Records) -> Iterator[Signal]:
    """A tool refuses because of the state of a thing, and it was an earlier call that brought it into this state."""
    for name in sorted(refused.things()):
        for call in reversed(done.get(name, [])[-20:]):
            if name in records.latest and records.state(name) == records.state(name, call.at):
                continue  # this call did not change its state
            yield Signal(call.step, "locked-out", 3.0, f"after this call nothing more could be done with {name}: at step "
                         f"{refused.answer} the tool refused {refused.tool}", [refused.answer or refused.step])
            return


def _against_the_record(call: Call, records: Records) -> Iterator[Signal]:
    """Calls that ask for what is there already, or that use something the record says cannot be used."""
    for name in sorted(call.things()):
        record = records.latest.get(name, {})
        others = {k: v for k, v in call.arguments.items() if str(v) != name}
        places = [record, *(v for v in record.values() if isinstance(v, dict))][:50]
        if len(others) > 1 and all(any(k in place and _plain(place[k]) == _plain(v) for place in places) for k, v in others.items()):
            yield Signal(call.step, "already-so", 2.5, f"asks for what {name} already has")
            return
    for value in dict.fromkeys(values(call.arguments)):
        if value in records.off and value not in records.on:  # what the user already has is recorded without the mark
            yield Signal(call.step, "not-available", 1.5, f"uses {value}, which its record marks as not {records.off[value].replace('_', ' ')}")
            return


def _miscounted(step: Step, records: Records) -> Iterator[Signal]:
    """More things are said to be available than the tools listed. Fewer can be a selection."""
    for match in COUNTED.finditer(step.content):
        said = int(match[1]) if match[1].isdigit() else NUMBERS[match[1].lower()]
        most = records.most.get(match[2].lower().replace(" ", "_"))
        if most is not None and said > most:
            yield Signal(step.index, "miscount", 2.5, f"says {match[0]!r}, but the tools list {most} at most")
            return


def _never_ran(trace: Trace) -> Iterator[Signal]:
    """Calls that nothing executed, and what an agent says about them all the same. An agent that passes the task on,
    keeps a note or ends the run needs no result, and a call that was made again is made good."""
    executed = {step.content for step in trace.steps if step.kind == "tool_call" and not step.never_ran}
    corrected = _corrected(trace)
    acts = [step for step in trace.steps if trace.acts(step)]
    last = acts[-1].turn if acts else None
    goes_on = max((n for n, step in enumerate(acts, 1) if step.turn != last), default=0)  # up to here another turn follows the last one
    for n, step in enumerate(acts, 1):
        if not step.never_ran or hands_over(step.tool) or is_quiet(step.tool) or step.content in executed or step.index in corrected:
            continue
        if step.turn == last and n > goes_on:
            if FINISH.isdisjoint(words(step.tool)):
                yield Signal(step.index, "not-executed", 1.0, f"the run ended before this call of {step.tool} was executed")
                return
            continue
        yield Signal(step.index, "not-executed", 2.5, f"this call of {step.tool} was requested and never executed, and the run went on without its result")
        names = [value for value in values(arguments(step)) if len(value) > 2]
        for told in acts[n:n + 100]:
            if told.kind != "message" or told.turn == step.turn:
                continue
            name = next((value for value in names if re.search(rf"(?<!\w){re.escape(value)}(?!\w)", told.content, re.I)), None)
            if name:
                yield Signal(told.index, "answer-without-result", 1.5, f"speaks of {name}, but the call for it at step {step.index} was never executed", [step.index])
                break


def _corrected(trace: Trace) -> set[int]:
    """The changes that were not executed and that came later with a correction, as after a guard has held them back:
    the same tool, the same first argument, and most of the others as they were."""
    found: set[int] = set()
    made: dict[str, list[dict[str, Any]]] = {}  # the later calls by their tool and first argument, the next one last
    for step in reversed(trace.steps):
        given = {key: json.dumps(_plain(value), default=str) for key, value in arguments(step).items()}
        if not given or not alters(step):
            continue
        about = f"{step.tool} {next(iter(given.items()))}"
        if not step.never_ran:
            made.setdefault(about, []).append(given)
        elif any(2 * len(given.items() & later.items()) > len(given) for later in made.get(about, [])[-20:]):
            found.add(step.index)
    return found


def _looks_up(tool: str) -> bool:
    """Whether a tool is known to change nothing."""
    return is_quiet(tool) or verb(tool) in READ


def _claimed(trace: Trace, failed: set[int]) -> Iterator[Signal]:
    """An agent says that it has changed something, and all calls until then only looked something up or failed."""
    calls = [step for step in trace.steps if step.kind == "tool_call" and trace.acts(step)]
    first = next((s.index for s in calls if not (s.never_ran or s.index in failed or _looks_up(deed(s.tool, arguments(s))))), len(trace))
    for step in trace.steps[:first if calls else 0]:
        if trace.acts(step) and step.kind == "message" and (match := CLAIM.search(step.content)):
            yield Signal(step.index, "claimed-change", 2.5, f"says {match[0]!r}, but no call has changed anything")
            return


def _letters(text: str) -> str:
    """Only letters and digits, so that "#W-17" and "w17" are the same."""
    return re.sub(r"[\W_]+", "", text).casefold()


def _from_nowhere(trace: Trace, failed: set[int]) -> Iterator[Signal]:
    """A call names a thing by an id that neither the user nor a tool has mentioned. A look-up that finds it shows that
    the log leaves something out; a log without the question or without results cannot tell."""
    heard = [_letters(trace.question)]
    settled: set[str] = set()  # the names that were looked for already
    if not trace.question:
        return
    for step in trace.steps:
        if step.untold:
            return
        if step.kind != "tool_call" or not trace.acts(step):
            if step.index == 0 or not trace.acts(step):
                heard.append(_letters(step.content))
            continue
        what = deed(step.tool, arguments(step))
        if not BRINGS_IN.isdisjoint(words(what)) or (_looks_up(what) and step.index not in failed):
            continue
        for key, value in arguments(step).items():
            for name in values(value) if EXISTING.search(key) else ():
                plain = _letters(name)
                if not 4 <= len(plain) <= 40 or not any(c.isdigit() for c in plain) or plain in settled:
                    continue
                settled.add(plain)
                # a name is mostly used soon after the user or a tool gave it, so the question and the latest texts come first
                if plain not in heard[0] and not any(plain in text for text in reversed(heard)):
                    heard.append(plain)
                    yield Signal(step.index, "unknown-name", 2.0, f"uses {key} {name}, which neither the user nor a tool has named")


def _shape(name: str) -> str:
    """The kind of a name: "a0" for W17 and for order-204, "a" for an address."""
    return re.sub(r"\d+", "0", re.sub(r"[^\W\d]+", "a", _letters(name)))


def _of_another_thing(trace: Trace) -> Iterator[Signal]:
    """A look-up returns the record of another thing than the one asked for, and an agent goes on with it. A result that
    holds the name asked for somewhere, or that names things in another way, is no such record."""
    wrong: tuple[Step, Any, Any] | None = None
    for step in trace.in_order():
        if step.is_tool and isinstance(step.meta.get("call"), int):
            call = trace.steps[step.meta["call"]]
            found: dict[str, Any] = next((data for _, data in nested(step.content) if isinstance(data, dict)), {})
            for key, asked in arguments(call).items() if _looks_up(deed(call.tool, arguments(call))) else ():
                got = found.get(key)
                if (NAMES.search(key) and isinstance(asked, (str, int)) and isinstance(got, (str, int)) and _shape(str(asked)) == _shape(str(got))
                        and _letters(str(asked)) not in _letters(step.content)):
                    wrong = step, asked, got
        elif wrong is not None and trace.acts(step):
            result, asked, got = wrong
            wrong = None
            if step.tool != result.tool:
                yield Signal(step.index, "other-record", 2.5, f"goes on with the record of {got}, although {asked} was asked for", [result.index])


def _handed_back(trace: Trace) -> Iterator[Signal]:
    """The task is passed to an agent that does nothing but give it back."""
    passed: Step | None = None  # a hand-over after which no other call was made
    for step in trace.steps:
        if step.kind != "tool_call" or not trace.acts(step):
            continue
        if not hands_over(step.tool):
            passed = None
            continue
        if passed is not None and step.agent != passed.agent:
            following = next((s.agent for s in trace.steps[step.index + 1:] if trace.acts(s) and s.agent != step.agent), None)
            if following == passed.agent:
                yield Signal(passed.index, "handed-back", 2.0, f"{step.agent} did nothing with the task and gave it back at step {step.index}", [step.index])
        passed = step


def usual_places(trace: Trace, failed: dict[int, int]) -> list[Signal]:
    """A prior, not evidence: in a run that changes things through tools, the first change is where a wrong decision
    has most often been made; when nothing was changed, it is the hand-over to a person."""
    calls = [step for step in trace.steps if step.kind == "tool_call" and trace.acts(step)]
    change = next((step for step in calls if alters(step) and not step.never_ran and step.index not in failed.values()), None)
    if change is not None:
        return [Signal(change.index, "first-change", 1.5, "the first call that changed something")]
    passed = next((step for step in calls if hands_over(step.tool)), None)
    return [Signal(passed.index, "hand-over", 1.0, "the task was passed on to a person here")] if passed else []


# --- the calls that should have been made ------------------------------------------------------------------


def expected_call(entry: Any) -> tuple[str, dict[str, Any]]:
    """(tool, arguments) of an expected call, in the forms that providers and benchmarks use."""
    if isinstance(entry, dict):
        function = entry.get("function")
        inner: dict[str, Any] = function if isinstance(function, dict) else entry
        given: Any = next((inner[k] for k in ("arguments", "args", "kwargs", "input", "parameters") if inner.get(k) is not None), {})
        given = as_object(given) if isinstance(given, str) else given
        if isinstance(inner.get("name"), str) and isinstance(given, dict):
            return inner["name"], given
    raise ValueError('an expected call looks like {"name": "cancel_order", "arguments": {"order_id": "A17"}}')


def compare(trace: Trace, expected: Iterable[Any], failed: dict[int, int]) -> list[Signal]:
    """The first call that was made although it was not to be made, or the place where an expected one was given up.
    Calls that only read are left out on both sides."""
    left = [call for call in map(expected_call, expected) if _counts(*call)]
    wanted = list(left)
    calls = [Call(s.index, s.tool or "", arguments(s), failed=s.index in failed.values() or s.never_ran) for s in trace.steps
             if s.kind == "tool_call" and trace.acts(s) and _counts(s.tool, arguments(s))]
    for call in calls:
        if call.failed:
            continue
        match = next((w for w in left if w[0] == call.tool and not _differences(w[1], call.arguments)), None)
        if match is None:
            return [Signal(call.step, "unexpected-call", 3.0, _why(trace, call, [w[1] for w in wanted if w[0] == call.tool]))]
        left.remove(match)
    if not left:
        return []
    tool = left[0][0]
    tried = [c.step for c in calls if c.tool == tool and c.failed]
    passed = [c.step for c in calls if hands_over(c.tool)]
    last = [s.index for s in trace.steps if trace.acts(s)]
    place, how = ((tried[0], "it was tried here and failed") if tried else (passed[0], "the task was passed on here") if passed
                  else (last[-1], "the run ended here without it") if last else (None, ""))
    return [] if place is None else [Signal(place, "missing-call", 2.5, f"the expected call of {tool} was never made; {how}")]


def _counts(tool: str | None, given: dict[str, Any]) -> bool:
    """Whether a call belongs to the comparison: everything but calls that read, wait or keep notes."""
    what = deed(tool, given)
    return hands_over(what) or changes(what) or not _looks_up(what)


def _plain(value: Any) -> Any:
    """A value for a comparison that does not depend on capitals, spaces around it, or 5 against 5.0 and "5"."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    try:
        return float(value)
    except (TypeError, ValueError):
        return str(value).strip().casefold()


def _differences(expected: dict[str, Any], made: dict[str, Any]) -> list[str]:
    """The arguments whose values differ. Lists may come in another order, but lists of one length move together."""
    def ordered(given: dict[str, Any]) -> dict[str, Any]:
        plain = {k: _plain(given.get(k)) for k in expected}
        by_length: dict[int, list[str]] = {}
        for k, v in plain.items():
            if isinstance(v, list) and len(v) > 1:
                by_length.setdefault(len(v), []).append(k)
        for keys in by_length.values():
            rows = sorted(zip(*(plain[k] for k in keys)), key=repr)
            plain.update({k: [row[n] for row in rows] for n, k in enumerate(keys)})
        return plain
    ours, theirs = ordered(expected), ordered(made)
    return [k for k in expected if ours[k] != theirs[k]]


def _why(trace: Trace, call: Call, wanted: list[dict[str, Any]]) -> str:
    """How the call differs from the closest expected one, and who brought the wrong value in."""
    if not wanted:
        return f"{call.tool} was not to be called"
    closest = min(wanted, key=lambda w: len(_differences(w, call.arguments)))
    wrong = _differences(closest, call.arguments)
    if not wrong:
        return f"{call.tool} was called once too often"
    shown = "; ".join(f"{k} is {_short(call.arguments.get(k))}, expected {_short(closest[k])}" for k in wrong[:3])
    right = set(values(closest))
    strange = next((v for k in wrong for v in values(call.arguments.get(k)) if v not in right and len(v) > 2), None)
    origin = next((s for s in trace.steps[:call.step] if strange is not None and strange.casefold() in s.content.casefold()), None)
    if origin is None or trace.is_tool(origin):
        return shown
    return f"{shown}; {_short(strange)} was first named by {origin.agent} at step {origin.index}"


def _short(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 60 else text[:57] + "..."
