<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/result-dark.svg">
    <img src="docs/result-light.svg" alt="The steps of a failed run in the lanes of its agents: step 3 went on with assumed numbers and everything after it builds on them" width="100%">
  </picture>
</p>

<h1 align="center">brillQ Culprit</h1>

<p align="center"><b>Which agent broke the task? Find the decisive step, not the last one.</b></p>

<p align="center">
  <a href="https://github.com/brillQ-today/brillq-culprit/actions/workflows/ci.yml"><img alt="Status of the tests on Linux, macOS and Windows" src="https://img.shields.io/github/actions/workflow/status/brillQ-today/brillq-culprit/ci.yml?branch=main&style=flat-square&labelColor=2A2F35&logo=github&logoColor=white&label=tests%20on%20Linux%20%C2%B7%20macOS%20%C2%B7%20Windows"></a>
  <a href="https://github.com/brillQ-today/brillq-culprit/tree/coverage"><img alt="Share of the code that the tests run" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2FbrillQ-today%2Fbrillq-culprit%2Fcoverage%2Fbadge.json&style=flat-square&labelColor=2A2F35"></a>
  <a href="validation/README.md"><img alt="Status of the measurement on data made by others" src="https://img.shields.io/github/actions/workflow/status/brillQ-today/brillq-culprit/validation.yml?branch=main&style=flat-square&labelColor=2A2F35&logo=github&logoColor=white&label=measured%20on%20data%20of%20others"></a>
  <br>
  <img alt="Python 3.10 or newer" src="https://img.shields.io/badge/python-3.10%2B-C9971C?style=flat-square&labelColor=2A2F35&logo=python&logoColor=white">
  <img alt="No dependencies" src="https://img.shields.io/badge/dependencies-none-C9971C?style=flat-square&labelColor=2A2F35">
  <img alt="model: optional" src="https://img.shields.io/badge/model-optional-C9971C?style=flat-square&labelColor=2A2F35">
  <a href="LICENSE"><img alt="Licence: Apache 2.0" src="https://img.shields.io/badge/licence-Apache%202.0-C9971C?style=flat-square&labelColor=2A2F35"></a>
</p>

<p align="center">
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-every-result-is-a-picture">Pictures and reports</a> ·
  <a href="#-side-by-side">Side by side</a> ·
  <a href="#-measured-on-data-made-by-others">Measured</a> ·
  <a href="#-usage">Usage</a> ·
  <a href="#-the-brillq-family">The brillQ family</a>
</p>

<table>
  <tr>
    <td width="50%" valign="top"><b>🎯 Names the step and the agent</b><br>The earliest step after which the task could no longer succeed, with the reason in plain words.</td>
    <td width="50%" valign="top"><b>🔎 Evidence from the log itself</b><br>Failed calls, assumptions, invented data, values from nowhere, failures reported as success.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><b>🧭 Says how sure it is</b><br>High, medium or low, with the reason. Without enough evidence the verdict reads "Possible cause", not "Decisive step".</td>
    <td width="50%" valign="top"><b>🧩 Wrong decisions that work</b><br>The call succeeded and closed the way for the next one, the customer objects, or it was not the call that solves the task.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><b>🆓 No model needed</b><br>No API key, no cost, the same answer every time. A model judge can be added for subtle mistakes.</td>
    <td width="50%" valign="top"><b>📏 Measured against experts</b><br>Compared with the marks of people and with the calls that benchmarks expect, on five public collections, weak spots included.</td>
  </tr>
</table>

## 🚀 Quick start

```bash
pip install git+https://github.com/brillQ-today/brillq-culprit
brillq-culprit demo
```

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/demo-dark.svg">
    <img src="docs/demo-light.svg" alt="brillq-culprit demo: the command is typed, then its real output appears" width="100%">
  </picture>
</p>

The demo runs in about a second on built-in sample data, with no API key, no network and no configuration, and the animation shows its real output. The failed run is an example; the analysis is computed and calls no model. If the command is not found, `python -m brillq_culprit demo` does the same.

## 🎨 Every result is a picture

`--report FILE` saves the result as a page you can send to anyone: the animated picture first, then the details in tables. It is one file that works offline, runs no scripts, loads nothing and follows the light or dark setting of the reader. A name ending in `.svg` saves the picture alone, ready for a README or a pull request.

```bash
brillq-culprit analyze run.json --report run.html
brillq-culprit demo --report demo.html
```

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/more-dark.svg">
    <img src="docs/more-light.svg" alt="Another team: the exchange rate service did not answer, and the coder went on with a placeholder." width="100%">
  </picture>
</p>

<p align="center"><sub>Another team: the exchange rate service did not answer, and the coder went on with a placeholder. Both pictures on this page are drawn by the tool from a real result.</sub></p>

## 🆚 Side by side

| | Reading the log | Asking a model about the whole log | brillQ Culprit |
|---|:---:|:---:|:---:|
| Looks for the first mistake, not the last visible one | with patience | sometimes | ✅, [measured](#-measured-on-data-made-by-others) |
| Every verdict points at its evidence | — | — | ✅ |
| Says how sure it is, by a rule you can check | — | — | ✅ |
| Compares the run with the calls that solve the task | by hand | when they are in the prompt | ✅ `--expected-calls` |
| Same answer every time | — | — | ✅ |
| Cost per run | your time | tokens for the whole log | none |
| Log stays on your machine | ✅ | only with a local model | ✅ |
| Mistakes that leave no trace in the text | ✅ | sometimes | with the expected calls or a model judge |

## 📏 Measured on data made by others

<p align="center">
  <picture>
    <source media="(max-width: 700px) and (prefers-color-scheme: dark)" srcset="docs/measured-phone-dark.svg">
    <source media="(max-width: 700px)" srcset="docs/measured-phone-light.svg">
    <source media="(prefers-color-scheme: dark)" srcset="docs/measured-dark.svg">
    <img src="docs/measured-light.svg" alt="In 42 of 100 runs it names the step that experts marked. The decisive step, as experts marked it (65 failed runs of automatically built teams): brillQ Culprit, right answer known 49.2%, brillQ Culprit 41.5%, the first step with an error word 26.2%. A step in which experts marked an error (114 runs on research questions): brillQ Culprit 48.2%, the first step of the agent 35.1%. A step in which experts marked an error, by verdict (144 runs): it says: Decisive step 78.0%, it says: Possible cause 40.8%. The wrong decision that worked (489 failed runs in an airline; the wrong change went through): brillQ Culprit 82.4%, the first call that changed something 85.5%. The root cause in customer service (29 failed runs in a shop, known when the rules were written): brillQ Culprit 37.9%, the first step with an error word 17.2%. Missed: what a browsing agent overlooked or misread. In such teams a simple rule does as well." width="100%">
  </picture>
</p>

Research groups published failed runs of agents and had people mark what went wrong: [Who&When](https://github.com/mingyin1/Agents_Failure_Attribution), [TRAIL](https://github.com/patronus-ai/trail-benchmark) and [AgentRx](https://github.com/microsoft/AgentRx). For the airline runs of [tau-bench](https://github.com/sierra-research/tau-bench) and [tau2-bench](https://github.com/sierra-research/tau2-bench) it is known which calls solve the task. brillQ Culprit read the same logs, without a model. Its rules were written on other runs; only those of AgentRx were known.

- **Mistakes that leave a trace are found.** In automatically built teams it names the decisive step in 41.5% of the runs, and in 49.2% when it knows the right answer. The best simple rule reaches 26.2%. On research questions the step it names has a marked error in 48.2% of the runs, against 35.1%.
- **The word tells how far to trust it.** On the runs of TRAIL a "Decisive step" has a marked error in 78.0% of the cases, a "Possible cause" in 40.8%.
- **Wrong decisions that work are pointed at, rarely proven.** An agent changes the wrong booking, and the call succeeds. In 82.4% of 489 such runs Culprit names that call. It is mostly the usual place: the first call that changes something is the wrong one in 85.5%. So the verdict stays a "Possible cause" until the log proves it.
- **What a browsing agent misread is missed.** On the runs of Magentic-One it names the marked step in 8.0%, and a simple rule in 16.0%. For these there are the [model judges](#-in-python).
- **People do not agree either.** Two groups marked the same 44 runs and chose the same step in 36% of them. More in [validation/README.md](validation/README.md).

brillQ ran the measurement; the data and the labels are the work of others. [GitHub repeats it](https://github.com/brillQ-today/brillq-culprit/actions/workflows/validation.yml) after every change of the code, and so can you: `python validation/run.py --check`. If you try the library on data of your own, [tell us what came out](https://github.com/brillQ-today/brillq-culprit/issues/new?template=2-measurement.yml), good or bad.

## 💡 In plain words

When a team of AI agents gets a task wrong, the last step is rarely the guilty one. One agent could not reach a source and quietly assumed the numbers, another computed correctly on them, and a third checked the arithmetic and approved. Fixing the agent that looks guilty changes nothing, and reading long logs to find the real first mistake is slow.

brillQ Culprit reads the log of a failed run and points at the decisive step: the earliest one after which the task could no longer succeed, and the agent responsible for it. It collects evidence from the log itself (failed tool calls, assumptions, made-up data, values no earlier step produced, failures reported as success), ranks the candidates and says how sure it is. When the evidence is too thin, it speaks of a possible cause. No model is needed; an optional model judge can add what no rule can see.

Use it on any failed run of a multi-agent system, from chat logs, message lists or OpenTelemetry traces.

## ✨ What it does

What the analysis gives:

- 🔎 **Evidence** from the log itself, each item pointing at the step responsible for it: failed and empty tool calls (blamed on the step that made the call), agents proceeding on assumptions, simulated or placeholder data, values stated that no earlier step or tool produced, failures treated as success, repeated actions, the system's own reports of no progress, and, when the correct answer is known, where the wrong final value first appeared and where a correct value was available but not used.
- 🧩 **Wrong decisions that work**, found by comparing what an agent does with the records its tools returned and with what follows: a change after which a later call is refused, a change the user objects to, a call that asks for what is there already or uses what is not available, more options than the tools listed. With `--expected-calls` the first call that was not to be made is named, with the argument that differs, or the call that is missing.
- ⚖️ **A verdict**: the earliest step with strong evidence, the responsible agent, the ranked alternatives and each agent's share of the evidence.
- 🧭 **How sure it is**: "high" when two kinds of evidence agree or the log itself proves the mistake, "medium" for one kind that reaches the threshold, "low" below it. Then the verdict is called a "Possible cause", and when nothing in the log shows a mistake, it says so and names the usual place.
- 🤫 **Tools that return nothing by design**: an empty answer of `think`, `send_email` or `browser_click` is no failure. Further tools can be named with `--silent-tool`.
- 🧑‍⚖️ **Model judges**, for mistakes no rule can see (the wrong link clicked, the wrong plan): `shortlist` asks a model to choose among the steps the evidence points at, and `all_at_once`, `step_by_step` and `binary_search` follow the protocols of the Who&When study. A judge is any function from prompt to text, so any provider or local model works.
- 🔁 **Confirmation by replay**: if you can rerun the system with one step corrected, `confirm` checks the candidates until a correction makes the task succeed.
- 📊 **Measurement**: a harness for the [Who&When benchmark](https://github.com/mingyin1/Agents_Failure_Attribution) with a fixed development and held-out split, random and positional baselines, and the same measures as the paper.

It reads chat logs with agent names (AutoGen, Magentic-One, CaptainAgent and similar), OpenAI and Anthropic message lists with tool calls, OpenTelemetry GenAI spans (OTLP JSON) and plain JSON lines.

## 📦 Install

```bash
pip install git+https://github.com/brillQ-today/brillq-culprit
```

Python 3.10 or newer, no dependencies.

Run `brillq-culprit` without arguments for an overview and `brillq-culprit --help` for every option. Output is coloured on a terminal (set `NO_COLOR=1` to switch that off). Wrong input gets a one-line message and exit code 2, not a traceback.

## 📖 Usage

`examples/rainfall-run.json` is a short made-up run in which a team computes the average monthly rainfall of a city:

```text
$ brillq-culprit analyze examples/rainfall-run.json
Decisive step: 3 (DataResearcher)
Confidence: high, 2 kinds of evidence agree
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

When you know which calls solve the task, from a test or a run that went well, give them in a file. The run is then compared with them:

```text
$ cat calls.json
[{"name": "cancel_order", "arguments": {"order_id": "W1", "item": "hose"}}]

$ brillq-culprit analyze run.json --expected-calls calls.json
Decisive step: 3 (assistant)
Confidence: high, the log itself proves it
Why: item is all, expected hose
```

Name tools that return nothing when all is well with `--silent-tool audit_log`. A `*` stands for any characters, and the option can be repeated.

## 🐍 In Python

```python
from brillq_culprit import load, attribute, shortlist

trace = load("run.json")                      # or from_messages(...), from_otlp(...)
result = attribute(trace, ground_truth=None)  # evidence only, no model calls
print(result.label, result.step, result.agent, result.confidence, result.reason)
for candidate in result.candidates[:5]:
    print(candidate.step, candidate.agent, candidate.score, [s.kind for s in candidate.signals])

def judge(prompt: str) -> str:
    return my_model(prompt)                   # any model: hosted API, local model, a person

result = shortlist(trace, judge)              # one model call, two when it rejects every candidate
result = attribute(trace, expected_calls=[{"name": "cancel_order", "arguments": {"order_id": "W1"}}],
                   silent_tools=["audit_*"])  # both are optional, for the judges too
```

The word of a model is an opinion, not evidence. So a step that a judge names is a "Decisive step" only when the log has evidence for it.

`brillq-culprit analyze run.json --judge mypackage.judges:judge --protocol shortlist` does the same from the command line.

## 📊 Measure your own judge

The harness for the [Who&When benchmark](https://github.com/mingyin1/Agents_Failure_Attribution) (Zhang et al., ICML 2025) is part of the tool. It measures the evidence alone, two simple rules or any model judge, with the measures of the paper and on a fixed half of the runs:

```bash
brillq-culprit bench path/to/Who&When
brillq-culprit bench path/to/Who&When --method shortlist --judge mypackage.judges:judge
```

| All 184 runs, right answer known | Automatically built teams, 126 runs: agent / step | Magentic-One, 58 runs: agent / step |
|---|---|---|
| brillQ Culprit, evidence only | 63.5% / 46.8% | 56.9% / 12.1% |
| Best result of a GPT-4o judge in the paper (its Table 1) | 54.3% / 25.5% | 55.2% / 8.8% |

Read this table with care: the evidence rules were designed on one half of these runs. The [figures above](#-measured-on-data-made-by-others) are from the other half. `python bench/run_bench.py path/to/Who&When` writes them to `bench/results.json`.

## 🤖 Agent Skill

`skills/brillq-culprit/SKILL.md` teaches a coding agent to find the root cause of a failed multi-agent run and to fix the agent responsible. Copy the folder into your agent's skills directory.

## ⚠️ Limitations

- Evidence rules read text. They find mistakes that leave marks (errors, assumptions, values from nowhere, loops). A wrong decision that looks like ordinary work is named as a possible cause at best, unless the expected calls are given.
- What a tool does is read from the verb in its name (`cancel_order` changes something, `get_order` does not). The rules for wrong decisions need tool calls with JSON arguments and results.
- "Unsupported values" means a number no earlier step or tool produced. Values an agent computed in its head or knows correctly are also reported; read the reason before acting on it.
- The judge protocols send the log to the model you choose; long logs are cut to about 1,500 characters per step.
- The measurements cover a handful of agent systems. Logs of others may need `--tool-agent` to name agents that only run tools.

## 🧰 The brillQ family

Ten small tools for people who build with AI agents. Each works on its own, has no dependencies and shows its result as a picture.

| | |
|---|---|
| [brillQ Playbook](https://github.com/brillQ-today/brillq-playbook) | ten skills that teach coding agents to build agent systems |
| [brillQ Probe](https://github.com/brillQ-today/brillq-probe) | an MCP server seen the way an agent sees it |
| [brillQ Schema](https://github.com/brillQ-today/brillq-schema) | one JSON Schema for every model provider |
| [brillQ Digest](https://github.com/brillQ-today/brillq-digest) | tables and time series in a few hundred tokens |
| [brillQ Patch](https://github.com/brillQ-today/brillq-patch) | applies the patches models actually write |
| [brillQ Flow](https://github.com/brillQ-today/brillq-flow) | stops prompt injection at the tool call |
| [brillQ Ledger](https://github.com/brillQ-today/brillq-ledger) | approvals, exactly-once actions and budgets |
| [brillQ Fuse](https://github.com/brillQ-today/brillq-fuse) | a circuit breaker for runs that loop or overspend |
| [brillQ Signal](https://github.com/brillQ-today/brillq-signal) | checks agent traces against the OpenTelemetry conventions |
| **brillQ Culprit** | finds the step that broke a failed run |

## 🤝 Quality, security and contributions

| | |
|---|---|
| **Tests** | [run on GitHub](https://github.com/brillQ-today/brillq-culprit/actions/workflows/ci.yml) after every change and every week: Linux with Python 3.10 to 3.15, Windows and macOS with Python 3.13, together with checks of types and style |
| **The family** | [one agent that uses all ten](https://github.com/brillQ-today/brillQ-today/tree/main/integration): after every push this library [runs together with the nine others](https://github.com/brillQ-today/brillq-culprit/actions/workflows/family.yml) |
| **Coverage** | [a public page](https://github.com/brillQ-today/brillq-culprit/tree/coverage) shows for every file which lines and branches the tests run |
| **Validation** | [validation/](validation/README.md): the library measured on data and labels made by others, with what it misses; [repeated on GitHub](https://github.com/brillQ-today/brillq-culprit/actions/workflows/validation.yml) after every change of the code |
| **Security** | [SECURITY.md](SECURITY.md): what the library touches, its known limits, and how to report a vulnerability |
| **Contributions** | [CONTRIBUTING.md](CONTRIBUTING.md): where to start, how to set up, and what we look for |
| **Citation** | [CITATION.cff](CITATION.cff), also behind "Cite this repository" on GitHub |

## 📄 Licence

Apache License 2.0. Copyright 2026 brillQ sp. z o.o. The fonts in the reports (Poppins, Caveat, JetBrains Mono) are under the SIL Open Font License 1.1.

Contact: hello@brillq.today

## 🔗 Links

- [brillq.today](https://brillq.today)
- [Who&When paper](https://arxiv.org/abs/2505.00212) and [dataset](https://github.com/mingyin1/Agents_Failure_Attribution)
