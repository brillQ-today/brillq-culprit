"""What a tool does, judged by its name, and what its result says: failed, empty, or a record of something."""

from __future__ import annotations

import json
import re
from bisect import bisect_left
from collections.abc import Iterable, Iterator
from fnmatch import fnmatchcase
from typing import Any

from .trace import Step

FAILED = re.compile(r"(exitcode:\s*[1-9]\d*|exit code:?\s*[1-9]\d*|traceback \(most recent call last\)|"
                    r"\b\w*error:(?!\s*(?:(?:none|null|false|0)\b|no\s*(?:$|[\n,;.})\]])))|\bexception\b(?! (?:of|to|for)\b)|"
                    r"[\"']error[\"']\s*:(?!\s*(?:null|none|false|0\b|\"\"|''|\{\s*\}|\[\s*\]))|execution failed|\b(4\d\d|5\d\d) (client|server) error|"
                    r"command not found|no such file or directory|timed out|timeout\b|permission denied)", re.I)
MEASURE = re.compile(r"\b(?:mean|squared|absolute|standard|relative|percentage|rounding|sampling|estimation|"
                     r"prediction|average|maximum)[ _-]error:\s*[-+]?[\d.]", re.I)
EMPTY = re.compile(r"(no results? found|not found\.?\s*$|returned no (data|results)|(?<![\d.,])0 results|"
                   r"nothing was found|empty result)", re.I | re.M)
EMPTY_VALUE = re.compile(r"\[\]|\{\}|none|null|nan", re.I)
OUTPUT_LABEL = re.compile(r"\bcode output:", re.I)
FRAME = re.compile(r"exit ?code:?\s*0\b.*|.*:", re.I)  # a status line or a label, not output

CHANGE = frozenset(["accept", "activate", "add", "apply", "approve", "archive", "assign", "ban", "block", "book", "buy", "cancel", "change", "charge", "checkout", "clear", "close", "commit", "create", "deactivate", "decline", "delete", "deploy", "deposit", "disable", "edit", "enable", "exchange", "forward", "grant", "insert", "install", "invite", "lock", "merge", "modify", "move", "pay", "post", "publish", "purchase", "push", "put", "rebook", "refund", "register", "reject", "remove", "rename", "replace", "reply", "reschedule", "reserve", "reset", "restart", "restore", "return", "revoke", "save", "schedule", "send", "set", "share", "submit", "subscribe", "swap", "transfer", "unblock", "uninstall", "unlock", "unsubscribe", "update", "upgrade", "upload", "void", "withdraw", "write"])
READ = frozenset(["analyse", "analyze", "ask", "browse", "calculate", "check", "compare", "compute", "count", "describe", "download", "estimate", "evaluate", "explain", "extract", "fetch", "find", "get", "inspect", "list", "load", "look", "lookup", "open", "parse", "plan", "preview", "print", "query", "read", "retrieve", "scan", "search", "select", "show", "summarise", "summarize", "test", "think", "validate", "verify", "view", "visit", "wait"])
QUIET = frozenset(["click", "drag", "fill", "focus", "forget", "goto", "hover", "key", "log", "memorize", "navigate", "note", "notify", "pause", "plan", "press", "print", "record", "remember", "scroll", "sleep", "tap", "think", "thought", "type", "wait"])
HAND_OVER = frozenset({"transfer", "escalate", "handoff", "handover", "hand", "pass", "forward"})
PEOPLE = frozenset(["agent", "agents", "human", "humans", "operator", "person", "representative", "specialist", "staff", "supervisor", "support"])
FLAGS = ("available", "in_stock", "active", "enabled", "open", "valid")  # fields that say whether a thing can be used
STATE_FIELDS = frozenset({"status", "state", "stage", "phase"})
WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
NAMES = re.compile(r"(?:^|_|(?<=[a-z]))(?:id|ID|Id|number|code|key|ref|reference|uuid|sku)$")  # a field that names a thing


def words(tool: str | None) -> list[str]:
    """The words of a tool name: ``cancel_order``, ``orders.cancelOrder`` and ``mcp__shop__cancel-order`` alike."""
    return [word.lower() for word in WORD.findall(tool or "")]


def hands_over(tool: str | None) -> bool:
    """Whether a tool passes the task on to a person."""
    name = set(words(tool))
    return "escalate" in name or bool(HAND_OVER & name and PEOPLE & name)


def changes(tool: str | None) -> bool:
    """Whether a tool changes something. The first verb in its name decides."""
    first = next((word for word in words(tool) if word in CHANGE or word in READ), "")
    return first in CHANGE and not hands_over(tool)


def is_silent(tool: str | None, named: Iterable[str] = ()) -> bool:
    """Whether a tool has nothing to return when all is well: it changes something, waits, or keeps a note.
    ``named`` holds further names, with ``*`` for any characters."""
    name = words(tool)
    return (changes(tool) or hands_over(tool) or (bool(name) and (name[0] in QUIET or name[-1] in QUIET))
            or any(fnmatchcase((tool or "").lower(), pattern.lower()) for pattern in named))


def is_failure(step: Step) -> bool:
    """Whether a tool result says that the call failed."""
    return step.error or bool(FAILED.search(MEASURE.sub(" ", step.content)))


def is_empty(text: str) -> bool:
    """Whether a result shows no output, or only empty values such as ``None`` and ``[]``."""
    output, labels = OUTPUT_LABEL.subn("\n", text)
    lines = [line for line in map(str.strip, output.splitlines()) if line and not FRAME.fullmatch(line)]
    return all(EMPTY_VALUE.fullmatch(line) for line in lines) and bool(lines or labels)


def says_nothing_found(text: str) -> bool:
    """Whether a result says in words that there was nothing to find."""
    return bool(EMPTY.search(text[-300:]))


def arguments(step: Step) -> dict[str, Any]:
    """The named arguments of a tool call, or none when the log does not hold them as JSON."""
    if step.kind != "tool_call" or not step.tool or not step.content.startswith(f"{step.tool}("):
        return {}
    return as_object(step.content[len(step.tool) + 1:-1]) or {}


def as_object(text: str) -> dict[str, Any] | None:
    try:
        found = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def values(data: Any) -> Iterator[str]:
    """Every single value inside nested data, as text."""
    stack = [data]
    while stack:
        item = stack.pop()
        if isinstance(item, (dict, list)):
            stack += reversed(list(item.values()) if isinstance(item, dict) else item)
        elif item is not None:
            yield str(item)


def nested(text: str) -> Iterator[tuple[str | None, Any]]:
    """Every object, list and single value in a result that is JSON, each with the key it stands under."""
    if text.lstrip()[:1] not in ("{", "["):
        return
    try:
        stack: list[tuple[str | None, Any]] = [(None, json.loads(text))]
    except (ValueError, RecursionError):
        return
    while stack:
        key, data = stack.pop()
        yield key, data
        if isinstance(data, dict):
            stack += [(str(k), v) for k, v in data.items()]
        elif isinstance(data, list):
            stack += [(key, item) for item in data]


def group(data: Any) -> list[dict[str, Any]]:
    """The records in a list, or in an object that holds one record under each name."""
    inside = list(data.values()) if isinstance(data, dict) else data if isinstance(data, list) else []
    return inside if len(inside) > 1 and all(isinstance(item, dict) for item in inside) else []


def flagged(items: list[dict[str, Any]]) -> Iterator[tuple[str, int]]:
    """How many records of a list are available, active and so on, for the marks that all of them carry."""
    for flag in FLAGS:
        marks = [item.get(flag) for item in items]
        if marks and all(isinstance(mark, bool) for mark in marks):
            yield flag, sum(map(bool, marks))


class Records:
    """What tools have returned so far about things that have a name: an order, an item, a user."""

    def __init__(self) -> None:
        self.latest: dict[str, dict[str, Any]] = {}  # name: the last record of the thing itself
        self.states: dict[str, list[tuple[int, dict[str, Any]]]] = {}  # name: its state fields, and the steps that gave them
        self.off: dict[str, str] = {}  # things marked as not available, not active ...
        self.on: set[str] = set()  # things that some record holds without such a mark
        self.most: dict[str, int] = {}  # flag: how many things of one list had it, at most

    def learn(self, step: int, text: str) -> None:
        for key, data in nested(text):
            for flag, count in flagged(group(data)):
                self.most[flag] = max(self.most.get(flag, 0), count)
            if isinstance(data, dict):
                self._keep(step, key, data)

    def _keep(self, step: int, key: str | None, data: dict[str, Any]) -> None:
        names = [str(v) for k, v in data.items() if NAMES.search(k) and isinstance(v, (str, int)) and str(v)]
        if key and any(c.isdigit() for c in key):
            names.insert(0, key)
        if not names:
            return
        self.latest[names[0]] = data
        state = {k: v for k, v in data.items() if k.lower() in STATE_FIELDS}
        if state:
            self.states.setdefault(names[0], []).append((step, state))
        flag = next((flag for flag in FLAGS if data.get(flag) is False), None)
        for name in names:
            if flag:
                self.off[name] = flag
            else:
                self.on.add(name)

    def state(self, name: str, before: int | None = None) -> dict[str, Any] | None:
        """The last known state of a thing, or the last one from before a step."""
        known = self.states.get(name, [])
        end = len(known) if before is None else bisect_left(known, before, key=lambda entry: entry[0])
        return known[end - 1][1] if end else None
