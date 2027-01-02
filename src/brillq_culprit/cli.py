"""Command line: brillq-culprit analyze | bench."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from . import __version__
from ._console import echo, one_line, report_option, run_cli, save_report
from .attribute import Attribution, attribute, printable, where
from .decisions import expected_call
from .judge import PROTOCOLS, Judge
from .trace import Trace, load
from .whowhen import BASELINES, Case, evaluate, random_baseline
from .whowhen import load as load_cases

HELP = """Find which agent and which step made a multi-agent task fail.

examples:
  brillq-culprit analyze run.json
  brillq-culprit analyze run.json --expected "17.056" --markdown
  brillq-culprit analyze run.json --expected-calls calls.json
  brillq-culprit analyze run.json --judge mypackage.judges:gpt --protocol shortlist
  brillq-culprit bench "path/to/Who&When" --split test
"""


def _judge(spec: str | None) -> Judge | None:
    if not spec:
        return None
    module, _, name = spec.partition(":")
    if not name:
        raise ValueError("--judge must be module:function")
    if not {"", os.getcwd()} & set(sys.path):
        sys.path.insert(0, os.getcwd())  # an installed command does not look for modules in the current folder
    function = getattr(importlib.import_module(module), name, None)
    if not callable(function):
        raise ValueError(f"--judge: there is no function {name} in {module}")
    judge: Judge = function
    return judge


def _expected_calls(path: str | None) -> list[Any] | None:
    """The calls in a JSON file: a list of {"name": ..., "arguments": {...}}."""
    if path is None:
        return None
    calls = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(calls, list):
        raise ValueError('--expected-calls: the file has to hold a list, such as [{"name": "cancel_order", "arguments": {"order_id": "A17"}}]')
    for call in calls:
        expected_call(call)
    return calls


MARKUP = re.compile(r"[\\`*\[\]<>|~&$]|(?<!\w)_|_(?!\w)|:(?=//)|(?<=www)\.")  # what Markdown would act on, a bare address among it
MENTION = re.compile(r"(?<=@)(?=\w)|(?<=#)(?=\d)")  # "@name" and "#12" call a person or an issue, also behind a backslash


def _literal(text: object) -> str:
    """Text from a log as Markdown that shows it as it is, on one line: no link, no picture, no markup, no mention."""
    return MENTION.sub("<!-- -->", MARKUP.sub(r"\\\g<0>", one_line(printable(str(text)))))


def _markdown(result: Attribution, trace: Trace) -> str:
    lines = ["## Failure attribution", ""]
    if result.step is None:
        return "\n".join([*lines, "No responsible step found.", ""])
    lines += [f"- {result.label}: **{result.step}** ({_literal(result.agent)}){_literal(where(trace, result.step))}",
              f"- Confidence: {result.confidence}, {result.why_so_sure()}", *([f"- Note: {_literal(result.note)}"] if result.note else []),
              f"- Why: {_literal(result.reason)}", f"- Method: {result.method}", ""]
    if result.candidates:
        lines += ["| | Step | Agent | How likely | Why |", "|---|---|---|---|---|"]
        lines += [f"| {n} | {c.step} | {_literal(c.agent)} | {c.probability:.0%} | {_literal(c.why)} |" for n, c in enumerate(result.causes, 1)]
    return "\n".join(lines) + "\n"


def _analyze(args: argparse.Namespace) -> int:
    trace = load(args.trace, run=args.run, question=args.question or "", tool_agents=set(args.tool_agent))
    several = len({step.meta.get("run") for step in trace.steps})
    if several > 1:
        echo(f"brillq-culprit: the log holds {several} runs, read here as one; --run 0 reads the first one alone", file=sys.stderr)
    judge = _judge(args.judge)
    known = {"expected_calls": _expected_calls(args.expected_calls), "silent_tools": args.silent_tool}
    if judge is not None:
        result = PROTOCOLS[args.protocol](trace, judge, args.expected, **known)
        if result.note:
            echo(f"brillq-culprit: {result.note}", file=sys.stderr)
    else:
        result = attribute(trace, args.expected, **known)
    if args.report:
        from . import visual

        save_report(args.report, visual.draw(result, trace), visual.report(result, trace))
    if args.json:
        echo(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    elif args.markdown:
        echo(_markdown(result, trace))
    else:
        echo(result.to_text(trace, limit=args.top))
    return 0


def _bench(args: argparse.Namespace) -> int:
    cases = load_cases(args.folder)
    if args.split != "all":
        cases = [c for c in cases if c.split == args.split]
    judge = _judge(args.judge)

    def method(case: Case) -> Attribution:
        truth = case.ground_truth if args.with_truth else None
        if args.method in BASELINES:
            return BASELINES[args.method](case)
        if judge is not None:
            result = PROTOCOLS[args.method](case.trace, judge, truth)
            return Attribution(None, None, result.note, args.method) if result.note else result  # no answer of the judge is no hit of the judge
        return attribute(case.trace, truth)

    if args.method in PROTOCOLS and judge is None:
        raise ValueError(f"--method {args.method} needs --judge module:function")
    report = {}
    for subset in ("Algorithm-Generated", "Hand-Crafted"):
        sub = [c for c in cases if c.subset == subset]
        if not sub:
            continue
        result = evaluate(sub, method)
        base = random_baseline(sub)
        report[subset] = {"cases": result["cases"], "agent_accuracy": round(result["agent_accuracy"], 4),
                          "step_accuracy": round(result["step_accuracy"], 4), "first_three_accuracy": round(result["first_three_accuracy"], 4),
                          "random_agent": round(base["agent_accuracy"], 4), "random_step": round(base["step_accuracy"], 4)}
        if args.json:
            continue
        echo(f"{subset:20} n={result['cases']:3}  agent {result['agent_accuracy']:.1%}  step {result['step_accuracy']:.1%}  among three {result['first_three_accuracy']:.1%}"
              f"  (random: agent {base['agent_accuracy']:.1%}, step {base['step_accuracy']:.1%})")
    if args.json:
        echo(json.dumps(report, indent=2))
    return 0


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="brillq-culprit", description=HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"brillq-culprit {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)
    report_option(sub.add_parser("demo", help="a short tour on built-in sample data, no setup needed"))

    p = sub.add_parser("analyze", help="attribute the failure in one trace")
    p.add_argument("trace", help="messages JSON, {\"history\": [...]}, OTLP JSON or JSON lines")
    p.add_argument("--run", help="which run of a log that holds several: its number, counted from 0, or its trace or conversation id")
    p.add_argument("--question", help="the task, when the trace does not start with it")
    p.add_argument("--expected", help="the correct answer, when known")
    p.add_argument("--expected-calls", metavar="FILE", help="the tool calls that solve the task, when known: a JSON list of "
                   "{\"name\": ..., \"arguments\": {...}}")
    p.add_argument("--silent-tool", action="append", default=[], metavar="NAME",
                   help="tool that returns nothing when all is well; * stands for any characters (repeatable)")
    p.add_argument("--tool-agent", action="append", default=[], help="agent that only runs tools (repeatable)")
    p.add_argument("--judge", help="module:function taking a prompt and returning the model's answer")
    p.add_argument("--protocol", choices=sorted(PROTOCOLS), default="shortlist",
                   help="how the judge is asked (default: shortlist, about the most probable steps only)")
    p.add_argument("--top", type=int, default=3, metavar="N", help="how many causes to list (default 3)")
    fmt = p.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="print JSON")
    fmt.add_argument("--markdown", action="store_true", help="print Markdown, for a pull request or an issue")

    report_option(p)

    p = sub.add_parser("bench", help="measure a method on the Who&When benchmark")
    p.add_argument("folder", help="the Who&When folder of github.com/mingyin1/Agents_Failure_Attribution")
    p.add_argument("--split", choices=["dev", "test", "all"], default="test",
                   help="which half of the runs: test (default), dev, by which the rules were made, or all")
    p.add_argument("--method", default="signals", choices=["signals", *sorted(BASELINES), *sorted(PROTOCOLS)],
                   help="signals: Culprit without a language model (default); two simple rules; or how a --judge is asked")
    p.add_argument("--judge", help="module:function for the judge protocols")
    p.add_argument("--with-truth", action="store_true", help="give the correct answer to the method")
    p.add_argument("--json", action="store_true", help="print JSON")

    args = parser.parse_args(argv)
    return {"analyze": _analyze, "bench": _bench}[args.cmd](args)


def main(argv: list[str] | None = None) -> int:
    """Entry point: welcome screen without arguments, the demo, and messages instead of tracebacks."""
    from . import demo

    return run_cli(_main, "brillq-culprit", argv, intro=demo.intro, demo=demo.run)
