"""What a tool does, judged by its name, and what its result says: failed, empty, or a record of something."""

from __future__ import annotations

import json
import re
from bisect import bisect_left
from collections.abc import Iterable, Iterator
from fnmatch import fnmatchcase
from typing import Any

from .trace import Step, Trace

FAILED = re.compile(r"(exitcode:\s*[1-9]\d*|exit code:?\s*[1-9]\d*|traceback \(most recent call last\)|"
                    r"\b\w*error:(?!\s*(?:(?:none|null|false|0)\b|no\s*(?:$|[\n,;.})\]])))|\bexception\b(?! (?:of|to|for)\b)|"
                    r"[\"']error[\"']\s*:(?!\s*(?:null|none|false|0\b|\"\"|''|\{\s*\}|\[\s*\]))|execution failed|\b(4\d\d|5\d\d) (client|server) error|"
                    r"\ban? (?:\w+ )?error (?:has )?occurred\b|command not found|no such file or directory|timed out|timeout\b(?!\s*=)|permission denied)", re.I)
NO_RESULT = re.compile(r"\A\W*(?:(?!(?:no|except) )[a-z]+ ){0,2}\w*(?:error|exception)\b[\"']?\s*:(?!\s*(?:(?:none|null|false|0)\b|no\s*(?:$|[\n,;.])))|"
                       r"\A\W*(?:an? )?(?:[a-z]+ )?\w*(?:error|exception) (?:occurred|while|accessing|executing|fetching|loading|opening|reading|visiting)\b|"
                       r"\A\W*(?:traceback \(most recent|failed\b|(?:(?:connection|gateway|read|request) )?timeout\b(?!\s*[=:]\s*\d))|"
                       r"\A(?:(?!\.\s).)*(?:no such file or directory|command not found|permission denied|cannot access|timed out|timeout (?:\d+ ?m?s )?exceeded|"
                       r"\b[45]\d\d (?:client|server) error)", re.I)  # the first sentence, when it stands instead of a page, a record or a file
EXIT_CODE = re.compile(r"exit ?code:?\s*[1-9]\d*", re.I)
MEASURE = re.compile(r"\b(?:mean|squared|absolute|standard|relative|percentage|rounding|sampling|estimation|"
                     r"prediction|average|maximum)[ _-]error:\s*[-+]?[\d.]", re.I)
EMPTY = re.compile(r"(no results? found|not found\.?\s*$|returned no (data|results)|(?<![\d.,])0 results|"
                   r"nothing was found|empty result)", re.I | re.M)
EMPTY_VALUE = re.compile(r"\[\]|\{\}|none|null|nan", re.I)
OUTPUT_LABEL = re.compile(r"\bcode output:", re.I)
FRAME = re.compile(r"exit ?code:?\s*0\b.*|.*:", re.I)  # a status line or a label, not output

CHANGE = frozenset(["accept", "activate", "add", "apply", "approve", "archive", "assign", "ban", "block", "book", "buy", "cancel", "change", "charge", "checkout", "clear", "close", "commit", "create", "deactivate", "decline", "delete", "deploy", "deposit", "disable", "edit", "enable", "exchange", "forward", "grant", "insert", "install", "invite", "lock", "merge", "modify", "move", "patch", "pay", "post", "publish", "purchase", "push", "put", "rebook", "refund", "register", "reject", "remove", "rename", "replace", "reply", "reschedule", "reserve", "reset", "restart", "restore", "return", "revoke", "save", "schedule", "send", "set", "share", "submit", "subscribe", "swap", "transfer", "unblock", "uninstall", "unlock", "undo", "unsubscribe", "update", "upgrade", "upload", "void", "withdraw", "write"])
READ = frozenset(["analyse", "analyze", "ask", "browse", "calculate", "check", "compare", "compute", "count", "describe", "download", "estimate", "evaluate", "explain", "extract", "fetch", "find", "get", "inspect", "list", "load", "look", "lookup", "open", "parse", "plan", "preview", "print", "query", "read", "retrieve", "scan", "search", "select", "show", "summarise", "summarize", "test", "think", "validate", "verify", "view", "visit", "wait"])
QUIET = frozenset(["click", "drag", "fill", "focus", "forget", "goto", "hover", "key", "log", "memorize", "navigate", "note", "notify", "pause", "plan", "press", "print", "record", "remember", "scroll", "sleep", "tap", "think", "thought", "type", "wait"])
FINISH = frozenset(["answer", "complete", "completed", "completion", "conclude", "done", "end", "exit", "final", "finish", "finished", "respond", "response", "stop", "submit", "terminate"])
HAND_OVER = frozenset({"transfer", "escalate", "delegate", "handoff", "handover", "hand", "pass", "forward"})
PEOPLE = frozenset(["agent", "agents", "human", "humans", "operator", "person", "representative", "specialist", "staff", "supervisor", "support"])
TO_AGENT = re.compile(r"(?:^|__)(?:transfer|hand_?off|delegate)_(?:back_)?to_(?!.*(?:account|balance|bank|card|checking|deposit|fund|iban|payee|recipient|savings|wallet))", re.I)  # transfer_to_billing
USES = ("command", "action", "operation", "method")  # the argument that says what a tool with many uses is to do
USE = re.compile(r"[A-Za-z]+(?:[_-][A-Za-z]+)*")
QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
SHOWS = re.compile(r"(?:awk|cat|cd|cut|echo|egrep|find(?!.* -(?:delete|exec))|git\s+(?:blame|branch|diff|grep|log|show|status)|grep|head|less|ls|more|nl|pwd|rg|"
                   r"sed\s+-n|sort|tail|tr|tree|uniq|wc|xargs\s+(?:cat|e?grep|head|ls|wc))\b")  # programs that only show what is there
PROGRAMS = frozenset(["bash", "build", "cmd", "command", "compile", "exec", "execute", "execution", "executor", "interpreter", "powershell", "program", "pytest", "python", "repl", "run", "runner", "sandbox", "shell", "terminal", "test", "tests"])  # in the name of a tool that runs something
ROWS = frozenset(["query", "report", "search", "sql"])  # in the name of one that returns what it found, as run_query does
ERROR_FIELDS = frozenset(["error", "errors", "errormessage", "exception", "traceback"])  # of a result in JSON, without "_" and in small letters
NO_ERROR = frozenset(["", "0", "false", "no", "none", "null"])
EXIT_FIELDS = frozenset(["exitcode", "exitstatus", "returncode"])
NUMBERED = re.compile(r"^[ \t]*\d+(?:\t|[ ]*\|).*$|^[^\s:]+\.\w+[:-]\d+[:-].*$", re.M)  # lines of a file as ``cat -n`` and ``grep -n`` give them
WRITES = re.compile(r"(?:^|[;&|(]\s*)(?:sudo\s+)?(?:(?:cat|echo|printf)\b[^|;&\n]{0,999}>(?![\s>]*(?:/dev/|&))|sed\s+(?:-\w+\s+)*-i|(?:tee|mv|cp|rm|patch|"
                    r"git\s+(?:apply|checkout|reset|restore|stash))\b)", re.M)  # a shell command that changes files
PATHS = ("path", "file_path", "file", "filename")
WRITTEN = re.compile(r">\s*['\"]?([^\s'\"<>&|;]+)")  # the file that a shell command writes to
TRIAL = re.compile(r"(?:^|/)(?:__tests__|tests?|specs?|tmp|temp|scratch|examples?)/|(?<![a-z])(?:tests?|specs?|repro\w*|debug\w*|tmp|temp|scratch|demo)(?![a-z])[^/]*$", re.I)
FLAGS = ("available", "in_stock", "active", "enabled", "open", "valid")  # fields that say whether a thing can be used
STATE_FIELDS = frozenset({"status", "state", "stage", "phase"})
WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
NAMES = re.compile(r"(?:^|_|(?<=[a-z]))(?:id|ID|Id|number|code|key|ref|reference|uuid|sku)$")  # a field that names a thing


def words(tool: str | None) -> list[str]:
    """The words of a tool name: ``cancel_order``, ``orders.cancelOrder`` and ``mcp__shop__cancel-order`` alike."""
    return [word.lower() for word in WORD.findall(tool or "")]


def hands_over(tool: str | None) -> bool:
    """Whether a tool passes the task on to a person or to another agent."""
    name = set(words(tool))
    return "escalate" in name or bool(HAND_OVER & name and PEOPLE & name) or bool(TO_AGENT.search(tool or ""))


def verb(tool: str | None) -> str:
    """The first known verb in the name of a tool, which says what it does."""
    return next((word for word in words(tool) if word in CHANGE or word in READ), "")


def changes(tool: str | None) -> bool:
    """Whether a tool changes something."""
    return verb(tool) in CHANGE and not hands_over(tool)


def deed(tool: str | None, given: dict[str, Any]) -> str:
    """The name that says what a call does: that of the tool or, for a tool with many uses, that of the use, as in
    ``str_replace_editor({"command": "view"})``. A shell command that changes files is a "write", one that only shows
    them a "read"."""
    use = next((given[key] for key in USES if isinstance(given.get(key), str)), "")
    if USE.fullmatch(use) and not (CHANGE | READ | QUIET).isdisjoint(words(use)):
        return str(use)
    if WRITES.search(use):
        return "write"
    parts = [part.strip() for part in re.split(r"&&|\|\||[;|\n]", QUOTED.sub("", use))] if " " in use else []
    return "read" if parts and all(SHOWS.match(part) for part in parts if part) else tool or ""


def alters(call: Step) -> bool:
    """Whether a call changes something that counts. A test or a file for a trial is no part of the work itself."""
    given = arguments(call)
    what = deed(call.tool, given)
    paths = [given[key] for key in PATHS if isinstance(given.get(key), str)] or WRITTEN.findall(str(given.get("command", "")))
    return changes(what) and not (paths and all(TRIAL.search(path) for path in paths))


def is_quiet(tool: str | None) -> bool:
    """Whether a tool only waits, keeps a note, or moves something on a page."""
    name = words(tool)
    return bool(name) and (name[0] in QUIET or name[-1] in QUIET)


def is_named(call: Step, named: Iterable[str]) -> bool:
    """Whether the tool of a call is one of ``named``, where ``*`` stands for any characters."""
    return any(fnmatchcase((call.tool or "").lower(), pattern.lower()) for pattern in named)


def is_silent(call: Step, named: Iterable[str] = ()) -> bool:
    """Whether a call has nothing to return when all is well: it changes something, waits, or keeps a note.
    ``named`` holds further names of tools, with ``*`` for any characters."""
    what = deed(call.tool, arguments(call))
    return changes(what) or hands_over(what) or is_quiet(what) or is_named(call, named)


def _tells_failure(key: str, value: Any) -> bool:
    """Whether a field with which a result in JSON speaks about the call itself says that it failed."""
    name = re.sub(r"[\W_]+", "", key).lower()
    if name in ERROR_FIELDS:
        return bool(value) and str(value).strip().lower() not in NO_ERROR and not (name == "errors" and isinstance(value, int))  # a number of errors is a count
    if name in ("status", "statuscode"):
        return value == "error" or (isinstance(value, int) and 400 <= value < 600)
    return ((name == "iserror" and value is True) or (name in ("success", "ok") and value is False)
            or (name in EXIT_FIELDS and isinstance(value, int) and value != 0))


def says_failed(call: Step, result: Step) -> bool:
    """Whether a result says that its call failed. The output of a program may hold the error anywhere. What another tool
    returns, a page, a record or the hits of a search, can speak of errors itself. There only the beginning of the text
    counts and, in JSON, the fields in which the tool speaks about the call, such as "error" and "success"."""
    tool = call.tool or result.tool
    name = set(words(tool))
    program = not tool or (bool(name & PROGRAMS) and not name & ROWS)
    found = [data for _, data in nested(result.content)]  # the result itself, when it is JSON, and all that it holds
    if program and deed(tool, arguments(call)) != "read":
        said = "\n".join(data for data in found if isinstance(data, str)) if found else NUMBERED.sub(" ", result.content)
        return bool(FAILED.search(MEASURE.sub(" ", said))) or any(_tells_failure(k, v) for data in found if isinstance(data, dict) for k, v in data.items())
    data = found[0] if found else NUMBERED.sub(" ", result.content)
    while isinstance(data, dict) and data and not program:
        if any(_tells_failure(k, v) for k, v in data.items()):
            return True
        data = next(iter(data.values())) if len(data) == 1 else None  # {"result": ...}
    return isinstance(data, str) and bool(NO_RESULT.search(MEASURE.sub(" ", data[:2000])) or (program and EXIT_CODE.search(data)))


def failures(trace: Trace) -> dict[int, int]:
    """The results that say that a call failed, each with the step of the call: by their status, by an exit code, or
    in words such as "Error:"."""
    return {step.index: author for step, author in zip(trace.steps, trace.authors())
            if trace.is_tool(step) and not trace.outside(step) and (step.error or says_failed(trace.steps[author], step))}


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
