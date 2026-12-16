"""Traces of multi-agent runs as a flat list of steps, read from chat logs (AutoGen and similar,
OpenAI, Anthropic), OpenTelemetry GenAI spans or plain JSON lines."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TOOL_AGENT = re.compile(r"(terminal|executor|computer|tool|function|code_?runner|python_?repl|sandbox|shell)", re.I)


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
class Trace:
    steps: list[Step]
    question: str = ""
    final_answer: str | None = None
    tool_agents: set[str] = field(default_factory=set)

    def __len__(self) -> int:
        return len(self.steps)

    def is_tool(self, step: Step) -> bool:
        return step.is_tool or step.agent in self.tool_agents

    def agents(self) -> list[str]:
        """Agents that act (tool agents and the user excluded), in order of first appearance."""
        seen: list[str] = []
        for step in self.steps:
            if not self.is_tool(step) and step.agent not in seen and step.agent not in ("human", "user"):
                seen.append(step.agent)
        return seen

    def author_of(self, index: int) -> int:
        """The step responsible for step ``index``: itself, or for a tool result the latest acting step before it."""
        step = self.steps[index]
        if not self.is_tool(step):
            return index
        for j in range(index - 1, -1, -1):
            if not self.is_tool(self.steps[j]) and self.steps[j].agent not in ("human", "user"):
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


def from_messages(messages: list[dict[str, Any]], *, question: str = "",
                  tool_agents: set[str] | None = None) -> Trace:
    """Chat messages with an agent ``name`` (AutoGen, Magentic-One, CaptainAgent, Who&When) or plain
    OpenAI / Anthropic messages. Tool calls become steps of the calling agent; tool results become
    tool steps."""
    steps: list[Step] = []
    tool_agents = set(tool_agents or set())
    names: dict[str, str] = {}
    for message in messages:
        if not isinstance(message, dict):
            continue
        raw_name = str(message.get("name") or message.get("role") or "unknown")
        agent = _agent_name(raw_name)
        role = message.get("role")
        content = message.get("content")
        if role == "tool":
            tool = names.get(str(message.get("tool_call_id")), message.get("name") or "tool")
            steps.append(Step(len(steps), str(tool), _text(content), "tool_result", str(tool), meta={"raw": raw_name}))
            continue
        if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    tool = names.get(str(block.get("tool_use_id")), "tool")
                    steps.append(Step(len(steps), tool, _text(block.get("content")), "tool_result", tool,
                                      error=bool(block.get("is_error")), meta={"raw": raw_name}))
            continue
        text = _text(content)
        calls = message.get("tool_calls") or []
        uses = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_use"] if isinstance(content, list) else []
        if text.strip() or not (calls or uses):
            steps.append(Step(len(steps), agent, text, meta={"raw": raw_name}))
        for call in calls:
            function = call.get("function") or {}
            names[str(call.get("id"))] = str(function.get("name"))
            steps.append(Step(len(steps), agent, f"{function.get('name')}({function.get('arguments', '')})", "tool_call",
                              str(function.get("name")), meta={"raw": raw_name}))
        for use in uses:
            names[str(use.get("id"))] = str(use.get("name"))
            steps.append(Step(len(steps), agent, f"{use.get('name')}({json.dumps(use.get('input'), ensure_ascii=False)})",
                              "tool_call", str(use.get("name")), meta={"raw": raw_name}))
    for step in steps:
        if step.kind == "message" and TOOL_AGENT.search(step.agent) and not step.agent.lower().endswith("expert"):
            tool_agents.add(step.agent)
    if not question and steps and steps[0].agent in ("human", "user"):
        question = steps[0].content
    return Trace(steps, question.strip(), None, tool_agents)


def from_otlp(data: dict[str, Any], *, question: str = "") -> Trace:
    """OpenTelemetry GenAI spans (OTLP JSON): agent invocations, model calls and tool executions in time order."""
    spans = []
    for resource in data.get("resourceSpans", []):
        for scope in resource.get("scopeSpans", []):
            spans += scope.get("spans", [])

    def attrs(span: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for item in span.get("attributes", []):
            value = item.get("value", {})
            out[item.get("key")] = next(iter(value.values()), None) if value else None
        return out

    by_id = {s.get("spanId"): s for s in spans}

    def agent_of(span: dict[str, Any]) -> str:
        current: dict[str, Any] | None = span
        while current is not None:
            name = attrs(current).get("gen_ai.agent.name")
            if name:
                return str(name)
            current = by_id.get(current.get("parentSpanId"))
        return "agent"

    steps: list[Step] = []
    for span in sorted(spans, key=lambda s: int(s.get("startTimeUnixNano", 0))):
        a = attrs(span)
        operation = a.get("gen_ai.operation.name")
        failed = (span.get("status") or {}).get("code") in (2, "STATUS_CODE_ERROR") or bool(a.get("error.type"))
        if operation == "execute_tool":
            tool = str(a.get("gen_ai.tool.name") or span.get("name"))
            steps.append(Step(len(steps), agent_of(span), f"{tool}({a.get('gen_ai.tool.call.arguments', '')})",
                              "tool_call", tool))
            result = a.get("gen_ai.tool.call.result") or (span.get("status") or {}).get("message") or ""
            steps.append(Step(len(steps), tool, str(result), "tool_result", tool, error=failed))
        elif operation in ("chat", "text_completion", "generate_content", "invoke_agent"):
            output = a.get("gen_ai.output.messages") or a.get("gen_ai.completion") or ""
            steps.append(Step(len(steps), agent_of(span), str(output), error=failed,
                              meta={"operation": operation}))
    return Trace(steps, question, None, set())


def load(path: str | Path, **kwargs: Any) -> Trace:
    """A trace from a file: a list of messages, {"history"|"messages": [...]} (with an optional
    "question"), OTLP JSON or JSON lines."""
    text = Path(path).read_text(encoding="utf-8")
    try:
        data: Any = json.loads(text)
    except ValueError:
        data = [json.loads(line) for line in text.splitlines() if line.strip()]
    return from_data(data, **kwargs)


def from_data(data: Any, **kwargs: Any) -> Trace:
    if isinstance(data, dict) and "resourceSpans" in data:
        return from_otlp(data, question=kwargs.get("question", ""))
    question = kwargs.pop("question", "")
    if isinstance(data, dict):
        question = question or str(data.get("question") or "")
        data = data.get("history") or data.get("messages") or data.get("steps") or []
    if data and isinstance(data[0], dict) and "agent" in data[0] and "content" in data[0]:
        data = [{"name": d["agent"], "content": d.get("content"), "role": d.get("role", "assistant")} for d in data]
    return from_messages(list(data), question=question, **kwargs)
