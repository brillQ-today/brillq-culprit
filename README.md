<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/result-dark.svg">
    <img src="docs/result-light.svg" alt="The steps of a failed run in the lanes of its agents: step 3, where an agent goes on with assumed numbers, is most likely where the run was lost. Below it the three most probable causes, each with its probability and its evidence" width="100%">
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
    <td width="50%" valign="top"><b>🎯 Names the three most probable causes</b><br>The step, the agent and the reason in plain words, the most probable one first.</td>
    <td width="50%" valign="top"><b>🔎 Evidence from the log itself</b><br>Failed calls, calls that never ran, assumptions, invented data, values from nowhere, failures reported as success.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><b>🧭 Says how sure it is</b><br>A probability for every cause and for the three together. Without evidence in the log the verdict reads "Possible cause", not "Decisive step".</td>
    <td width="50%" valign="top"><b>🧩 Wrong decisions that work</b><br>The call succeeded and closed the way for the next one, the customer objects, or it was not the call that solves the task.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><b>🆓 No language model needed</b><br>Rules and a small statistical model inside the library. No API key, no cost, the same answer every time. A model judge can be added.</td>
    <td width="50%" valign="top"><b>📏 Measured on runs kept unread</b><br>457 failed runs that other people marked stayed closed until the rules were settled. The weak spots are shown too.</td>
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
    <img src="docs/more-light.svg" alt="Another team: the forecast for Paris was requested and never executed, and the answer recommends Paris all the same." width="100%">
  </picture>
</p>

<p align="center"><sub>Another team: the forecast for Paris was requested and never executed, and the answer recommends Paris all the same. Both pictures on this page are what the tool draws for the runs in <a href="examples">examples</a>.</sub></p>

## 🆚 Side by side

| | Reading the log | Asking a model about the whole log | brillQ Culprit |
|---|:---:|:---:|:---:|
| Looks for the first mistake, not the last visible one | with patience | sometimes | ✅, [measured](#-measured-on-data-made-by-others) |
| Every verdict points at its evidence | — | — | ✅ |
| Says how sure it is, and how often that is true | — | — | ✅, [measured](validation/README.md#how-far-to-trust-the-probabilities) |
| Compares the run with the calls that solve the task | by hand | when they are in the prompt | ✅ `--expected-calls` |
| Same answer every time | — | — | ✅ |
| Cost per run | your time | tokens for the whole log | none |
| Log stays on your machine | ✅ | only with a local model | ✅ |
| Mistakes that leave no trace in the text | ✅ | sometimes | as a usual place at best, or with the expected calls or a model judge |

## 📏 Measured on data made by others

<p align="center">
  <picture>
    <source media="(max-width: 700px) and (prefers-color-scheme: dark)" srcset="docs/measured-phone-dark.svg">
    <source media="(max-width: 700px)" srcset="docs/measured-phone-light.svg">
    <source media="(prefers-color-scheme: dark)" srcset="docs/measured-dark.svg">
    <img src="docs/measured-light.svg" alt="In 48 of 100 runs the step that people marked is among its three causes. All kinds of work together (457 runs, 19 steps at the median): brillQ Culprit: 48.4%; the three longest steps: 45.1%; three steps drawn by chance: 21.9%. Customer service in an airline (221 runs, 13 steps at the median): brillQ Culprit: 72.4%; the three longest steps: 70.1%; three steps drawn by chance: 26.2%. Coding (37 runs, 58 steps at the median): brillQ Culprit: 56.8%; the three longest steps: 43.2%; three steps drawn by chance: 5.8%. Research questions (49 runs, 12 steps at the median): brillQ Culprit: 51.0%; the first three steps: 55.1%; three steps drawn by chance: 44.5%. One-line actions in a game or a shop (150 runs, 30 steps at the median): brillQ Culprit: 10.0%; the first three steps: 23.3%; three steps drawn by chance: 12.0%. How sure it is, and how often it is right (the same 457 runs): it says 75% or more, on average 86%: 77.6%; it says 50% to 75%, on average 64%: 67.3%; it says less than 50%, on average 22%: 21.1%. The wrong decision that worked (489 failed airline runs; the wrong change went through): brillQ Culprit: 86.3%; the first three changes: 98.6%. Missed: mistakes in runs of one-line actions. There it is no better than chance." width="100%">
  </picture>
</p>

Research groups published failed runs of agents in which people marked the step that decided the failure. 457 of them, from [TrajErrBench](https://github.com/THU-KEG/TrajDebug) and [AgentErrorBench](https://github.com/ulab-uiuc/AgentDebug), stayed closed until the rules and the weights of brillQ Culprit were settled. Then they were measured, without a language model.

- **It helps where agents write:** to customers, and about code. The marked step is among the three causes in 72.4% of the customer service runs and in 56.8% of the coding runs. Chance reaches 26.2% and 5.8%. A simple rule, the three longest steps, comes close with 70.1% and 43.2%.
- **It is of no use where every action is one line.** In a game and a web shop the marked step is among the three in 10.0% of the runs, no better than chance.
- **The probability of the three causes holds.** Where it says 75% or more, the marked step is among them in 77.6%. For the first cause alone it is too sure when it says more than 50%.
- **Good language models find the step more often.** The authors of TrajErrBench asked seven of them, on partly the same runs: they name it first in 19.5% to 30.3%, averaged over the five kinds of work. Microsoft's AgentRx, which also asks a language model, reaches 18.9% there, and Culprit 18.4% without one.
- **If your agent made a wrong change, look at its changes first.** In 489 airline runs Culprit has the wrong one among its three in 86.3%, the first three calls that changed something in 98.6%.

The aim is 80% among the three. Over all 457 runs it is 48.4%. Which runs were used for what, every interval and everything that it misses: [validation/README.md](validation/README.md).

brillQ ran the measurement; the data and the marks are the work of others. [GitHub repeats it](https://github.com/brillQ-today/brillq-culprit/actions/workflows/validation.yml) after every change of the code, and so can you: `python validation/run.py --check`. If you try the library on data of your own, [tell us what came out](https://github.com/brillQ-today/brillq-culprit/issues/new?template=2-measurement.yml), good or bad.

## 💡 In plain words

When a team of AI agents gets a task wrong, the last step is rarely the guilty one. One agent could not reach a source and quietly assumed the numbers, another computed correctly on them, and a third checked the arithmetic and approved. Fixing the agent that looks guilty changes nothing, and reading long logs to find the real first mistake is slow.

brillQ Culprit reads the log of a failed run and names the three most probable causes: the step at which the task was lost, and the agent responsible for it. It collects evidence from the log itself (failed tool calls, calls that never ran, assumptions, made-up data, values no earlier step produced, failures reported as success). A small statistical model weighs that evidence together with what kind of step it is, and says how likely each cause is. When the log shows nothing, it says so and speaks of a possible cause. No language model is needed; an optional model judge can add what no rule can see.

Use it on failed runs of one agent or of a team, from chat logs, message lists or OpenTelemetry traces. It helps where agents write more than one line at a time.

## ✨ What it does

What the analysis gives:

- 🎯 **The three most probable causes**, in the text, the JSON, the Markdown, the picture and the Python API: the step, the agent, the evidence in plain words, and how likely it is that the run was lost there.
- 🔎 **Evidence** from the log itself, each item pointing at the step responsible for it: failed and empty tool calls (blamed on the step that made the call), calls that were requested, never executed and not made good later, agents proceeding on assumptions, simulated or placeholder data, values stated that no earlier step or tool produced, failures treated as success, repeated actions, tasks handed back at once, the system's own reports of no progress, and, when the correct answer is known, where the wrong final value first appeared and where a correct value was available but not used.
- 🔗 **Requests and results joined** by the id of the call, inside their own run. Without ids the tool and its arguments decide, then the order. The same tool with other arguments is another call, a retry is a call of its own, and a call that never ran stays in the run as a step.
- 🧩 **Wrong decisions that work**, found by comparing what an agent does and says with the records its tools returned and with what follows: a change after which a later call is refused or to which the user objects, a change that is claimed and was never made, a call for what is there already or what is not available, an id that nobody gave, the record of another thing, more options than the tools listed. With `--expected-calls` the first call that was not to be made is named, with the argument that differs, or the call that is missing.
- ⚖️ **A ranking by a small statistical model**: ten features of every step, among them its evidence, its length and whether it changes something, are weighed and become probabilities. The ten weights are numbers in [`assets/ranking.json`](src/brillq_culprit/assets/ranking.json). They were learned from 701 failed runs by [`validation/train.py`](validation/train.py). No feature depends on the name of an agent or a framework.
- 🧭 **How sure it is**: "high" when it is more likely than not that the run was lost at the first cause and the log shows evidence there, "medium" from 25% on, "low" below, and always "low" when the log leaves out what the agents wrote. Only "high" is called a "Decisive step", all else a "Possible cause". When nothing in the log shows a mistake, it says so and names the usual places.
- 🤫 **Tools that return nothing by design**: an empty answer of `think`, `send_email` or `browser_click` is no failure. Further tools can be named with `--silent-tool`.
- 🧑‍⚖️ **Model judges**, for mistakes no rule can see (the wrong link clicked, the wrong plan): `shortlist` asks a model to choose among the steps the evidence points at, and `all_at_once`, `step_by_step` and `binary_search` follow the protocols of the Who&When study. A judge is any function from prompt to text, so any provider or local model works.
- 🔁 **Confirmation by replay**: if you can rerun the system with one step corrected, `confirm` checks the candidates until a correction makes the task succeed.
- 📊 **Measurement**: a harness for the [Who&When benchmark](https://github.com/mingyin1/Agents_Failure_Attribution) with a fixed development and held-out split, random and positional baselines, and the same measures as the paper.

It reads chat logs with agent names (AutoGen, Magentic-One, CaptainAgent and similar), message lists with tool calls (OpenAI, Anthropic, Gemini, LangChain, Pydantic AI), OpenTelemetry GenAI spans (OTLP JSON) and plain JSON lines.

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
Confidence: high, 55% that the run was lost here, 78% that it was at one of the three steps below
Why: proceeds on an assumption ("Let's assume"); states values no earlier step or tool
     produced (38, 31, 35, 33)
Step 3: The search tool is not available, so I cannot access the weather service. Let's
     assume typical values for the Baltic coast: 38, 31, 35, 33, 47, 61, 78, 70, 58, 55, 52,
     46 mm.

Most probable causes:
  1. step 3, DataResearcher: 55%
     proceeds on an assumption ("Let's assume"); states values no earlier step or tool
     produced (38, 31, 35, 33)
  2. step 1, DataResearcher: 12%
     the call made here failed at step 2
  3. step 4, Analyst: 10%
     no evidence in the log, but a usual place of mistakes: first contribution of Analyst
By agent: DataResearcher 67%, Checker 15%, Analyst 10%, Planner 7%
```

Add `--expected "54.2"` when the correct answer is known, `--top 5` for more causes, `--markdown` for a report and `--json` for the full result. A log that holds several runs is read as one; `--run` picks one of them by its number, counted from 0, or by its trace id.

When you know which calls solve the task, from a test or a run that went well, give them in a file. The run is then compared with them:

```text
$ cat examples/wrong-item-calls.json
[{"name": "cancel_order", "arguments": {"order_id": "W1", "item": "hose"}}]

$ brillq-culprit analyze examples/wrong-item-run.json --expected-calls examples/wrong-item-calls.json
Decisive step: 3 (assistant)
Confidence: high, 93% that the run was lost here
Why: item is all, expected hose
Step 3: cancel_order({"order_id": "W1", "item": "all"})
```

Name tools that return nothing when all is well with `--silent-tool audit_log`. A `*` stands for any characters, and the option can be repeated.

## 🐍 In Python

```python
from brillq_culprit import load, attribute, shortlist

trace = load("run.json")                      # or from_messages(...), from_otlp(...)
result = attribute(trace, ground_truth=None)  # no language model is called
print(result.label, result.step, result.agent, result.probability, result.reason)
for cause in result.causes:                   # the three most probable ones; result.candidates holds every step
    print(cause.step, cause.agent, cause.probability, cause.why, [s.kind for s in cause.signals])

def judge(prompt: str) -> str:
    return my_model(prompt)                   # any model: hosted API, local model, a person

result = shortlist(trace, judge)              # one model call, two when it rejects every candidate
result = attribute(trace, expected_calls=[{"name": "cancel_order", "arguments": {"order_id": "W1"}}],
                   silent_tools=["audit_*"])  # both are optional, for the judges too
```

The word of a model is an opinion, not evidence. So a step that a judge names is a "Decisive step" only when the log has strong evidence for it.

`brillq-culprit analyze run.json --judge mypackage.judges:judge --protocol shortlist` does the same from the command line.

## 📊 Measure your own judge

The harness for the [Who&When benchmark](https://github.com/mingyin1/Agents_Failure_Attribution) (Zhang et al., ICML 2025) is part of the tool. It measures Culprit without a language model, two simple rules or any model judge, with the measures of the paper and on a fixed half of the runs:

```bash
brillq-culprit bench "path/to/Who&When"
brillq-culprit bench "path/to/Who&When" --method shortlist --judge mypackage.judges:judge
```

| All 184 runs, right answer known | Automatically built teams, 126 runs: agent / step | Magentic-One, 58 runs: agent / step |
|---|---|---|
| brillQ Culprit, without a language model | 63.5% / 46.8% | 58.6% / 19.0% |
| Best result of a GPT-4o judge in the paper (its Table 1) | 54.3% / 25.5% | 55.2% / 8.8% |

Read this table with care: the rules were designed and the weights were learned on one half of these runs. `python bench/run_bench.py "path/to/Who&When"` measures the other half and writes `bench/results.json`.

## 🤖 Agent Skill

`skills/brillq-culprit/SKILL.md` teaches a coding agent to find the root cause of a failed multi-agent run and to fix the agent responsible. Copy the folder into your agent's skills directory.

## ⚠️ Limitations

- It takes for granted that the run failed. It names causes for every log, so it cannot tell you whether a run went well.
- Runs in which every action is one line, as in games or clicks on a page, are beyond it. What it has learned is mostly that long contributions carry the decisions.
- The probabilities were compared with the marks of people on five kinds of runs. On other kinds they may be off.
- It has learned from runs of single agents that a call that changes something is a usual place of mistakes. No team among these runs makes such calls, so in a team they rank higher only when there is evidence.
- OpenTelemetry leaves the texts out of its spans unless told otherwise. Such a log shows little more than failed and missing calls. Record the content of the messages.
- Evidence rules read text. They find mistakes that leave marks (errors, assumptions, values from nowhere, loops). A wrong decision that looks like ordinary work is named as a possible cause at best, unless the expected calls are given.
- A call counts as never executed only when the log holds results of other calls. In a log without any results nobody can tell.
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
| [brillQ Flow](https://github.com/brillQ-today/brillq-flow) | holds back tool calls that prompt injection may have caused |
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
