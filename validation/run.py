"""Measure brillQ Culprit on failed agent runs whose mistakes were marked by other people.

    python validation/run.py            download, measure, print the tables, write results.json
    python validation/run.py --check    measure again and exit 1 when a figure differs from results.json

Culprit puts the steps of a run in an order, the most probable cause first. Counted is how often the step that people
marked comes first, how often it is among the first three, and the mean of 1 / its place (mean reciprocal rank). A
step is one message of an agent, or one span of a model, with the calls in it.

- Blind runs: TrajErrBench (airline, and half of the coding runs) and AgentErrorBench. Nobody read them, and no rule
  and no weight was chosen with them. They were measured when the rules and the weights were settled, and again after
  corrections; ``first_measurement.json`` holds the figures of the first time, and the fingerprint of both then.
- Known runs: the half of Who&When that no weight was learned from, and AgentRx. They are no blind test (see marked.py).
- TRAIL: annotators marked every error they found in a trace, with its impact, and no single decisive step. Counted
  is whether the named step carries a marked error, and whether it is the earliest step with an error of the highest
  impact in that trace, the closest these labels come to "the decisive step". No rule and no weight comes from them.
- Wrong decisions that work, on the airline runs of tau-bench and tau2-bench: failed runs in which the agent changed
  something that was not to be changed, although every such call succeeded. The benchmarks say which calls were
  expected; the first change that is not among them is the one to be named. The successful runs of the same files show
  how often Culprit finds strong evidence against an agent that did its work.
- Confidence: how often the first cause, and one of the three, is right, next to the probability that Culprit states,
  and how often the words "Decisive step" are right.
- The same 44 runs were marked by two groups of annotators (Who&When and AgentRx). How often the two groups name the
  same step shows how well the question can be answered at all.

Simple rules put the same steps in an order of their own: from the last one back, from the first one on, those with an
error word first, the longest first, and for wrong decisions the calls that changed something. Random is the expected
value for an order drawn by chance. No model is called, and the correct answer or the expected calls are given to the
library only where it says so.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from marked import Marked, service_runs, who_and_when
from marked import load as load_marked

import brillq_culprit
from brillq_culprit import Step, Trace, attribute, from_messages
from brillq_culprit.ranking import PRIORS, turns
from brillq_culprit.whowhen import BASELINES, agent_match, random_baseline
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
    "taubench_shop": {  # only for the learning of the weights, as the next one
        "name": "tau-bench (Yao et al., 2024, arXiv 2406.12045)",
        "url": "https://github.com/sierra-research/tau-bench",
        "commit": "59a200c6d575d595120f1cb70fea53cef0632f6b",
        "licence": "MIT",
        "paths": ["/historical_trajectories/*retail.json"],
    },
    "tau2bench_shop": {
        "name": "tau2-bench (Barres et al., 2025, arXiv 2506.07982)",
        "url": "https://github.com/sierra-research/tau2-bench",
        "commit": "9826b62bc1ef4d00e70339c0d84a083d7e35ec79",
        "licence": "MIT",
        "paths": ["/data/tau2/results/final/gpt-4.1-2025*retail*.json", "/data/tau2/results/final/o4-mini*retail*.json"],
    },
    "trajdebug": {
        "name": "TrajErrBench and AgentErrorBench, as published with TrajDebug (Tsinghua University, EMNLP Findings 2026, arXiv 2608.06346)",
        "url": "https://github.com/THU-KEG/TrajDebug",
        "commit": "5b04f98b1995ec758d9aba70940d17bb7d2d169b",
        "licence": "MIT",
        "paths": ["/data/trajerrbench/en/", "/data/agentdebugbench/"],
    },
}
ERROR_WORD = re.compile(r"error|exception|traceback|failed|failure", re.I)
IMPACT = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}
CATEGORIES = (  # the taxonomy of TRAIL, as listed in the scoring script of its authors
    "Language-only", "Tool-related", "Poor Information Retrieval", "Incorrect Memory Usage",
    "Tool Output Misinterpretation", "Incorrect Problem Identification", "Tool Selection Errors",
    "Formatting Errors", "Instruction Non-compliance", "Tool Definition Issues", "Environment Setup Errors",
    "Rate Limiting", "Authentication Errors", "Service Errors", "Resource Not Found", "Resource Exhaustion",
    "Timeout Issues", "Context Handling Failures", "Resource Abuse", "Goal Deviation", "Task Orchestration")

DECIDES = ("trace.py", "tools.py", "signals.py", "decisions.py", "ranking.py", "assets/ranking.json")  # find the evidence and rank the steps
Order = Callable[[Trace], list[int]]  # the steps of a run, the most suspicious first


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
    """One TRAIL trace as steps the library reads, and the place of every span among them. The model calls of one
    numbered step of an agent belong together: they are one unit, the ``turn`` of its steps."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.steps: list[Step] = []
        self.unit_of_span: dict[str, str] = {}
        self.question = ""
        for span in data["spans"]:
            self._visit(span, "agent", None, False, {})
        self.trace = Trace(self.steps, self.question)

    def _add(self, unit: str, agent: str, content: str, kind: str = "message", tool: str | None = None,
             error: bool = False, **meta: Any) -> int:
        self.steps.append(Step(len(self.steps), agent, content, kind, tool, error, {"span": unit, **meta}))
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

def culprit(trace: Trace) -> list[int]:
    return [cause.step for cause in attribute(trace).candidates]


def agent_steps(trace: Trace) -> dict[int, int]:
    """The first step of every turn of an agent, and how much was written in the turn."""
    return {steps[0].index: sum(len(s.content) for s in steps) for steps, _ in turns(trace, [])}


def last_steps(trace: Trace) -> list[int]:
    return [*agent_steps(trace)][::-1]


def first_steps(trace: Trace) -> list[int]:
    return sorted(agent_steps(trace), key=lambda step: step == 0)


def error_words(trace: Trace) -> list[int]:
    """The steps with an error word, or those that made the call when a tool said it; then the others, from the last one back."""
    return [trace.author_of(step.index) for step in trace.steps[1:] if (trace.is_tool(step) or trace.acts(step)) and ERROR_WORD.search(step.content)] + last_steps(trace)


def longest_steps(trace: Trace) -> list[int]:
    return sorted(written := agent_steps(trace), key=lambda step: -written[step])


RULES: dict[str, Order] = {"the last steps": last_steps, "the first steps after the opening one": first_steps,
                           "the steps with an error word": error_words, "the longest steps": longest_steps}


def in_turns(trace: Trace, steps: Iterable[int]) -> list[Any]:
    """An order of steps as an order of turns, each of them once."""
    return list(dict.fromkeys(trace.steps[step].turn for step in steps))


def wilson(hits: float, n: float, z: float = 1.959964) -> list[float]:
    if n == 0:
        return [0.0, 1.0]
    p = hits / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def share(flags: Iterable[bool], problems: Iterable[str] | None = None) -> dict[str, Any]:
    """How many of the runs, with a 95% interval. Several runs on one problem tell less than as many on different ones:
    when their results are alike, the interval is that of a smaller number of runs, which is written down as well."""
    values = [bool(f) for f in flags]
    n, hits = len(values), sum(values)
    alone = float(n)
    if problems is not None and 0 < hits < n:
        part = hits / n
        apart: dict[str, float] = {}
        for value, problem in zip(values, problems):
            apart[problem] = apart.get(problem, 0.0) + value - part
        alone = min(alone, n * n * part * (1 - part) / sum(x * x for x in apart.values()))
    return {"hits": hits, "n": n, "share": round(hits / n, 6) if n else None, "ci95": wilson(hits / max(1, n) * alone, alone)} | (
        {"counts_as": round(alone, 1)} if problems is not None else {})


def exact(row: dict[str, Any]) -> float:
    """A share in full, from hits and n, so that it is rounded only where it is shown."""
    return float(row["hits"] / row["n"] if "hits" in row else row["share"])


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


def compare(hits: dict[str, list[bool]], problems: list[str] | None = None) -> dict[str, Any]:
    """The share of every method, and for a simple rule the paired test against each way of using Culprit."""
    ours = [name for name in hits if name.startswith("brillQ Culprit")]
    return {name: share(flags, problems) | ({} if name in ours else {"against": {o: paired(hits[o], flags) for o in ours}})
            for name, flags in hits.items()}


def by_confidence(verdicts: Iterable[tuple[str, bool]]) -> dict[str, Any]:
    """How often the named step is the right one, for every level of confidence and for the two words used for it."""
    rows = list(verdicts)
    return {level: share(hit for given, hit in rows if given == level) for level in ("high", "medium", "low")} | {
        "Decisive step": share(hit for given, hit in rows if given == "high"),
        "Possible cause": share(hit for given, hit in rows if given != "high")}


def said_and_true(rows: list[tuple[float, bool, str]], *cuts: float) -> list[dict[str, Any]]:
    """How likely Culprit said something was, on average, and how often it was so: for all runs, and between the cuts."""
    out = []
    for low, high in ((0.0, 1.01), *zip((0.0, *cuts), (*cuts, 1.01))):
        some = [row for row in rows if low <= row[0] < high]
        if some:
            out.append({"from": low, "to": min(high, 1.0), "said": round(sum(row[0] for row in some) / len(some), 6),
                        **share([row[1] for row in some], [row[2] for row in some])})
    return out


TOLD = {"ground_truth": "answer known", "expected_calls": "expected calls known"}


def ranked(runs: list[Marked], **more: list[list[Any]]) -> dict[str, Any]:
    """Where the marked step stands in the order of Culprit and in those of the simple rules; ``more`` holds further
    orders, one for every run."""
    places: dict[str, list[int]] = {}
    sizes, possible, stated, near, decisive, silent = [], [], [], [], [], 0
    for number, run in enumerate(runs):
        verdicts = {", ".join(["brillQ Culprit", *(TOLD[key] for key in known)]): attribute(run.trace, **known) for known in run.known}
        orders = {name: in_turns(run.trace, [cause.step for cause in verdict.candidates]) for name, verdict in verdicts.items()}
        orders |= {name: in_turns(run.trace, rule(run.trace)) for name, rule in RULES.items()}
        orders |= {name.replace("_", " "): given[number] for name, given in more.items()}
        for name, order in orders.items():
            places.setdefault(name, []).append(order.index(run.step) + 1 if run.step in order else 0)
        mine, place = verdicts["brillQ Culprit"], places["brillQ Culprit"][-1]
        silent += mine.method == "fallback"  # it finds nothing in the log and says that it only names a usual place
        stated.append((mine.probability, sum(cause.probability for cause in mine.causes), place))
        every, first = orders["the last steps"], orders["brillQ Culprit"][0]
        near.append(first in every and run.step in every and abs(every.index(first) - every.index(run.step)) <= 2)
        decisive += [place == 1] if mine.label == "Decisive step" else []
        sizes.append(len(every))
        possible.append(run.step in every)
    problems = [run.problem for run in runs]
    return {
        "runs": len(runs), "problems": len({*problems}), "runs_without_evidence": silent,
        "steps_of_agents": {"median": statistics.median(sizes), "fewest": min(sizes), "most": max(sizes)},
        "marked_step_is_no_step_of_an_agent": possible.count(False),
        "first": compare({name: [place == 1 for place in found] for name, found in places.items()}, problems)
        | {"random": expected(there / n for n, there in zip(sizes, possible))},
        "first_three": compare({name: [1 <= place <= 3 for place in found] for name, found in places.items()}, problems)
        | {"random": expected(there * min(1.0, 3 / n) for n, there in zip(sizes, possible))},
        "mean_reciprocal_rank": {name: round(sum(1 / place for place in found if place) / len(runs), 6) for name, found in places.items()}
        | {"random": round(sum(there * sum(1 / k for k in range(1, n + 1)) / n for n, there in zip(sizes, possible)) / len(runs), 6)},
        "within_two_steps": share(near, problems), "decisive_step_is_right": share(decisive),
        "said_and_true": {"first": said_and_true([(said, place == 1, problem) for (said, _, place), problem in zip(stated, problems)], 0.25, 0.5),
                          "first_three": said_and_true([(said, 1 <= place <= 3, problem) for (_, said, place), problem in zip(stated, problems)], 0.5, 0.75)},
    }


# --- the parts -------------------------------------------------------------------------------------------

def blind(runs: list[Marked], questions: list[str]) -> dict[str, Any]:
    """Every collection for itself, all runs together, and the mean of the collections, which are of different size.

    Customer service, coding and research also occur among the runs for learning, a game and a web shop do not. Some of
    the research ``questions`` are even the same there, put to other agents."""
    out = {name: ranked([run for run in runs if run.collection == name]) for name in dict.fromkeys(run.collection for run in runs)}
    means = {measure: {name: round(sum(exact(found[measure][name]) for found in out.values()) / len(out), 6) for name in next(iter(out.values()))[measure]}
             for measure in ("first", "first_three")}
    foreign = ("AgentErrorBench, alfworld", "AgentErrorBench, webshop")
    return {"collections": out, "all": ranked(runs), "mean_of_the_collections": means,
            "kinds_of_work_that_were_learned_from": ranked([run for run in runs if run.collection not in foreign]),
            "other_kinds_of_work": ranked([run for run in runs if run.collection in foreign]),
            "research_questions_that_were_not_learned_from": ranked([
                run for run in runs if run.collection == "AgentErrorBench, gaia" and not any(question in words(run.problem) for question in questions)])}


def evidence(runs: list[Marked]) -> dict[str, Any]:
    """For every kind of evidence: how many runs show it somewhere, and how many of them at the marked step."""
    out: dict[str, list[bool]] = {}
    for run in runs:
        at: dict[str, set[Any]] = {}
        for cause in attribute(run.trace).candidates:
            for signal in cause.signals:
                if signal.kind not in PRIORS:
                    at.setdefault(signal.kind, set()).add(run.trace.steps[cause.step].turn)
        for kind, places in at.items():
            out.setdefault(kind, []).append(run.step in places)
    return {kind: share(flags) for kind, flags in sorted(out.items(), key=lambda item: (-len(item[1]), item[0]))}


def agents_named(folder: Path) -> dict[str, Any]:
    """The agent that Culprit names next to the marked one, the other measure of the Who&When paper."""
    out = {}
    for subset in ("Algorithm-Generated", "Hand-Crafted"):
        chosen = [case for case in load_cases(folder / "Who&When", (subset,)) if case.split == "test"]
        named = {"brillQ Culprit": [attribute(case.trace).agent for case in chosen],
                 "brillQ Culprit, answer known": [attribute(case.trace, case.ground_truth).agent for case in chosen]}
        named |= {name: [case.trace.steps[rule(case.trace)[0]].agent for case in chosen] for name, rule in RULES.items()}
        named["the second agent"] = [BASELINES["second-agent-first-step"](case).agent for case in chosen]
        out[subset] = compare({name: [agent_match(agent, case.agent) for agent, case in zip(agents, chosen)] for name, agents in named.items()}) | {
            "random": {"n": len(chosen), "share": round(random_baseline(chosen)["agent_accuracy"], 6)}}
    return out


def trail_runs(folder: Path, system: str) -> Iterator[tuple[Run, list[dict[str, Any]]]]:
    root = folder / "benchmarking"
    for path in sorted((root / f"processed_annotations_{system.lower().replace(' ', '_')}").glob("*.json")):
        yield Run(read_json(root / "data" / system / path.name)), read_json(path).get("errors") or []


def trail(folder: Path) -> dict[str, Any]:
    out: dict[str, Any] = {}
    lost = 0
    for system in ("GAIA", "SWE Bench"):
        questions = ("the_first_has_a_marked_error", "one_of_three_has_a_marked_error", "the_first_is_the_earliest_of_the_highest_impact",
                     "one_of_three_is_the_earliest_of_the_highest_impact")
        hits: dict[str, dict[str, list[bool]]] = {question: {} for question in questions}
        chance: dict[str, list[float]] = {question: [] for question in questions}
        levels: list[str] = []
        silent = without_errors = 0
        found: dict[str, list[bool]] = {}
        evidence_at: dict[bool, list[bool]] = {True: [], False: []}
        for run, errors in trail_runs(folder, system):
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
                without_errors += 1
                continue
            verdict = attribute(run.trace)
            levels.append(verdict.confidence)
            silent += verdict.method == "fallback"
            order = in_turns(run.trace, agent_steps(run.trace))
            earliest = next(u for u in order if marked.get(u) == max(marked.values()))
            for method, rule in {"brillQ Culprit": culprit, **RULES}.items():
                units = in_turns(run.trace, rule(run.trace))
                for question, hit in zip(questions, (units[0] in marked, not marked.keys().isdisjoint(units[:3]), units[0] == earliest, earliest in units[:3])):
                    hits[question].setdefault(method, []).append(hit)
            n, good = len(order), sum(u in marked for u in order)
            for question, likely in zip(questions, (good / n, 1 - math.comb(n - good, 3) / math.comb(n, 3) if n > 3 else float(good > 0), 1 / n, min(1.0, 3 / n))):
                chance[question].append(likely)
            evidence = {run.steps[cause.step].turn for cause in verdict.candidates if cause.evidence}
            for unit, kind in kinds:
                found.setdefault(kind, []).append(unit in evidence)
            for unit in order:
                evidence_at[unit in marked].append(unit in evidence)
        out[system] = {
            "runs": len(levels), "runs_without_marked_errors": without_errors, "runs_without_evidence": silent,
            **{question: compare(hits[question]) | {"random": expected(chance[question])} for question in questions},
            "marked_error_by_confidence": by_confidence(zip(levels, hits[questions[0]]["brillQ Culprit"])),
            "evidence_at_steps_with_a_marked_error": share(evidence_at[True]), "evidence_at_steps_without_one": share(evidence_at[False]),
            "evidence_by_category": {name: share(flags) for name, flags in sorted(found.items(), key=lambda item: (-len(item[1]), item[0]))},
        }
    return out | {"labels_that_name_no_span": lost}


# --- wrong decisions that work ---------------------------------------------------------------------------

def wrong_decisions(folder: Path) -> dict[str, Any]:
    """Failed runs in which a change that should not have been made went through, and the successful runs beside them."""
    runs: list[Marked] = []
    changed: list[list[Any]] = []
    strong: dict[bool, list[bool]] = {True: [], False: []}
    sure: list[bool] = []
    for run, solved, made in service_runs(folder):
        verdict = attribute(run.trace)
        strong[solved].append(any(cause.strength for cause in verdict.candidates))
        sure += [verdict.label == "Decisive step"] if solved else []
        if run.step >= 0:
            runs.append(run)
            changed.append(made)
    several = [number for number, made in enumerate(changed) if len(made) > 1]
    return {"failed_runs": len(strong[False]), "successful_runs": len(strong[True]),
            **ranked(runs, the_calls_that_changed_something=changed),
            "when_several_calls_changed_something": ranked([runs[i] for i in several], the_calls_that_changed_something=[changed[i] for i in several]),
            "strong_evidence_in_failed_runs": share(strong[False]), "strong_evidence_in_successful_runs": share(strong[True]),
            "decisive_step_said_of_successful_runs": share(sure)}


def went_well() -> dict[str, Any]:
    """Made-up runs without a mistake, such as a search that rightly finds nothing and a failed call that was repeated:
    how often Culprit says "Decisive step" all the same."""
    return {group: share(attribute(from_messages(run["messages"])).label == "Decisive step" for run in runs)
            for group, runs in read_json(HERE / "went_well.json").items()}


def _root_cause(label: dict[str, Any]) -> dict[str, Any]:
    chosen = str(label["root_cause"]["failure_id"])  # written as text in one label
    cause: dict[str, Any] = next(f for f in label["failures"] if str(f["failure_id"]) == chosen)
    return cause


def customer_service(folder: Path, runs: list[Marked]) -> dict[str, Any]:
    """AgentRx: whose fault it was, and what kind of mistake Culprit finds."""
    causes = {str(label["trajectory_id"]): _root_cause(label) for label in read_json(folder / "data/ground_truth/tau_ground_truth.json")}
    by_category: dict[str, list[bool]] = {}
    for run in runs:
        named = attribute(run.trace).causes
        by_category.setdefault(causes[run.name]["failure_category"], []).append(any(run.trace.steps[cause.step].turn == run.step for cause in named))
    by_agent = [run for run in runs if causes[run.name]["failed_agent"] != "User"]
    return {"root_cause_is_the_customer": len(runs) - len(by_agent), "when_the_agent_is_the_cause": ranked(by_agent),
            "among_three_by_category": {name: {"hits": sum(flags), "n": len(flags)} for name, flags in sorted(by_category.items(), key=lambda item: -len(item[1]))}}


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

def fingerprint() -> str:
    """The sha256 of the files that find the evidence and rank the steps, the weights among them."""
    folder = Path(brillq_culprit.__file__).parent
    return hashlib.sha256(b"".join((folder / name).read_bytes().replace(b"\r\n", b"\n") for name in DECIDES)).hexdigest()


def measure(cache: Path) -> dict[str, Any]:
    folders = {key: fetch(key, cache) for key in SOURCES if not key.endswith("_shop")}
    marked = [folders[key] for key in ("whowhen", "agentrx", "trajdebug")]
    closed, known = load_marked(*marked, "blind"), load_marked(*marked, "known")
    return {
        "sources": {key: {k: s[k] for k in ("name", "url", "commit", "licence")} for key, s in SOURCES.items()},
        "fingerprint_of_rules_and_weights": fingerprint(),
        "blind": blind(closed, [words(run.problem) for run in who_and_when(folders["whowhen"]) if run.part == "work"]),
        "known": {name: ranked([run for run in known if run.collection == name]) for name in dict.fromkeys(run.collection for run in known)},
        "evidence_in_blind_and_known_runs": evidence([*closed, *known]),
        "agents_of_who_and_when": agents_named(folders["whowhen"]),
        "agentrx_customer_service": customer_service(folders["agentrx"], [run for run in known if run.collection.startswith("AgentRx")]),
        "trail": trail(folders["trail"]),
        "wrong_decisions_airline": {"tau-bench": wrong_decisions(folders["taubench"]), "tau2-bench": wrong_decisions(folders["tau2bench"])},
        "decisive_step_said_of_made_up_runs_that_went_well": went_well(),
        "two_groups_of_annotators": two_groups(folders["whowhen"], folders["agentrx"]),
    }


def words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def cell(result: dict[str, Any] | float) -> str:
    if isinstance(result, float):
        return f"{result:.3f}"
    text = f"{exact(result):6.1%}"
    return text + (f" [{result['ci95'][0]:.0%}, {result['ci95'][1]:.0%}]" if "ci95" in result else "")


def table(title: str, columns: dict[str, dict[str, Any]]) -> None:
    print(f"\n{title}")
    width = max(len(name) for column in columns.values() for name in column)
    print(" " * (width + 2) + "".join(f"{name:<24}" for name in columns))
    for name in dict.fromkeys(name for column in columns.values() for name in column):
        print(f"  {name:<{width}}" + "".join(f"{cell(column[name]) if name in column else '':<24}" for column in columns.values()))


def places(title: str, part: dict[str, Any]) -> None:
    """The table of a collection: first, among three, mean reciprocal rank; then what was said next to what was true."""
    steps = part["steps_of_agents"]
    table(f"{title}: {part['runs']} runs on {part['problems']} problems, {steps['fewest']} to {steps['most']} steps of agents, median {steps['median']:g}; "
          f"no evidence in {part['runs_without_evidence']}, no step of an agent marked in {part['marked_step_is_no_step_of_an_agent']}",
          {"comes first": part["first"], "is among three": part["first_three"], "mean reciprocal rank": part["mean_reciprocal_rank"]})
    for name, rows in part["said_and_true"].items():
        print(f"  {name.replace('_', ' ')}: " + "; ".join(f"{'all' if row['to'] - row['from'] == 1 else format(row['from'], '.0%') + ' to ' + format(row['to'], '.0%')}: "
                                                         f"said {row['said']:.0%}, true {row['hits']} of {row['n']} ({row['share']:.0%})" for row in rows))
    near, sure = part["within_two_steps"], part["decisive_step_is_right"]
    print(f"  the first cause is within two steps of the marked one in {near['hits']} of {near['n']}; \"Decisive step\" was said of {sure['n']} and right in {sure['hits']}")


def beside_the_first(results: dict[str, Any]) -> None:
    """What was measured when the blind runs were opened, beside the present figures."""
    first = read_json(HERE / "first_measurement.json")
    present = {"blind": {**results["blind"]["collections"], "all": results["blind"]["all"]}, "known": results["known"], "wrong_decisions_airline": results["wrong_decisions_airline"]}
    print("\nThe first measurement and this one: first cause, among three, and how often \"Decisive step\" was right")
    for group, parts in present.items():
        for name, found in parts.items():
            before = first[group][name]
            print(f"  {group.replace('_', ' ')}, {name}: " + "; ".join(
                f"{old['hits']} and {now['hits']} of {now['n']}" for old, now in ((before[m], found[m]["brillQ Culprit"]) for m in ("first", "first_three")))
                + "; {hits} of {n}".format(**before["decisive_step_is_right"]) + " and {hits} of {n}".format(**found["decisive_step_is_right"])
                + ("; said of {} and {} runs that went well".format(before["decisive_step_said_of_successful_runs"]["hits"], found["decisive_step_said_of_successful_runs"]["hits"])
                   if "decisive_step_said_of_successful_runs" in before else ""))


def show(results: dict[str, Any]) -> None:
    for name, part in results["blind"]["collections"].items():
        places(f"Blind, {name}", part)
    places("Blind, all together", results["blind"]["all"])
    for name in ("kinds_of_work_that_were_learned_from", "other_kinds_of_work", "research_questions_that_were_not_learned_from"):
        places(f"Blind, {name.replace('_', ' ')}", results["blind"][name])
    table("Blind, mean of the collections", {"comes first": {k: {"share": v} for k, v in results["blind"]["mean_of_the_collections"]["first"].items()},
                                             "is among three": {k: {"share": v} for k, v in results["blind"]["mean_of_the_collections"]["first_three"].items()}})
    for name, part in results["known"].items():
        places(f"Known, {name}", part)
    service = results["agentrx_customer_service"]
    places(f"AgentRx without the {service['root_cause_is_the_customer']} runs that the customer caused", service["when_the_agent_is_the_cause"])
    print("  among three, by category:", ", ".join(f"{k} {v['hits']}/{v['n']}" for k, v in service["among_three_by_category"].items()))
    print("\nEvidence in the blind and the known runs, and how often it is at the marked step:",
          ", ".join(f"{kind} {row['hits']}/{row['n']}" for kind, row in results["evidence_in_blind_and_known_runs"].items()))
    table("Who&When: the marked agent", results["agents_of_who_and_when"])
    for system in ("GAIA", "SWE Bench"):
        part = results["trail"][system]
        table(f"TRAIL, {system}, {part['runs']} runs with marked errors; no evidence in {part['runs_without_evidence']}",
              {"a marked error": part["the_first_has_a_marked_error"], "in one of three": part["one_of_three_has_a_marked_error"],
               "the earliest of the": part["the_first_is_the_earliest_of_the_highest_impact"], "highest impact in three": part["one_of_three_is_the_earliest_of_the_highest_impact"]})
        print("  a marked error, by confidence:", ", ".join(f"{level} {row['hits']}/{row['n']}" for level, row in part["marked_error_by_confidence"].items()))
        print(f"  steps with evidence: {cell(part['evidence_at_steps_with_a_marked_error'])} of those with a marked error, {cell(part['evidence_at_steps_without_one'])} of the others")
        print("  by category:", ", ".join(f"{name} {v['hits']}/{v['n']}" for name, v in part["evidence_by_category"].items()))
    for source, part in results["wrong_decisions_airline"].items():
        places(f"Wrong decisions that work, airline runs of {source}", part)
        several = part["when_several_calls_changed_something"]
        table(f"The {several['runs']} of them with several changes", {"comes first": several["first"], "is among three": several["first_three"]})
        print(f"  strong evidence in {cell(part['strong_evidence_in_failed_runs'])} of the {part['failed_runs']} failed and in "
              f"{cell(part['strong_evidence_in_successful_runs'])} of the {part['successful_runs']} successful runs; \"Decisive step\" was said of "
              f"{part['decisive_step_said_of_successful_runs']['hits']} successful ones")
    print("\n\"Decisive step\" was said of made-up runs that went well: " + ", ".join(
        f"{row['hits']} of {row['n']} {group.replace('_', ' ')}" for group, row in results["decisive_step_said_of_made_up_runs_that_went_well"].items()))
    beside_the_first(results)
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
    first = read_json(HERE / "first_measurement.json")["fingerprint_of_rules_and_weights"]
    print(f"\nRules and weights: sha256 {fingerprint()}, " + ("as they were when the blind runs were first measured" if fingerprint() == first else
                                                             f"corrected since the blind runs were first measured with {first}: see README.md"))
    print(f"{time.monotonic() - start:.0f} seconds")
    target = HERE / "results.json"
    if not args.check:
        target.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        return 0
    found = differences(json.loads(target.read_text(encoding="utf-8")), results)
    print("\n".join(found) if found else "The figures are those in results.json.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
