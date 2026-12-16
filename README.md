<p align="center">
  <img src="docs/banner.png" alt="brillQ Culprit" width="100%">
</p>

<p align="center">
  <b>Which agent broke the task? Find the decisive step, not the last one.</b>
</p>

<p align="center">
  <img alt="Python 3.10 or newer" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white">
  <a href="LICENSE"><img alt="Licence: Apache 2.0" src="https://img.shields.io/badge/licence-Apache%202.0-D22128?logo=apache&logoColor=white"></a>
  <img alt="No dependencies" src="https://img.shields.io/badge/dependencies-none-2EA043">
  <img alt="Tested on Linux, macOS and Windows" src="https://img.shields.io/badge/tested%20on-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-0969DA?logo=githubactions&logoColor=white">
  <img alt="model: optional" src="https://img.shields.io/badge/model-optional-1B9AAA">
</p>

<p align="center">
  <a href="#-what-it-does">What it does</a> ·
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-usage">Usage</a> ·
  <a href="#-on-the-whowhen-benchmark">Who&When benchmark</a>
</p>

<p align="center">
  <sub>Python library and command line tool by <a href="https://brillq.today">brillQ</a></sub>
</p>

## 💡 In plain words

When a team of AI agents gets a task wrong, the last step is rarely the guilty one. One agent could not reach a source and quietly assumed the numbers, another computed correctly on them, and a third checked the arithmetic and approved. Fixing the agent that looks guilty changes nothing, and reading long logs to find the real first mistake is slow.

brillQ Culprit reads the log of a failed run and points at the decisive step: the earliest one after which the task could no longer succeed, and the agent responsible for it. It collects evidence from the log itself (failed tool calls, assumptions, made-up data, values no earlier step produced, failures reported as success) and ranks the candidates. No model is needed; an optional model judge can add what no rule can see.

Use it on any failed run of a multi-agent system, from chat logs, message lists or OpenTelemetry traces.

## ✨ What it does

What the analysis gives:

- 🔎 **Evidence** from the log itself, each item pointing at the step responsible for it: failed and empty tool calls (blamed on the step that made the call), agents proceeding on assumptions, simulated or placeholder data, values stated that no earlier step or tool produced, failures treated as success, repeated actions, the system's own reports of no progress, and, when the correct answer is known, where the wrong final value first appeared and where a correct value was available but not used.
- ⚖️ **A verdict**: the earliest step with strong evidence, the responsible agent, the ranked alternatives and each agent's share of the evidence.
- 🧑‍⚖️ **Model judges**, for mistakes no rule can see (the wrong link clicked, the wrong plan): `shortlist` asks a model to choose among the steps the evidence points at, and `all_at_once`, `step_by_step` and `binary_search` follow the protocols of the Who&When study. A judge is any function from prompt to text, so any provider or local model works.
- 🔁 **Confirmation by replay**: if you can rerun the system with one step corrected, `confirm` checks the candidates until a correction makes the task succeed.
- 📊 **Measurement**: a harness for the [Who&When benchmark](https://github.com/mingyin1/Agents_Failure_Attribution) with a fixed development and held-out split, random and positional baselines, and the same measures as the paper.

It reads chat logs with agent names (AutoGen, Magentic-One, CaptainAgent and similar), OpenAI and Anthropic message lists with tool calls, OpenTelemetry GenAI spans (OTLP JSON) and plain JSON lines.

## 🚀 Quick start

<p align="center">
  <img src="docs/demo.gif" alt="brillq-culprit demo: the command is typed, then its real output appears" width="100%">
</p>

```bash
pip install brillq-culprit
brillq-culprit demo
```

That is all it takes to see it work. The demo runs in about a second on built-in sample data, with no API key, no network and no configuration, and the animation above shows its real output. The failed run is an example; the analysis is computed and calls no model. If the command is not found, `python -m brillq_culprit demo` does the same.

## 📦 Install

```bash
pip install brillq-culprit
```

Python 3.10 or newer, no dependencies.

Run `brillq-culprit` without arguments for an overview and `brillq-culprit --help` for every option. Output is coloured on a terminal (set `NO_COLOR=1` to switch that off). Wrong input gets a one-line message and exit code 2, not a traceback.

## 📖 Usage

`examples/rainfall-run.json` is a short made-up run in which a team computes the average monthly rainfall of a city:

```text
$ brillq-culprit analyze examples/rainfall-run.json
Decisive step: 3 (DataResearcher)
Why: proceeds on an assumption ("Let's assume"); states values no earlier step or tool
     produced (38, 31, 35, 33)
Step 3: The search tool is not available, so I cannot access the weather service. Let's
     assume typical values for the Baltic coast: 38, 31, 35, 33, 47, 61, 78, 70, 58, 55, 52,
     46 mm.

Candidates:
  step   3  DataResearcher           score  5.0  assumption, unsupported-values
  step   1  DataResearcher           score  1.5  execution-failure, first-contribution
  step   4  Analyst                  score  0.5  first-contribution
  step   6  Checker                  score  0.5  first-contribution
Share of evidence by agent: DataResearcher 87%, Analyst 7%, Checker 7%
```

Add `--expected "54.2"` when the correct answer is known, `--markdown` for a report and `--json` for the full result.

## 🐍 In Python

```python
from brillq_culprit import load, attribute, shortlist

trace = load("run.json")                      # or from_messages(...), from_otlp(...)
result = attribute(trace, ground_truth=None)  # evidence only, no model calls
print(result.step, result.agent, result.reason)
for candidate in result.candidates[:5]:
    print(candidate.step, candidate.agent, candidate.score, [s.kind for s in candidate.signals])

def judge(prompt: str) -> str:
    return my_model(prompt)                   # any model: hosted API, local model, a person

result = shortlist(trace, judge)              # one model call, two when it rejects every candidate
```

`brillq-culprit analyze run.json --judge mypackage.judges:judge --protocol shortlist` does the same from the command line.

## 📊 On the Who&When benchmark

[Who&When](https://github.com/mingyin1/Agents_Failure_Attribution) (Zhang et al., ICML 2025) holds failed runs of multi-agent systems with the responsible agent and the decisive step marked by people: 126 runs of automatically built agent teams (algorithm-generated) and 58 runs of the Magentic-One system (hand-crafted). The cases are split in half by a hash of their id. The evidence rules and their weights were designed on one half; the table shows the other half, measured once with the rules frozen. No model was called.

| Method | Algorithm-generated, 65 runs: agent / step | Hand-crafted, 25 runs: agent / step |
|---|---|---|
| brillQ Culprit, evidence only, with the correct answer | 63.1% / 43.1% | 52.0% / 8.0% |
| brillQ Culprit, evidence only, without the correct answer | 60.0% / 41.5% | 44.0% / 8.0% |
| Random guess among acting agents and steps | 40.8% / 12.1% | 41.0% / 3.2% |
| First step after the opening one | 50.8% / 24.6% | 28.0% / 0.0% |
| First step of the second agent to speak | 40.0% / 24.6% | 64.0% / 16.0% |

On all 184 runs the evidence-only method scores 60.3% / 40.5% (algorithm-generated) and 53.4% / 10.3% (hand-crafted) with the correct answer. For reference, the Who&When paper reports for GPT-4o judges on the whole benchmark at most 54.3% agent and 25.5% step accuracy on the algorithm-generated runs, and at most 55.2% and 8.8% on the hand-crafted ones (its Table 1).

What this shows, and what it does not:

- On the algorithm-generated runs, where mistakes leave traces such as invented data and failed code, the evidence alone finds the decisive step more than three times as often as a random guess, and clearly more often than either positional rule.
- On the hand-crafted runs, the mistakes are judgement calls (clicking the wrong result, trusting a search snippet) that leave no trace a rule can read. There the evidence barely beats chance, and the simple rule "first step of the second agent" does better. Use a model judge for runs like these.
- The samples are small: 25 hand-crafted runs give a 95% confidence interval of 2% to 25% for step accuracy. The paper's numbers cover all runs and count agents differently for its random baseline, so the comparison is indicative.

Reproduce with `python bench/run_bench.py path/to/Who&When` (results in `bench/results.json`) or measure your own judge with `brillq-culprit bench path/to/Who&When --method shortlist --judge mypackage.judges:judge`.

## 🤖 Agent Skill

`skills/brillq-culprit/SKILL.md` teaches a coding agent to find the root cause of a failed multi-agent run and to fix the agent responsible. Copy the folder into your agent's skills directory.

## ⚠️ Limitations

- Evidence rules read text. They find mistakes that leave marks (errors, assumptions, values from nowhere, loops) and miss wrong decisions that look like ordinary work.
- "Unsupported values" means a number no earlier step or tool produced. Values an agent computed in its head or knows correctly are also reported; read the reason before acting on it.
- The judge protocols send the log to the model you choose; long logs are cut to about 1,500 characters per step.
- The benchmark covers two kinds of system. Other frameworks may need `--tool-agent` to name agents that only run tools.

## 📄 Licence

Apache License 2.0. Copyright 2026 brillQ sp. z o.o.

Contact: hello@brillq.today

## 🔗 Links

- [brillq.today](https://brillq.today)
- [PyPI](https://pypi.org/project/brillq-culprit/)
- [Who&When paper](https://arxiv.org/abs/2505.00212) and [dataset](https://github.com/mingyin1/Agents_Failure_Attribution)
