"""Traces of multi-agent runs as a flat list of steps, read from chat logs (AutoGen and similar,
OpenAI, Anthropic), OpenTelemetry GenAI spans or plain JSON lines."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TOOL_AGENT = re.compile(r"(terminal|executor|computer|tool|function|code_?runner|python_?repl|sandbox|shell)", re.I)
PERSON = re.compile(r"(expert|scientist|engineer|analyst|researcher|developer|designer|architect|specialist)$", re.I)
OUTSIDE = frozenset({"human", "user", "system", "developer"})  # roles that are not agents of the run
MODEL_CALLS = ("chat", "text_completion", "generate_content")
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
        """Whether an agent of the run took this step, not a tool, the user or a system prompt."""
        return not self.is_tool(step) and step.agent not in OUTSIDE

    def agents(self) -> list[str]:
        """Agents that act (tool agents, the user and system prompts excluded), in order of first appearance."""
        seen: list[str] = []
        for step in self.steps:
            if self.acts(step) and step.agent not in seen:
                seen.append(step.agent)
        return seen

    def author_of(self, index: int) -> int:
        """The step responsible for step ``index``: itself, or for a tool result the step that made
        the call (without call ids, the latest acting step before it)."""
        step = self.steps[index]
        if not self.is_tool(step):
            return index
        if isinstance(step.meta.get("call"), int):
            return int(step.meta["call"])
        for j in range(index - 1, -1, -1):
            if self.acts(self.steps[j]):
                return j
        return index


def _agent_name(raw: str) -> str:
    """'Orchestrator (thought)' and 'Orchestrator (-> WebSurfer)' are the Orchestrator."""
    return re.sub(r"\s*\(.*\)\s*$", "", raw).strip() or raw


def _text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                if block.get("type") in ("text", "input_text", "output_text"):
                    parts.append(str(block.get("text", "")))
                elif block.get("type") == "tool_result":
                    parts.append(_text(block.get("content")))
        return "\n".join(parts)
    return json.dumps(content, ensure_ascii=False)


def _arguments(value: Any) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _add(steps: list[Step], agent: str, content: str, kind: str = "message", tool: str | None = None,
         error: bool = False, **meta: Any) -> Step:
    # half of a surrogate pair, left by a tool that cut an emoji in two, cannot be printed or saved
    content = content.encode("utf-8", "replace").decode("utf-8")
    step = Step(len(steps), agent, content, kind, tool, error, meta)
    steps.append(step)
    return step


def _calls(message: dict[str, Any], blocks: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """(id, tool, arguments) of every tool call in a message."""
    found = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") or call  # some logs keep the name and the arguments beside the id
        found.append((call.get("id"), function.get("name"), function.get("arguments")))
    if message.get("function_call"):
        found.append((None, message["function_call"].get("name"), message["function_call"].get("arguments")))
    if message.get("type") == "function_call":
        found.append((message.get("call_id"), message.get("name"), message.get("arguments")))
    for block in blocks:
        if block.get("type") == "tool_use":
            arguments = json.dumps(block.get("input"), ensure_ascii=False)
            found.append((block.get("id"), block.get("name"), arguments))
        elif "type" not in block and "name" in block and "arguments" in block:  # AutoGen
            found.append((block.get("id"), block.get("name"), block.get("arguments")))
    return [(str(i or ""), str(name or "tool"), _arguments(arguments)) for i, name, arguments in found]


def _results(message: dict[str, Any], blocks: list[dict[str, Any]]) -> list[tuple[str, str, str, bool]]:
    """(call id, tool, output, failed) of every tool result in a message."""
    if message.get("type") == "function_call_output":
        return [(str(message.get("call_id") or ""), "tool", _text(message.get("output")), False)]
    if message.get("role") in ("tool", "function"):
        return [(str(message.get("tool_call_id") or message.get("id") or ""), str(message.get("name") or "tool"),
                 _text(message.get("content")), bool(message.get("error") or message.get("is_error")))]
    found = []
    for block in blocks:
        if block.get("type") == "tool_result":
            found.append((str(block.get("tool_use_id") or ""), "tool", _text(block.get("content")),
                          bool(block.get("is_error"))))
        elif "type" not in block and "call_id" in block:  # AutoGen
            found.append((str(block["call_id"]), str(block.get("name") or "tool"), _text(block.get("content")),
                          bool(block.get("is_error"))))
    return found


def _is_message(entry: Any) -> bool:
    return isinstance(entry, dict) and (
        any(key in entry for key in ("name", "agent", "source", "role", "content"))
        or entry.get("type") in ("function_call", "function_call_output"))


def from_messages(messages: list[dict[str, Any]], *, question: str = "",
                  tool_agents: set[str] | None = None) -> Trace:
    """Chat messages with an agent ``name`` (AutoGen, Magentic-One, CaptainAgent, Who&When) or plain
    OpenAI / Anthropic messages. Tool calls become steps of the calling agent; tool results become
    tool steps. ``meta["message"]`` of a step is the position of its message in the list."""
    if messages and not any(_is_message(m) for m in messages):
        raise ValueError(f"no messages found in the log: {UNREADABLE}")
    steps: list[Step] = []
    tool_agents = set(tool_agents or set())
    made: dict[str, Step] = {}  # call id: the step that made the call
    for position, message in enumerate(messages):
        if not isinstance(message, dict) or message.get("type") == "reasoning":
            continue
        sender = message.get("name") if message.get("type") != "function_call" else None
        fallback = "assistant" if message.get("type") == "function_call" else "unknown"
        raw_name = str(sender or message.get("agent") or message.get("source") or message.get("role") or fallback)
        agent = _agent_name(raw_name)
        meta: dict[str, Any] = {"raw": raw_name, "message": position}
        content = message.get("content")
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        results = _results(message, blocks)
        for call_id, tool, output, failed in results:
            call = made.get(call_id)
            if call is not None:
                tool = call.tool or tool
                _add(steps, tool, output, "tool_result", tool, failed, **meta, call=call.index)
            else:
                _add(steps, tool, output, "tool_result", tool, failed, **meta)
        if results:
            if blocks and message.get("role") not in ("tool", "function"):
                text = _text([b for b in blocks if b.get("type") != "tool_result"])
                if text.strip():
                    _add(steps, agent, text, **meta)
            continue
        text = _text(content)
        calls = _calls(message, blocks)
        if text.strip() or not calls:
            _add(steps, agent, text, **meta)
        for call_id, tool, arguments in calls:
            step = _add(steps, agent, f"{tool}({arguments})", "tool_call", tool, **meta)
            if call_id:
                made[call_id] = step
    for step in steps:
        if step.kind == "message" and TOOL_AGENT.search(step.agent) and not PERSON.search(step.agent):
            tool_agents.add(step.agent)
    if not question:
        opening = next((s for s in steps if s.agent not in ("system", "developer")), None)
        if opening is not None and opening.agent in ("human", "user"):
            question = opening.content
    return Trace(steps, question.strip(), None, tool_agents)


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


def _genai_text(value: Any) -> tuple[str, list[tuple[str, str]]]:
    """(text, tool calls) of a GenAI attribute that holds messages or plain text."""
    messages = _genai_messages(value)
    if messages is None:
        return _arguments(value), []
    texts, calls = [], []
    for message in messages:
        texts.append(_text(message.get("content")))
        for part in message.get("parts") or []:
            if isinstance(part, dict) and part.get("type") == "text":
                texts.append(_text(part.get("content")))
            elif isinstance(part, dict) and part.get("type") == "tool_call":
                calls.append((str(part.get("name") or "tool"), _arguments(part.get("arguments"))))
    return "\n".join(t for t in texts if t), calls


def from_otlp(data: dict[str, Any], *, question: str = "", tool_agents: set[str] | None = None) -> Trace:
    """OpenTelemetry GenAI spans (OTLP JSON): agent invocations, model calls and tool executions in time order.
    A call takes its place when it starts, an output when it ends."""
    spans = []
    for resource in data.get("resourceSpans", []):
        for scope in resource.get("scopeSpans", []):
            spans += scope.get("spans", [])
    spans.sort(key=lambda s: int(s.get("startTimeUnixNano") or 0))
    attributes = [{item.get("key"): _attribute(item.get("value")) for item in span.get("attributes") or []}
                  for span in spans]
    position = {(s.get("traceId"), s.get("spanId")): i for i, s in enumerate(spans)}

    def failed(i: int) -> bool:
        code = (spans[i].get("status") or {}).get("code")
        return code in (2, "STATUS_CODE_ERROR") or bool(attributes[i].get("error.type"))

    def ancestors(i: int) -> list[int]:
        """The span itself, its parent, and so on."""
        line: list[int] = []
        current: int | None = i
        while current is not None and current not in line:
            line.append(current)
            current = position.get((spans[current].get("traceId"), spans[current].get("parentSpanId")))
        return line

    def output(i: int) -> tuple[str, list[tuple[str, str]]]:
        a = attributes[i]
        return _genai_text(a.get("gen_ai.output.messages") or a.get("gen_ai.completion"))

    names: list[str] = []
    said_inside: dict[int, set[str]] = {}
    failed_inside: set[int] = set()
    executed = {str(a.get("gen_ai.tool.name")) for a in attributes if a.get("gen_ai.operation.name") == "execute_tool"}
    for i, a in enumerate(attributes):
        line = ancestors(i)
        names.append(next((str(attributes[j]["gen_ai.agent.name"]) for j in line
                           if attributes[j].get("gen_ai.agent.name")), "agent"))
        if failed(i):
            failed_inside.update(line[1:])
        if a.get("gen_ai.operation.name") in MODEL_CALLS:
            text = output(i)[0].strip()
            for j in line[1:]:
                said_inside.setdefault(j, set()).add(text)
        if not question and a.get("gen_ai.operation.name") in (*MODEL_CALLS, "invoke_agent"):
            asked = a.get("gen_ai.input.messages") or a.get("gen_ai.prompt")
            messages = _genai_messages(asked)
            if messages is None:
                question = _arguments(asked)
            else:
                question = next((_genai_text(m)[0] for m in messages if m.get("role") == "user"), "")

    # (time, order of the span, what happened): a call and its result are apart when calls overlap
    moments: list[tuple[int, int, str]] = []
    for i, (span, a) in enumerate(zip(spans, attributes)):
        start = int(span.get("startTimeUnixNano") or 0)
        end = max(start, int(span.get("endTimeUnixNano") or 0))
        operation = a.get("gen_ai.operation.name")
        if operation == "execute_tool":
            moments += [(start, i, "call"), (end, i, "result")]
        elif operation in MODEL_CALLS:
            moments.append((end, i, "message"))
        elif operation == "invoke_agent":
            text = output(i)[0].strip()
            broke = failed(i) and i not in failed_inside
            if not text and not broke:
                moments.append((start, i, "message"))
            elif broke or text not in said_inside.get(i, set()):
                moments.append((end, i, "message"))
    steps: list[Step] = []
    made: dict[int, int] = {}
    for _, i, what in sorted(moments, key=lambda m: m[:2]):
        a = attributes[i]
        tool = str(a.get("gen_ai.tool.name") or spans[i].get("name"))
        if what == "call":
            made[i] = _add(steps, names[i], f"{tool}({_arguments(a.get('gen_ai.tool.call.arguments'))})",
                           "tool_call", tool).index
        elif what == "result":
            result = a.get("gen_ai.tool.call.result")
            if result in (None, ""):
                result = (spans[i].get("status") or {}).get("message")
            # exporters leave content out unless told otherwise: that says nothing about the result
            recorded = result is not None or "gen_ai.tool.call.result" in a
            _add(steps, tool, _arguments(result), "tool_result", tool, failed(i), call=made[i], recorded=recorded)
        else:
            text, calls = output(i)
            calls = [c for c in calls if c[0] not in executed]
            operation = a.get("gen_ai.operation.name")
            broke = failed(i) and not (operation == "invoke_agent" and i in failed_inside)
            if text or broke or not output(i)[1]:
                _add(steps, names[i], text, error=broke, operation=operation)
            for name, arguments in calls:
                _add(steps, names[i], f"{name}({arguments})", "tool_call", name, operation=operation)
    return Trace(steps, question.strip(), None, set(tool_agents or set()))


def load(path: str | Path, **kwargs: Any) -> Trace:
    """A trace from a file: a list of messages, {"history"|"messages": [...]} (with an optional
    "question"), OTLP JSON or JSON lines."""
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


def from_data(data: Any, **kwargs: Any) -> Trace:
    if isinstance(data, dict) and "resourceSpans" in data:
        return from_otlp(data, **kwargs)
    if isinstance(data, list) and data and all(isinstance(d, dict) and "resourceSpans" in d for d in data):
        return from_otlp({"resourceSpans": [r for d in data for r in d["resourceSpans"]]}, **kwargs)
    question = kwargs.pop("question", "")
    if isinstance(data, dict):
        question = question or str(data.get("question") or "")
        listed = next((data[key] for key in ("history", "messages", "steps") if data.get(key) is not None), None)
        data = [data] if listed is None and _is_message(data) else listed
    if not isinstance(data, list):
        raise ValueError(f"no list of messages found: {UNREADABLE}")
    return from_messages(data, question=question, **kwargs)
