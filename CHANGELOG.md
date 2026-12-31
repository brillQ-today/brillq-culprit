# Changelog

## 0.1.0

First public release.

- Trace readers for chat logs with agent names, OpenAI and Anthropic messages with tool calls, OTLP GenAI spans and JSON lines.
- Evidence: failed and empty tool calls, assumptions, unsupported values, ignored failures, repetition, reported lack of progress, first contributions, and answer lineage when the correct answer is known.
- Wrong decisions that work: a change after which a later call is refused or to which the user objects, a call for what is there already or for what is not available, more options than the tools listed; and, with the expected calls (`--expected-calls`), the first call that was not to be made or the one that is missing.
- An empty answer is no failure for tools that return nothing by design; more of them can be named with `--silent-tool`.
- Attribution to the earliest strongly supported step, with ranked candidates and each agent's share of the evidence.
- A level of confidence for every verdict (high, medium, low) with its reason; below the threshold the verdict is called a "Possible cause".
- Judge protocols: shortlist, all at once, step by step and binary search; counterfactual confirmation by replay.
- Who&When harness with a fixed development and held-out split, random and positional baselines; benchmark script and results.
- Measured against the marks of people in Who&When, TRAIL and AgentRx, and on the airline runs of tau-bench and tau2-bench, where it is known which calls solve the task (`validation/`).
- Commands `analyze` and `bench`, example run, Agent Skill in `skills/brillq-culprit`.
- `brillq-culprit demo`: a tour on built-in sample data that needs no setup, and an overview when the command is run without arguments.
- Coloured output on terminals (switched off by `NO_COLOR`), one-line messages instead of tracebacks for wrong input, and `python -m brillq_culprit` as a second way to start the tool.
- Visual reports: `brillq-culprit analyze run.json --report run.html` saves the result as an animated picture (`.svg`) or a self-contained page (`.html`), in light and dark.
