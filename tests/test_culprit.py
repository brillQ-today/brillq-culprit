from __future__ import annotations

import json
from pathlib import Path

from brillq_culprit import (
    all_at_once,
    attribute,
    binary_search,
    confirm,
    find,
    from_data,
    from_messages,
    from_otlp,
    load,
    shortlist,
    step_by_step,
)
from brillq_culprit.cli import main
from brillq_culprit.whowhen import BASELINES, evaluate, random_baseline
from brillq_culprit.whowhen import load as load_cases

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "rainfall-run.json"


def kinds(signals, step=None):
    return {s.kind for s in signals if step is None or s.step == step}


def test_example_run():
    trace = load(EXAMPLE)
    assert trace.question.startswith("What was the average")
    assert "Computer_terminal" in trace.tool_agents
    result = attribute(trace)
    assert (result.step, result.agent) == (3, "DataResearcher")
    assert {"assumption", "unsupported-values"} <= kinds(result.candidates[0].signals)
    failure = next(s for s in find(trace) if s.kind == "execution-failure")
    assert failure.step == 1 and failure.evidence == [2]
    with_truth = find(trace, "54.2")
    origin = next(s for s in with_truth if s.kind == "wrong-value-origin")
    assert origin.step == 4 and "50.3" in origin.reason


def test_signals():
    trace = from_messages([
        {"name": "user", "content": "Count the orders from 2024 in orders.csv"},
        {"name": "Coder", "content": "```python\nprint(len(rows))\n```"},
        {"name": "Computer_terminal", "content": "exitcode: 0 (execution succeeded)\nCode output: []"},
        {"name": "Coder", "content": "```python\nprint(len(rows))\n```"},
        {"name": "Computer_terminal", "content": "exitcode: 1 (execution failed)\nCode output: KeyError: 'date'"},
        {"name": "Reviewer", "content": "Verified, the count is correct. TERMINATE"},
    ])
    signals = find(trace)
    assert "empty-result" in kinds(signals, 1)
    assert "execution-failure" in kinds(signals, 3)
    assert "ignored-failure" in kinds(signals, 5)
    loop = from_messages([{"name": "user", "content": "go"}] + [
        {"name": "Surfer", "content": "I scrolled down one page in the browser and saw the same list."}] * 4)
    assert next(s for s in find(loop) if s.kind == "repetition").step == 2


def test_observed_text_and_log_noise_are_not_claims():
    trace = from_messages([
        {"name": "user", "content": "Find the price"},
        {"name": "Surfer", "content": "I clicked the link. The following text is visible: price 1234.50, stock 9876"},
        {"name": "Orchestrator", "content": "/usr/lib/site.py:216: UserWarning: model gpt-4o-2024-08-06\nNext speaker Surfer"},
    ])
    assert "unsupported-values" not in kinds(find(trace))


def test_lineage_finds_lost_correct_value():
    trace = from_messages([
        {"name": "user", "content": "How many moons?"},
        {"name": "Searcher", "content": "The page says there are 95 moons."},
        {"name": "Writer", "content": "Final answer: 83"},
    ])
    signals = find(trace, "95")
    assert next(s for s in signals if s.kind == "correct-value-lost").step == 2


def test_loaders():
    openai_messages = [
        {"role": "user", "content": "Weather in Oslo?"},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "1", "type": "function", "function": {"name": "weather", "arguments": "{\"city\": \"Olso\"}"}}]},
        {"role": "tool", "tool_call_id": "1", "content": "Error: unknown city"},
        {"role": "assistant", "content": "It is sunny in Oslo."},
    ]
    trace = from_messages(openai_messages)
    assert [s.kind for s in trace.steps] == ["message", "tool_call", "tool_result", "message"]
    assert trace.author_of(2) == 1
    anthropic = [
        {"role": "user", "content": "Weather in Oslo?"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "a", "name": "weather", "input": {"city": "Olso"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "unknown city",
                                      "is_error": True}]},
    ]
    trace = from_messages(anthropic)
    assert trace.steps[2].error and trace.steps[2].agent == "weather"
    assert next(s for s in find(trace) if s.kind == "execution-failure").step == 1
    plain = from_data([{"agent": "A", "content": "hello"}, {"agent": "B", "content": "world"}])
    assert [s.agent for s in plain.steps] == ["A", "B"]


def test_otlp():
    def span(sid, parent, start, attrs, status=None):
        return {"spanId": sid, "parentSpanId": parent, "startTimeUnixNano": str(start),
                "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in attrs.items()],
                "status": status or {}}
    data = {"resourceSpans": [{"scopeSpans": [{"spans": [
        span("1", "", 1, {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": "planner"}),
        span("2", "1", 2, {"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": "search"},
             {"code": 2, "message": "HTTP 500"}),
    ]}]}]}
    trace = from_otlp(data)
    assert [s.kind for s in trace.steps] == ["message", "tool_call", "tool_result"]
    assert trace.steps[1].agent == "planner" and trace.steps[2].error


def test_judge_protocols():
    trace = load(EXAMPLE)
    prompts = []

    def picks_three(prompt):
        prompts.append(prompt)
        return '{"agent": "DataResearcher", "step": 3, "reason": "made up the data"}'

    assert all_at_once(trace, picks_three).step == 3
    assert "Step 3 (agent DataResearcher)" in prompts[-1]
    result = shortlist(trace, picks_three)
    assert result.method == "shortlist" and result.step == 3 and len(prompts) == 2
    answers = iter(['{"agent": null, "step": null}', '{"agent": "DataResearcher", "step": 3}'])  # none of these, then one of all
    assert shortlist(trace, lambda p: next(answers)).method == "shortlist+all-at-once"

    def yes_at_three(prompt):
        return "YES, it invents values" if "Is step 3 " in prompt else "NO"

    assert step_by_step(trace, yes_at_three).step == 3

    def halves(prompt):
        first = int(prompt.split("Is the decisive mistake in steps ")[1].split(" ")[0])
        upper_end = int(prompt.split("Is the decisive mistake in steps ")[1].split(" to ")[1].split(" ")[0])
        return "UPPER" if first <= 3 <= upper_end else "LOWER"

    assert binary_search(trace, halves).step == 3
    tool_pick = all_at_once(trace, lambda p: '{"agent": "Computer_terminal", "step": 2}')
    assert (tool_pick.step, tool_pick.agent) == (1, "DataResearcher")


def test_confirm():
    trace = load(EXAMPLE)
    result = attribute(trace)
    confirmed = confirm(trace, result, lambda step: step == 1)
    assert confirmed.method == "confirmed" and confirmed.step == 1
    assert confirm(trace, result, lambda step: False) is result


def _dataset(tmp_path):
    folder = tmp_path / "Who&When"
    for subset, files in (("Hand-Crafted", 2), ("Algorithm-Generated", 2)):
        (folder / subset).mkdir(parents=True)
        for n in range(1, files + 1):
            history = json.loads(EXAMPLE.read_text(encoding="utf-8"))["history"]
            (folder / subset / f"{n}.json").write_text(json.dumps({
                "history": history, "question": "rainfall", "ground_truth": "54.2", "question_ID": f"{subset}{n}",
                "mistake_agent": "DataResearcher", "mistake_step": "3", "mistake_reason": "invented data"}), encoding="utf-8")
    return folder


def test_whowhen_harness(tmp_path):
    cases = load_cases(_dataset(tmp_path))
    assert len(cases) == 4 and {c.split for c in cases} <= {"dev", "test"}
    result = evaluate(cases, lambda c: attribute(c.trace, c.ground_truth))
    assert result["agent_accuracy"] == 1.0 and result["step_accuracy"] == 1.0
    assert evaluate(cases, BASELINES["first-acting-step"])["step_accuracy"] == 0.0
    assert 0 < random_baseline(cases)["step_accuracy"] < 1


def test_cli(tmp_path, capsys):
    assert main(["analyze", str(EXAMPLE)]) == 0
    assert "Decisive step: 3 (DataResearcher)" in capsys.readouterr().out
    assert main(["analyze", str(EXAMPLE), "--json", "--expected", "54.2"]) == 0
    assert json.loads(capsys.readouterr().out)["step"] == 3
    assert main(["analyze", str(EXAMPLE), "--markdown"]) == 0
    assert "| 3 | DataResearcher |" in capsys.readouterr().out
    folder = _dataset(tmp_path)
    assert main(["bench", str(folder), "--split", "all"]) == 0
    assert "agent 100.0%" in capsys.readouterr().out
