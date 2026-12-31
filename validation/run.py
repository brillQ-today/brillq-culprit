"""Measure brillQ Culprit on failed agent runs whose mistakes were marked by other people.

    python validation/run.py            download, measure, print the tables, write results.json
    python validation/run.py --check    measure again and exit 1 when a figure differs from results.json

- Who&When: the named agent and the named step are the ones the annotators marked (the measures of the
  paper). Only the half of the runs that was not used to design the rules (``Case.split == "test"``).
- TRAIL: annotators marked every error they found in a trace, with its impact, and no single decisive
  step. Counted is (1) whether the step that Culprit names carries a marked error, and (2) whether it is
  the earliest step with an error of the highest impact in that trace, the closest these labels come to
  "the decisive step". A step is one model call of an agent with the tool call it makes and its result.
  No rule was written or tuned on these labels.
- Wrong decisions that work, on the airline runs of tau-bench and tau2-bench: failed runs in which the agent
  changed something that was not to be changed, although every such call succeeded. The benchmarks say which
  calls were expected; the first change that is not among them is the one to be named. No airline run was read
  before the rules were settled. They were developed on the shop runs of the same benchmarks.
  The successful runs of the same files show how often Culprit accuses an agent that did its work.
- AgentRx: the step that the annotators marked as the root cause of a failed customer service run. These runs
  are not a blind test: their labels were read while the rules for wrong decisions were written.
- Confidence: how often the named step is right at each level. Above the threshold Culprit speaks of the
  "Decisive step", below it of a "Possible cause".
- The same 44 runs were marked by two groups of annotators (Who&When and AgentRx). How often the two
  groups name the same step shows how well the question can be answered at all.

Baselines on the same steps: a random step (its expected value), the last step, the first step after the
opening one, the first step with an error word in it, and for wrong decisions the first and the last call that
changed something. No model is called, and the correct answer or the expected calls are given to the library
only where it says so.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from brillq_culprit import Step, Trace, attribute, from_messages
from brillq_culprit.whowhen import BASELINES, Case, agent_match, random_baseline
from brillq_culprit.whowhen import load as load_cases

HERE = Path(__file__).resolve().parent
SOURCES: dict[str, dict[str, Any]] = {
    "whowhen": {
        "name": "Who&When (Zhang et al., ICML 2025, arXiv 2505.00212)",
        "url": "https://github.com/mingyin1/Agents_Failure_Attribution",
        "commit": "b2bae5c5b06d681d04ea5e9b63b7a30525c04925",
        "licence": "MIT",
        "paths": ["/Who&When/"],
    },
    "trail": {
        "name": "TRAIL (Deshpande et al., 2025, arXiv 2505.08638)",
        "url": "https://github.com/patronus-ai/trail-benchmark",
        "commit": "0ffbed9db859b4a66250dc783fa4dccf86869595",
        "licence": "MIT",
        "paths": ["/benchmarking/data/", "/benchmarking/processed_annotations_gaia/",
                  "/benchmarking/processed_annotations_swe_bench/"],
    },
    "agentrx": {
        "name": "AgentRx (Barke et al., 2026, arXiv 2602.02475)",
        "url": "https://github.com/microsoft/AgentRx",
        "commit": "7a18c79708e7671be15124460f4f7296107c2a55",
        "licence": "MIT",
        "paths": ["/data/ground_truth/", "/data/tau_retail/tau_dataset_failed.json"],
    },
    "taubench": {
        "name": "tau-bench (Yao et al., 2024, arXiv 2406.12045)",
        "url": "https://github.com/sierra-research/tau-bench",
        "commit": "59a200c6d575d595120f1cb70fea53cef0632f6b",
        "licence": "MIT",
        "paths": ["/historical_trajectories/*airline.json"],
    },
    "tau2bench": {
        "name": "tau2-bench (Barres et al., 2025, arXiv 2506.07982)",
        "url": "https://github.com/sierra-research/tau2-bench",
        "commit": "9826b62bc1ef4d00e70339c0d84a083d7e35ec79",
        "licence": "MIT",
        "paths": ["/data/tau2/results/final/*airline*.json"],
    },
}
AIRLINE_CHANGES = ("book_reservation", "cancel_reservation", "send_certificate", "update_reservation_baggages",
                   "update_reservation_flights", "update_reservation_passengers")  # the tools that write to its database
ERROR_WORD = re.compile(r"error|exception|traceback|failed|failure", re.I)
IMPACT = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}
CATEGORIES = (  # the taxonomy of TRAIL, as listed in the scoring script of its authors
    "Language-only", "Tool-related", "Poor Information Retrieval", "Incorrect Memory Usage",
    "Tool Output Misinterpretation", "Incorrect Problem Identification", "Tool Selection Errors",
    "Formatting Errors", "Instruction Non-compliance", "Tool Definition Issues", "Environment Setup Errors",
    "Rate Limiting", "Authentication Errors", "Service Errors", "Resource Not Found", "Resource Exhaustion",
    "Timeout Issues", "Context Handling Failures", "Resource Abuse", "Goal Deviation", "Task Orchestration")

Method = Callable[[Trace], int | None]


# --- data ------------------------------------------------------------------------------------------------

def fetch(key: str, cache: Path) -> Path:
    """The files of a source at its pinned commit, and nothing else of the repository."""
    source = SOURCES[key]
    folder = cache / f"{key}-{source['commit'][:12]}"
    if (folder / ".complete").is_file():
        return folder
    folder.mkdir(parents=True, exist_ok=True)

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(folder), *args], check=True, stdout=subprocess.DEVNULL)

    git("init", "--quiet")
    git("config", "remote.origin.url", source["url"])
    git("config", "remote.origin.promisor", "true")
    git("config", "remote.origin.partialclonefilter", "blob:none")
    git("config", "core.autocrlf", "false")
    git("fetch", "--quiet", "--depth", "1", "--filter=blob:none", "origin", source["commit"])
    git("sparse-checkout", "set", "--no-cone", *source["paths"])
    git("checkout", "--quiet", "--force", "FETCH_HEAD")
    (folder / ".complete").touch()
    return folder


def read_json(path: Path) -> Any:
    """JSON; one label file of TRAIL has a comma after the last item of a list, which JSON does not allow."""
    text = path.read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return json.loads(re.sub(r",(\s*[\]}])", r"\1", text))


# --- TRAIL: spans as steps -------------------------------------------------------------------------------

class Run:
    """One TRAIL trace as steps the library reads, and the place of every span among them."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.steps: list[Step] = []
        self.unit_of_step: list[str] = []      # for every step the agent step ("unit") it belongs to
        self.unit_of_span: dict[str, str] = {}
        self.question = ""
        for span in data["spans"]:
            self._visit(span, "agent", None, False, {})
        self.trace = Trace(self.steps, self.question)

    def _add(self, unit: str, agent: str, content: str, kind: str = "message", tool: str | None = None,
             error: bool = False, **meta: Any) -> int:
        self.steps.append(Step(len(self.steps), agent, content, kind, tool, error, meta))
        self.unit_of_step.append(unit)
        return len(self.steps) - 1

    def _visit(self, span: dict[str, Any], agent: str, unit: str | None, inside_tool: bool,
               managed: dict[str, str]) -> int | None:
        """Add the steps of a span and everything below it; the number of the step it took, for a model call."""
        attributes = span["span_attributes"]
        kind = attributes.get("openinference.span.kind")
        identity = span["span_id"]
        taken: int | None = None
        if kind == "AGENT":
            name = span["span_name"].split(".")[0]
            agent = managed.get("name") or name  # an agent run by another one has a name, the first one has none
            managed = {"name": str(attributes.get("smolagents.managed_agents.0.name") or "")}
            if not self.question:
                self.question = str(json.loads(attributes["input.value"]).get("task") or "")
            unit = None
        elif kind == "CHAIN":
            unit = identity
        elif kind == "TOOL":
            inside_tool = True
        elif kind == "LLM" and unit is None:
            unit = identity  # planning, outside the numbered steps
        if kind == "LLM" and not inside_tool:
            assert unit is not None
            taken = self._model_call(span, unit, agent)
        self.unit_of_span[identity] = unit or identity
        author: int | None = None
        for child in span["child_spans"]:
            name = agent if kind in ("AGENT", "CHAIN", "TOOL", "LLM") else span["span_name"]
            step = self._visit(child, name, unit, inside_tool, managed)
            author = step if step is not None else author
        if kind == "CHAIN" and unit is not None:
            failed = span["status_code"] == "Error"
            seen = span["status_message"] if failed else attributes.get("output.value")
            if author is not None and (failed or seen is not None):  # what the agent got back in this step
                tool = self.steps[author].tool or "python_interpreter"
                self._add(unit, tool, str(seen or ""), "tool_result", tool, failed, call=author)
        return taken

    def _model_call(self, span: dict[str, Any], unit: str, agent: str) -> int:
        a = span["span_attributes"]
        text = str(a.get("llm.output_messages.0.message.content") or "")
        calls: list[tuple[str, str]] = []
        while (name := a.get(f"llm.output_messages.0.message.tool_calls.{len(calls)}.tool_call.function.name")) is not None:
            calls.append((str(name), str(a.get(
                f"llm.output_messages.0.message.tool_calls.{len(calls)}.tool_call.function.arguments") or "")))
        step = -1
        if text.strip() or not calls:
            step = self._add(unit, agent, text)
        for name, arguments in calls:
            step = self._add(unit, agent, f"{name}({arguments})", "tool_call", name)
        if span["status_code"] == "Error":
            self._add(unit, "model", str(span["status_message"]), "tool_result", "model", True, call=step)
        return step


def category(raw: str) -> str:
    """The annotators wrote some categories in more than one way ("Language-Only", "Context Handling Failure")."""
    def plain(text: str) -> str:
        text = re.sub(r"[^a-z]", "", text.lower()).replace("complience", "compliance")
        return re.sub(r"(errors?|issues?|s)$", "", text)

    known = {plain(name): name for name in CATEGORIES}
    return known[plain(raw)]


# --- methods and measures --------------------------------------------------------------------------------

def culprit(trace: Trace) -> int | None:
    return attribute(trace).step


def guesses(traces: Iterable[Trace]) -> int:
    """Runs where Culprit finds nothing in the log and says that the step it names is only its usual place."""
    return sum(attribute(trace).method == "fallback" for trace in traces)


def by_confidence(verdicts: Iterable[tuple[str, bool]]) -> dict[str, Any]:
    """How often the named step is the right one, for every level of confidence and for the two words used for it."""
    rows = list(verdicts)
    return {level: share(hit for given, hit in rows if given == level) for level in ("high", "medium", "low")} | {
        "Decisive step": share(hit for given, hit in rows if given != "low"),
        "Possible cause": share(hit for given, hit in rows if given == "low")}


def last_step(trace: Trace) -> int | None:
    return next((s.index for s in reversed(trace.steps) if trace.acts(s)), None)


def first_step(trace: Trace) -> int | None:
    return next((s.index for s in trace.steps[1:] if trace.acts(s)), None)


def first_error_word(trace: Trace) -> int | None:
    """The first step with an error word, or the step that made the call when a tool said it; else the last step."""
    for step in trace.steps[1:]:
        if (trace.is_tool(step) or trace.acts(step)) and ERROR_WORD.search(step.content):
            return trace.author_of(step.index)
    return last_step(trace)


METHODS: dict[str, Method] = {"brillQ Culprit": culprit, "last step": last_step,
                              "first step after the opening one": first_step,
                              "first step with an error word": first_error_word}


def wilson(hits: float, n: int, z: float = 1.959964) -> list[float]:
    if n == 0:
        return [0.0, 1.0]
    p = hits / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def share(flags: Iterable[bool]) -> dict[str, Any]:
    values = [bool(f) for f in flags]
    n = len(values)
    return {"hits": sum(values), "n": n, "share": round(sum(values) / n, 4) if n else None,
            "ci95": wilson(sum(values), n)}


def expected(chances: Iterable[float]) -> dict[str, Any]:
    values = list(chances)
    return {"n": len(values), "share": round(sum(values) / len(values), 6) if values else None}


def paired(ours: list[bool], theirs: list[bool]) -> dict[str, Any]:
    """Runs that only one of two methods gets right, and the exact two-sided McNemar test."""
    a = sum(x and not y for x, y in zip(ours, theirs))
    b = sum(y and not x for x, y in zip(ours, theirs))
    n = a + b
    p = min(1.0, 2 * sum(math.comb(n, k) for k in range(min(a, b) + 1)) / 2 ** n) if n else 1.0
    return {"only_culprit": a, "only_baseline": b, "p_value": float(f"{p:.2g}")}


def compare(hits: dict[str, list[bool]]) -> dict[str, Any]:
    """The share of every method, and for a simple rule the paired test against each way of using Culprit."""
    ours = [name for name in hits if name.startswith("brillQ Culprit")]
    return {name: share(flags) | ({} if name in ours else {"against": {o: paired(hits[o], flags) for o in ours}})
            for name, flags in hits.items()}


# --- the parts -------------------------------------------------------------------------------------------

def who_and_when(folder: Path) -> dict[str, Any]:
    cases = [c for c in load_cases(folder / "Who&When") if c.split == "test"]
    out = {}
    for subset in ("Algorithm-Generated", "Hand-Crafted"):
        chosen = [c for c in cases if c.subset == subset]
        verdicts: dict[str, Callable[[Case], tuple[str | None, int | None]]] = {
            "brillQ Culprit": lambda c: _named(attribute(c.trace, c.ground_truth)),
            "brillQ Culprit, answer not known": lambda c: _named(attribute(c.trace)),
            "last step": lambda c: _at(c.trace, last_step(c.trace)),
            "first step after the opening one": lambda c: _at(c.trace, first_step(c.trace)),
            "first step with an error word": lambda c: _at(c.trace, first_error_word(c.trace)),
            "first step of the second agent": lambda c: _named(BASELINES["second-agent-first-step"](c)),
        }
        given = {name: [verdict(c) for c in chosen] for name, verdict in verdicts.items()}
        chance = random_baseline(chosen)
        out[subset] = {
            "runs": len(chosen), "runs_without_evidence": guesses(c.trace for c in chosen),
            "agent": compare({k: [agent_match(a, c.agent) for (a, _), c in zip(v, chosen)] for k, v in given.items()})
            | {"random": {"n": len(chosen), "share": round(chance["agent_accuracy"], 6)}},
            "step": compare({k: [s == c.step for (_, s), c in zip(v, chosen)] for k, v in given.items()})
            | {"random": {"n": len(chosen), "share": round(chance["step_accuracy"], 6)}},
            "step_by_confidence": by_confidence((v.confidence, v.step == c.step) for c in chosen for v in [attribute(c.trace)]),
            "agent_by_confidence": by_confidence((v.confidence, agent_match(v.agent, c.agent))
                                                 for c in chosen for v in [attribute(c.trace)]),
        }
    return out


def _named(result: Any) -> tuple[str | None, int | None]:
    return result.agent, result.step


def _at(trace: Trace, step: int | None) -> tuple[str | None, int | None]:
    return (None if step is None else trace.steps[step].agent), step


def trail_runs(folder: Path) -> Iterator[tuple[str, str, Run, list[dict[str, Any]]]]:
    root = folder / "benchmarking"
    for system, labels in (("GAIA", "processed_annotations_gaia"), ("SWE Bench", "processed_annotations_swe_bench")):
        for path in sorted((root / labels).glob("*.json")):
            errors = read_json(path).get("errors") or []
            yield system, path.stem, Run(read_json(root / "data" / system / path.name)), errors


def trail(folder: Path) -> dict[str, Any]:
    named: dict[str, dict[str, list[bool]]] = {}
    earliest: dict[str, dict[str, list[bool]]] = {}
    chance: dict[str, dict[str, list[float]]] = {}
    without_errors: dict[str, int] = {}
    traces: dict[str, list[Trace]] = {}
    levels: dict[str, list[str]] = {}
    lost = 0
    found: dict[str, dict[str, list[bool]]] = {}
    marked_steps: dict[str, list[bool]] = {}
    other_steps: dict[str, list[bool]] = {}
    for system, _, run, errors in trail_runs(folder):
        marked: dict[str, int] = {}
        kinds: set[tuple[str, str]] = set()
        for error in errors:
            unit = run.unit_of_span.get(str(error["location"]))
            if unit is None:
                lost += 1  # the label names a span that the trace does not have
                continue
            marked[unit] = max(marked.get(unit, 0), IMPACT[error["impact"]])
            kinds.add((unit, category(error["category"])))
        if not marked:
            without_errors[system] = without_errors.get(system, 0) + 1
            continue
        order = list(dict.fromkeys(u for s, u in zip(run.steps, run.unit_of_step) if run.trace.acts(s)))
        first = next(u for u in order if marked.get(u) == max(marked.values()))
        traces.setdefault(system, []).append(run.trace)
        levels.setdefault(system, []).append(attribute(run.trace).confidence)
        for name, method in METHODS.items():
            step = method(run.trace)
            unit = None if step is None else run.unit_of_step[step]
            named.setdefault(system, {}).setdefault(name, []).append(unit in marked)
            earliest.setdefault(system, {}).setdefault(name, []).append(unit == first)
        chances = chance.setdefault(system, {"marked": [], "first": []})
        chances["marked"].append(sum(u in marked for u in order) / len(order))
        chances["first"].append(1 / len(order))
        evidence = {run.unit_of_step[s] for s in _with_evidence(run.trace)}
        for unit, kind in kinds:
            found.setdefault(system, {}).setdefault(kind, []).append(unit in evidence)
        for unit in order:
            (marked_steps if unit in marked else other_steps).setdefault(system, []).append(unit in evidence)
    out: dict[str, Any] = {}
    for system in ("GAIA", "SWE Bench"):
        out[system] = {
            "runs": len(traces[system]), "runs_without_marked_errors": without_errors.get(system, 0),
            "runs_without_evidence": guesses(traces[system]),
            "named_step_has_a_marked_error": compare(named[system]) | {"random": expected(chance[system]["marked"])},
            "earliest_error_of_highest_impact": compare(earliest[system]) | {"random": expected(chance[system]["first"])},
            "marked_error_by_confidence": by_confidence(zip(levels[system], named[system]["brillQ Culprit"])),
            "earliest_error_by_confidence": by_confidence(zip(levels[system], earliest[system]["brillQ Culprit"])),
            "evidence_at_steps_with_a_marked_error": share(marked_steps[system]),
            "evidence_at_steps_without_one": share(other_steps[system]),
            "evidence_by_category": {name: share(flags) for name, flags in
                                     sorted(found[system].items(), key=lambda item: (-len(item[1]), item[0]))},
        }
    out["labels_that_name_no_span"] = lost
    return out


def _with_evidence(trace: Trace) -> set[int]:
    """Steps with evidence of a mistake. That an agent speaks for the first time is a prior, not evidence."""
    return {c.step for c in attribute(trace).candidates if any(s.kind != "first-contribution" for s in c.signals)}


# --- wrong decisions that work ---------------------------------------------------------------------------

def service_runs(folder: Path) -> Iterator[tuple[list[dict[str, Any]], bool, list[dict[str, Any]]]]:
    """(messages, whether the task was solved, the calls that were expected) of every run in the files of a benchmark."""
    for path in sorted(folder.glob("historical_trajectories/*.json")):
        for run in read_json(path):
            yield run["traj"], run["reward"] >= 1, [{"name": a["name"], "arguments": a["kwargs"]} for a in run["info"]["task"]["actions"]]
    for path in sorted(folder.glob("data/tau2/results/final/*.json")):
        data = read_json(path)
        tasks = {task["id"]: task["evaluation_criteria"]["actions"] or [] for task in data["tasks"]}
        for run in data["simulations"]:
            yield (run["messages"], run["reward_info"]["reward"] >= 1,
                   [{"name": a["name"], "arguments": a["arguments"]} for a in tasks[run["task_id"]]])


def plain(value: Any) -> str:
    """A value as text that does not depend on capitals, on the order inside it, or on 5 against 5.0."""
    if isinstance(value, dict):
        return "{" + ",".join(f"{k}:{plain(v)}" for k, v in sorted(value.items())) + "}"
    if isinstance(value, list):
        return "[" + ",".join(sorted(map(plain, value))) + "]"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{float(value):g}"
    return str(value).strip().lower()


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


def wrong_change(messages: list[dict[str, Any]], expected_calls: list[dict[str, Any]], tools: Iterable[str]) -> int | None:
    """The message with the first change that is not among the expected ones."""
    left = Counter((a["name"], plain(a["arguments"])) for a in expected_calls)
    for number, name, given in changes_made(messages, tools):
        if not left[name, given]:
            return number
        left[name, given] -= 1
    return None


def wrong_decisions(folder: Path, tools: tuple[str, ...] = AIRLINE_CHANGES) -> dict[str, Any]:
    """Failed runs in which a change that should not have been made went through, and the successful runs beside them."""
    hits: dict[str, list[bool]] = {name: [] for name in (*METHODS, "first call that changed something", "last call that changed something")}
    chances: list[float] = []
    among_changes: list[float] = []
    several: list[int] = []
    levels: list[tuple[str, bool]] = []
    decisive: dict[bool, list[bool]] = {True: [], False: []}
    for messages, solved, expected_calls in service_runs(folder):
        trace = from_messages(messages)
        verdict = attribute(trace)
        decisive[solved].append(verdict.label == "Decisive step")
        wrong = None if solved else wrong_change(messages, expected_calls, tools)
        if wrong is None:
            continue
        for name, method in METHODS.items():
            step = method(trace)
            hits[name].append(step is not None and trace.steps[step].meta["message"] == wrong)
        made = sorted({number for number, _, _ in changes_made(messages, tools)})
        hits["first call that changed something"].append(made[0] == wrong)
        hits["last call that changed something"].append(made[-1] == wrong)
        among_changes.append(1 / len(made))
        if len(made) > 1:
            several.append(len(among_changes) - 1)
        acting = {s.meta["message"] for s in trace.steps if trace.acts(s)}
        chances.append(1 / len(acting))
        levels.append((verdict.confidence, hits["brillQ Culprit"][-1]))
    return {"runs": len(levels), "failed_runs": len(decisive[False]), "successful_runs": len(decisive[True]),
            "step": compare(hits) | {"random": expected(chances), "random call that changed something": expected(among_changes)},
            "step_when_several_calls_changed_something": compare({name: [flags[i] for i in several] for name, flags in hits.items()})
            | {"random call that changed something": expected(among_changes[i] for i in several)},
            "step_by_confidence": by_confidence(levels),
            "called_decisive_in_failed_runs": share(decisive[False]), "called_decisive_in_successful_runs": share(decisive[True])}


def _root_cause(label: dict[str, Any]) -> dict[str, Any]:
    chosen = str(label["root_cause"]["failure_id"])  # written as text in one label
    cause: dict[str, Any] = next(f for f in label["failures"] if str(f["failure_id"]) == chosen)
    return cause


def customer_service(folder: Path) -> dict[str, Any]:
    labels = read_json(folder / "data/ground_truth/tau_ground_truth.json")
    logs = {run["task_id"]: run for run in read_json(folder / "data/tau_retail/tau_dataset_failed.json")}
    hits: dict[str, list[bool]] = {name: [] for name in METHODS}
    with_calls: list[bool] = []
    chances: list[float] = []
    by_user: list[bool] = []
    by_category: dict[str, list[int]] = {}
    traces: list[Trace] = []
    levels: list[str] = []
    on_think = 0
    for label in labels:
        log = logs[label["trajectory_id"]]
        trace = from_messages(log["traj"])
        traces.append(trace)
        levels.append(attribute(trace).confidence)
        on_think += trace.steps[attribute(trace).step or 0].tool == "think"
        cause = _root_cause(label)
        message = cause["step_number"] - 1  # steps are counted from 1
        for name, method in METHODS.items():
            step = method(trace)
            hits[name].append(step is not None and trace.steps[step].meta["message"] == message)
        known = attribute(trace, expected_calls=log["info"]["task"]["actions"]).step
        with_calls.append(known is not None and trace.steps[known].meta["message"] == message)
        acting = {s.meta["message"] for s in trace.steps if trace.acts(s)}
        chances.append((message in acting) / len(acting))
        by_user.append(cause["failed_agent"] == "User")
        tally = by_category.setdefault(cause["failure_category"], [0, 0])
        tally[0] += hits["brillQ Culprit"][-1]
        tally[1] += 1
    agent_only = [i for i, user in enumerate(by_user) if not user]
    return {"runs": len(labels), "root_cause_is_the_customer": sum(by_user), "runs_without_evidence": guesses(traces),
            "verdicts_on_a_think_tool_that_returns_nothing": on_think,
            "step": compare(hits) | {"random": expected(chances)},
            "step_when_the_agent_is_the_cause": compare(
                {name: [flags[i] for i in agent_only] for name, flags in hits.items()})
            | {"random": expected([chances[i] for i in agent_only])},
            "step_with_the_expected_calls": share(with_calls),
            "step_with_the_expected_calls_when_the_agent_is_the_cause": share(with_calls[i] for i in agent_only),
            "step_by_confidence": by_confidence(zip(levels, hits["brillQ Culprit"])),
            "found_by_category": {k: {"hits": v[0], "n": v[1]} for k, v in sorted(by_category.items(), key=lambda i: -i[1][1])}}


def two_groups(whowhen: Path, agentrx: Path) -> dict[str, Any]:
    """The runs of Who&When that the authors of AgentRx marked again."""
    cases = {}
    for case in load_cases(whowhen / "Who&When", ("Hand-Crafted",)):
        path = whowhen / "Who&When" / f"{case.id}.json"
        cases[read_json(path)["question_ID"]] = case
    rows = []
    for label in read_json(agentrx / "data/ground_truth/magentic_one_ground_truth.json"):
        case, cause = cases[label["trajectory_id"]], _root_cause(label)
        any_step = {f["step_number"] - 1 for f in label["failures"]}
        rows.append((case, cause["failed_agent"], cause["step_number"] - 1, any_step))
    held_out = [r for r in rows if r[0].split == "test"]
    verdict = {r[0].id: attribute(r[0].trace) for r in held_out}
    return {
        "runs": len(rows),
        "same_agent": share(agent_match(agent, c.agent) for c, agent, _, _ in rows),
        "same_step": share(step == c.step for c, _, step, _ in rows),
        "within_two_steps": share(abs(step - c.step) <= 2 for c, _, step, _ in rows),
        "step_of_the_first_group_is_marked_by_the_second": share(c.step in any_step for c, _, _, any_step in rows),
        "culprit_on_the_held_out_runs": {
            "runs": len(held_out),
            "step_by_the_labels_of_who_and_when": share(verdict[c.id].step == c.step for c, _, _, _ in held_out),
            "step_by_the_labels_of_agentrx": share(verdict[c.id].step == step for c, _, step, _ in held_out),
        },
    }


# --- output ----------------------------------------------------------------------------------------------

def measure(cache: Path) -> dict[str, Any]:
    folders = {key: fetch(key, cache) for key in SOURCES}
    return {
        "sources": {key: {k: s[k] for k in ("name", "url", "commit", "licence")} for key, s in SOURCES.items()},
        "who_and_when_held_out": who_and_when(folders["whowhen"]),
        "trail": trail(folders["trail"]),
        "wrong_decisions_airline": {"tau-bench": wrong_decisions(folders["taubench"]), "tau2-bench": wrong_decisions(folders["tau2bench"])},
        "agentrx_customer_service": customer_service(folders["agentrx"]),
        "two_groups_of_annotators": two_groups(folders["whowhen"], folders["agentrx"]),
    }


def cell(result: dict[str, Any]) -> str:
    text = f"{result['hits'] / result['n'] if 'hits' in result else result['share']:6.1%}"
    return text + (f" [{result['ci95'][0]:.0%}, {result['ci95'][1]:.0%}]" if "ci95" in result else "")


def levels(part: dict[str, Any]) -> str:
    return ", ".join(f"{level} {result['hits']}/{result['n']}" for level, result in part.items())


def show(results: dict[str, Any]) -> None:
    def table(title: str, part: dict[str, Any], columns: dict[str, dict[str, Any]]) -> None:
        print(f"\n{title}" + (f"; no evidence in {part['runs_without_evidence']} of them" if "runs_without_evidence" in part else ""))
        width = max(len(name) for column in columns.values() for name in column)
        print(" " * (width + 2) + "".join(f"{name:<26}" for name in columns))
        for name in dict.fromkeys(name for column in columns.values() for name in column):
            print(f"  {name:<{width}}" + "".join(f"{cell(column[name]) if name in column else '':<26}" for column in columns.values()))

    for subset, part in results["who_and_when_held_out"].items():
        table(f"Who&When, {subset}, held-out half, {part['runs']} runs", part, {"agent": part["agent"], "step": part["step"]})
        print(f"  by confidence: the step {levels(part['step_by_confidence'])}; the agent {levels(part['agent_by_confidence'])}")
    for system in ("GAIA", "SWE Bench"):
        part = results["trail"][system]
        table(f"TRAIL, {system}, {part['runs']} runs with marked errors", part,
              {"has a marked error": part["named_step_has_a_marked_error"],
               "earliest, highest impact": part["earliest_error_of_highest_impact"]})
        print(f"  by confidence: a marked error {levels(part['marked_error_by_confidence'])}")
        print(f"  share of steps where Culprit has evidence: with a marked error "
              f"{cell(part['evidence_at_steps_with_a_marked_error'])}, without {cell(part['evidence_at_steps_without_one'])}")
        print("  by category:", ", ".join(f"{name} {v['hits']}/{v['n']}" for name, v in part["evidence_by_category"].items()))
    for source, part in results["wrong_decisions_airline"].items():
        table(f"Wrong decisions that work, airline runs of {source}: {part['runs']} of {part['failed_runs']} failed runs", part,
              {"the wrong change": part["step"], "with several changes": part["step_when_several_calls_changed_something"]})
        print(f"  by confidence: {levels(part['step_by_confidence'])}")
        print(f"  a decisive step is named in {cell(part['called_decisive_in_failed_runs'])} of the failed and in "
              f"{cell(part['called_decisive_in_successful_runs'])} of the {part['successful_runs']} successful runs")
    part = results["agentrx_customer_service"]
    table(f"AgentRx, customer service, {part['runs']} runs ({part['root_cause_is_the_customer']} caused by the customer)", part,
          {"root cause step": part["step"], "agent is the cause": part["step_when_the_agent_is_the_cause"]})
    print(f"  with the expected calls known: {cell(part['step_with_the_expected_calls'])}, when the agent is the cause "
          f"{cell(part['step_with_the_expected_calls_when_the_agent_is_the_cause'])}")
    print(f"  by confidence: {levels(part['step_by_confidence'])}")
    print(f"  verdicts on a think tool that returns nothing: {part['verdicts_on_a_think_tool_that_returns_nothing']}")
    print("  found by category:", ", ".join(f"{k} {v['hits']}/{v['n']}" for k, v in part["found_by_category"].items()))
    part = results["two_groups_of_annotators"]
    print(f"\nTwo groups of annotators on the same {part['runs']} runs: same agent {cell(part['same_agent'])}, "
          f"same step {cell(part['same_step'])}, within two steps {cell(part['within_two_steps'])}")
    ours = part["culprit_on_the_held_out_runs"]
    print(f"Culprit on the {ours['runs']} of them in the held-out half: step by the labels of Who&When "
          f"{cell(ours['step_by_the_labels_of_who_and_when'])}, by those of AgentRx {cell(ours['step_by_the_labels_of_agentrx'])}")


def differences(stored: Any, measured: Any, path: str = "") -> list[str]:
    if isinstance(stored, dict) and isinstance(measured, dict):
        return [line for key in sorted({*stored, *measured}, key=str)
                for line in differences(stored.get(key), measured.get(key), f"{path}/{key}")]
    return [] if stored == measured else [f"{path}: stored {stored}, measured {measured}"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure brillQ Culprit on failed runs marked by other people.")
    parser.add_argument("--check", action="store_true", help="compare with results.json instead of writing it")
    parser.add_argument("--cache", type=Path, default=HERE / ".cache", help="folder for the downloaded data")
    args = parser.parse_args()
    start = time.monotonic()
    results = json.loads(json.dumps(measure(args.cache)))
    show(results)
    print(f"\n{time.monotonic() - start:.0f} seconds")
    target = HERE / "results.json"
    if not args.check:
        target.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        return 0
    found = differences(json.loads(target.read_text(encoding="utf-8")), results)
    print("\n".join(found) if found else "The figures are those in results.json.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
