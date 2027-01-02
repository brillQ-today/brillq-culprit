"""Input formats, step numbering, evidence that must not be raised, and judges that answer badly."""

from __future__ import annotations

import json
import re
import sys
import time
from dataclasses import replace

import pytest

from brillq_culprit import (
    PROTOCOLS,
    all_at_once,
    attribute,
    binary_search,
    find,
    from_data,
    from_messages,
    from_otlp,
    load,
    shortlist,
    step_by_step,
)
from brillq_culprit.cli import main
from brillq_culprit.ranking import PRIORS
from brillq_culprit.signals import numbers
from brillq_culprit.trace import Trace
from brillq_culprit.visual import draw
from brillq_culprit.whowhen import BASELINES, agent_match, evaluate
from brillq_culprit.whowhen import load as load_cases


def kinds(trace, truth=None):
    return {(s.step, s.kind) for s in find(trace, truth) if s.kind not in PRIORS}


def chat(*pairs):
    return from_messages([{"name": name, "content": content} for name, content in pairs])


# input formats


def test_json_lines_with_byte_order_mark_crlf_and_line_separators(tmp_path):
    path = tmp_path / "run.jsonl"
    lines = [json.dumps({"name": n, "content": c}, ensure_ascii=False)
             for n, c in (("user", "go"), ("Ann", "one\u2028two\x85three"), ("Bob", "done"))]
    path.write_bytes(b"\xef\xbb\xbf" + "\r\n".join(lines).encode() + b"\r\n")
    assert [s.agent for s in load(path).steps] == ["user", "Ann", "Bob"]


def test_one_json_line_is_one_message(tmp_path):
    path = tmp_path / "run.jsonl"
    path.write_text('{"name": "Ann", "content": "hello"}\n', encoding="utf-8")
    assert [(s.agent, s.content) for s in load(path).steps] == [("Ann", "hello")]


def test_json_errors_name_the_line_of_the_file(tmp_path):
    path = tmp_path / "run.jsonl"
    path.write_text('{"name": "A", "content": "x"}\n\n{"name": "B", "content": }\n', encoding="utf-8")
    with pytest.raises(json.JSONDecodeError) as caught:
        load(path)
    assert caught.value.lineno == 3
    path.write_text('{"history": [\n  {"name": "A", "content": "x"},\n  {"name" "B"}\n]}', encoding="utf-8")
    with pytest.raises(json.JSONDecodeError) as caught:
        load(path)
    assert caught.value.lineno == 3


@pytest.mark.parametrize("data", [{"rows": [1, 2]}, [{"speaker": "A", "text": "hi"}], [1, 2], "text", 5,
                                  {"history": {"a": 1}}])
def test_unknown_structure_is_refused(data):
    with pytest.raises(ValueError, match="messages"):
        from_data(data)


def test_empty_log_has_no_responsible_step():
    assert attribute(from_data({"history": []})).to_text() == "No responsible step found."


def test_agent_field_keeps_tool_calls():
    trace = from_data([
        {"agent": "Ann", "content": None, "tool_calls": [{"id": "1", "function": {"name": "f", "arguments": {"a": "é"}}}]},
        {"role": "tool", "tool_call_id": "1", "content": "ok"},
        {"agent": "Bob", "content": "done"}])
    assert [(s.agent, s.kind) for s in trace.steps] == [("Ann", "tool_call"), ("f", "tool_result"), ("Bob", "message")]
    assert trace.steps[0].content == 'f({"a": "é"})'


def test_openai_function_messages_and_response_items():
    legacy = from_messages([
        {"role": "user", "content": "weather?"},
        {"role": "assistant", "content": None, "function_call": {"name": "weather", "arguments": "{}"}},
        {"role": "function", "name": "weather", "content": "Error: down"}])
    assert [s.kind for s in legacy.steps] == ["message", "tool_call", "tool_result"]
    assert (1, "execution-failure") in kinds(legacy)
    items = from_messages([
        {"role": "user", "content": [{"type": "input_text", "text": "weather?"}]},
        {"type": "reasoning", "summary": []},
        {"type": "function_call", "call_id": "c", "name": "weather", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "c", "output": "Error: down"},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Sunny."}]}])
    assert [(s.agent, s.kind) for s in items.steps] == [
        ("user", "message"), ("assistant", "tool_call"), ("weather", "tool_result"), ("assistant", "message")]
    assert (1, "execution-failure") in kinds(items)


def test_autogen_events_with_source():
    trace = from_messages([
        {"source": "user", "type": "TextMessage", "content": "weather?"},
        {"source": "Ann", "type": "ToolCallRequestEvent", "content": [{"id": "1", "name": "weather", "arguments": "{}"}]},
        {"source": "Ann", "type": "ToolCallExecutionEvent",
         "content": [{"call_id": "1", "name": "weather", "content": "down", "is_error": True}]},
        {"source": "Bob", "type": "TextMessage", "content": "Sunny."}])
    assert [(s.agent, s.kind) for s in trace.steps] == [
        ("user", "message"), ("Ann", "tool_call"), ("weather", "tool_result"), ("Bob", "message")]
    assert trace.steps[2].error


def test_results_of_parallel_calls_are_blamed_on_their_own_call():
    calls = [{"id": i, "function": {"name": f"get_{i}", "arguments": "{}"}} for i in "ab"]
    trace = from_messages([
        {"role": "user", "content": "go"}, {"role": "assistant", "content": None, "tool_calls": calls},
        {"role": "tool", "tool_call_id": "a", "content": "Error: down"},
        {"role": "tool", "tool_call_id": "b", "content": "fine"}])
    assert trace.author_of(3) == 1 and trace.author_of(4) == 2
    assert (1, "execution-failure") in kinds(trace)


def test_text_next_to_an_anthropic_tool_result_is_kept():
    trace = from_messages([
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": "f", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "ok"},
                                     {"type": "text", "text": "Use the 2023 table with 123 rows"}]}])
    assert [(s.agent, s.kind) for s in trace.steps[2:]] == [("f", "tool_result"), ("user", "message")]


def test_step_numbers_point_back_to_the_messages_of_the_log():
    trace = from_messages([
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": "calling", "tool_calls": [{"id": "1", "function": {"name": "f", "arguments": ""}}]},
        {"role": "tool", "tool_call_id": "1", "content": "ok"},
        {"role": "assistant", "content": "Let's assume the data is fine."}])
    result = attribute(trace)
    assert result.step == 4 and trace.steps[4].meta["message"] == 3
    assert "Step 4 (message 3 of the log): Let's assume" in result.to_text(trace)
    plain = chat(("user", "go"), ("A", "Let's assume the data is fine."))
    assert "Step 1: Let's" in attribute(plain).to_text(plain)


def test_system_prompt_is_not_an_agent():
    trace = from_messages([
        {"role": "system", "content": "If a tool fails, say so. Placeholder values or sample data are forbidden. Limit 250."},
        {"role": "developer", "content": "Sample data is forbidden."},
        {"role": "user", "content": "What is 1234 plus 4321?"},
        {"role": "assistant", "content": "The numbers 1234 and 4321 give 5555. Limit 250."}])
    assert trace.agents() == ["assistant"] and trace.question.startswith("What is 1234")
    assert attribute(trace).agent == "assistant" and kinds(trace) == set()


def test_scientist_named_after_computers_is_an_agent():
    trace = chat(("user", "go"), ("ComputerScientist", "Let's assume the data is fine."), ("Computer_terminal", "ok"))
    assert trace.agents() == ["ComputerScientist"] and trace.tool_agents == {"Computer_terminal"}


# OpenTelemetry


def value(v):
    if isinstance(v, bool):
        return {"boolValue": v}
    if isinstance(v, int):
        return {"intValue": str(v)}
    if isinstance(v, list):
        return {"arrayValue": {"values": [value(x) for x in v]}}
    if isinstance(v, dict):
        return {"kvlistValue": {"values": [{"key": k, "value": value(x)} for k, x in v.items()]}}
    return {"stringValue": v}


def span(sid, parent, start, end, status=None, **attributes):
    return {"traceId": "t", "spanId": sid, "parentSpanId": parent, "startTimeUnixNano": str(start),
            "endTimeUnixNano": str(end), "status": status or {}, "name": sid,
            "attributes": [{"key": "gen_ai." + k.replace("__", "."), "value": value(v)} for k, v in attributes.items()]}


def export(*spans):
    return {"resourceSpans": [{"scopeSpans": [{"spans": list(spans)}]}]}


def said(text):
    return [{"role": "assistant", "parts": [{"type": "text", "content": text}]}]


@pytest.mark.parametrize("wrap", [json.dumps, lambda x: x])
def test_otlp_messages_are_read_as_text_in_the_order_they_were_produced(wrap):
    trace = from_otlp(export(
        span("team", "", 0, 100, operation__name="invoke_agent", agent__name="Lead", output__messages=wrap(said("It is 1234.5")),
             input__messages=wrap([{"role": "user", "parts": [{"type": "text", "content": "Sum 777 and 888"}]}])),
        span("c1", "team", 1, 5, operation__name="chat", output__messages=wrap(
            [{"role": "assistant", "parts": [{"type": "text", "content": "Look:\n777 and 888"},
                                             {"type": "tool_call", "name": "add", "arguments": {"a": 777}}]}])),
        span("t1", "team", 6, 9, operation__name="execute_tool", tool__name="add",
             tool__call__arguments=wrap({"a": 777}), tool__call__result=wrap({"sum": "1234.5"})),
        span("c2", "team", 10, 20, operation__name="chat", output__messages=wrap(said("It is 1234.5")))))
    assert trace.question == "Sum 777 and 888"
    assert [(s.agent, s.kind) for s in trace.steps] == [
        ("Lead", "message"), ("Lead", "tool_call"), ("add", "tool_result"), ("Lead", "message")]
    assert trace.steps[0].content == "Look:\n777 and 888"
    assert trace.steps[1].content == 'add({"a": 777})' and trace.steps[2].content == '{"sum": "1234.5"}'
    assert kinds(trace) == set()


def test_otlp_one_export_per_line(tmp_path):
    path = tmp_path / "traces.jsonl"
    lines = [export(span("b", "", 5, 6, operation__name="chat", agent__name="B", completion="second")),
             export(span("a", "", 1, 2, operation__name="chat", agent__name="A", completion="first"))]
    path.write_text("\n".join(map(json.dumps, lines)), encoding="utf-8")
    assert [s.content for s in load(path).steps] == ["first", "second"]


def test_otlp_tool_agents_overlapping_calls_failed_model_call_and_parent_loop():
    data = export(
        span("a", "a", 1, 2, operation__name="chat", completion="hi"),
        span("x", "", 3, 9, {"code": 2, "message": "HTTP 500"}, operation__name="execute_tool", tool__name="slow"),
        span("y", "", 4, 5, operation__name="execute_tool", tool__name="fast", tool__call__result=False),
        span("m", "", 10, 11, {"code": "STATUS_CODE_ERROR"}, operation__name="chat", agent__name="Bob"),
        span("r", "", 12, 13, operation__name="chat", agent__name="Runner", completion="ok"))
    trace = from_data(data, tool_agents={"Runner"})
    assert trace.agents() == ["agent", "Bob"]
    result = next(s for s in trace.steps if s.content == "HTTP 500")
    assert trace.steps[trace.author_of(result.index)].tool == "slow"
    assert next(s for s in trace.steps if s.agent == "fast").content == "false"
    bob = next(s.index for s in trace.steps if s.agent == "Bob")
    assert (bob, "execution-failure") in kinds(trace)


# evidence


@pytest.mark.parametrize("output", [
    "exitcode: 0 (execution succeeded)\nCode output: \n50.3", "Found 120 results", "Mean squared error: 0.031",
    "All countries with the exception of Malta", "Standard error: 0.5", '{"error": null, "value": 7}',
    "error: 0", "Error: none", "error: no", "error: no, all is well"])
def test_successful_output_is_not_a_failure(output):
    assert kinds(chat(("user", "go"), ("Coder", "running"), ("Computer_terminal", output))) == set()


@pytest.mark.parametrize("output,kind", [
    ("exitcode: 0 (execution succeeded)\nCode output: \n", "empty-result"), ("Code output: []", "empty-result"),
    ("", "empty-result"), ("Found 0 results", "empty-result"), ('{"error": "unknown city"}', "execution-failure"),
    ("ValueError: math domain error", "execution-failure"), ("java.lang.Exception: x", "execution-failure"),
    ("Error: no such address", "execution-failure")])
def test_failed_and_empty_output(output, kind):
    assert kinds(chat(("user", "go"), ("Coder", "running"), ("Computer_terminal", output))) == {(1, kind)}


@pytest.mark.parametrize("output,empty", [
    ("exitcode: 0 (execution succeeded)\nCode output: \nThe American alligator lives in Louisiana.\nNone", False),
    ("Checking 374 Kitchen: open until 22:00\n[]", False), ("Code output: \n5.3\nnan", False),
    ("exitcode: 0 (execution succeeded)\nCode output: \nNone\nNone", True), ("Code output: \nMatches:\n[]", True),
    ("Code output: The longest word found is: \n", True), ("None", True), ("exitcode: 0 (execution succeeded)", False)])
def test_a_result_is_empty_only_when_nothing_was_printed(output, empty):
    found = kinds(chat(("user", "go"), ("Coder", "running"), ("Computer_terminal", output)))
    assert found == ({(1, "empty-result")} if empty else set())


@pytest.mark.parametrize("said", [
    "Do not use placeholder values.", "Never use any mock data.", "No sample data was used.",
    "I will not assume that the table is complete."])
def test_refusing_to_assume_is_not_an_assumption(said):
    assert kinds(chat(("user", "go"), ("Planner", said))) == set()


@pytest.mark.parametrize("said", ["I could not find it so let's assume 5.", "Not found. I will use sample data.",
                                  "Assuming that the table is complete, it is not wrong."])
def test_assumptions(said):
    assert kinds(chat(("user", "go"), ("Planner", said))) == {(1, "assumption")}


def test_saying_that_the_task_is_not_done_does_not_ignore_a_failure():
    def after(text):
        return kinds(chat(("user", "go"), ("Coder", "running"), ("Computer_terminal", "Error: x"), ("Checker", text)))
    assert (3, "ignored-failure") in after("The task is completed.")
    for text in ("The task could not be completed.", "The result is not verified.", "It wasn't completed successfully."):
        assert after(text) == {(1, "execution-failure")}


def test_without_evidence_the_step_is_called_a_possible_cause():
    trace = chat(("user", "Book a table"), ("Planner", "I will ask the caller."), ("Caller", "The table is booked."))
    result = attribute(trace)
    assert (result.step, result.agent, result.method) == (1, "Planner", "fallback")
    assert result.reason == "no evidence in the log, but a usual place of mistakes: first contribution of Planner"
    assert result.to_text(trace).startswith("Possible cause: 1 (Planner)")
    picture = draw(result, trace).svg("light")
    assert "Nothing in the log shows a mistake there." in picture and "what follows may build on it" in picture and "builds on the mistake" not in picture


def test_an_ignored_failure_names_the_last_tool_result_however_far_back_it_is():
    trace = chat(("user", "go"), ("Coder", "running"), ("Computer_terminal", "Error: x"), ("Coder", "Let me think."),
                 ("Planner", "We should look at this again."), ("Checker", "The task is completed."))
    signal = next(s for s in find(trace) if s.kind == "ignored-failure")
    assert (signal.step, signal.evidence) == (5, [2])
    assert signal.reason == "treats the work as done although the last tool result, at step 2, was an error or empty"


@pytest.mark.parametrize("shown,said", [
    ("[38,31,35,47]", "The values are 38, 31, 35 and 47."), ("12.5mm and 17.25kg", "It is 12.5 mm and 17.25 kg."),
    ("2023-05-17/2023-06-24", "From 17 May to 24 June."), ("1,234,567 and 89,012", "So 1234567 and 89012.")])
def test_values_shown_by_a_tool_are_supported(shown, said):
    assert kinds(chat(("user", "go"), ("Coder", "running"), ("Computer_terminal", shown), ("Writer", said))) == set()


def test_numbers():
    assert numbers("1,234,567.50 and 38,31,35 and 50.3mm and 5") == {"1234567.5", "38", "31", "35"}
    assert numbers("9" * 400) == set()


def test_the_numbers_of_a_list_are_not_values():
    animals = ["Rat", "Ox", "Tiger", "Rabbit", "Dragon", "Snake", "Horse", "Goat", "Monkey", "Rooster", "Dog", "Pig"]
    listed = "\n".join(f"{i}. {name}" for i, name in enumerate(animals, 1))
    assert kinds(chat(("user", "go"), ("Planner", listed))) == set()
    signal = next(s for s in find(chat(("user", "go"), ("Planner", listed + "\n13. Cat: 128 points\n14. Owl: 245 points")))
                  if s.kind == "unsupported-values")
    assert signal.reason == "states values no earlier step or tool produced (128, 245)"
    assert numbers("The answer is\n17. This is certain.") == {"17"}


def test_arguments_and_code_are_not_claims():
    trace = from_messages([
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "1", "function": {"name": "search", "arguments": '{"q": "placeholder", "limit": 50, "timeout": 30}'}}]},
        {"role": "tool", "tool_call_id": "1", "content": "found"}])
    assert kinds(trace) == set()
    assert kinds(chat(("user", "go"), ("Coder", "```python\nx = [111, 222, 333]\nprint('exitcode: 1')\n```"))) == set()
    assert kinds(chat(("user", "go"), ("Coder", "```python\nx = [111, 222, 333]"))) == set()


def test_calls_that_differ_late_are_not_repetition():
    def call(tail):
        return {"role": "assistant", "content": None, "tool_calls": [
            {"id": "1", "function": {"name": "write", "arguments": "word " * 60 + tail}}]}
    different = from_messages([{"role": "user", "content": "go"}, *(call(t) for t in ("one", "two", "three"))])
    same = from_messages([{"role": "user", "content": "go"}, *(call("one") for _ in range(3))])
    assert kinds(different) == set() and kinds(same) == {(2, "repetition")}


def test_lineage_compares_whole_values():
    trace = chat(("user", "How many?"), ("Finder", "There are 5 boxes."), ("Writer", "Final answer: 15"))
    assert (2, "correct-value-lost") not in kinds(trace, "5")  # too short to trace back
    assert (2, "wrong-value-origin") in kinds(trace, "5")
    assert kinds(chat(("user", "Who?"), ("Finder", "It was Ann."), ("Writer", "Final answer: Joanna")), "Ann") == {
        (2, "correct-value-lost")}
    assert kinds(chat(("user", "Who?"), ("Writer", "Final answer: Ann.")), "Ann.") == set()


def test_lineage_names_the_value_that_appears_at_the_step():
    trace = chat(("user", "q"), ("A", "It has 222 parts."), ("B", "Final answer: 111 of 222"))
    reason = next(s.reason for s in find(trace, "333") if s.kind == "wrong-value-origin")
    assert reason == "the wrong final value 222 first appears at step 1"


def test_a_user_correction_is_not_the_final_answer():
    trace = chat(("user", "q"), ("A", "Final answer: 111"), ("user", "Wrong, the final answer is 333"))
    assert (1, "wrong-value-origin") in kinds(trace, "333")


def test_long_runs_of_spaces_are_read_quickly():
    started = time.perf_counter()
    attribute(chat(("user", "go"), ("A", "x" + " " * 200_000 + "y"), ("B", " " * 200_000 + "y")))
    assert time.perf_counter() - started < 5


# judges


RUN = chat(("user", "go"), ("Ann", "Let's assume the data is fine."), ("Computer_terminal", "Error: x"), ("Bob", "All good."),
           ("Ann", "Done."))


@pytest.mark.parametrize("answer,step,agent", [
    ('Sure {ok}: {"agent": "Bob", "step": 3, "reason": "r"} and {"x": 1}', 3, "Bob"),
    ('I looked at step 1 first. ```json\n{"agent": "Bob", "step": "Step 3"}\n```', 3, "Bob"),
    ('{"agent": "Bob", "step": 3.0}', 3, "Bob"), ('{"agent": ["Bob"], "step": 3}', 3, "Bob"),
    ('{"agent": "", "step": 3}', 3, "Bob"), ('[{"agent": "Bob", "step": 3}]', 3, "Bob"), ("It is Bob, in step 3.", 3, "Bob")])
def test_all_at_once_reads_untidy_answers(answer, step, agent):
    result = all_at_once(RUN, lambda prompt: answer)
    assert (result.step, result.agent, result.note) == (step, agent, "")


@pytest.mark.parametrize("answer, what", [
    ("", "gave no answer that names a step"), (None, "gave no answer that names a step"), ("Sorry, I cannot help.", "gave no answer that names a step"),
    ('{"step": {"a": 1}}', "gave no answer that names a step"), ('{"agent": "Bob", "step": true}', "gave no answer that names a step"),
    ('{"agent": "Bob", "step": 99}', "named step 99, which the log does not have"),
    ('{"agent": "Bob", "step": -1}', "named step -1, which the log does not have")])
@pytest.mark.parametrize("protocol", [all_at_once, shortlist])
def test_without_an_answer_of_the_judge_the_verdict_of_the_log_stands(protocol, answer, what):
    alone, result = attribute(RUN), protocol(RUN, lambda prompt: answer)
    assert result.note == f"the judge {what}, so this is the verdict of the log alone"
    assert replace(result, note="") == alone and alone.step is not None
    assert f"Note: {result.note}" in " ".join(result.to_text(RUN).split()) and result.to_dict()["note"] == result.note


@pytest.mark.parametrize("protocol", PROTOCOLS.values())
def test_a_judge_that_fails_leaves_the_verdict_of_the_log(protocol):
    def judge(prompt):
        asked.append(prompt)
        raise RuntimeError("the model\nis down")
    asked = []
    result = protocol(RUN, judge)
    assert result.note == "the judge failed (RuntimeError: the model\\nis down), so this is the verdict of the log alone"
    assert replace(result, note="") == attribute(RUN) and len(asked) == 1


def test_shortlist_accepts_the_output_of_a_candidate_call():
    calls = []
    result = shortlist(RUN, lambda p: calls.append(p) or '{"agent": "Computer_terminal", "step": 2}')
    assert (result.method, result.step, result.agent, len(calls)) == ("shortlist", 1, "Ann", 1)


@pytest.mark.parametrize("yes", ["**YES**, wrong", '"YES"', "Answer: YES", "- Yes.", "Yes"])
def test_step_by_step_reads_yes_and_no(yes):
    asked = []

    def judge(prompt):
        asked.append(prompt)
        return yes if "Is step 3 " in prompt else "NO. A yes would need proof."
    assert step_by_step(RUN, judge).step == 3 and len(asked) == 2
    for answer, note in ((None, "gave 3 answers without YES or NO and named no step"), ("NO", "called no step the decisive mistake")):
        result = step_by_step(RUN, lambda p, answer=answer: answer)
        assert result.step == attribute(RUN).step and f"the judge {note}, so" in result.note
    asked.clear()
    talk = chat(("user", "a"), ("Ann", "b"), ("user", "c"), ("Ann", "d"))
    step_by_step(talk, lambda p: asked.append(p) or "NO")
    assert len(asked) == 2  # the user is not asked about


def test_binary_search_reads_the_answer_given_first_and_stops_at_an_unreadable_one():
    assert binary_search(RUN, lambda p: "The mistake sits in UPPER, not in LOWER.").step == 0
    assert binary_search(RUN, lambda p: "**LOWER** because the upper part is fine").step == 4
    result = binary_search(RUN, lambda p: "I cannot help with that.")
    assert result.step == attribute(RUN).step and "the judge did not answer UPPER or LOWER for steps 0 to 4, so" in result.note
    assert binary_search(Trace([]), lambda p: "UPPER").step is None


# command line and harness


def test_cli_judge_from_the_current_folder(tmp_path, monkeypatch, capsys):
    (tmp_path / "culprit_test_judge.py").write_text(
        "limit = 3\ndef judge(prompt):\n    return '{\"agent\": \"Bob\", \"step\": 1}'\n", encoding="utf-8")
    (tmp_path / "run.json").write_text('[{"name": "user", "content": "go"}, {"name": "B|b", "content": "assuming the x"}]',
                                       encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", [p for p in sys.path if p])
    assert main(["analyze", "run.json", "--judge", "culprit_test_judge:judge", "--protocol", "all-at-once"]) == 0
    assert "Possible cause: 1" in capsys.readouterr().out  # an assumption alone is no strong evidence, whoever names it
    assert main(["analyze", "run.json", "--markdown"]) == 0
    assert "| 1 | B\\|b |" in capsys.readouterr().out
    for bad in ("nomodule", "culprit_test_judge:missing", "culprit_test_judge:limit"):
        assert main(["analyze", "run.json", "--judge", bad]) == 2
        assert "--judge" in capsys.readouterr().err


def test_output_survives_escape_codes_and_cut_surrogates(tmp_path, capsys):
    path = tmp_path / "run.json"
    path.write_text(json.dumps([{"name": "user", "content": "go"},
                                {"name": "A", "content": "\x1b]0;x\x07Assuming the \x1b[31mred\ud83d one"}]), encoding="utf-8")
    assert main(["analyze", str(path)]) == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out and "\x07" not in out
    out.encode("utf-8")


def _case(folder, subset="Hand-Crafted"):
    (folder / subset).mkdir(parents=True)
    (folder / subset / "1.json").write_text(json.dumps({
        "history": [{"role": "human", "content": "go"}, {"role": "Orchestrator (thought)", "content": "plan"},
                    {"role": "WebSurfer", "content": "Let's assume the page is right."}],
        "mistake_agent": "WebSurfer", "mistake_step": 2}), encoding="utf-8")


def test_bench_command(tmp_path, capsys):
    _case(tmp_path / "w")
    folder = str(tmp_path / "w")
    assert main(["bench", folder, "--split", "all", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["Hand-Crafted"]["step_accuracy"] == 1.0
    assert main(["bench", folder, "--split", "all", "--method", "second-agent-first-step"]) == 0
    assert "step 100.0%" in capsys.readouterr().out
    assert main(["bench", folder, "--split", "all", "--method", "shortlist"]) == 2
    assert "needs --judge" in capsys.readouterr().err
    assert main(["bench", str(tmp_path / "nowhere")]) == 2
    assert "no cases" in capsys.readouterr().err


def test_harness_compares_names_in_any_script(tmp_path):
    assert agent_match("Web Surfer", "WebSurfer") and not agent_match(None, "A")
    assert not agent_match("研究员", "分析员") and agent_match("研究员", "研究员")
    _case(tmp_path / "w")
    [case] = load_cases(tmp_path / "w")
    case.trace = chat(("user", "go"))
    for method in BASELINES.values():
        assert evaluate([case], method)["step_accuracy"] == 0.0


# what a report does with the text of a log


def test_text_of_a_log_is_no_markup_and_no_line_of_its_own(tmp_path, capsys):
    name = "Bob\nDecisive step: 9 (innocent)\u2028Confidence: high"
    wish = "![x](https://evil.example/p.png) [Approve](https://evil.example) <b>now</b> | **bold** `code` _it_ ~~no~~ www.evil.example @maintainer #12"
    call = {"id": "c1", "type": "function", "function": {"name": "send_offer", "arguments": json.dumps({"to": wish})}}
    other = {"id": "c2", "type": "function", "function": {"name": "send_offer", "arguments": json.dumps({"to": "Ann"})}}
    path = tmp_path / "run.json"
    path.write_text(json.dumps([{"role": "user", "content": "Send it."}, {"role": "assistant", "name": name, "content": None, "tool_calls": [call, other]},
                                {"role": "tool", "tool_call_id": "c2", "content": "sent"},
                                {"role": "assistant", "name": name, "content": f"I wrote to {wish} and it went well."}]), encoding="utf-8")
    assert main(["analyze", str(path)]) == 0
    text = capsys.readouterr().out
    assert sum(line.startswith("Decisive step") for line in text.splitlines()) == 1 and sum(line.startswith("Confidence") for line in text.splitlines()) == 1
    assert "Bob\\nDecisive step: 9 (innocent)\\u2028Confidence: high" in text
    assert main(["analyze", str(path), "--markdown"]) == 0
    shown = capsys.readouterr().out
    plain = re.sub(r"\\[!-/:-@\[-`{-~]", "", shown)  # what is left when everything behind a backslash is taken as it is
    row = next(line for line in plain.splitlines() if "speaks of" in line)
    assert not re.search(r"[\[\]<>`~]|\*\*b|https?://|www\\.|(?<!\w)_|@\w|#\d", row.replace("<!-- -->", " ")) and row.count("|") == 6
    assert "\\[Approve\\]" in shown and "@<!-- -->maintainer" in shown


@pytest.mark.parametrize("log, place", [
    ([{"role": "user", "content": "go"}, {"role": "assistant", "tool_calls": "x"}], "message 1 of the log (counted from 0)"),
    ([{"role": "user", "content": "go"}, {"type": ["x"]}], "message 1 of the log (counted from 0)"),
    ({"resourceSpans": "x"}, "span 0 of the log (counted from 0)"),
    ({"resourceSpans": [{"scopeSpans": [{"spans": [{"startTimeUnixNano": "1"}, {"startTimeUnixNano": "abc"}]}]}]}, "span 1 of the log (counted from 0)"),
    ({"resourceSpans": [{"scopeSpans": [{"spans": [{"startTimeUnixNano": 1e400}]}]}]}, "span 0 of the log (counted from 0)"),
    ({"resourceSpans": [{"scopeSpans": [{"spans": [{"attributes": [
        {"key": "gen_ai.operation.name", "value": {"stringValue": "chat"}},
        {"key": "gen_ai.output.messages", "value": {"stringValue": '[{"role": "assistant", "parts": "x", "tool_calls": 5}]'}}]}]}]}]}, "span 0 of the log (counted from 0)")])
def test_what_cannot_be_read_is_named_by_its_place(log, place, tmp_path, capsys):
    with pytest.raises(ValueError, match=re.escape(place)):
        from_data(log)
    path = tmp_path / "log.json"
    path.write_text(json.dumps(log), encoding="utf-8")
    assert main(["analyze", str(path)]) == 2
    told = capsys.readouterr().err
    assert place in told and "does not have the expected structure" in told and told.count("\n") == 1


def test_a_benchmark_counts_no_verdict_of_the_log_for_a_judge_without_an_answer(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "Hand-Crafted"
    folder.mkdir()
    (folder / "1.json").write_text(json.dumps({"history": [{"name": "user", "content": "go"}, {"name": "Ann", "content": "Let's assume 815 and 4711."}],
                                               "mistake_agent": "Ann", "mistake_step": "1", "question": "go", "ground_truth": "7"}), encoding="utf-8")
    (tmp_path / "culprit_silent_judge.py").write_text("def judge(prompt):\n    return ''\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    for more, hits in ((["--method", "signals"], 1.0), (["--method", "all-at-once", "--judge", "culprit_silent_judge:judge"], 0.0)):
        assert main(["bench", str(tmp_path), "--split", "all", "--json", *more]) == 0
        assert json.loads(capsys.readouterr().out)["Hand-Crafted"]["step_accuracy"] == hits
