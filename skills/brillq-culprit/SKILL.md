---
name: brillq-culprit
description: Find the root cause of a failed multi-agent run with the brillq-culprit command, which names the decisive step and the responsible agent with evidence, then fix that agent. Use when a team of agents (AutoGen, Magentic-One, CrewAI-style, custom) produced a wrong answer or failed a task and the log or trace of the run is available.
license: Apache-2.0
compatibility: Requires Python 3.10+ and the brillq-culprit package (pip install git+https://github.com/brillQ-today/brillq-culprit). Model-judged protocols need a function that calls a model.
---

# Finding why a multi-agent run failed

## Steps

1. Get the run's log: a list of messages with agent names, OpenAI or Anthropic messages, an OTLP JSON export, or JSON lines.
2. Run `brillq-culprit analyze <log> --markdown`, adding `--expected "<correct answer>"` when it is known, `--expected-calls <file.json>` when it is known which tool calls solve the task (a list like `[{"name": "cancel_order", "arguments": {"order_id": "W1"}}]`), `--tool-agent <name>` for agents that only execute code or tools, and `--silent-tool <name>` for tools that return nothing when all is well.
3. Read the verdict, its confidence and its evidence, then open the log at that step and check it yourself:
   - an assumption or invented values: the agent lacked data; fix its access or tell it to stop and report instead of assuming;
   - a failed or empty tool call: fix the call or the tool;
   - a failure treated as success: tighten the checking agent's instructions;
   - a correct value that was lost: fix the hand-off between the agents named;
   - a wrong decision that worked (the user objects, a later call is refused, a call that was not expected): fix the rule or the check that should come before that call.
4. When the verdict reads "Possible cause" (confidence low), it is a lead and not a finding. Use a model judge: `brillq-culprit analyze <log> --judge <module:function> --protocol shortlist`, or read the log yourself.
5. If the system can be rerun with one step replaced, confirm the cause with `brillq_culprit.confirm` before changing prompts.
6. After the fix, rerun the task and check that the same step no longer appears.

## Notes

- The decisive step is the earliest one after which the task could not succeed; later steps that repeat the mistake are symptoms.
- Steps are counted from 0. In logs with tool calls one message can hold several steps; the text and Markdown output then also give the message number.
- A step blamed for a tool failure is the step that made the call, not the tool output.

## Show the result to a person

Save it as a page with a picture on top, one file that works offline, and give the person its path:

```bash
brillq-culprit analyze run.json --report run.html
```

A name ending in `.svg` saves the picture alone.
