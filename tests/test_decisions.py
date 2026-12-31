"""Wrong decisions that work, expected calls, tools that return nothing by design, and how sure a verdict is."""

from __future__ import annotations

import json

import pytest
from test_report import check

from brillq_culprit import (
    all_at_once,
    attribute,
    binary_search,
    confirm,
    find,
    from_messages,
    shortlist,
    step_by_step,
    visual,
)
from brillq_culprit.attribute import PRIORS, Attribution
from brillq_culprit.cli import main
from brillq_culprit.decisions import expected_call
from brillq_culprit.signals import mentioned, numbers
from brillq_culprit.tools import Records, as_object, changes, hands_over, is_silent, nested, words


def run(*turns):
    """A log from texts of the user and the agent, and from (tool, arguments, result) for a call with its result."""
    messages, speaker = [], "user"
    for number, turn in enumerate(turns):
        if isinstance(turn, tuple):
            tool, given, result = turn
            messages += [{"role": "assistant", "content": None, "tool_calls": [
                              {"id": f"c{number}", "type": "function", "function": {"name": tool, "arguments": json.dumps(given)}}]},
                         {"role": "tool", "tool_call_id": f"c{number}", "content": result if isinstance(result, str) else json.dumps(result)}]
            speaker = "assistant"
        else:
            messages.append({"role": speaker, "content": turn})
            speaker = "assistant" if speaker == "user" else "user"
    return from_messages(messages)


def evidence(trace, **known):
    return {(s.step, s.kind) for s in find(trace, **known) if s.kind not in PRIORS}


ORDER = {"order_id": "#W1", "status": "pending", "items": [{"item_id": "77", "name": "hose", "price": 20.5}, {"item_id": "78", "name": "tap", "price": 9.5}]}
CANCELLED = ORDER | {"status": "cancelled"}
SHOP = {"name": "lamp", "variants": {"11": {"item_id": "11", "available": True, "price": 30.0}, "12": {"item_id": "12", "available": False, "price": 45.0},
                                     "13": {"item_id": "13", "available": True, "price": 31.0}}}


# decisions that show in what follows -------------------------------------------------------------

def test_a_change_that_closes_the_way_for_what_comes_next():
    trace = run("Cancel the hose, and send the rest to my new address.", ("get_order", {"order_id": "#W1"}, ORDER),
                ("cancel_order", {"order_id": "#W1", "reason": "no longer needed"}, CANCELLED),
                ("modify_order_address", {"order_id": "#W1", "city": "Gdansk"}, "Error: non-pending order cannot be modified"))
    result = attribute(trace)
    assert (result.step, result.confidence, result.label) == (3, "high", "Decisive step")
    assert "nothing more could be done with #W1: at step 6 the tool refused modify_order_address" in result.reason
    assert result.why_so_sure() == "the log itself proves it"
    assert "after this, the way was closed" in visual.draw(result, trace).svg("light")


def test_a_refusal_for_another_reason_or_about_another_thing_blames_nobody():
    refused = ("modify_order_address", {"order_id": "#W1", "city": "Gdansk"}, "Error: non-pending order cannot be modified")
    unknown_city = ("modify_order_address", {"order_id": "#W1", "city": "Gdansk"}, "Error: unknown city")
    elsewhere = run("Go on.", ("get_order", {"order_id": "#W1"}, CANCELLED), ("cancel_order", {"order_id": "#W2"}, CANCELLED | {"order_id": "#W2"}), refused)
    same_state = run("Go on.", ("get_order", {"order_id": "#W1"}, CANCELLED), ("update_order_note", {"order_id": "#W1", "note": "call"}, CANCELLED), refused)
    other_reason = run("Go on.", ("cancel_order", {"order_id": "#W1"}, CANCELLED), unknown_city)
    for trace in (elsewhere, same_state, other_reason):
        assert "locked-out" not in {kind for _, kind in evidence(trace)}
    without_records = run("Go on.", ("cancel_order", {"order_id": "#W1"}, "done"), refused)
    assert (1, "locked-out") in evidence(without_records)


def test_the_user_objects_to_what_was_done():
    trace = run("Cancel the garden hose in my order.", ("cancel_order", {"order_id": "#W1"}, CANCELLED), "The order is cancelled.",
                "I only wanted to cancel the hose, not everything!")
    assert (1, "objection") in evidence(trace) and attribute(trace).confidence == "high"
    calm = run("Cancel my order.", ("cancel_order", {"order_id": "#W1"}, CANCELLED), "The order is cancelled.", "Thank you.")
    before = run("I never asked for this order!", ("cancel_order", {"order_id": "#W1"}, CANCELLED), "It is cancelled.")
    failed = run("Cancel it.", ("cancel_order", {"order_id": "#W1"}, "Error: unknown order"), "It did not work.", "That is not what I asked for.")
    for other in (calm, before, failed):
        assert "objection" not in {kind for _, kind in evidence(other)}


def test_a_call_that_asks_for_what_is_there_already():
    user = {"user_id": "ann", "address": {"street": "Long 1", "city": "Gdansk"}}
    trace = run("Set my address to Long 1 in Gdansk.", ("get_user", {"user_id": "ann"}, user),
                ("update_user_address", {"user_id": "ann", "street": "long 1", "city": "Gdansk"}, user))
    assert evidence(trace) == {(3, "already-so")}
    moved = run("Set my address.", ("get_user", {"user_id": "ann"}, user), ("update_user_address", {"user_id": "ann", "street": "Short 2", "city": "Gdansk"}, user))
    assert evidence(moved) == set()


def test_a_thing_that_its_record_marks_as_not_available():
    trace = run("Swap the lamp.", ("get_product", {"product_id": "5"}, SHOP), ("exchange_items", {"order_id": "#W1", "new_item_ids": ["12"]}, "done"))
    assert evidence(trace) == {(3, "not-available")}
    assert "uses 12, which its record marks as not available" in attribute(trace).reason
    held = run("Return the lamp.", ("get_product", {"product_id": "5"}, SHOP), ("get_order", {"order_id": "#W1"}, {"order_id": "#W1", "items": [{"item_id": "12"}]}),
               ("return_items", {"order_id": "#W1", "item_ids": ["12"]}, "done"))
    assert evidence(held) == set()


@pytest.mark.parametrize("said,wrong", [("We have 3 lamps available.", True), ("There are three available options.", True), ("There are 2 available lamps.", False),
                                        ("1 available in black.", False), ("3 lamps are in the list, 2 of them available.", False)])
def test_more_things_than_the_tools_listed(said, wrong):
    trace = run("How many lamps can I choose from?", ("get_product", {"product_id": "5"}, SHOP), said)
    assert ((3, "miscount") in evidence(trace)) == wrong


# the usual places --------------------------------------------------------------------------------

def test_without_evidence_the_first_change_is_a_possible_cause():
    trace = run("Return my hose.", ("get_order", {"order_id": "#W1"}, ORDER), ("return_items", {"order_id": "#W1", "item_ids": ["77"]}, "done"), "Done.")
    result = attribute(trace)
    assert (result.step, result.method, result.label) == (3, "fallback", "Possible cause")
    assert result.why_so_sure() == "nothing in the log shows a mistake here"
    assert result.reason == "no evidence of failure in the trace; the first call that changed something"
    page = visual.report(result, trace)
    assert "The usual places, likeliest first" in page and ">usual places<" in page and ">evidence<" not in page
    failed_first = run("Return my hose.", ("return_items", {"order_id": "#W1"}, "Error: items are missing"),
                       ("return_items", {"order_id": "#W1", "item_ids": ["77"]}, "done"))
    assert {(s.step, s.kind) for s in find(failed_first) if s.kind == "first-change"} == {(3, "first-change")}


def test_without_a_change_it_is_the_hand_over():
    trace = run("I need help.", ("get_order", {"order_id": "#W1"}, ORDER), ("transfer_to_human_agents", {"summary": "stuck"}, "Transfer successful"))
    assert (attribute(trace).step, attribute(trace).label) == (3, "Possible cause")


@pytest.mark.parametrize("tool,change", [("cancel_order", True), ("orders.cancelOrder", True), ("mcp__shop__cancel-order", True), ("get_updates", False),
                                         ("list_open_orders", False), ("transfer_to_human_agents", False), ("transfer_money", True), ("shop", False), (None, False)])
def test_what_a_tool_does_is_read_from_its_name(tool, change):
    assert changes(tool) == change


def test_names_of_tools():
    assert words("mcp__shop__cancelOrder") == ["mcp", "shop", "cancel", "order"]
    assert hands_over("escalate_ticket") and hands_over("handoff_to_support") and not hands_over("forward_email")
    assert is_silent("think") and is_silent("browser_click") and is_silent("send_email") and not is_silent("search_orders")
    assert is_silent("audit_trail", ["audit*"]) and not is_silent(None)


# tools that return nothing by design -------------------------------------------------------------

def test_an_empty_result_is_right_for_some_tools():
    def after(tool, result="", **known):
        return evidence(run("Go on.", (tool, {"text": "x"}, result), "Done."), **known)
    assert after("think") == after("send_email") == after("log_event") == set()
    assert after("search_orders") >= {(1, "empty-result")}
    assert after("search_orders", silent_tools=["search_*"]) == set()
    twice = run("Go on.", ("lookup", {"q": "x"}, ""), ("lookup", {"q": "y"}, ""), "I will look elsewhere.")
    assert evidence(twice, silent_tools=iter(["lookup"])) == set() and len(evidence(twice)) == 2
    assert after("send_email", "No results found") >= {(1, "empty-result")}  # said in words
    assert after("send_email", "Error: no such address") >= {(1, "execution-failure")}


def test_a_failure_that_the_agent_made_good_weighs_little():
    def weights(*calls):
        return {s.step: s.weight for s in find(run("Who am I?", *calls)) if s.kind == "execution-failure"}
    refused = ("find_user_by_email", {"email": "a@example.com", "shop": None}, "Error: user not found")
    assert weights(refused, ("find_user_by_name", {"name": "Ann"}, "ann_1")) == {1: 0.25}
    assert weights(refused, ("get_order", {"order_id": "#W1"}, ORDER)) == {1: 1.0}
    assert weights(("run_code", {"code": "a\nb"}, "Error: x"), ("run_code", {"code": "a\nc"}, "ok")) == {1: 1.0}
    trace = run("Who am I?", refused, "I cannot find your account, can you tell me your name?", "Ann", ("find_user_by_name", {"name": "Ann"}, "ann_1"))
    assert {s.kind: s.weight for s in find(trace) if s.kind == "cannot-access"} == {"cannot-access": 0.25}
    assert "ignored-failure" not in {kind for _, kind in evidence(run("Go on.", refused, "I cannot find the user, so this is not completed."))}


# values that somebody worked out -----------------------------------------------------------------

@pytest.mark.parametrize("said", [
    "Together that is 30.00, and the difference is 11.00.", "The two cost 20.5 and 9.5, which makes 30, so 11.0 more.",
    "I count 12 and 11 of them.", "It costs about 455 or 456."])
def test_values_that_can_be_worked_out_do_not_come_from_nowhere(said):
    listed = {"items": [ORDER["items"][0], ORDER["items"][1]], "total": 455.5, "boxes": [{"id": str(n), "available": n > 0} for n in range(12)]}
    assert evidence(run("What does it cost?", ("get_order", {"order_id": "#W1"}, listed), said)) == set()


def test_values_from_nowhere_and_amounts_in_a_long_list():
    assert evidence(run("Cost?", ("get_order", {"order_id": "#W1"}, ORDER), "It is 812.25 and 77.77.")) == {(3, "unsupported-values")}
    many = {"products": [{"id": f"p{n}", "price": round(100 + 7.13 * n, 2)} for n in range(60)], "codes": list(range(5000, 5200))}
    prices = [p["price"] for p in many["products"]]
    worked_out = f"You save {prices[9] - prices[2]:.2f} or {prices[30] - prices[4]:.2f}."
    assert evidence(run("Cost?", ("list_prices", {"page": 1}, many), worked_out)) == set()
    assert evidence(run("Cost?", ("list_prices", {"page": 1}, many), "You save 1.01 or 2.02.")) == {(3, "unsupported-values")}
    assert evidence(run("Cost?", ("list_prices", {"page": 1}, many), "The numbers are 123456789012 and 210987654321.")) == {(3, "unsupported-values")}


def test_thousands_with_a_space_are_one_number():
    assert numbers("It is $2 701.89, or 1\u202f250\u00a0500 in all.") == {"2701.89", "1250500"}
    assert numbers("sizes 12 345 and 7") == {"12", "345"} and "2701.89" in mentioned("\u20ac2 701.89")


# the calls that should have been made ------------------------------------------------------------

CANCEL = {"name": "cancel_order", "arguments": {"order_id": "#W1", "reason": "no longer needed"}}


def test_the_first_call_that_was_not_expected():
    trace = run("Cancel order #W2, please.", ("get_order", {"order_id": "#W2"}, ORDER | {"order_id": "#W2"}), ("cancel_order", {"order_id": "#W2", "reason": "No longer needed"}, "done"))
    result = attribute(trace, expected_calls=[{"name": "get_order", "arguments": {"order_id": "#W1"}}, CANCEL])
    assert (result.step, result.confidence, result.method) == (3, "high", "signals")
    assert result.reason == "order_id is #W2, expected #W1; #W2 was first named by user at step 0"
    assert "not to be called" in attribute(trace, expected_calls=[]).reason
    twice = run("Cancel it.", *[("cancel_order", CANCEL["arguments"], "done")] * 2)
    assert attribute(twice, expected_calls=[CANCEL]).reason == "cancel_order was called once too often"


def test_a_value_that_came_from_a_tool_or_from_nowhere_names_nobody():
    trace = run("Cancel my order.", ("get_order", {"user": "ann"}, ORDER | {"order_id": "#W2"}), ("cancel_order", {"order_id": "#W2", "reason": "no longer needed"}, "done"))
    assert attribute(trace, expected_calls=[CANCEL]).reason == "order_id is #W2, expected #W1"
    long = run("Cancel my order.", ("cancel_order", {"order_id": "#W1", "reason": "x" * 90}, "done"))
    assert f"reason is {'x' * 57}..., expected no longer needed" in attribute(long, expected_calls=[CANCEL]).reason


def test_the_order_in_lists_and_the_type_of_a_number_make_no_difference():
    expected = [{"name": "exchange_items", "arguments": {"item_ids": ["1", "2"], "new_item_ids": ["8", "9"], "fee": 5, "options": {"a": 1}}}]
    def made(**given):
        return evidence(run("Swap them.", ("exchange_items", given, "done")), expected_calls=expected)
    assert made(item_ids=["2", "1"], new_item_ids=["9", "8"], fee="5.0", options={"a": "1"}) == set()
    assert made(item_ids=["2", "1"], new_item_ids=["8", "9"], fee=5, options={"a": 1}) == {(1, "unexpected-call")}


def test_a_call_that_was_never_made():
    tried = run("Cancel it.", ("cancel_order", {"order_id": "#W1"}, "Error: the reason is missing"), "It does not work.")
    passed_on = run("Cancel it.", ("transfer_to_human_agents", {"summary": "x"}, "ok"), "Somebody will help you.")
    ended = run("Cancel it.", ("get_order", {"order_id": "#W1"}, ORDER), "Done, it is cancelled.")
    for trace, step, how in ((tried, 1, "it was tried here and failed"), (passed_on, 1, "the task was passed on here"), (ended, 3, "the run ended here without it")):
        wanted = [CANCEL, {"name": "transfer_to_human_agents", "arguments": {"summary": "x"}}] if trace is passed_on else [CANCEL]
        signal = next(s for s in find(trace, expected_calls=wanted) if s.kind == "missing-call")
        assert (signal.step, signal.reason) == (step, f"the expected call of cancel_order was never made; {how}")
    assert find(run("Cancel it."), expected_calls=[CANCEL]) == []
    right = run("Cancel it.", ("cancel_order", CANCEL["arguments"], "done"))
    assert find(right, expected_calls=[CANCEL]) == [s for s in find(right) if s.kind == "first-contribution"]


@pytest.mark.parametrize("entry", [
    {"name": "f", "arguments": {"a": 1}}, {"name": "f", "args": {"a": 1}}, {"name": "f", "kwargs": {"a": 1}}, {"name": "f", "input": {"a": 1}},
    {"name": "f", "arguments": '{"a": 1}'}, {"type": "function", "function": {"name": "f", "arguments": '{"a": 1}'}}])
def test_forms_of_an_expected_call(entry):
    assert expected_call(entry) == ("f", {"a": 1})


@pytest.mark.parametrize("entry", ["f", {"arguments": {}}, {"name": "f", "arguments": "not json"}, {"name": "f", "arguments": [1]}])
def test_what_is_no_expected_call(entry):
    with pytest.raises(ValueError, match="an expected call looks like"):
        attribute(run("Go on."), expected_calls=[entry])


# how sure the verdict is -------------------------------------------------------------------------

def test_levels_of_confidence():
    two_kinds = run("What is the rainfall?", "I cannot reach the service. Let's assume 38, 31 and 35.")
    one_kind = run("What is the rainfall?", "Let's assume it is dry.")
    weak = run("What is the rainfall?", ("get_rain", {"city": "Gdansk"}, "Error: down"), "I have no figures for you.")
    for trace, level, words_for_it in ((two_kinds, "high", "2 kinds of evidence agree"), (one_kind, "medium", "one kind of evidence, and nothing else confirms it"),
                                       (weak, "low", "the evidence stays below the threshold")):
        result = attribute(trace)
        label = "Possible cause" if level == "low" else "Decisive step"
        assert (result.confidence, result.label, result.why_so_sure()) == (level, label, words_for_it)
        assert result.to_text(trace).startswith(f"{label}: 1 (assistant)\nConfidence: {level}, {words_for_it}\nWhy: ")
        assert result.to_dict()["label"] == label and result.to_dict()["confidence"] == level
        page = visual.report(result, trace)
        assert f"{level}: {words_for_it}" in page and ("was lost" in page) == (level != "low")
        assert "Evidence, strongest first" in page and ">evidence<" in page
        check(visual.draw(result, trace), page)
    assert attribute(weak, threshold=1.0).label == "Decisive step"


def test_agreeing_evidence_comes_before_an_earlier_step_with_one_kind():
    trace = run("What is the rainfall?", "Let's assume that the city is Gdansk.", "Yes.", "I cannot reach the service. Let's assume 38, 31 and 35.")
    assert [c.confidence() for c in sorted(attribute(trace).candidates, key=lambda c: c.step)] == ["medium", "high"]
    assert attribute(trace).step == 3


def test_the_word_of_a_judge_is_not_evidence():
    trace = run("What is the rainfall?", ("get_rain", {"city": "Gdansk"}, "Error: down"), "Let's assume it is dry.", "Fine.", "You are welcome.")
    def verdict(step, protocol=all_at_once):
        return protocol(trace, lambda prompt: json.dumps({"agent": "assistant", "step": step, "reason": "r"}))
    levels = {step: (verdict(step).confidence, verdict(step).label, verdict(step).why_so_sure()) for step in (1, 3, 5)}
    assert levels[1] == ("medium", "Decisive step", "a model named this step, and the log has some evidence for it")
    assert levels[3] == ("high", "Decisive step", "a model named this step, and the log has strong evidence for it")
    assert levels[5] == ("low", "Possible cause", "nothing in the log shows a mistake here")
    assert verdict(3, shortlist).confidence == "high" and verdict(None).confidence == "low"
    assert step_by_step(trace, lambda prompt: "YES" if "Is step 3 " in prompt else "NO").confidence == "high"
    assert binary_search(trace, lambda prompt: "UPPER").label == "Possible cause"


def test_a_confirmed_step_is_certain():
    trace = run("What is the rainfall?", "Let me see.", "Well?", "It is dry.")
    confirmed = confirm(trace, attribute(trace), lambda step: step == 1)
    assert (confirmed.confidence, confirmed.label) == ("high", "Decisive step")
    assert confirmed.why_so_sure() == "the task succeeded when this step was corrected"
    assert Attribution("a", 1, "r", "judge").why_so_sure() == "nothing in the log shows a mistake here"


def test_judges_are_told_the_expected_calls():
    trace = run("Cancel it.", ("cancel_order", {"order_id": "#W2"}, "done"), "Done.")
    asked = []
    for protocol in (all_at_once, step_by_step, binary_search, shortlist):
        protocol(trace, lambda prompt: asked.append(prompt) or "NO", expected_calls=iter([CANCEL]), silent_tools=iter(["x"]))
    assert len(asked) >= 5 and all('The tool calls that solve the task: [{"name": "cancel_order"' in prompt for prompt in asked)


# reading -----------------------------------------------------------------------------------------

def test_calls_that_keep_name_and_arguments_beside_the_id():
    trace = from_messages([
        {"role": "user", "content": "Cancel it."},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "c", "name": "cancel_order", "arguments": {"order_id": "#W1"}, "requestor": "assistant"}]},
        {"role": "tool", "id": "c", "content": "unknown order", "error": True, "requestor": "assistant"}])
    assert [(s.kind, s.tool, s.error) for s in trace.steps[1:]] == [("tool_call", "cancel_order", False), ("tool_result", "cancel_order", True)]
    assert trace.author_of(2) == 1


def test_records_keep_what_tools_said():
    records = Records()
    records.learn(1, json.dumps(ORDER))
    records.learn(3, json.dumps(CANCELLED))
    records.learn(5, "[not json")
    assert records.latest["#W1"]["status"] == "cancelled"
    assert (records.state("#W1", 3), records.state("#W1"), records.state("#W1", 1), records.state("#W9")) == ({"status": "pending"}, {"status": "cancelled"}, None, None)
    assert list(nested("plain text")) == [] and as_object("[1]") is None and as_object("{") is None


def test_a_long_run_with_many_changes_is_read_quickly():
    import time
    orders = [("update_order", {"order_id": f"#W{n % 40}", "note": str(n)}, {"order_id": f"#W{n % 40}", "status": "pending", "price": n / 7}) for n in range(1500)]
    started = time.perf_counter()
    attribute(run("Go on.", *orders, ("cancel_order", {"order_id": "#W1"}, "Error: order is locked")))
    assert time.perf_counter() - started < 10


# command line ------------------------------------------------------------------------------------

def test_expected_calls_and_silent_tools_on_the_command_line(tmp_path, capsys):
    log, calls = tmp_path / "run.json", tmp_path / "calls.json"
    log.write_text(json.dumps([
        {"role": "user", "content": "Cancel #W2."},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "a", "function": {"name": "lookup", "arguments": "{}"}}]}, {"role": "tool", "tool_call_id": "a", "content": ""},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "b", "function": {"name": "cancel_order", "arguments": '{"order_id": "#W2"}'}}]},
        {"role": "tool", "tool_call_id": "b", "content": "done"}]), encoding="utf-8")
    calls.write_text(json.dumps([{"name": "cancel_order", "arguments": {"order_id": "#W1"}}]), encoding="utf-8")
    assert main(["analyze", str(log), "--expected-calls", str(calls)]) == 0
    assert "Decisive step: 3 (assistant)\nConfidence: high, the log itself proves it\nWhy: order_id is #W2, expected #W1" in capsys.readouterr().out
    assert main(["analyze", str(log), "--silent-tool", "look*", "--markdown"]) == 0
    out = capsys.readouterr().out
    assert "- Possible cause: **3** (assistant)" in out and "- Confidence: low, nothing in the log shows a mistake here" in out and "returned nothing" not in out
    for bad, message in (("{}", "has to hold a list"), ('["x"]', "an expected call looks like")):
        calls.write_text(bad, encoding="utf-8")
        assert main(["analyze", str(log), "--expected-calls", str(calls)]) == 2
        assert message in capsys.readouterr().err
