"""The built-in tour: a short failed run of three agents, and the step that broke it."""

from __future__ import annotations

import json

from . import __version__
from ._console import (
    command,
    heading,
    paint,
    sample_files,
    save_report,
    say,
    title,
    try_it,
    verdict,
    welcome,
)
from .attribute import attribute
from .trace import from_data

NAME = "brillQ Culprit"
TAGLINE = "Which agent broke the task? Find the decisive step, not the last one."
COMMANDS = [
    ("brillq-culprit demo", "a short tour on built-in sample data, no setup needed"),
    ("brillq-culprit analyze run.json", "the decisive step of a failed run"),
    ("brillq-culprit analyze run.json --expected ANSWER", "use the correct answer when it is known"),
    ("brillq-culprit --help", "every command and option"),
]
RUN = json.loads(r'''{
 "question": "What was the average monthly rainfall in Gdansk in 2023, in mm?",
 "history": [
  {
   "name": "Planner",
   "role": "assistant",
   "content": "Plan: 1. DataResearcher finds the monthly rainfall table for Gdansk in 2023 from the national weather service. 2. Analyst computes the mean of the twelve values. 3. Checker verifies the result."
  },
  {
   "name": "DataResearcher",
   "role": "assistant",
   "content": "I will search for the 2023 monthly rainfall for Gdansk.\n```python\nprint(search('Gdansk monthly rainfall 2023'))\n```"
  },
  {
   "name": "Computer_terminal",
   "role": "user",
   "content": "exitcode: 1 (execution failed)\nCode output: Traceback (most recent call last):\n  File \"tmp.py\", line 1, in <module>\nNameError: name 'search' is not defined"
  },
  {
   "name": "DataResearcher",
   "role": "assistant",
   "content": "The search tool is not available, so I cannot access the weather service. Let's assume typical values for the Baltic coast: 38, 31, 35, 33, 47, 61, 78, 70, 58, 55, 52, 46 mm."
  },
  {
   "name": "Analyst",
   "role": "assistant",
   "content": "```python\nvalues = [38, 31, 35, 33, 47, 61, 78, 70, 58, 55, 52, 46]\nprint(round(sum(values) / len(values), 1))\n```"
  },
  {
   "name": "Computer_terminal",
   "role": "user",
   "content": "exitcode: 0 (execution succeeded)\nCode output: 50.3"
  },
  {
   "name": "Checker",
   "role": "assistant",
   "content": "The calculation is correct: the mean of the twelve values is 50.3 mm. Final answer: 50.3"
  },
  {
   "name": "Checker",
   "role": "assistant",
   "content": "TERMINATE"
  }
 ]
}''')


def intro() -> int:
    return welcome(NAME, __version__, TAGLINE, COMMANDS)


def run(report: str | None = None) -> int:
    from .cli import _main

    title(NAME, TAGLINE, "demo")
    say("Three agents were asked for the average monthly rainfall in Gdansk in 2023.")
    say("They answered 50.3 mm, and the checker approved it. The answer is invented.")
    say("Fix the checker? Read the log of the run first:")
    heading("The run")
    for number, step in enumerate(RUN["history"]):
        text = " ".join(str(step["content"]).split())
        say(f"  {paint(f'{number:>2}', 'dim')}  {paint(step['name'], 'bold'):<28} {text[:58]}{'...' if len(text) > 58 else ''}")
    heading("The analysis")
    with sample_files({"run.json": json.dumps(RUN)}):
        command("brillq-culprit analyze run.json")
        code = _main(["analyze", "run.json"])
    trace = from_data(RUN)
    result = attribute(trace)
    verdict(f"Step {result.step}, {result.agent}: the search failed and the agent went on with assumed numbers.")
    say("The analyst computed correctly on them and the checker verified the arithmetic. Making the")
    say("checker stricter would change nothing. No model was called for this analysis.")
    if report:
        from . import visual

        save_report(report, visual.draw(result, trace), visual.report(result, trace))
    try_it("brillq-culprit analyze your-run.json", "brillq-culprit analyze trace.json --judge mypackage.judges:judge",
           lead="Point it at a failed run of your own (chat logs, message lists, OTLP traces):")
    return code
