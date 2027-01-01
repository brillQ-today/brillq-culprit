"""Requested calls, their executions, and calls that never ran: the same run gives the same steps in every log format."""

from __future__ import annotations

import json

import pytest

from brillq_culprit import from_data, from_messages, from_otlp, load
from brillq_culprit.cli import main
from brillq_culprit.trace import OUTSIDE

ROME, PARIS = ("c1", "get_weather", {"city": "Rome"}), ("c2", "get_weather", {"city": "Paris"})
TWO_CITIES = [("user", "Weather in Rome and Paris?"), ("ask", "", [ROME, PARIS]), ("result", ROME, "21 C", False),
              ("say", "Rome has 21 C, Paris has 21 C.")]
SWAPPED = [("user", "Weather in Rome and Paris?"), ("ask", "I look both up.", [ROME, PARIS]), ("result", PARIS, "19 C", False),
           ("result", ROME, "21 C", False), ("say", "Rome has 21 C, Paris has 19 C.")]
AGAIN = ("c9", "get_weather", {"city": "Rome"})
RETRY = [("user", "Weather in Rome?"), ("ask", "", [ROME]), ("result", ROME, "Error: timed out", True), ("ask", "Once more.", [AGAIN]),
         ("result", AGAIN, "21 C", False), ("say", "Rome has 21 C.")]


# one run, written down in the formats of providers and frameworks


def openai(run):
    for what, text, *more in run:
        if what == "user":
            yield {"role": "user", "content": text}
        elif what == "say":
            yield {"role": "assistant", "content": text}
        elif what == "ask":
            yield {"role": "assistant", "content": text or None, "tool_calls": [
                {"id": i, "type": "function", "function": {"name": name, "arguments": json.dumps(given)}} for i, name, given in more[0]]}
        else:
            yield {"role": "tool", "tool_call_id": text[0], "content": more[0]}


def responses(run):
    for what, text, *more in run:
        if what in ("user", "say") or (what == "ask" and text):
            kind, role = ("input_text", "user") if what == "user" else ("output_text", "assistant")
            yield {"type": "message", "role": role, "content": [{"type": kind, "text": text}]}
        if what == "ask":
            for i, name, given in more[0]:
                yield {"type": "function_call", "id": f"fc_{i}", "call_id": i, "name": name, "arguments": json.dumps(given)}
        elif what == "result":
            yield {"type": "function_call_output", "call_id": text[0], "output": more[0]}


def anthropic(run):
    for what, text, *more in run:
        if what == "ask":
            yield {"role": "assistant", "content": [{"type": "text", "text": text}] * bool(text) + [
                {"type": "tool_use", "id": i, "name": name, "input": given} for i, name, given in more[0]]}
        elif what == "result":
            yield {"role": "user", "content": [{"type": "tool_result", "tool_use_id": text[0], "content": [{"type": "text", "text": more[0]}], "is_error": more[1]}]}
        else:
            yield {"role": "user" if what == "user" else "assistant", "content": text}


def langchain(run):
    for what, text, *more in run:
        if what == "ask":  # with a model of Anthropic the calls stand in the content as well
            yield {"type": "ai", "content": [{"type": "text", "text": text}] * bool(text) + [{"type": "tool_use", "id": i, "name": name, "input": given} for i, name, given in more[0]],
                   "tool_calls": [{"id": i, "name": name, "args": given, "type": "tool_call"} for i, name, given in more[0]]}
        elif what == "result":
            yield {"type": "tool", "content": more[0], "tool_call_id": text[0], "id": "run-1", "name": text[1], "status": "error" if more[1] else "success"}
        else:
            yield {"type": "human" if what == "user" else "ai", "content": text, "name": None}


def langchain_saved(run):
    return ({"type": m["type"], "data": {k: v for k, v in m.items() if k != "type"}} for m in langchain(run))


def langchain_dumped(run):
    names = {"human": "HumanMessage", "ai": "AIMessage", "tool": "ToolMessage"}
    for m in langchain(run):
        more = {"additional_kwargs": {"tool_calls": [{"id": c["id"], "function": {"name": c["name"], "arguments": json.dumps(c["args"])}}
                                                    for c in m.pop("tool_calls", [])]}}
        content = m.pop("content")
        text = content if isinstance(content, str) else "".join(b["text"] for b in content if b["type"] == "text")
        yield {"lc": 1, "type": "constructor", "id": ["langchain", "schema", "messages", names[m["type"]]], "kwargs": {**m, "content": text, **more}}


def gemini(run):  # no ids: the order tells which result belongs to which call
    for what, text, *more in run:
        if what == "ask":
            yield {"role": "model", "parts": [{"text": "Hm.", "thought": True}] + [{"text": text}] * bool(text)
                   + [{"functionCall": {"name": name, "args": given}} for _, name, given in more[0]]}
        elif what == "result":
            yield {"role": "user", "parts": [{"functionResponse": {"name": text[1], "response": {"result": more[0]}}}]}
        else:
            yield {"role": "user" if what == "user" else "model", "parts": [text]}


def pydantic_ai(run):
    for what, text, *more in run:
        if what == "user":
            yield {"kind": "request", "parts": [{"part_kind": "system-prompt", "content": "Be brief."}, {"part_kind": "user-prompt", "content": text}]}
        elif what == "result":
            yield {"kind": "request", "parts": [{"part_kind": "retry-prompt" if more[1] else "tool-return", "tool_name": text[1], "content": more[0], "tool_call_id": text[0]}]}
        else:
            yield {"kind": "response", "parts": [{"part_kind": "text", "content": text}] * bool(text) + [
                {"part_kind": "tool-call", "tool_name": name, "args": given, "tool_call_id": i} for i, name, given in (more[0] if more else [])]}


def autogen(run):
    for what, text, *more in run:
        if what == "ask":
            if text:
                yield {"source": "assistant", "type": "TextMessage", "content": text}
            yield {"source": "assistant", "type": "ToolCallRequestEvent", "content": [{"id": i, "name": name, "arguments": json.dumps(given)} for i, name, given in more[0]]}
        elif what == "result":
            yield {"source": "assistant", "type": "ToolCallExecutionEvent", "content": [{"call_id": text[0], "name": text[1], "content": more[0], "is_error": more[1]}]}
        else:
            yield {"source": "user" if what == "user" else "assistant", "type": "TextMessage", "content": text}


def value(v):
    return {"intValue": str(v)} if isinstance(v, int) else {"stringValue": v if isinstance(v, str) else json.dumps(v)}


def span(sid, start, end, operation, parent=None, trace="t1", failed=False, **attributes):
    return {"traceId": trace, "spanId": sid, "parentSpanId": parent, "name": operation, "startTimeUnixNano": str(start), "endTimeUnixNano": str(end),
            "status": {"code": 2} if failed else {}, "attributes": [{"key": "gen_ai.operation.name", "value": value(operation)}] + [
                {"key": "gen_ai." + k.replace("__", "."), "value": value(v)} for k, v in attributes.items()]}


def export(*spans):
    return {"resourceSpans": [{"scopeSpans": [{"spans": list(spans)}]}]}


def asks(*calls, text=""):
    return [{"role": "assistant", "parts": [{"type": "text", "content": text}] * bool(text) + [
        {"type": "tool_call", "id": i, "name": name, "arguments": given} for i, name, given in calls]}]


def answers(call, text):
    return {"role": "tool", "parts": [{"type": "tool_call_response", "id": call[0], "response": text}]}


def asked(text):
    return [{"role": "user", "parts": [{"type": "text", "content": text}]}]


def executes(sid, start, end, call, result, **more):
    return span(sid, start, end, "execute_tool", tool__name=call[1], tool__call__id=call[0], tool__call__arguments=call[2], tool__call__result=result, **more)


def spans(run, tools=True):
    """Model calls that repeat the whole history, as instrumentations record them, and the tools between them."""
    history, out, now = [], [], 0
    for what, text, *more in run:
        now += 10
        if what == "user":
            history += asked(text)
        elif what == "result":
            if tools:
                out.append(executes(f"s{now}", now, now + 5, text, more[0], failed=more[1]))
            history.append(answers(text, more[0]))
        else:
            said = asks(*(more[0] if more else []), text=text)
            out.append(span(f"s{now}", now, now + 5, "chat", input__messages=list(history), output__messages=said))
            history += said
    return export(*out)


def read(log):
    trace = from_data(log if isinstance(log, dict) else list(log))
    return [(s.kind, s.content, trace.steps[s.meta["call"]].content if "call" in s.meta else None, s.never_ran)
            for s in trace.steps if s.agent not in OUTSIDE]


FORMATS = [openai, responses, anthropic, langchain, langchain_saved, langchain_dumped, gemini, pydantic_ai, autogen, spans,
           lambda run: spans(run, tools=False)]
NAMES = [*(f.__name__ for f in FORMATS[:-1]), "spans_without_tools"]


def call(city):
    return f'get_weather({{"city": "{city}"}})'


@pytest.mark.parametrize("write", FORMATS, ids=NAMES)
def test_a_requested_call_that_never_ran_stays_in_the_trace(write):
    steps = read(write(TWO_CITIES))
    result = '{"result": "21 C"}' if write is gemini else "21 C"
    assert steps == [("tool_call", call("Rome"), None, False), ("tool_call", call("Paris"), None, True),
                     ("tool_result", result, call("Rome"), False), ("message", "Rome has 21 C, Paris has 21 C.", None, False)]


@pytest.mark.parametrize("write", FORMATS, ids=NAMES)
def test_results_in_another_order_find_their_own_call(write):
    if write is gemini:
        pytest.skip("without ids the order is all there is")
    found = {(text, asked_for) for kind, text, asked_for, _ in read(write(SWAPPED)) if kind == "tool_result"}
    assert found == {("19 C", call("Paris")), ("21 C", call("Rome"))}


@pytest.mark.parametrize("write", FORMATS, ids=NAMES)
def test_a_retry_is_a_call_of_its_own(write):
    trace = from_data(write(RETRY) if write in FORMATS[-2:] else list(write(RETRY)))
    calls = [s.index for s in trace.steps if s.kind == "tool_call"]
    results = [(s.meta["call"], "timed out" in s.content) for s in trace.steps if s.is_tool]
    assert results == [(calls[0], True), (calls[1], False)] and not any(s.never_ran for s in trace.steps)


# chat messages


def test_an_id_that_is_used_again_means_the_latest_call():
    def ask(city):
        return {"role": "assistant", "tool_calls": [{"id": "call_0", "function": {"name": "get_weather", "arguments": f'{{"city": "{city}"}}'}}]}
    steps = read([ask("Rome"), {"role": "tool", "tool_call_id": "call_0", "content": "21 C"}, ask("Paris"), ask("Oslo"),
                  {"role": "tool", "tool_call_id": "call_0", "content": "3 C"}])
    assert [(text, never) for kind, text, _, never in steps if kind == "tool_call"] == [(call("Rome"), False), (call("Paris"), True), (call("Oslo"), False)]
    assert [asked_for for kind, _, asked_for, _ in steps if kind == "tool_result"] == [call("Rome"), call("Oslo")]


def test_without_ids_the_tool_and_then_the_order_decide():
    def ask(*calls):
        return {"role": "assistant", "tool_calls": [{"function": {"name": name, "arguments": f'{{"city": "{city}"}}'}} for name, city in calls]}
    steps = read([ask(("get_weather", "Rome"), ("get_weather", "Paris"), ("get_time", "Rome")), {"role": "tool", "name": "get_time", "content": "12:00"},
                  {"role": "tool", "name": "get_weather", "content": "21 C"}, {"role": "assistant", "content": "done"}])
    assert [(text, asked_for) for kind, text, asked_for, _ in steps if kind == "tool_result"] == [("12:00", 'get_time({"city": "Rome"})'), ("21 C", call("Rome"))]
    assert [text for _, text, _, never in steps if never] == [call("Paris")]


def test_hundreds_of_calls_without_ids_find_their_own_results():
    run = [{"role": "user", "content": "go"}, {"role": "assistant", "tool_calls": [{"function": {"name": "get_order", "arguments": {"order": n}}} for n in range(500)]}]
    trace = from_messages([*run, *({"role": "tool", "name": "get_order", "content": f"order {n}"} for n in range(450))])
    assert [s.meta["call"] for s in trace.steps if s.kind == "tool_result"] == [*range(1, 451)] and [s.index for s in trace.steps if s.never_ran] == [*range(451, 501)]
    calls = [("", "get_order", {"order": n}) for n in range(500)]
    steps = read(export(span("a", 1, 2, "chat", output__messages=asks(*calls)), *(executes(f"t{n}", 3 + n, 9 + n, call, f"order {n}") for n, call in enumerate(calls) if n != 7)))
    assert [text for _, text, _, never in steps if never] == ['get_order({"order": 7})']
    assert {(text, asked_for) for kind, text, asked_for, _ in steps if kind == "tool_result"} == {(f"order {n}", f'get_order({{"order": {n}}})') for n in range(500) if n != 7}


def test_arguments_that_are_nested_too_deep_are_compared_as_text():
    deep = "[" * 200_000 + "]" * 200_000
    steps = read(export(span("a", 1, 2, "chat", output__messages=asks(("", "f", deep), ("", "f", "[1]"))), executes("b", 3, 4, ("", "f", "[2]"), "two"), executes("c", 5, 6, ("", "f", deep), "deep")))
    assert [(text[:4], never) for kind, text, _, never in steps if kind == "tool_call"] == [("f([[", False), ("f([1", True), ("f([2", False)]


def test_a_call_without_arguments_has_no_first_claim_on_a_result():
    asked = [{"function": {"name": "get_weather", "arguments": '{"city": "Rome"}'}}, {"function": {"name": "get_time", "arguments": ""}}]
    steps = read([{"role": "assistant", "tool_calls": asked}, {"role": "tool", "content": "21 C"}, {"role": "tool", "content": "12:00"}])
    assert [(text, asked_for) for kind, text, asked_for, _ in steps if kind == "tool_result"] == [("21 C", call("Rome")), ("12:00", "get_time()")]


def test_a_result_that_nobody_asked_for_answers_no_call():
    lost = {"role": "tool", "tool_call_id": "other", "name": "get_weather", "content": "21 C"}
    ask = {"role": "assistant", "tool_calls": [{"id": "c1", "function": {"name": "get_weather", "arguments": "{}"}}, {"id": "c2", "function": {"name": "get_time", "arguments": "{}"}}]}
    trace = from_messages([ask, lost, {"role": "tool", "tool_call_id": "c3", "name": "get_rain", "content": "none"}, {"role": "assistant", "content": "ok"}])
    assert "call" not in trace.steps[2].meta and "call" not in trace.steps[3].meta
    # its id may have been rewritten on the way: then nobody can say that the call never ran
    trace = from_messages([ask, lost, {"role": "tool", "tool_call_id": "c2", "content": "12:00"}])
    assert [s.never_ran for s in trace.steps] == [False, False, False, False]


def test_a_log_without_any_result_says_nothing_about_the_calls():
    ask = {"role": "assistant", "tool_calls": [{"id": "c1", "function": {"name": "look", "arguments": "{}"}}]}
    assert not any(s.never_ran for s in from_messages([ask, ask, {"role": "assistant", "content": "done"}]).steps)
    assert [s.never_ran for s in from_messages([ask, {"role": "assistant", "content": "done"}]).steps] == [True, False]


def test_two_runs_in_one_list_may_use_the_same_ids():
    def ask(run, city):
        return {"trace_id": run, "role": "assistant", "tool_calls": [{"id": "c1", "function": {"name": "get_weather", "arguments": f'{{"city": "{city}"}}'}}]}
    def result(run, text):
        return {"trace_id": run, "role": "tool", "tool_call_id": "c1", "content": text}
    steps = read([ask("a", "Rome"), ask("b", "Paris"), result("a", "21 C"), result("b", "19 C")])
    assert [(text, asked_for) for kind, text, asked_for, _ in steps if kind == "tool_result"] == [("21 C", call("Rome")), ("19 C", call("Paris"))]


def test_calls_that_the_provider_runs_itself_and_results_without_text():
    hit = {"type": "web_search_result", "title": "Rain in Gdansk", "url": "https://example.org"}
    trace = from_messages([{"role": "assistant", "content": [
        {"type": "text", "text": "I search."}, {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "rain"}},
        {"type": "web_search_tool_result", "tool_use_id": "s1", "content": [hit]}, {"type": "text", "text": "It rains."}]},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "s2", "name": "screenshot", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "s2", "content": [{"type": "image", "source": {"data": "AAAA"}}]}]},
        {"role": "assistant", "tool_calls": [{"id": "s3", "type": "custom", "custom": {"name": "rows", "input": "all"}}]},
        {"role": "tool", "tool_call_id": "s3", "content": [{"id": 1}, {"id": 2}]}])
    assert [(s.kind, s.content) for s in trace.steps] == [
        ("message", "I search."), ("tool_call", 'web_search({"query": "rain"})'), ("tool_result", "[web_search_result] Rain in Gdansk https://example.org"),
        ("message", "It rains."), ("tool_call", "screenshot({})"), ("tool_result", "[image]"), ("tool_call", "rows(all)"), ("tool_result", '{"id": 1}\n{"id": 2}')]


# spans


def test_the_same_tool_in_another_trace_is_another_call():
    log = export(span("a", 1, 2, "chat", output__messages=asks(ROME)), executes("b", 3, 4, ROME, "21 C"),
                 span("a", 5, 6, "chat", trace="t2", output__messages=asks(("c1", "get_weather", {"city": "Oslo"}))), span("b", 7, 8, "chat", trace="t2", output__messages="It is cold."))
    assert [(text, never) for kind, text, _, never in read(log) if kind == "tool_call"] == [(call("Rome"), False), (call("Oslo"), True)]
    assert {s.meta["trace"] for s in from_otlp(log).steps} == {"t1", "t2"}
    assert [s.content for s in from_otlp(log, run="t2").steps] == [s.content for s in from_data(log, run=1).steps] == [call("Oslo"), "It is cold."]
    with pytest.raises(ValueError, match="no run 't3' in the log: it holds 2"):
        from_otlp(log, run="t3")


@pytest.mark.parametrize("executed, never", [({"city": "Paris"}, [call("Rome")]), ({"city": "Paris", "unit": "C"}, [call("Rome")]), ("", [call("Paris")]), ({"city": "Oslo"}, [call("Rome"), call("Paris")])])
def test_spans_without_ids_are_joined_by_their_arguments_then_by_the_order(executed, never):
    no_ids = [("", name, given) for _, name, given in (ROME, PARIS)]
    steps = read(export(span("a", 1, 2, "chat", output__messages=asks(*no_ids)), executes("b", 3, 4, ("", "get_weather", executed), "19 C")))
    assert [text for _, text, _, left in steps if left] == never
    assert len([1 for kind, *_ in steps if kind == "tool_call"]) == (3 if len(never) == 2 else 2)


@pytest.mark.parametrize("requested, executed", [("", {"city": "Rome"}), ({}, {"city": "Rome"}), ({"city": "Rome"}, {})])
def test_a_side_that_does_not_tell_the_arguments_is_joined_all_the_same(requested, executed):
    steps = read(export(span("a", 1, 2, "chat", output__messages=asks(("", "get_weather", requested))), executes("b", 3, 4, ("", "get_weather", executed), "19 C")))
    assert [(kind, never) for kind, _, _, never in steps] == [("tool_call", False), ("tool_result", False)]


def test_what_several_spans_repeat_is_one_step():
    agent = span("run", 0, 90, "invoke_agent", agent__name="Weather", output__messages=[*asks(ROME, text="I look it up."), answers(ROME, "21 C")])
    framework = span("model", 1, 20, "chat", parent="run", output__messages=asks(ROME, text="I look it up."))
    provider = span("sdk", 2, 19, "chat", parent="model", output__messages=asks(ROME, text="I look it up."))
    tool = executes("tool", 30, 50, ROME, "21 C", parent="run")
    client = executes("mcp", 31, 49, ("", *ROME[1:]), "21 C", parent="tool")
    assert read(export(agent, framework, provider, tool, client)) == [("message", "I look it up.", None, False), ("tool_call", call("Rome"), None, False), ("tool_result", "21 C", call("Rome"), False)]


def test_an_id_that_a_provider_uses_again_in_spans():
    first, second, third = (("call_0", "get_weather", {"city": city}) for city in ("Rome", "Paris", "Oslo"))
    steps = read(export(span("a", 1, 2, "chat", output__messages=asks(first)), executes("b", 3, 4, first, "21 C"), span("c", 5, 6, "chat", output__messages=asks(second)),
                        executes("d", 7, 8, second, "19 C"), span("e", 9, 10, "chat", output__messages=asks(third)), span("f", 11, 12, "chat", output__messages="Oslo has 3 C.")))
    assert [(asked_for, text) for kind, text, asked_for, _ in steps if kind == "tool_result"] == [(call("Rome"), "21 C"), (call("Paris"), "19 C")]
    assert [text for _, text, _, never in steps if never] == [call("Oslo")]


def test_a_tool_that_starts_before_the_model_is_done_and_clocks_that_differ():
    early = read(export(span("a", 1, 9, "chat", output__messages=asks(ROME, text="I look it up.")), executes("b", 3, 4, ROME, "21 C")))
    assert [text for _, text, *_ in early] == [call("Rome"), "21 C", "I look it up."]
    skewed = read(export(span("a", 1, 9, "chat", output__messages=asks(ROME)), executes("b", 9, 2, ROME, "21 C")))
    assert [text for _, text, *_ in skewed] == [call("Rome"), "21 C"]


def test_a_result_that_only_the_history_holds_is_filled_in():
    silent = span("b", 30, 40, "execute_tool", tool__name="get_weather", tool__call__id="c1")
    later = span("c", 50, 60, "chat", input__messages=asked("Rome?") + asks(ROME) + [answers(ROME, "21 C")], output__messages="21 C it is.")
    trace = from_otlp(export(span("a", 10, 20, "chat", output__messages=asks(ROME)), silent, later))
    assert [(s.kind, s.content) for s in trace.steps] == [("tool_call", call("Rome")), ("tool_result", "21 C"), ("message", "21 C it is.")]
    assert trace.steps[1].meta["recorded"] and trace.question == "Rome?"


# files with several runs


def test_one_run_of_a_file_is_chosen_by_its_number(tmp_path, capsys):
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(json.dumps({"messages": [{"name": "Ann", "content": text}]}) for text in ("one", "two")), encoding="utf-8")
    assert [load(path, run=i).steps[0].content for i in (0, 1)] == ["one", "two"]
    with pytest.raises(ValueError, match=r"holds 2 runs.*run=0 to run=1, or --run"):
        load(path)
    with pytest.raises(ValueError, match="no run 2"):
        load(path, run=2)
    with pytest.raises(ValueError, match="no run 1 in the log: it holds 1"):
        from_data([{"name": "Ann", "content": "x"}], run=1)
    assert main(["analyze", str(path)]) != 0 and "--run" in capsys.readouterr().err
    assert main(["analyze", str(path), "--run", "1"]) == 0 and "two" in capsys.readouterr().out
