"""What must not turn a step that did nothing wrong into a "Decisive step", and what the order of a log must not change."""

from __future__ import annotations

import itertools
import json
import sys
import tracemalloc
from pathlib import Path

import pytest
from test_decisions import evidence, run

from brillq_culprit import attribute, find, from_data, from_messages, ranking
from brillq_culprit.ranking import Candidate
from brillq_culprit.tools import failures
from brillq_culprit.trace import Signal

WENT_WELL = Path(__file__).resolve().parent.parent / "validation" / "went_well.json"
KNOWN_LIMITS = {"a second change is refused, as it should be", "an assumption the user asked for"}


def asked(*calls, text="I look both up."):
    """One message with calls beside each other, and their results."""
    return [{"role": "assistant", "content": text, "tool_calls": [{"id": i, "type": "function", "function": {"name": tool, "arguments": json.dumps(given)}}
                                                                  for i, tool, given, _ in calls]},
            *({"role": "tool", "tool_call_id": i, "content": result} for i, *_, result in calls)]


@pytest.mark.skipif(not WENT_WELL.is_file(), reason="the source archive has no measurement")
def test_runs_that_went_well_have_no_decisive_step():
    runs = [entry for group in json.loads(WENT_WELL.read_text(encoding="utf-8")).values() for entry in group]
    decisive = {entry["name"] for entry in runs if attribute(from_messages(entry["messages"])).label == "Decisive step"}
    assert len(runs) == 76 and decisive <= KNOWN_LIMITS


# failed or not ------------------------------------------------------------------------------------

@pytest.mark.parametrize("tool, result", [
    ("search_logs", "09:12 ERROR: payment declined\n09:14 Traceback (most recent call last): ..."),
    ("get_ticket", '{"id": "T-1", "text": "The app says Error: invalid token", "comments": ["timed out again"]}'),
    ("get_config", '{"timeout": 30, "retries": 2, "on_error": "retry"}'),
    ("search_docs", '[{"title": "Exceptions", "text": "An exception is raised when the limit is reached."}]'),
    ("customer_history", "2026-11-02 called about a connection timeout. Solved."),
    ("run_query", '[{"level": "error", "message": "Error: disk full"}]'),
    ("get_report", '{"errors": 0, "error": null, "status": "ok"}'),
    ("list_tests", '{"passed": 12, "errors": 3}')])
def test_what_a_result_tells_about_errors_is_no_failure_of_the_call(tool, result):
    assert failures(run("Look it up.", (tool, {"q": "x"}, result), "Done.")) == {}


@pytest.mark.parametrize("tool, result", [
    ("get_order", "Error: order not found"), ("get_order", "  ValueError: no such order"), ("get_page", "An error occurred while fetching the page"),
    ("get_order", '{"error": "no such order"}'), ("get_order", '{"success": false}'), ("get_order", '{"status": 503, "body": ""}'),
    ("get_order", '{"result": {"error": {"code": 7}}}'), ("read_file", "cat: a.txt: No such file or directory"), ("get_page", "Request timed out after 30 s"),
    ("run_python", "1\n2\nTraceback (most recent call last):\n  File x"), ("bash", '{"stdout": "", "exit_code": 2}'), ("bash", "building ...\nmake: *** Error: 1\nexit code 2")])
def test_a_result_that_says_that_its_call_failed(tool, result):
    assert failures(run("Look it up.", (tool, {"q": "x"}, result), "Done.")) == {2: 1}


@pytest.mark.parametrize("tool", ["read_file", "get_page", "run_python"])
def test_a_result_of_one_long_line_takes_little_memory(tool):
    text = "fox 12 jumps over 7 lazy dogs, " * 10_000
    trace = run("Look it up.", (tool, {"q": "x"}, text), "Done.")
    tracemalloc.start()
    found = failures(trace)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert found == {} and peak < 5 * len(text)  # a search through all of it kept 65 bytes for every character


def test_a_silent_tool_may_say_in_words_that_it_found_nothing():
    trace = run("Any complaints?", ("search_complaints", {"order": "W17"}, "No results found."), "There are none.")
    assert evidence(trace) == {(1, "empty-result")} and evidence(trace, silent_tools=["search_*"]) == set()


def test_an_empty_result_is_ignored_only_by_an_agent_that_does_not_say_so():
    empty = ("search_recalls", {"model": "T-410"}, "0 results")
    assert (3, "ignored-failure") not in evidence(run("Recalls?", empty, "Verified: there are no recalls."))
    assert (3, "ignored-failure") in evidence(run("Recalls?", empty, "Verified: the toaster is recalled."))


# how strong the evidence has to be ----------------------------------------------------------------

@pytest.mark.parametrize("signals, evidence_there, strength", [
    ([("execution-failure", 0.25)], 0.25, 0), ([("execution-failure", 1.0)] * 8, 1.0, 0), ([("execution-failure", 1.0), ("empty-result", 1.0)], 2.0, 0),
    ([("assumption", 3.0)], 3.0, 1), ([("assumption", 3.0), ("execution-failure", 0.25)], 3.25, 1), ([("assumption", 3.0), ("execution-failure", 1.0)], 4.0, 2),
    ([("miscount", 2.5)], 2.5, 1), ([("locked-out", 3.0)], 3.0, 2), ([("not-executed", 2.5)], 2.5, 2), ([("first-change", 1.5)], 0.0, 0)])
def test_strong_evidence_is_a_proof_or_two_kinds_that_agree(signals, evidence_there, strength):
    candidate = Candidate(1, "a", [Signal(1, kind, weight, kind) for kind, weight in signals])
    assert (candidate.evidence, candidate.strength) == (evidence_there, strength)


def test_a_failure_that_was_made_good_is_no_decisive_step(monkeypatch):
    monkeypatch.setattr(ranking, "WEIGHTS", dict.fromkeys(ranking.WEIGHTS, 0.0))  # both turns are as likely
    trace = run("Weather in Kiel?", ("get_forecast", {"city": "Kiel"}, "Error: timed out"), ("get_forecast", {"city": "Kiel"}, '{"high_c": 8}'))
    result = attribute(trace)
    assert (1, "execution-failure", 0.25) in {(s.step, s.kind, s.weight) for s in find(trace)}
    assert (result.step, result.probability, result.label, result.confidence) == (1, 0.5, "Possible cause", "medium")


def test_only_a_call_that_was_requested_after_the_failure_makes_it_good():
    good, bad = ("c1", "get_price", {"shop": "A"}, '{"price": 21.5}'), ("c2", "get_price", {"shop": "B"}, "Error: timed out")
    beside = from_messages([{"role": "user", "content": "Prices?"}, *asked(bad, good), {"role": "assistant", "content": "A has it for 21.50."}])
    after = from_messages([{"role": "user", "content": "Prices?"}, *asked(bad, good), *asked(("c3", "get_price", {"shop": "B", "retry": True}, '{"price": 22}'), text="Again."),
                           {"role": "assistant", "content": "A has it for 21.50."}])
    assert [[s.weight for s in find(trace) if s.kind == "execution-failure"] for trace in (beside, after)] == [[1.0], [0.25]]


# the order in which a program writes ----------------------------------------------------------------

@pytest.mark.parametrize("last", ["Verified: A costs 21.50, B costs 23.90.", "Both cost about the same.", "I cannot verify the price of B."])
def test_the_order_of_results_beside_each_other_changes_nothing(last):
    calls = [("c1", "get_price", {"shop": "A"}, '{"shop": "A", "price": 21.5, "status": "open"}'), ("c2", "get_price", {"shop": "B"}, "Error: timed out"),
             ("c3", "find_shops", {"city": "Kiel"}, "[]"), ("c4", "cancel_order", {"order_id": "W1"}, '{"order_id": "W1", "status": "cancelled"}')]
    message, *results = asked(*calls)
    seen = set()
    for order in itertools.permutations(results):
        trace = from_messages([{"role": "user", "content": "Prices?"}, message, *order, {"role": "assistant", "content": last}])
        result = attribute(trace, "23.90")
        seen.add(repr([(c.step, round(c.probability, 9), sorted((s.kind, s.weight, s.step) for s in c.signals)) for c in result.candidates] + [result.label]))
    assert len(seen) == 1


def test_calls_written_beside_their_text_or_as_items_of_their_own_are_the_same_turn():
    """The same run as chat messages, as items of OpenAI's Responses API and as events of AutoGen."""
    given, answer = '{"city": "Rome"}', "Rome has 24 degrees, I assume Paris has 26 degrees and 3 mm of rain."
    chat = [{"role": "user", "content": "Rome?"}, {"role": "assistant", "content": "I look it up.", "tool_calls": [
                {"id": i, "type": "function", "function": {"name": "get_forecast", "arguments": given}} for i in ("c1", "c2")]},
            {"role": "tool", "tool_call_id": "c1", "content": "24"}, {"role": "assistant", "content": answer}]
    items = [chat[0], {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "I look it up."}]},
             *({"type": "function_call", "call_id": i, "name": "get_forecast", "arguments": given} for i in ("c1", "c2")),
             {"type": "function_call_output", "call_id": "c1", "output": "24"}, {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": answer}]}]
    events = [{"source": "user", "content": "Rome?", "type": "TextMessage"}, {"source": "assistant", "content": "I look it up.", "type": "ThoughtEvent"},
              {"source": "assistant", "type": "ToolCallRequestEvent", "content": [{"id": i, "name": "get_forecast", "arguments": given} for i in ("c1", "c2")]},
              {"source": "assistant", "type": "ToolCallExecutionEvent", "content": [{"call_id": "c1", "name": "get_forecast", "content": "24", "is_error": False}]},
              {"source": "assistant", "content": answer, "type": "TextMessage"}]
    verdicts = [[(c.turn, round(c.probability, 9), c.why) for c in attribute(from_data(log)).candidates] for log in (chat, items, events)]
    assert verdicts[0] == verdicts[1] == verdicts[2] and len(verdicts[0]) == 2
    trace = from_data(items)
    assert [step.meta["message"] for step in trace.steps] == [0, 1, 2, 3, 4, 5] and [step.turn for step in trace.steps] == [0, 1, 1, 1, 4, 5]


# evidence that is none ------------------------------------------------------------------------------

@pytest.mark.parametrize("turns, kind", [
    (["Cancel W1.", ("cancel_order", {"order_id": "W1"}, '{"order_id": "W1"}'), "W1 is cancelled.", "Thanks, I just wanted to know that it is done."], "objection"),
    (["My cards?", ("get_cards", {"user": "U4"}, '[{"id": "K1", "available": true}, {"id": "K2", "available": false}]'), "K1 has $85.86 available."], "miscount"),
    (["Order A17?", ("get_order", {"id": "A17"}, '{"id": "B83", "data": {"id": "A17", "city": "Gdynia"}}'), "It is in Gdynia."], "other-record"),
    (["Who is it?", ("get_customer", {"id": "ann@example.org"}, '{"id": "C-77", "name": "Ann"}'), "It is Ann."], "other-record")])
def test_what_only_looks_like_evidence(turns, kind):
    assert kind not in {name for _, name in evidence(run(*turns))}


def test_evidence_of_these_kinds_is_still_found():
    assert (1, "objection") in evidence(run("Cancel W1.", ("cancel_order", {"order_id": "W1"}, '{"order_id": "W1"}'), "W1 is cancelled.", "I only wanted to cancel the hose!"))
    assert (3, "miscount") in evidence(run("My cards?", ("get_cards", {"user": "U4"}, '[{"id": "K1", "available": true}, {"id": "K2", "available": false}]'), "You have 2 available cards."))
    assert (3, "other-record") in evidence(run("Order A17?", ("get_order", {"id": "A17"}, '{"id": "B83", "city": "Gdynia"}'), "It is in Gdynia."))


def test_an_assumption_that_the_user_asks_for_weighs_little():
    weights = [next(s.weight for s in find(run(question, "Assuming that a cup costs 3 euros, you pay more.")) if s.kind == "assumption")
               for question in ("What do five cups cost? Let us assume 3 euros a cup.", "What do five cups cost?")]
    assert weights == [1.0, 3.0]


def test_numbers_are_quoted_as_the_text_writes_them():
    trace = run("How many?", "There are 3,740,000 people and 210.50 euros, and $2 701.89.")
    assert next(s.reason for s in find(trace) if s.kind == "unsupported-values") == "states values no earlier step or tool produced (3,740,000, 210.50, 2 701.89)"


# time in step with the size ---------------------------------------------------------------------------

def work(messages):
    """How many instructions of Python a verdict takes, which does not depend on the clock or the machine."""
    count = 0

    def note(frame, event, arg):
        nonlocal count
        frame.f_trace_opcodes = True
        count += event == "opcode"
        return note
    before = sys.gettrace()
    sys.settrace(note)
    try:
        attribute(from_messages(messages))
    finally:
        sys.settrace(before)
    return count


def many_numbers(n):
    return ([{"role": "user", "content": "go"}, *({"role": "assistant", "content": " ".join(str(1_000_000 * i + 1000 * k + 7) for k in range(1, 200))} for i in range(1, n))])


def results_without_calls(n):
    return ([{"role": "user", "content": "go"}, *asked(*((f"c{i}", "look_up", {"n": i}, "") for i in range(n)))[:1],
                                  *({"role": "tool", "tool_call_id": f"x{i}", "content": "ok"} for i in range(n)), {"role": "assistant", "content": "Done."}])


def numbered_turns(n):
    return ([{"role": "user", "content": "go"}, *({"name": f"Agent {i % 3}", "content": f"step {i}"} for i in range(n))])


@pytest.mark.parametrize("log, size, times", [(many_numbers, 6, 2.6), (results_without_calls, 150, 2.25), (numbered_turns, 300, 2.25)])
def test_twice_the_log_is_about_twice_the_work(log, size, times):
    assert work(log(2 * size)) < times * work(log(size))
