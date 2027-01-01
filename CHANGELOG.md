# Changelog

## 0.1.0

First public release.

- Trace readers for chat logs with agent names, message lists with tool calls (OpenAI, Anthropic, Gemini, LangChain, Pydantic AI), OTLP GenAI spans and JSON lines. `--run` picks one run of a log that holds several.
- Requested calls and their results are joined by the id of the call, inside their own run; without ids by the tool and its arguments, then by the order. A call that was requested and never executed stays in the run as a step. It is evidence, unless the agent made the call again, or made the change in a corrected form.
- The three most probable causes in every output: text, JSON, Markdown, picture and Python API. Each has its step, its agent, the evidence in plain words and a probability.
- The ranking comes from a small statistical model without dependencies: ten features of every step and ten weights in `assets/ranking.json`. `validation/train.py` learns them from failed runs with a marked step.
- Evidence: failed and empty tool calls, calls that were never executed, assumptions, unsupported values, ignored failures, repetition, tasks handed back at once, reported lack of progress, and answer lineage when the correct answer is known.
- Wrong decisions that work: a change after which a later call is refused or to which the user objects, a change that is claimed and was never made, a call for what is there already or for what is not available, an id that nobody gave, the record of another thing, more options than the tools listed; and, with the expected calls (`--expected-calls`), the first call that was not to be made or the one that is missing.
- An empty answer is no failure for tools that return nothing by design; more of them can be named with `--silent-tool`.
- A level of confidence for every verdict (high, medium, low), tied to its probability. It is called a "Decisive step" only when it is more likely than not and the log shows evidence of it, and a "Possible cause" otherwise. The confidence stays low when the log leaves out what the agents wrote.
- Judge protocols: shortlist, all at once, step by step and binary search; counterfactual confirmation by replay.
- Who&When harness with a fixed development and held-out split, random and positional baselines; benchmark script and results.
- Measured on 457 failed runs of TrajErrBench and AgentErrorBench that were kept closed until the rules and the weights were settled, and on known runs of Who&When, TRAIL, AgentRx, tau-bench and tau2-bench; what was said about the chances is compared with what was true (`validation/`).
- Commands `analyze` and `bench`, example runs, Agent Skill in `skills/brillq-culprit`.
- `brillq-culprit demo`: a tour on built-in sample data that needs no setup, and an overview when the command is run without arguments.
- Coloured output on terminals (switched off by `NO_COLOR`), one-line messages instead of tracebacks for wrong input, and `python -m brillq_culprit` as a second way to start the tool.
- Visual reports: `brillq-culprit analyze run.json --report run.html` saves the result as an animated picture (`.svg`) or a self-contained page (`.html`), in light and dark.
