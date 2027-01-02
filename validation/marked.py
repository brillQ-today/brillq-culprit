"""Failed runs in which one step is marked as the decisive one, from several collections, in one form.

Most marks were set by people. In the customer service runs of tau-bench and tau2-bench the mark follows from the
benchmark, which knows the right calls: it is the first change that should not have been made.

``part`` says what a run was used for. It follows from the collection and the name of the file, by a rule that was
written down before any blind run was opened:

- "work": the rules were written and the weights of the ranking were learned on these runs.
- "known": no weight was learned from them, but they are no blind test. The other half of Who&When was measured and
  published several times while the rules grew. The labels of AgentRx were read while rules were written.
- "blind": never read and never used to choose a rule or a weight. They were measured when both were settled, and again
  after corrections that were chosen without them.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brillq_culprit import Trace, from_messages
from brillq_culprit.whowhen import load as load_cases

CALLS = re.compile(r"^(?:\[tool_calls\]|Tool calls:)[ \t]*$", re.M)
CALL = re.compile(r"^(?:- )?([A-Za-z_][\w.\-]*)\(", re.M)
CUSTOMER = re.compile(r"\b[a-z]+_[a-z]+_\d{4}\b")
CHANGES = {  # the tools that write to the database
    "airline": ("book_reservation", "cancel_reservation", "send_certificate", "update_reservation_baggages",
                "update_reservation_flights", "update_reservation_passengers"),
    "shop": ("cancel_pending_order", "exchange_delivered_order_items", "modify_pending_order_address", "modify_pending_order_items",
             "modify_pending_order_payment", "modify_user_address", "return_delivered_order_items"),
}


@dataclass
class Marked:
    collection: str
    part: str
    name: str
    problem: str  # runs on the same problem are never divided between learning and measuring
    trace: Trace
    step: int  # the position of the marked message
    known: list[dict[str, Any]] = field(default_factory=lambda: [{}])  # what may be told to Culprit: nothing, and the answer or the right calls
    by_people: bool = True  # False: the mark follows from the calls that the benchmark expects


def half(task: str) -> str:
    return "blind" if int(hashlib.sha256(task.encode()).hexdigest(), 16) % 2 else "work"


def with_calls(message: dict[str, Any]) -> dict[str, Any]:
    """A message of TrajErrBench, where the requested calls stand in the text, in the form of OpenAI."""
    content = message["content"]
    found = CALLS.search(content) if message["role"] == "assistant" else None
    if not found:
        return {"role": message["role"], "content": content}
    rest, calls, at = content[found.end():], [], 0
    while match := CALL.search(rest, at):
        try:
            given, at = json.JSONDecoder().raw_decode(rest, match.end())
        except ValueError:
            given, at = rest[match.end():].rstrip().removesuffix(")"), len(rest)
        calls.append({"function": {"name": match[1], "arguments": given if isinstance(given, str) else json.dumps(given, ensure_ascii=False)}})
    return {"role": "assistant", "content": content[:found.start()].strip() or None, "tool_calls": calls}


def customer(messages: list[dict[str, Any]], otherwise: str) -> str:
    """The customer of a shop or an airline run: the tasks of one customer are alike."""
    return next((m[0] for x in messages if x["role"] != "system" and (m := CUSTOMER.search(json.dumps(x, ensure_ascii=False)))), otherwise)


def who_and_when(folder: Path) -> Iterator[Marked]:
    for case in load_cases(folder / "Who&When"):
        kind = "automatically built teams" if case.subset == "Algorithm-Generated" else "Magentic-One"
        yield Marked(f"Who&When, {kind}", "work" if case.split == "dev" else "known", case.id, case.trace.question, case.trace, case.step,
                     [{}, {"ground_truth": case.ground_truth}])


def agentrx(folder: Path) -> Iterator[Marked]:
    logs = {run["task_id"]: run for run in json.loads((folder / "data/tau_retail/tau_dataset_failed.json").read_text(encoding="utf-8"))}
    for label in json.loads((folder / "data/ground_truth/tau_ground_truth.json").read_text(encoding="utf-8")):
        log, chosen = logs[label["trajectory_id"]], str(label["root_cause"]["failure_id"])  # written as text in one label
        cause = next(f for f in label["failures"] if str(f["failure_id"]) == chosen)
        yield Marked("AgentRx, shop", "known", str(label["trajectory_id"]), customer(log["traj"], str(log["task_id"])), from_messages(log["traj"]),
                     cause["step_number"] - 1, [{}, {"expected_calls": log["info"]["task"]["actions"]}])


def trajdebug(folder: Path, parts: tuple[str, ...]) -> Iterator[Marked]:
    """TrajErrBench (shop, airline, coding) and AgentErrorBench (ALFWorld, GAIA, WebShop). Files of other parts stay closed."""
    for path in sorted((folder / "data/trajerrbench/en").glob("*/*.json")):
        name = path.stem
        if path.parent.name == "tau2bench":
            kind, part = ("shop", "work") if name.startswith("retail") else ("airline", "blind")
        else:
            kind, name = "coding", name.split("_instance_")[1]
            part = half(name)
        if part in parts:
            data = json.loads(path.read_text(encoding="utf-8"))
            messages = [with_calls(m) for m in data["messages"]]
            question = next(m["content"] for m in messages if m["role"] == "user")
            yield Marked(f"TrajErrBench, {kind}", part, path.stem, name if kind == "coding" else customer(data["messages"], path.stem),
                         from_messages(messages, question=question), data["metadata"]["annotation"]["critical_error_step"])
    for path in sorted((folder / "data/agentdebugbench").glob("*/*.json")) if "blind" in parts else ():
        data = json.loads(path.read_text(encoding="utf-8"))
        step = data["metadata"]["annotation"]["critical_error_step"]
        if step is not None:  # the user in these logs is the environment, which answers every action
            yield Marked(f"AgentErrorBench, {path.parent.name}", "blind", path.stem, data["metadata"]["task_description"],
                         from_messages(data["messages"], question=data["metadata"]["task_description"], tool_agents={"user"}), step)


def service_runs(folder: Path) -> Iterator[tuple[Marked, bool, list[int]]]:
    """(run, whether it was solved, the messages with a call that changed something) for the logs of tau-bench or tau2-bench.
    The mark is the first wrong change of a failed run, or -1. The weights are learned from the shop, not from the airline."""
    for path in sorted([*folder.glob("historical_trajectories/*.json"), *folder.glob("data/tau2/results/final/*.json")]):
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            name = "tau-bench"
            runs = [(run["task_id"], run["traj"], run["reward"], [(a["name"], a["kwargs"]) for a in run["info"]["task"]["actions"]]) for run in data]
        else:
            name, tasks = "tau2-bench", {task["id"]: task["evaluation_criteria"]["actions"] or [] for task in data["tasks"]}
            runs = [(run["task_id"], run["messages"], run["reward_info"]["reward"], [(a["name"], a["arguments"]) for a in tasks[run["task_id"]]])
                    for run in data["simulations"]]
        kind, part = ("shop", "work") if "retail" in path.name else ("airline", "known")
        for task, messages, reward, right in runs:
            made = changes_made(messages, CHANGES[kind])
            wrong = None if reward >= 1 else wrong_change(made, right)
            yield (Marked(f"{name}, {kind}, wrong change", part, str(task), customer(messages, f"{kind} {task}"), from_messages(messages),
                          -1 if wrong is None else wrong, by_people=False),
                   reward >= 1, list(dict.fromkeys(number for number, _, _ in made)))


def changes_made(messages: list[dict[str, Any]], tools: Iterable[str]) -> list[tuple[int, str, str]]:
    """(message, tool, arguments) of every call that changed something: one of the writing tools, without an error.
    The logs of tau-bench use the same id for several calls, so the answer is the next one with the id of the call."""
    out = []
    for number, message in enumerate(messages):
        for call in message.get("tool_calls") or []:
            function = call.get("function") or call
            answer = next((m for m in messages[number + 1:] if m["role"] == "tool"
                           and (m.get("tool_call_id") or m.get("id")) == call["id"]), {})
            if function["name"] in tools and not answer.get("error") and not str(answer.get("content")).lower().startswith("error"):
                given = function["arguments"]
                out.append((number, function["name"], plain(json.loads(given) if isinstance(given, str) else given)))
    return out


def wrong_change(made: list[tuple[int, str, str]], right: list[tuple[str, Any]]) -> int | None:
    """The message with the first change that is not among the expected ones."""
    left = Counter((name, plain(given)) for name, given in right)
    for number, name, given in made:
        if not left[name, given]:
            return number
        left[name, given] -= 1
    return None


def plain(value: Any) -> str:
    """A value as text that does not depend on capitals, on the order inside it, or on 5 against 5.0."""
    if isinstance(value, dict):
        return "{" + ",".join(f"{k}:{plain(v)}" for k, v in sorted(value.items())) + "}"
    if isinstance(value, list):
        return "[" + ",".join(sorted(map(plain, value))) + "]"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{float(value):g}"
    return str(value).strip().lower()


def load(whowhen: Path, rx: Path, debug: Path, *parts: str) -> list[Marked]:
    """The runs of these parts."""
    return [run for run in (*who_and_when(whowhen), *trajdebug(debug, parts), *agentrx(rx)) if run.part in parts]
