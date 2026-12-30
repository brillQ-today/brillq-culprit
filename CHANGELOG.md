# Changelog

## 0.1.0

First public release.

- Trace readers for chat logs with agent names, OpenAI and Anthropic messages with tool calls, OTLP GenAI spans and JSON lines.
- Evidence: failed and empty tool calls, assumptions, unsupported values, ignored failures, repetition, reported lack of progress, first contributions, and answer lineage when the correct answer is known.
- Attribution to the earliest strongly supported step, with ranked candidates and each agent's share of the evidence.
- Judge protocols: shortlist, all at once, step by step and binary search; counterfactual confirmation by replay.
- Who&When harness with a fixed development and held-out split, random and positional baselines; benchmark script and results.
- Measured against the marks of people in Who&When, TRAIL and AgentRx (`validation/`); a verdict without evidence is called a best guess.
- Commands `analyze` and `bench`, example run, Agent Skill in `skills/brillq-culprit`.
- `brillq-culprit demo`: a tour on built-in sample data that needs no setup, and an overview when the command is run without arguments.
- Coloured output on terminals (switched off by `NO_COLOR`), one-line messages instead of tracebacks for wrong input, and `python -m brillq_culprit` as a second way to start the tool.
- Visual reports: `brillq-culprit analyze run.json --report run.html` saves the result as an animated picture (`.svg`) or a self-contained page (`.html`), in light and dark.
