"""Logs at the edge: content in unusual shapes, runs that nobody finished, judges with little to go on."""

import json

from test_report import check

from brillq_culprit import attribute, find, from_messages, from_otlp, shortlist, visual
from brillq_culprit.attribute import Attribution
from brillq_culprit.cli import main
from brillq_culprit.judge import render
from brillq_culprit.signals import final_answer
from brillq_culprit.trace import Step, Trace
from brillq_culprit.whowhen import BASELINES, Case

LEDGER = '{"is_progress_being_made": {"answer": false, "reason": "the same page again"}}'  # as Magentic-One writes it


def chat(*pairs):
    return from_messages([{"name": name, "content": content} for name, content in pairs])


def kinds(trace, truth=None):
    return {(s.step, s.kind) for s in find(trace, truth) if s.kind != "first-contribution"}


def otlp(*spans):
    """OTLP JSON from (name, start, end, attributes, parent) tuples; the position is the span id."""
    def value(v):
        return {"intValue": str(v)} if isinstance(v, int) else {"stringValue": v} if isinstance(v, str) else v
    return {"resourceSpans": [{"scopeSpans": [{"spans": [
        {"traceId": "t", "spanId": str(i), "parentSpanId": parent, "name": name, "startTimeUnixNano": str(start), "endTimeUnixNano": str(end),
         "attributes": [{"key": k, "value": value(v)} for k, v in attributes.items()]}
        for i, (name, start, end, attributes, parent) in enumerate(spans)]}]}]}


# reading -------------------------------------------------------------------------------------

def test_content_in_blocks_plain_strings_and_nested_results():
    trace = from_messages([
        {"role": "user", "content": ["Find ", {"type": "text", "text": "the price"}, {"type": "image", "source": "x"}, 7]},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "c1", "name": "shop", "input": {"q": "tea"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": [{"type": "text", "text": "12 euros"}]}]},
        {"role": "assistant", "content": {"price": 12}},
    ])
    assert [s.content for s in trace.steps] == ["Find \nthe price", 'shop({"q": "tea"})', "12 euros", '{"price": 12}']
    nested = from_messages([{"name": "Ann", "content": [{"type": "text", "text": "seen:"}, {"type": "tool_result", "content": ["a", {"type": "text", "text": "b"}]}]}])
    assert any("a\nb" in step.content for step in nested.steps)
    inside = from_messages([{"role": "tool", "name": "shop", "content": [{"type": "tool_result", "content": [{"type": "text", "text": "b"}]}]}])
    assert [s.content for s in inside.steps] == ["b"]


def test_a_tool_result_that_nobody_asked_for_is_its_own_author():
    trace = from_messages([{"role": "tool", "content": "error: no such file"}, {"role": "assistant", "content": "ok"}])
    assert trace.author_of(0) == 0
    asked_between = chat(("user", "go"), ("Coder", "print(1)"), ("user", "Go on."), ("Computer_terminal", "Error: x"))
    assert asked_between.author_of(3) == 1


def test_attributes_that_hold_nothing_or_text_that_only_looks_like_json():
    asked = {"gen_ai.operation.name": "chat", "gen_ai.agent.name": "Ann", "gen_ai.input.messages": "[not json", "gen_ai.completion": "{neither",
             "empty": {}, "list": {"arrayValue": {"values": [{"stringValue": "x"}]}}}
    trace = from_otlp(otlp(("chat", 1, 2, asked, "")))
    assert trace.question == "[not json" and [s.content for s in trace.steps] == ["{neither"]


def test_calls_that_only_the_model_message_shows():
    said = json.dumps([{"role": "assistant", "parts": [{"type": "text", "content": "Looking it up."}, "noise", {"type": "image"},
                                                       {"type": "tool_call", "name": "search", "arguments": {"q": "x"}}]}])
    trace = from_otlp(otlp(("chat", 1, 2, {"gen_ai.operation.name": "chat", "gen_ai.output.messages": said}, "")))
    assert [(s.kind, s.content) for s in trace.steps] == [("message", "Looking it up."), ("tool_call", 'search({"q": "x"})')]
    wordless = json.dumps([{"role": "assistant", "parts": [{"type": "tool_call", "name": "search", "arguments": {"q": "x"}}]}])
    trace = from_otlp(otlp(("chat", 1, 2, {"gen_ai.operation.name": "chat", "gen_ai.output.messages": wordless}, "")))
    assert [(s.kind, s.content) for s in trace.steps] == [("tool_call", 'search({"q": "x"})')]


def test_an_agent_whose_last_words_are_not_in_any_model_call():
    trace = from_otlp(otlp(
        ("run", 1, 9, {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": "Ann", "gen_ai.completion": "All done."}, ""),
        ("chat", 2, 3, {"gen_ai.operation.name": "chat", "gen_ai.completion": "Thinking."}, "0"),
        ("other", 4, 5, {"gen_ai.operation.name": "embeddings"}, "0"),
    ))
    assert [(s.agent, s.content) for s in trace.steps] == [("Ann", "Thinking."), ("Ann", "All done.")]
    repeated = from_otlp(otlp(
        ("run", 1, 9, {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": "Ann", "gen_ai.completion": "Thinking."}, ""),
        ("chat", 2, 3, {"gen_ai.operation.name": "chat", "gen_ai.completion": "Thinking."}, "0"),
    ))
    assert [s.content for s in repeated.steps] == ["Thinking."]


# evidence ------------------------------------------------------------------------------------

def test_the_final_answer_is_the_last_thing_an_agent_said():
    assert final_answer(chat(("user", "go"), ("Ann", "It is 12. TERMINATE"), ("Bob", "TERMINATE"))) == (1, "It is 12.")
    assert final_answer(chat(("user", "go"), ("user", "still there?"))) is None


def test_reports_of_no_access_and_of_no_progress():
    trace = chat(("user", "go"), ("Ann", "I cannot access the page, so I am unable to retrieve the data."),
                 ("Orchestrator", LEDGER))
    assert {(1, "cannot-access"), (1, "no-progress")} <= kinds(trace)
    alone = chat(("Ann", LEDGER), ("Ann", LEDGER))
    assert "no-progress" not in {kind for _, kind in kinds(alone)}


def test_an_expected_answer_without_anything_to_compare_it_with():
    silent = chat(("user", "What is it?"), ("user", "Hello?"))
    assert "wrong-value-origin" not in {kind for _, kind in kinds(silent, "12")}
    assert kinds(chat(("user", "What is it?"), ("Ann", "The answer is 7.")), " . ") == kinds(chat(("user", "What is it?"), ("Ann", "The answer is 7.")))


def test_values_of_the_user_are_not_blamed_and_a_lost_value_needs_a_later_step():
    trace = chat(("Ann", "The first estimate is 40."), ("user", "I have read 41 somewhere."), ("Bob", "FINAL ANSWER: 41"))
    found = {s.kind: s.step for s in find(trace, "57")}
    assert found.get("wrong-value-origin") == 2
    cut = chat(("user", "go"), ("Ann", "FINAL ANSWER: " + "x " * 248 + "1234567"))
    assert "wrong-value-origin" not in {kind for _, kind in kinds(cut, "99")}  # only the first digits are part of the answer
    last = Trace([Step(0, "user", "go"), Step(1, "Ann", "FINAL ANSWER: seven"), Step(2, "tool", "57", "tool_result")])
    assert "correct-value-lost" not in {kind for _, kind in kinds(last, "57")}


# results -------------------------------------------------------------------------------------

def test_a_run_without_steps(tmp_path, capsys):
    path = tmp_path / "empty.json"
    path.write_text("[]", encoding="utf-8")
    assert main(["analyze", str(path), "--markdown"]) == 0
    assert "No responsible step found." in capsys.readouterr().out
    result = attribute(Trace([]))
    check(visual.draw(result, Trace([])), visual.report(result, Trace([])))
    asked = []
    shortlist(Trace([Step(0, "user", "go")]), lambda prompt: asked.append(prompt) or '{"step": null}', "57")
    assert asked and "The correct answer is: 57" in asked[0]


def test_a_decisive_step_that_the_log_does_not_hold():
    trace = chat(("user", "go"), ("Ann", "done"))
    text = Attribution("Ann", 7, "said so", "judge").to_text(trace)
    assert "Possible cause: 7" in text and '"' not in text.split("Why")[0]
    bare = Attribution("Ann", 1, "said so", "judge")
    from brillq_culprit.cli import _markdown
    assert "| Step |" not in _markdown(bare, trace) and "**1**" in _markdown(bare, trace)


def test_evidence_about_steps_outside_the_run_is_left_out():
    from brillq_culprit.attribute import candidates
    from brillq_culprit.signals import Signal
    trace = chat(("user", "go"), ("Ann", "done"))
    assert [c.step for c in candidates(trace, [Signal(9, "x", 1.0, "r"), Signal(1, "x", 1.0, "r")])] == [1]


def test_long_steps_are_cut_for_the_judge():
    assert render(chat(("Ann", "word " * 100)), max_chars=20).endswith("[...]")


def test_pictures_of_a_failed_tool_and_of_a_crowded_run():
    failed = from_messages([
        {"role": "assistant", "content": [{"type": "tool_use", "id": "c", "name": "shop", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c", "is_error": True, "content": "error: timeout"}]},
        {"role": "assistant", "content": "I will assume that the price is 12."}])
    result = attribute(failed)
    check(visual.draw(result, failed), visual.report(result, failed))
    for decisive in (0, 1, 2):
        chosen = Attribution(failed.steps[decisive].agent, decisive, "chosen by hand", "judge")
        check(visual.draw(chosen, failed), visual.report(chosen, failed))
    for size in (2, 30, 120):
        crowd = chat(*[(f"agent {i % 9}", f"message {i}") for i in range(size)])
        for decisive in (0, size // 2, size - 1):
            chosen = Attribution(crowd.steps[decisive].agent, decisive, "chosen by hand", "judge")
            check(visual.draw(chosen, crowd), visual.report(chosen, crowd))


# Who&When ------------------------------------------------------------------------------------

def test_the_benchmark_on_one_split_with_a_judge(tmp_path, capsys, monkeypatch):
    from brillq_culprit import whowhen
    for i in range(6):
        folder = tmp_path / "Hand-Crafted"
        folder.mkdir(exist_ok=True)
        (folder / f"{i}.json").write_text(json.dumps({
            "question": "What is it?", "ground_truth": "57", "mistake_agent": "Ann", "mistake_step": "1", "question_ID": f"q{i}",
            "history": [{"role": "human", "content": "What is it?"}, {"role": "Ann", "content": "I assume 12."}, {"role": "Bob", "content": "12"}]}), encoding="utf-8")
    (tmp_path / "judging.py").write_text("def judge(prompt):\n    return '{\"agent\": \"Ann\", \"step\": 1, \"reason\": \"assumed\"}'\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    total = len(whowhen.load(tmp_path))
    counts = []
    for split in ("dev", "test"):
        assert main(["bench", str(tmp_path), "--split", split, "--method", "all-at-once", "--judge", "judging:judge", "--json"]) == 0
        report = json.loads(capsys.readouterr().out)
        counts.append(sum(part["cases"] for part in report.values()))
        assert all(part["step_accuracy"] == 1.0 for part in report.values())
    assert sum(counts) == total == 6


def test_the_second_agent_baseline_with_one_agent_only():
    trace = chat(("user", "go"), ("Ann", "one"), ("Ann", "two"), ("Bob", "three"))
    case = Case.__new__(Case)
    case.__dict__["trace"] = trace
    assert [BASELINES[name](case).step for name in BASELINES if "second" in name] == [3]
