# Changelog

## 0.1.0

First public release.

- Trace readers for chat logs with agent names, message lists with tool calls (OpenAI, Anthropic, Gemini, LangChain, Pydantic AI), OTLP GenAI spans and JSON lines. `--run` picks one run of a log that holds several.
- Requested calls and their results are joined by the id of the call, inside their own run or a later one of the same conversation; without ids by the tool and its arguments, then by the order. A result with an id that no call has stands for one earlier call without a result, a second copy of a result for none. A call that was requested and never executed stays in the run as a step. It is evidence, unless the agent made the call again, or made the change in a corrected form.
- OpenTelemetry traces that share a `gen_ai.conversation.id` are one run. Calls that are written as items of their own, as in OpenAI's Responses API, are one turn with the text before them.
- The three most probable causes in every output: text, JSON, Markdown, picture and Python API. Each has its step, its agent, the evidence in plain words and a probability.
- The ranking comes from a small statistical model without dependencies: ten features of every step and ten weights in `assets/ranking.json`. `validation/train.py` learns them from failed runs with a marked step.
- Evidence: failed and empty tool calls, calls that were never executed, assumptions, unsupported values, ignored failures, repetition, tasks handed back at once, reported lack of progress, and answer lineage when the correct answer is known.
- Wrong decisions that work: a change after which a later call is refused or to which the user objects, a change that is claimed and was never made, a call for what is there already or for what is not available, an id that nobody gave, the record of another thing, more options than the tools listed; and, with the expected calls (`--expected-calls`), the first call that was not to be made or the one that is missing.
- An empty answer is no failure for tools that return nothing by design; more of them can be named with `--silent-tool`. What a page, a record or a search says about errors is no failure of its call, and a failed call that was made good weighs little.
- The order in which a log writes the results of calls that were asked for together changes nothing in the verdict.
- A level of confidence for every verdict (high, medium, low), tied to its probability. It is called a "Decisive step" only when it is more likely than not and the log has strong evidence of it, a proof or two kinds that agree, and a "Possible cause" otherwise. The confidence stays low when the log leaves out what the agents wrote.
- Judge protocols: shortlist, all at once, step by step and binary search; counterfactual confirmation by replay. When a judge fails or names no step of the run, the verdict of the log stands, with a note.
- Who&When harness with a fixed development and held-out split, random and positional baselines; benchmark script and results.
- Measured on 457 failed runs of TrajErrBench and AgentErrorBench that nobody read and no rule was chosen with, and on known runs of Who&When, TRAIL, AgentRx, tau-bench and tau2-bench; what was said about the chances is compared with what was true (`validation/`).
- Commands `analyze` and `bench`, example runs, Agent Skill in `skills/brillq-culprit`.
- `brillq-culprit demo`: a tour on built-in sample data that needs no setup, and an overview when the command is run without arguments.
- Text from a log is shown as it is: no markup and no line of its own in the text and Markdown reports, and numbers as the log writes them. A message or span that cannot be read is named by its place.
- Coloured output on terminals (switched off by `NO_COLOR`), one-line messages instead of tracebacks for wrong input, and `python -m brillq_culprit` as a second way to start the tool.
- Visual reports: `brillq-culprit analyze run.json --report run.html` saves the result as an animated picture (`.svg`) or a self-contained page (`.html`), in light and dark.
