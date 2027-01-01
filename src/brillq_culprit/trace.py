"""Traces of agent runs as a flat list of steps, read from chat logs (OpenAI, Anthropic, Gemini, LangChain,
Pydantic AI, AutoGen and similar), OpenTelemetry GenAI spans or plain JSON lines.

A requested call and its execution are joined by the id of the call, inside their own run. A call that was
requested and never ran stays in the trace and says so."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

TOOL_AGENT = re.compile(r"(terminal|executor|computer|tool|function|code_?runner|python_?repl|sandbox|shell)", re.I)
PERSON = re.compile(r"(expert|scientist|engineer|analyst|researcher|developer|designer|architect|specialist)$", re.I)
OUTSIDE = frozenset({"human", "user", "system", "developer"})  # roles that are not agents of the run
MODEL_CALLS = ("chat", "text_completion", "generate_content")
CALLS = frozenset({"tool_use", "server_tool_use", "mcp_tool_use", "tool_call", "function_call", "custom_tool_call"})
RESULTS = frozenset({"tool_result", "web_search_tool_result", "mcp_tool_result", "tool_call_response", "tool_return",
                     "retry_prompt", "function_call_output", "custom_tool_call_output"})
TEXTS = {"text": "", "input_text": "", "output_text": "", "refusal": "", "user_prompt": "user", "system_prompt": "system"}
ROLES = {"human": "user", "ai": "assistant", "system": "system", "tool": "tool", "function": "function",  # LangChain
         "request": "user", "response": "assistant"}  # Pydantic AI
RUN_IDS = ("trace_id", "run_id", "conversation_id", "session_id", "thread_id")
LISTS = ("history", "messages", "steps", "contents")
UNREADABLE = ('expected a list of messages with "content" and "name" or "role", {"history": [...]}, '
              '{"messages": [...]}, OTLP JSON or JSON lines')


@dataclass
class Step:
    index: int
    agent: str
    content: str
    kind: str = "message"  # message, tool_call, tool_result
    tool: str | None = None
    error: bool = False
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def is_tool(self) -> bool:
        return self.kind == "tool_result"

    @property
    def never_ran(self) -> bool:
        """Whether this is a call that was requested and that the log never shows being executed."""
        return self.kind == "tool_call" and self.meta.get("ran") is False

    @property
    def untold(self) -> bool:
        """Whether the log leaves out what was said or returned here, as OpenTelemetry does unless told otherwise."""
        return self.meta.get("recorded") is False

    @property
    def turn(self) -> Any:
        """What all steps of one message, or of one span, have in common."""
        return self.meta.get("message", self.meta.get("span", self.index))


@dataclass
class Signal:
    """Evidence of a mistake at a step, with a weight and a reason that a person can check."""

    step: int
    kind: str
    weight: float
    reason: str
    evidence: list[int] = field(default_factory=list)  # steps that show it


@dataclass
class Trace:
    steps: list[Step]
    question: str = ""
    final_answer: str | None = None
    tool_agents: set[str] = field(default_factory=set)

    def __len__(self) -> int:
        return len(self.steps)

    def is_tool(self, step: Step) -> bool:
        return step.is_tool or step.agent in self.tool_agents

    def acts(self, step: Step) -> bool:
        """Whether an agent of the run took this step, not a tool, the user or a system prompt. A span that only tells
        that an agent was called, without a word of it, is no act."""
        called = step.untold and step.meta.get("operation") == "invoke_agent" and not step.error
        return not self.is_tool(step) and step.agent not in OUTSIDE and not called

    def outside(self, step: Step) -> bool:
        """Whether this is the user, a system prompt, or the opening message, which is the task even when a tool gives it."""
        return not self.acts(step) and (not self.is_tool(step) or (step.index == 0 and step.kind == "message"))

    def agents(self) -> list[str]:
        """Agents that act (tool agents, the user and system prompts excluded), in order of first appearance."""
        return list(dict.fromkeys(step.agent for step in self.steps if self.acts(step)))

    def authors(self) -> list[int]:
        """The step responsible for every step: itself, or for a tool result the step that made
        the call (without call ids, the latest acting step before it)."""
        out: list[int] = []
        latest: int | None = None
        for i, step in enumerate(self.steps):
            call = step.meta.get("call") if self.is_tool(step) else i
            out.append(call if isinstance(call, int) else i if latest is None else latest)
            if self.acts(step):
                latest = i
        return out

    def author_of(self, index: int) -> int:
        """The step responsible for step ``index``, as ``authors`` tells it for all of them."""
        return self.authors()[index]


# --- what a message holds ------------------------------------------------------------------------------------

class Part(NamedTuple):
    """One thing in a message: a text, a requested call, or the result of one."""

    kind: str  # text, call, result
    text: str  # the words, the arguments, the output
    id: str = ""  # of the call
    name: str = ""  # the tool, or the speaker when the part itself says who speaks
    failed: bool = False


def _first(data: dict[str, Any], *keys: str) -> Any:
    return next((data[key] for key in keys if data.get(key) is not None), None)


def _agent_name(raw: str) -> str:
    """'Orchestrator (thought)' and 'Orchestrator (-> WebSurfer)' are the Orchestrator."""
    return (raw.partition("(")[0] if raw.rstrip().endswith(")") else raw).strip() or raw


def _text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(block if isinstance(block, str) else str(_first(block, "text", "content", "refusal") or "") for block in content
                         if isinstance(block, str) or (isinstance(block, dict) and block.get("type") in TEXTS))
    return json.dumps(content, ensure_ascii=False)


def _arguments(value: Any) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _call(data: dict[str, Any], call_id: Any = None) -> Part:
    return Part("call", _arguments(_first(data, "arguments", "args", "input")),
                str(call_id or _first(data, "call_id", "tool_call_id", "id") or ""), str(_first(data, "name", "tool_name") or "tool"))


def _result(data: dict[str, Any]) -> Part:
    output = _first(data, "content", "output", "response", "result")
    text = _text(output)
    if not text.strip() and isinstance(output, list):  # a picture or a list of hits is not an empty result
        text = "\n".join(" ".join(str(v) for v in (f"[{b['type']}]", b.get("title"), b.get("url")) if v)
                         if isinstance(b, dict) and "type" in b else _arguments(b) for b in output)
    return Part("result", text, str(_first(data, "tool_use_id", "tool_call_id", "call_id", "id") or ""), str(_first(data, "name", "tool_name") or ""),
                bool(data.get("is_error") or data.get("error") or data.get("status") == "error" or data.get("part_kind") == "retry-prompt"))


def _part(block: Any) -> Part | None:
    """A block of content in the forms of providers and frameworks, or None for one that holds neither words nor a call."""
    if not isinstance(block, dict):
        return Part("text", block) if isinstance(block, str) else None
    for key, read in (("functionCall", _call), ("function_call", _call), ("functionResponse", _result), ("function_response", _result)):
        if isinstance(block.get(key), dict):  # Gemini
            return read(block[key])
    kind = str(_first(block, "type", "part_kind") or "").replace("-", "_")
    if kind in CALLS or (not kind and "name" in block and "arguments" in block):  # AutoGen writes no type
        return _call(block)
    if kind in RESULTS or (not kind and "call_id" in block):
        return _result(block)
    if kind in TEXTS or (not kind and "text" in block and not block.get("thought")):
        return Part("text", _text(_first(block, "text", "content", "refusal")), name=TEXTS.get(kind, ""))
    return None


def _role(message: dict[str, Any]) -> str:
    """Who speaks, in the words of OpenAI. LangChain and Pydantic AI tell it by the type of the message, Gemini says "model"."""
    kind = re.sub(r"message(chunk)?$", "", str(_first(message, "type", "kind") or ""), flags=re.I).lower()
    role = str(message.get("role") or ROLES.get(kind, ""))
    return "assistant" if role == "model" else role


def _parts(message: dict[str, Any]) -> list[Part]:
    """What a message holds, in order. Texts beside each other are one; a call that is written twice, as LangChain does
    with the calls of Anthropic models, counts once."""
    if message.get("type") in CALLS:
        return [_call(message)]
    if message.get("type") in RESULTS:
        return [_result(message)]
    content = _first(message, "content", "parts", "refusal")
    found = [p for b in content if (p := _part(b))] if isinstance(content, list) else [Part("text", _text(content))]
    if _role(message) in ("tool", "function") and not any(p.kind == "result" for p in found):
        return [_result(message)]
    more = message if message.get("tool_calls") or message.get("function_call") else message.get("additional_kwargs") or {}
    written = {p.id for p in found if p.kind == "call" and p.id}
    listed = [_call(c.get("function") or c.get("custom") or c, c.get("id")) for c in more.get("tool_calls") or []]
    found += [p for p in listed + ([_call(more["function_call"])] if more.get("function_call") else []) if p.id not in written]
    merged: list[Part] = []
    for part in found:
        if merged and part.kind == merged[-1].kind == "text" and part.name == merged[-1].name:
            merged[-1] = part._replace(text=f"{merged[-1].text}\n{part.text}")
        else:
            merged.append(part)
    return merged


def _unwrapped(entry: dict[str, Any]) -> dict[str, Any]:
    """LangChain saves a message as {"type": "ai", "data": {...}} or as {"lc": 1, "id": [..., "AIMessage"], "kwargs": {...}}."""
    inner = entry.get("kwargs") if "lc" in entry else None if "content" in entry else entry.get("data")
    if not isinstance(inner, dict):
        return entry
    return {"type": str((entry.get("id") or [""])[-1]) if "lc" in entry else entry.get("type"), **inner}


def _is_message(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    message = _unwrapped(entry)
    return any(key in message for key in ("name", "agent", "source", "role", "content", "parts")) or message.get("type") in CALLS | RESULTS


# --- which result belongs to which call ----------------------------------------------------------------------

@dataclass(eq=False)
class _Request:
    """A call that waits for its result."""

    run: str
    part: Part
    place: int  # the message or the span that asks for it
    step: Step | None = None


def _alike(asked: str, given: str) -> int:
    """How well the arguments of a request and of an execution agree: 3 they are the same, 2 what both name is the same,
    1 one side does not say, 0 they differ."""
    if not asked.strip() or not given.strip():
        return 1
    loaded = []
    for text in (asked, given):
        try:
            loaded.append(json.loads(text))
        except (ValueError, RecursionError):
            loaded.append(text.strip())
    a, b = loaded
    if a == b != "":
        return 3
    if not a or not b:
        return 1
    shared = a.keys() & b.keys() if isinstance(a, dict) and isinstance(b, dict) else ()
    return 2 if shared and all(a[key] == b[key] for key in shared) else 0


def _spelled(tool: str, arguments: str) -> str:
    """A call in a form in which the same arguments look the same."""
    try:
        return f"{tool}({json.dumps(json.loads(arguments), sort_keys=True)})"
    except (ValueError, RecursionError):
        return f"{tool}({arguments.strip()})"


class _Calls:
    """The requested calls of every run that wait for a result."""

    def __init__(self) -> None:
        self.waiting: dict[str, dict[int, _Request]] = {}  # of every run, in the order in which they were asked for
        self.named: dict[tuple[str, str, str], list[_Request]] = {}  # the same by their id, by the whole call, and by the tool
        self.count: dict[str, int] = {}
        self.answered: set[str] = set()  # runs that show the result of some call

    def ask(self, request: _Request) -> _Request:
        self.waiting.setdefault(request.run, {})[id(request)] = request
        part = request.part
        for what, name in {("id", part.id), ("call", _spelled(part.name, part.text)), ("tool", part.name), ("tool", "")}:
            self.named.setdefault((request.run, what, name), []).append(request)
        self.count[request.run] = self.count.get(request.run, 0) + 1
        return request

    def _open(self, run: str, what: str, name: str) -> list[_Request]:
        """The requests with this id, call or tool that still wait."""
        waiting = self.waiting.get(run, {})
        found = self.named[run, what, name] = [r for r in self.named.get((run, what, name), []) if id(r) in waiting]
        return found

    def close(self, request: _Request) -> None:
        """Note that a request has its result."""
        self.answered.add(request.run)
        self.waiting[request.run].pop(id(request), None)

    def answer(self, run: str, result: Part, arguments: str = "") -> _Request | None:
        """The request that a result or an execution belongs to: the one with its id. Where one side has no id, the same
        tool with the same arguments, then the order, and never the name of the tool alone when the arguments differ.
        When an id or a call was used twice, the latest message that asks for it is meant."""
        fitting = self._open(run, "id", result.id) if result.id else []
        if not fitting and arguments.strip():
            fitting = [r for r in self._open(run, "call", _spelled(result.name, arguments)) if not (result.id and r.part.id)]
        if not fitting:
            fitting = [r for r in self._open(run, "tool", result.name) if not (result.id and r.part.id)]
            if arguments.strip():
                level = [(_alike(r.part.text, arguments), r) for r in fitting[-200:]]  # of hundreds, the latest are meant
                best = max((agree for agree, _ in level), default=0)
                fitting = [r for agree, r in level if best and agree == best]
        if not fitting:
            return None
        found = next(r for r in fitting if r.place == fitting[-1].place)
        self.close(found)
        return found

    def never_ran(self) -> list[_Request]:
        """The requests without a result. A run that shows no result at all says nothing about them, unless it made one call only."""
        return [r for run, waiting in self.waiting.items() if run in self.answered or self.count[run] == 1 for r in waiting.values()]


# --- chat messages -------------------------------------------------------------------------------------------

def _add(steps: list[Step], agent: str, content: str, kind: str = "message", tool: str | None = None,
         error: bool = False, **meta: Any) -> Step:
    # half of a surrogate pair, left by a tool that cut an emoji in two, cannot be printed or saved
    content = content.encode("utf-8", "replace").decode("utf-8")
    step = Step(len(steps), agent, content, kind, tool, error, meta)
    steps.append(step)
    return step


def from_messages(messages: list[dict[str, Any]], *, question: str = "",
                  tool_agents: set[str] | None = None) -> Trace:
    """Chat messages with an agent ``name`` (AutoGen, Magentic-One, CaptainAgent, Who&When) or plain messages of
    OpenAI, Anthropic, Gemini, LangChain and Pydantic AI. Tool calls become steps of the calling agent; tool results
    become tool steps that point at their call. ``meta["message"]`` of a step is the position of its message in the list."""
    if messages and not any(_is_message(m) for m in messages):
        raise ValueError(f"no messages found in the log: {UNREADABLE}")
    steps: list[Step] = []
    tool_agents = set(tool_agents or set())
    calls = _Calls()
    strays: list[tuple[Step, str, str]] = []  # results that belong to no call: the step, its run, its tool
    for position, entry in enumerate(messages):
        if not isinstance(entry, dict) or entry.get("type") == "reasoning":
            continue
        message = _unwrapped(entry)
        request = message.get("type") in CALLS  # its name is the name of the tool
        raw_name = str((None if request else message.get("name")) or message.get("agent") or message.get("source")
                       or _role(message) or ("assistant" if request else "unknown"))
        agent = _agent_name(raw_name)
        meta: dict[str, Any] = {"raw": raw_name, "message": position}
        run = str(_first(message, *RUN_IDS) or "")
        parts = _parts(message) or [Part("text", "")]
        for part in parts:
            if part.kind == "result":
                asked = calls.answer(run, part)
                if asked is not None and asked.step is not None:
                    tool = asked.part.name
                    _add(steps, tool, part.text, "tool_result", tool, part.failed, **meta, call=asked.step.index)
                else:
                    tool = part.name or "tool"
                    strays.append((_add(steps, tool, part.text, "tool_result", tool, part.failed, **meta), run, part.name))
            elif part.kind == "call":
                calls.ask(_Request(run, part, position, _add(steps, agent, f"{part.name}({part.text})", "tool_call", part.name, **meta)))
            elif part.text.strip() or len(parts) == 1:
                _add(steps, part.name or agent, part.text, **meta)
    for left in calls.never_ran():
        if left.step is not None and not any(run == left.run and name in ("", left.part.name) and stray.index > left.step.index
                                             for stray, run, name in strays):
            left.step.meta["ran"] = False
    for step in steps:
        if step.kind == "message" and TOOL_AGENT.search(step.agent) and not PERSON.search(step.agent):
            tool_agents.add(step.agent)
    if not question:
        opening = next((s for s in steps if s.agent not in ("system", "developer")), None)
        if opening is not None and opening.agent in ("human", "user"):
            question = opening.content
    return Trace(steps, question.strip(), None, tool_agents)


# --- OpenTelemetry -------------------------------------------------------------------------------------------

def _attribute(value: Any) -> Any:
    """The plain value of an OTLP attribute."""
    if not isinstance(value, dict) or not value:
        return None
    kind, content = next(iter(value.items()))
    if kind == "arrayValue":
        return [_attribute(v) for v in (content or {}).get("values", [])]
    if kind == "kvlistValue":
        return {v.get("key"): _attribute(v.get("value")) for v in (content or {}).get("values", [])}
    return int(content) if kind == "intValue" else content


def _genai_messages(value: Any) -> list[dict[str, Any]] | None:
    """The messages in a GenAI attribute (structured or JSON text), or None when it is something else."""
    if isinstance(value, str) and value.lstrip()[:1] in ("[", "{"):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if isinstance(value, dict):
        value = [value]
    if isinstance(value, list) and value and all(isinstance(m, dict) and ("parts" in m or "role" in m) for m in value):
        return value
    return None


def _genai_parts(value: Any) -> list[Part]:
    """What a GenAI attribute holds: messages, or plain text."""
    messages = _genai_messages(value)
    return [Part("text", _arguments(value))] if messages is None else [part for message in messages for part in _parts(message)]


def _history(parts: list[Part]) -> dict[Part, Part]:
    """The requests in the messages that a model was given, each with the result that follows it there."""
    calls = _Calls()
    found = {}
    for place, part in enumerate(parts):
        if part.kind == "call":
            calls.ask(_Request("", part, place))
        elif part.kind == "result" and (asked := calls.answer("", part)):
            found[asked.part] = part
    return found


def from_otlp(data: dict[str, Any], *, question: str = "", tool_agents: set[str] | None = None,
              run: int | str | None = None) -> Trace:
    """OpenTelemetry GenAI spans (OTLP JSON): agent invocations, model calls and tool executions in time order. A call
    that a model asks for and its execution are one step, an output takes its place when it ends. Several traces in the
    data are read as one run, unless ``run`` names one of them: its trace id, or its position (0 is the first)."""
    spans = [span for resource in data.get("resourceSpans", []) for scope in resource.get("scopeSpans", [])
             for span in scope.get("spans", [])]
    spans.sort(key=lambda s: int(s.get("startTimeUnixNano") or 0))
    if run is not None:
        ids = list(dict.fromkeys(str(s.get("traceId") or "") for s in spans))
        spans = [s for s in spans if str(s.get("traceId") or "") == _pick(ids, run)]
    traces = [str(s.get("traceId") or "") for s in spans]
    attributes = [{item.get("key"): _attribute(item.get("value")) for item in span.get("attributes") or []} for span in spans]
    starts = [int(s.get("startTimeUnixNano") or 0) for s in spans]
    ends = [max(start, int(s.get("endTimeUnixNano") or 0)) for start, s in zip(starts, spans)]
    operations = [str(a.get("gen_ai.operation.name") or "") for a in attributes]
    position = {(trace, s.get("spanId")): i for i, (trace, s) in enumerate(zip(traces, spans))}

    def failed(i: int) -> bool:
        code = (spans[i].get("status") or {}).get("code")
        return code in (2, "STATUS_CODE_ERROR") or bool(attributes[i].get("error.type"))

    def ancestors(i: int) -> list[int]:
        """The span itself, its parent, and so on."""
        line: list[int] = []
        current: int | None = i
        while current is not None and current not in line:
            line.append(current)
            current = position.get((traces[current], spans[current].get("parentSpanId")))
        return line

    lines = [ancestors(i) for i in range(len(spans))]
    names = [next((str(attributes[j]["gen_ai.agent.name"]) for j in line if attributes[j].get("gen_ai.agent.name")), "agent") for line in lines]
    models = [i for i, operation in enumerate(operations) if operation in MODEL_CALLS]
    speakers = [i for i, operation in enumerate(operations) if operation in (*MODEL_CALLS, "invoke_agent")]
    said = {i: _genai_parts(attributes[i].get("gen_ai.output.messages") or attributes[i].get("gen_ai.completion")) for i in speakers}
    given = {i: _genai_parts(attributes[i].get("gen_ai.input.messages") or attributes[i].get("gen_ai.prompt")) for i in models}
    words = {i: "\n".join(p.text for p in parts if p.kind == "text" and p.text) for i, parts in said.items()}
    inside: dict[int, set[str]] = {}  # what the model calls inside a span said
    for i in models:
        for j in lines[i][1:]:
            inside.setdefault(j, set()).add(words[i].strip())
    broken_inside = {j for i, line in enumerate(lines) if failed(i) for j in line[1:]}
    for i in speakers:
        if not question:
            asked = attributes[i].get("gen_ai.input.messages") or attributes[i].get("gen_ai.prompt")
            messages = _genai_messages(asked)
            question = (_arguments(asked) if messages is None else
                        next((p.text for m in messages if _role(m) == "user" for p in _parts(m) if p.kind == "text"), ""))

    def execution(i: int) -> Part:
        a = attributes[i]
        return Part("result", "", str(a.get("gen_ai.tool.call.id") or ""), str(a.get("gen_ai.tool.name") or spans[i].get("name")))

    def arguments(i: int) -> str:
        return _arguments(attributes[i].get("gen_ai.tool.call.arguments"))

    def covered(i: int) -> bool:
        """Whether a tool span only repeats the one around it, as the span of an MCP client does inside that of the framework."""
        around = next((j for j in lines[i][1:] if operations[j]), None)
        return (around is not None and operations[around] == "execute_tool" and execution(around).name == execution(i).name
                and _alike(arguments(around), arguments(i)) > 0)

    requests: list[_Request] = []
    asked_before: dict[tuple[str, Part], list[int]] = {}  # the spans that ask for a call

    def repeated(i: int, part: Part) -> bool:
        """Whether a span inside or around this one has asked for the same already, or the output is a history that holds the result."""
        places = asked_before.get((traces[i], part), [])
        return bool(places) and (any(p.kind == "result" and p.id == part.id for p in said[i]) or any(j in lines[i] or i in lines[j] for j in places))

    # a model asks for tools when it ends, a tool runs when it starts; ids that a provider uses again need this order
    calls = _Calls()
    tools = [i for i, operation in enumerate(operations) if operation == "execute_tool" and not covered(i)]
    ran: dict[int, _Request] = {}
    for _, runs, i in sorted([(ends[i], 0, i) for i in speakers] + [(starts[i], 1, i) for i in tools]):
        if runs:
            if found := calls.answer(traces[i], execution(i), arguments(i)):
                ran[i] = found
        else:
            asked = [calls.ask(_Request(traces[i], p, i)) for p in said[i] if p.kind == "call" and not repeated(i, p)]
            requests += asked
            for request in asked:
                asked_before.setdefault((request.run, request.part), []).append(i)
    for i in tools:
        if i not in ran:  # started before the model had finished, or never asked for in this log
            tool = execution(i)
            ran[i] = (calls.answer(traces[i], tool, arguments(i))
                      or _Request(traces[i], Part("call", arguments(i), tool.id, tool.name), i))
            calls.answered.add(traces[i])
    shown: dict[tuple[str, Part], list[tuple[int, Part]]] = {}  # the model calls that were given a result, by the request for it
    for i in models:
        for part, result in _history(given[i]).items():
            shown.setdefault((traces[i], part), []).append((i, result))
    told: dict[int, tuple[int, Part]] = {}  # what a later model call was given as the result of a request
    for request in requests:
        seen = next(((i, result) for i, result in shown.get((request.run, request.part), []) if starts[i] >= ends[request.place]), None)
        if seen is not None:
            told[id(request)] = seen
            calls.close(request)
    missing = {id(r) for r in calls.never_ran()}
    executed = {id(r) for r in ran.values()}

    # (time, span, order in it, what happened)
    moments: list[tuple[int, int, int, str, Any]] = []
    for i in speakers:
        agent_only = operations[i] == "invoke_agent"
        broke = failed(i) and not (agent_only and i in broken_inside)
        if words[i].strip() and words[i].strip() in inside.get(i, ()) and not broke:
            continue
        if words[i] or broke or not any(p.kind == "call" for p in said[i]):
            moments.append((starts[i] if agent_only and not words[i] and not broke else ends[i], i, 0, "message", broke))
    begun = {id(request): starts[i] for i, request in ran.items()}
    for order, request in enumerate([*requests, *(r for i, r in ran.items() if r.place == i)], 1):
        at = ends[request.place] if request.place in said else starts[request.place]
        at = min(at, begun.get(id(request), at))
        moments.append((at, request.place, order, "call", request))
        if id(request) in told and id(request) not in executed:
            i, answer = told[id(request)]
            moments.append((starts[i], i, -1, "told", (request, answer)))
        begun[id(request)] = at
    moments += [(max(ends[i], begun[id(request)]), i, 1 << 30, "result", request) for i, request in ran.items()]
    steps: list[Step] = []
    made: dict[int, int] = {}
    for _, i, _, what, item in sorted(moments, key=lambda m: m[:3]):
        meta = {"span": spans[i].get("spanId"), "trace": traces[i]}
        if what == "message":
            recorded = any(key in attributes[i] for key in ("gen_ai.output.messages", "gen_ai.completion"))
            _add(steps, names[i], words[i], error=item, operation=operations[i], recorded=recorded, **meta)
        elif what == "call":
            step = _add(steps, names[i], f"{item.part.name}({item.part.text})", "tool_call", item.part.name, operation=operations[i], **meta)
            made[id(item)] = step.index
            if id(item) in missing:
                step.meta["ran"] = False
        elif what == "told":
            request, answer = item
            _add(steps, request.part.name, answer.text, "tool_result", request.part.name, answer.failed, call=made[id(request)], recorded=True, **meta)
        else:
            output = attributes[i].get("gen_ai.tool.call.result")
            if output in (None, ""):
                output = (spans[i].get("status") or {}).get("message") or (told[id(item)][1].text if id(item) in told else None)
            # exporters leave content out unless told otherwise: that says nothing about the result
            recorded = output is not None or "gen_ai.tool.call.result" in attributes[i]
            _add(steps, item.part.name, _arguments(output), "tool_result", item.part.name, failed(i), call=made[id(item)], recorded=recorded, **meta)
    return Trace(steps, question.strip(), None, set(tool_agents or set()))


# --- files ---------------------------------------------------------------------------------------------------

def load(path: str | Path, **kwargs: Any) -> Trace:
    """A trace from a file: a list of messages, {"history"|"messages": [...]} (with an optional "question"), OTLP JSON
    or JSON lines. When the file holds several runs, ``run`` picks one: its position (0 is the first) or its trace id."""
    text = Path(path).read_text(encoding="utf-8-sig")
    try:
        return from_data(json.loads(text), **kwargs)
    except json.JSONDecodeError as error:
        whole = error
    rows = []
    offset = 0
    for line in text.split("\n"):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as error:
                if not rows:
                    raise whole from None  # not JSON lines
                raise json.JSONDecodeError(error.msg, text, offset + error.pos) from None
        offset += len(line) + 1
    return from_data(rows, **kwargs)


def _listed(data: dict[str, Any]) -> Any:
    return _first(data, *LISTS)


def _pick(names: list[str], run: int | str) -> str:
    """The run that is meant by its name or by its position."""
    if str(run) in names:
        return str(run)
    if str(run).isdigit() and int(run) < len(names):
        return names[int(run)]
    raise ValueError(f"no run {run!r} in the log: it holds {len(names)}, counted from 0")


def from_data(data: Any, *, run: int | str | None = None, **kwargs: Any) -> Trace:
    """A trace from data that were read already, in any of the forms of ``load``."""
    if isinstance(data, dict) and "resourceSpans" in data:
        return from_otlp(data, run=run, **kwargs)
    if isinstance(data, list) and data and all(isinstance(d, dict) and "resourceSpans" in d for d in data):
        return from_otlp({"resourceSpans": [r for d in data for r in d["resourceSpans"]]}, run=run, **kwargs)
    if isinstance(data, list) and data and all(isinstance(d, dict) and isinstance(_listed(d), list) for d in data):
        if run is None and len(data) > 1:
            raise ValueError(f"the log holds {len(data)} runs, and a verdict is about one of them: choose it with run=0 to "
                             f"run={len(data) - 1}, or --run on the command line")
        return from_data(data[int(_pick([str(i) for i in range(len(data))], run or 0))], **kwargs)
    if run is not None:
        _pick(["0"], run)
    question = kwargs.pop("question", "")
    if isinstance(data, dict):
        question = question or str(data.get("question") or "")
        data = [data] if _listed(data) is None and _is_message(data) else _listed(data)
    if not isinstance(data, list):
        raise ValueError(f"no list of messages found: {UNREADABLE}")
    return from_messages(data, question=question, **kwargs)
