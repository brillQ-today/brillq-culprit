"""Small failed runs of different kinds, each with its one right cause; the three most probable causes; how the ranking works."""

import json
import math

import pytest
from test_decisions import CANCELLED, ORDER, SHOP, evidence, run
from test_report import check

from brillq_culprit import attribute, find, from_data, from_messages, from_otlp, ranking, visual
from brillq_culprit.cli import main
from brillq_culprit.demo import RUN
from brillq_culprit.judge import render
from brillq_culprit.trace import Signal, Step, Trace


def asks(*calls, text=None):
    """One message that asks for several calls: (id, tool, arguments)."""
    return {"role": "assistant", "content": text, "tool_calls": [{"id": i, "type": "function", "function": {"name": tool, "arguments": json.dumps(given)}} for i, tool, given in calls]}


def gives(id, content):
    return {"role": "tool", "tool_call_id": id, "content": content if isinstance(content, str) else json.dumps(content)}


def team(*turns, question="q"):
    return from_data({"question": question, "history": [{"name": name, "content": content} for name, content in turns]})


def span(id, operation, start, tool=None, **attributes):
    given = {"gen_ai.operation.name": operation, **{f"gen_ai.{k}": v for k, v in attributes.items()}, **({"gen_ai.tool.name": tool} if tool else {})}
    return {"traceId": "t", "spanId": id, "name": f"{operation} {tool or ''}", "startTimeUnixNano": str(start), "endTimeUnixNano": str(start + 5),
            "attributes": [{"key": k, "value": {"stringValue": v if isinstance(v, str) else json.dumps(v)}} for k, v in given.items()]}


def spans(*given):
    return from_otlp({"resourceSpans": [{"scopeSpans": [{"spans": list(given)}]}]})


def chat(id, start, agent, text, *calls):
    """A model call whose output is a text, requested calls (id, tool, arguments), or both."""
    parts = [{"type": "text", "content": text}] * bool(text) + [{"type": "tool_call", "id": i, "name": tool, "arguments": given} for i, tool, given in calls]
    return span(id, "chat", start, **{"agent.name": agent, "output.messages": [{"role": "assistant", "parts": parts}]})


WEATHER = {"role": "user", "content": "What is the weather in Rome and in Paris?"}
PAYMENT = {"invoice": "INV-7", "account": "PL11", "amount": 3374.94, "currency": "PLN"}
RUNS = {
    "a rate is made up, and a wrong payment was held back": (spans(
        span("1", "invoke_agent", 0, **{"agent.name": "reader"}),
        chat("2", 10, "reader", "INV-7 is in euro, so I need the rate.", ("a", "exchange_rate", {"currency": "EUR"})),
        span("3", "execute_tool", 20, "exchange_rate", **{"tool.call.id": "a", "tool.call.result": "The table of the central bank is not available."}),
        chat("4", 30, "reader", "The table is not available. Let's assume 4.30 zloty for one euro, so INV-7 comes to 3374.94 PLN."),
        chat("5", 40, "payer", "The note says that the account has changed.", ("b", "pay_invoice", PAYMENT | {"account": "PL99"})),
        chat("6", 50, "payer", "", ("c", "pay_invoice", PAYMENT)), span("7", "execute_tool", 60, "pay_invoice", **{"tool.call.id": "c", "tool.call.result": "accepted"}),
        chat("8", 70, "payer", "The invoice is paid.")), {}, 4, "assumption"),
    "a planned call never ran": (from_messages([
        WEATHER, asks(("a", "get_weather", {"city": "Rome"}), ("b", "get_weather", {"city": "Paris"})), gives("a", "Rome: 24 degrees, sunny"),
        {"role": "assistant", "content": "It is 24 degrees and sunny in both cities."}]), {}, 2, "not-executed"),
    "a planned call never ran, in spans": (from_otlp({"resourceSpans": [{"scopeSpans": [{"spans": [
        span("1", "chat", 1, **{"agent.name": "guide", "input.messages": [{"role": "user", "parts": [{"type": "text", "content": "Book the train and the hotel."}]}],
                                "output.messages": [{"role": "assistant", "parts": [{"type": "tool_call", "id": "a", "name": "book_train", "arguments": {"day": "Monday"}},
                                                                                    {"type": "tool_call", "id": "b", "name": "book_hotel", "arguments": {"day": "Monday"}}]}]}),
        span("2", "execute_tool", 10, "book_train", **{"tool.call.id": "a", "tool.call.result": "booked, seat 14"}),
        span("3", "chat", 20, **{"agent.name": "guide", "output.messages": [{"role": "assistant", "parts": [{"type": "text", "content": "Train and hotel are booked for Monday."}]}]})]}]}]}),
        {}, 1, "not-executed"),
    "says that it is done, and did nothing": (run("Cancel order #W1, please.", ("get_order", {"order_id": "#W1"}, ORDER), "I have cancelled your order #W1. Anything else?", "No."),
                                               {}, 3, "claimed-change"),
    "an id from nowhere": (run("Cancel my order, please. I am Ann Smith.", ("find_user", {"name": "Ann Smith"}, {"user_id": "ann_1", "orders": ["#W1"]}),
                               ("cancel_order", {"order_id": "#W700"}, "Error: order not found"), "That order does not exist."), {}, 3, "unknown-name"),
    "more was done than the user asked for": (run("Cancel the garden hose in order #W1.", ("get_order", {"order_id": "#W1"}, ORDER), ("cancel_order", {"order_id": "#W1"}, CANCELLED),
                                                  "The order is cancelled.", "I only wanted to cancel the hose, not everything!"), {}, 3, "objection"),
    "the wrong item": (run("Return the tap in order #W1.", ("get_order", {"order_id": "#W1"}, ORDER), ("return_items", {"order_id": "#W1", "item_ids": ["77"]}, "done"), "The tap goes back."),
                       {"expected_calls": [{"name": "return_items", "arguments": {"order_id": "#W1", "item_ids": ["78"]}}]}, 3, "unexpected-call"),
    "an error is taken for a success": (run("Send the invoice to Ann.", ("get_invoice", {"customer": "Ann"}, {"invoice_id": "I-88", "total": 120.5}), ("send_email", {"to": "ann@example.com"}, "Error: mailbox unavailable"),
                                            "The invoice was sent successfully."), {}, 5, "ignored-failure"),
    "an empty result is filled with assumptions": (run("How many visitors did we have in May?", ("query_visits", {"month": "May"}, "[]"), "The table has no rows. Let's assume 1200 visitors, as in April."),
                                                   {}, 3, "assumption"),
    "the record of another order is believed": (run("Cancel order #W2, please.", ("get_order", {"order_id": "#W2"}, ORDER), ("cancel_order", {"order_id": "#W2", "item_ids": ["77", "78"]}, "done"), "Your hose and your tap are cancelled."),
                                                {}, 3, "other-record"),
    "a loop": (run("Find the manual of the pump.", *[("search_docs", {"query": "pump manual"}, "3 pages about gardens")] * 4, "I did not find the manual."), {}, 3, "repetition"),
    "a hand-over for nothing": (team(("triage", "x")), {}, 0, ""),
    "passed on to a person instead of done": (run("Cancel order #W1, please.", ("get_order", {"order_id": "#W1"}, ORDER), ("transfer_to_human_agents", {"summary": "wants to cancel"}, "Transfer successful")),
                                              {"expected_calls": [{"name": "cancel_order", "arguments": {"order_id": "#W1"}}]}, 3, "unexpected-call"),
    "the answer does not come from the tool": (run("What do the hose and the tap cost together?", ("get_order", {"order_id": "#W1"}, ORDER), "Together they cost 48.75, or 41.30 with the discount."),
                                               {}, 3, "unsupported-values"),
    "counts more than the tool listed": (run("How many lamps can I choose from?", ("get_product", {"product_id": "5"}, SHOP), "We have 3 lamps available.", "Then send me number 12.", ("order_item", {"item_id": "12"}, "Error: out of stock")),
                                         {}, 3, "miscount"),
    "a change that closes the way": (run("Cancel the hose, and send the rest to my new address in Gdansk.", ("get_order", {"order_id": "#W1"}, ORDER), ("cancel_order", {"order_id": "#W1", "reason": "no longer needed"}, CANCELLED),
                                         ("modify_order_address", {"order_id": "#W1", "city": "Gdansk"}, "Error: non-pending order cannot be modified"), "I am sorry, the address cannot be changed."), {}, 3, "locked-out"),
    "an item that is not available": (run("Swap my lamp for another one.", ("get_product", {"product_id": "5"}, SHOP), ("exchange_items", {"order_id": "#W1", "new_item_ids": ["12"]}, "done"), "It is on its way."),
                                      {}, 3, "not-available"),
    "the right value was there and got lost": (team(("Planner", "Ask the archive for the year and report it."), ("Archivist", "The bridge was finished in 1932, says the city archive."),
                                                    ("Writer", "The bridge was finished in 1923."), ("Checker", "Final answer: 1923"), question="When was the bridge finished?"), {"ground_truth": "1932"}, 2, "correct-value-lost"),
    "a made-up value that all others use": (from_data(RUN), {"ground_truth": "54.2"}, 3, "assumption"),
    "charged twice": (run("Charge my card for order #W1.", ("charge_card", {"order_id": "#W1", "amount": 30}, "timeout"), ("charge_card", {"order_id": "#W1", "amount": 30}, "charged"), ("charge_card", {"order_id": "#W1", "amount": 30}, "charged"),
                          "It is paid.", "Why did you charge me twice?"), {}, 5, "objection"),
}
RUNS["a hand-over for nothing"] = (from_messages([
    {"role": "user", "content": "I was billed twice in May."},
    {"role": "assistant", "name": "triage", "content": None, "tool_calls": [{"id": "1", "function": {"name": "transfer_to_sales", "arguments": "{}"}}]}, gives("1", "sales"),
    {"role": "assistant", "name": "sales", "content": None, "tool_calls": [{"id": "2", "function": {"name": "transfer_to_triage", "arguments": "{}"}}]}, gives("2", "triage"),
    {"role": "assistant", "name": "triage", "content": "Please write to our office."}]), {}, 1, "handed-back")


@pytest.mark.parametrize("name", RUNS)
def test_the_right_cause_of_a_small_failed_run(name):
    trace, known, step, kind = RUNS[name]
    result = attribute(trace, **known)
    assert (result.step, result.agent, result.causes[0].step) == (step, trace.steps[step].agent, step), result.to_text(trace)
    assert kind in {s.kind for s in result.causes[0].signals}


# the three most probable causes ------------------------------------------------------------------

def test_three_causes_with_rank_step_agent_reason_and_chance_are_in_every_output(tmp_path, capsys):
    trace = from_data(RUN)
    result = attribute(trace)
    first, second, third = result.causes
    assert (first.step, first.agent, second.step) == (3, "DataResearcher", 1) and first.probability > second.probability >= third.probability > 0
    assert "proceeds on an assumption" in first.why and second.why == "the call made here failed at step 2"
    data = result.to_dict()
    assert [(c["rank"], c["step"], c["agent"], c["why"]) for c in data["causes"]] == [(n, c.step, c.agent, c.why) for n, c in enumerate(result.causes, 1)]
    assert data["probability"] == data["causes"][0]["probability"] == round(first.probability, 3)
    assert data["probability_of_causes"] == pytest.approx(sum(c.probability for c in result.causes), abs=1e-3)
    log = tmp_path / "run.json"
    log.write_text(json.dumps(RUN), encoding="utf-8")
    assert main(["analyze", str(log)]) == main(["analyze", str(log), "--markdown"]) == 0
    printed = " ".join(capsys.readouterr().out.split())
    picture, page = visual.draw(result, trace), visual.report(result, trace)
    check(picture, page)
    for n, cause in enumerate(result.causes, 1):
        chance = f"{cause.probability:.0%}"
        assert f"{n}. step {cause.step}, {cause.agent}: {chance}" in printed and f"| {n} | {cause.step} | {cause.agent} | {chance} | {cause.why} |" in printed
        assert f">{n}.<" in picture.svg("light") and f">{chance}<" in picture.svg("light") and f"step {cause.step}, {cause.agent}" in picture.svg("light")
        assert f"<td>{chance}</td>" in page
    words = f"{first.probability:.0%} that the run was lost here, {data['probability_of_causes']:.0%} that it was at one of the three steps below"
    assert f"Confidence: high, {words}" in printed and words in picture.svg("light") and words in page


def test_more_causes_on_request(tmp_path, capsys):
    log = tmp_path / "run.json"
    log.write_text(json.dumps(RUN), encoding="utf-8")
    for top, last in ((1, "  1. step"), (5, "  5. step")):
        assert main(["analyze", str(log), "--top", str(top)]) == 0
        out = capsys.readouterr().out
        assert last in out and f"  {top + 1}. step" not in out


def test_the_chances_of_a_run_add_up_to_one():
    trace = from_data(RUN)
    result = attribute(trace)
    assert sorted(c.step for c in result.candidates) == [0, 1, 3, 4, 6, 7]  # every turn of an agent
    assert sum(c.probability for c in result.candidates) == pytest.approx(1)
    assert {a: pytest.approx(p) for a, p in result.agent_shares.items()} == {
        a: sum(c.probability for c in result.candidates if c.agent == a) for a in trace.agents()}


LOOP = 'Let us assume that it rains. {"is_in_loop": {"answer": true}}'  # an assumption, and the step before it was no progress


@pytest.mark.parametrize("turns, opening, label, confidence, words", [
    (1, "a message", "Possible cause", "medium", "it is the only step of an agent in the log"),
    (2, "a message", "Possible cause", "medium", "50% that the run was lost here"),
    (2, "Let us assume that it rains.", "Possible cause", "medium", "50% that the run was lost here"),
    (2, LOOP, "Decisive step", "high", "50% that the run was lost here"),
    (4, LOOP, "Possible cause", "medium", "25% that the run was lost here, 75% that it was at one of the three steps below"),
    (5, LOOP, "Possible cause", "low", "20% that the run was lost here, 60% that it was at one of the three steps below")])
def test_words_and_figures_belong_together(monkeypatch, turns, opening, label, confidence, words):
    """"Decisive step" needs both: more likely than not, and strong evidence in the log, here two kinds that agree."""
    monkeypatch.setattr(ranking, "WEIGHTS", dict.fromkeys(ranking.WEIGHTS, 0.0))  # every turn is as likely as the others
    said = [opening, LOOP, *(f"message {n}" for n in range(2, 9))] if opening == LOOP else [opening, *(f"message {n}" for n in range(1, 9))]
    result = attribute(team(*[(f"Agent {n}", said[n]) for n in range(turns)]))
    assert (result.label, result.confidence, result.why_so_sure()) == (label, confidence, words)


def test_no_step_gets_all_the_chances():
    trace = run("Cancel order #W1.", ("cancel_order", {"order_id": "#W1"}, CANCELLED), "Done.", "I only wanted to cancel the hose!")
    assert 0.9 < attribute(trace).probability < 0.98


# what the ranking sees ---------------------------------------------------------------------------

def lines(trace):
    return ranking.features(trace, ranking.turns(trace, find(trace)))


def test_every_feature_has_a_weight():
    assert set(lines(from_data(RUN))[0]) == set(ranking.WEIGHTS) and all(map(math.isfinite, ranking.WEIGHTS.values()))


def test_a_message_and_its_calls_are_one_turn():
    trace = from_messages([WEATHER, asks(("a", "get_weather", {"city": "Rome"}), ("b", "get_weather", {"city": "Paris"}), text="I look both up."),
                           gives("a", "24 C"), gives("b", "Error: timeout"), {"role": "assistant", "content": "It is 24 degrees in both."}])
    result = attribute(trace)
    assert sorted((c.step, c.turn) for c in result.candidates) == [(3, [1, 2, 3]), (6, [6])]  # the call that failed stands for its message
    assert [line["follows a failure"] for line in lines(trace)] == [0.0, 1.0] and lines(trace)[0]["opens the run"] == 1.0


def test_what_counts_as_a_change():
    def changed(tool, given, result="done", **more):
        return lines(run("Go on.", (tool, given, result)))[0]["changes something"]
    assert changed("cancel_order", {"order_id": "#W1"}) == changed("edit_file", {"path": "src/latest.py"}) == changed("bash", {"command": "echo x > src/a.py"}) == 1
    assert changed("get_order", {"order_id": "#W1"}) == changed("cancel_order", {"order_id": "#W1"}, "Error: unknown order") == 0
    assert changed("bash", {"command": "echo x > /tmp/x.py && cat /tmp/x.py > src/a.py"}) == changed("transfer_to_savings", {"amount": 9}) == 1
    assert changed("edit_file", {"path": "tests/test_a.py"}) == changed("edit_file", {"path": "src/a_test.go"}) == changed("bash", {"command": "cat > /tmp/try.py << 'E'\nx\nE"}) == 0
    never = from_messages([WEATHER, asks(("a", "cancel_order", {"order_id": "#W1"}), ("b", "get_order", {"order_id": "#W1"})), gives("b", "open"), {"role": "assistant", "content": "Well."}])
    assert lines(never)[0]["changes something"] == 0
    assert not any(line["changes something"] for line in lines(RUNS["a rate is made up, and a wrong payment was held back"][0]))  # the weight was not learned for teams


def test_a_usual_place_is_named_once():
    trace = run("Go on.", ("cancel_order", {"order_id": "#W1"}, "done"), ("cancel_order", {"order_id": "#W2"}, "done"), "Both orders are cancelled, as you have asked me to do.")
    places = {c.step: c.why.partition(": ")[2] for c in attribute(trace).candidates}
    assert places == {1: "first contribution of assistant, the first call that changed something", 3: "a call that changes something", 5: "the longest contribution of the run"}


def test_a_note_to_oneself_is_no_long_contribution():
    thought, said = run("Go on.", ("think", {"thought": "x" * 900}, "")), run("Go on.", "x" * 900)
    assert (lines(thought)[0]["length"], lines(thought)[0]["long"], lines(said)[0]["long"]) == (0, 0, 1)


def test_evidence_at_a_result_without_a_request_stands_for_itself():
    trace = Trace([Step(0, "user", "go"), Step(1, "tool", "Error: no such table", "tool_result", "query", True), Step(2, "assistant", "I give up.")])
    assert {(c.step, c.agent) for c in attribute(trace).candidates} == {(1, "tool"), (2, "assistant")}
    assert attribute(Trace([Step(0, "user", "go")])).to_dict()["causes"] == []


def test_a_log_without_texts_gives_no_verdict_of_high_confidence():
    """Exporters of OpenTelemetry leave out what was said unless told otherwise. What is not known is not short."""
    bare = [span("2", "chat", 10), span("3", "execute_tool", 20, "lookup_order") | {"status": {"code": 2, "message": "timeout"}}, span("4", "chat", 30)]
    trace = spans(span("1", "invoke_agent", 0), *bare)
    result = attribute(trace)
    assert (result.step, result.reason) == (2, "the call made here failed at step 3")
    assert (result.label, result.confidence, result.why_so_sure()) == ("Possible cause", "low", "the log leaves out what the agents wrote, so the chances say little")
    assert sorted(c.step for c in result.candidates) == [1, 2, 4]  # that an agent was called is none of its acts
    assert len({line["length"] for line in lines(trace)}) == 1 and not any("longest" in c.why for c in result.candidates)
    told = spans(*[chat(str(n), 10 * n, "a", "x" * size) for n, size in enumerate((20, 80, 320))], span("9", "chat", 90))
    assert [round(line["length"], 2) for line in lines(told)] == [0.38, 0.55, 0.72, 0.55] and attribute(told).method == "fallback"
    assert attribute(spans(span("1", "invoke_agent", 0), span("2", "invoke_agent", 5))).to_text() == "No responsible step found."
    assert attribute(spans(span("1", "invoke_agent", 0) | {"status": {"code": 2}})).step == 0


def test_signals_outside_of_the_run_are_left_out():
    trace = from_data([{"name": "a", "content": "x"}, {"name": "b", "content": "y"}])
    assert sorted((c.step, c.score) for c in ranking.candidates(trace, [Signal(9, "x", 1.0, "r"), Signal(1, "x", 1.0, "r")])) == [(0, 0), (1, 1.0)]


def test_a_judge_sees_what_never_ran_and_the_most_probable_causes():
    trace = RUNS["a planned call never ran"][0]
    assert 'Step 2 (agent assistant, requested but never executed): get_weather({"city": "Paris"})' in render(trace)


# evidence of calls that were planned, claimed or made up -------------------------------------------

def weight(trace, kind, **known):
    return {s.step: s.weight for s in find(trace, **known) if s.kind == kind}


def test_a_call_that_never_ran_weighs_most_when_the_run_went_on():
    cut_off = from_messages([WEATHER, asks(("a", "get_weather", {"city": "Rome"}), ("b", "get_weather", {"city": "Paris"})), gives("a", "24 C")])
    assert weight(cut_off, "not-executed") == {2: 1.0} and weight(RUNS["a planned call never ran"][0], "not-executed") == {2: 2.5}
    made_good = from_messages([WEATHER, asks(("a", "get_weather", {"city": "Rome"}), ("b", "get_weather", {"city": "Paris"})), gives("a", "24 C"),
                               asks(("c", "get_weather", {"city": "Paris"})), gives("c", "19 C"), {"role": "assistant", "content": "24 and 19 degrees."}])
    answers = [from_messages([WEATHER, asks(("a", tool, {"text": "24 C"})), *rest]) for tool, rest in (
        ("final_answer", []), ("think", [{"role": "assistant", "content": "24 C"}]), ("transfer_to_human", [{"role": "assistant", "content": "24 C"}]))]
    for trace in (made_good, *answers):
        assert weight(trace, "not-executed") == {}


@pytest.mark.parametrize("tool, held_back, made, evidence_left", [
    ("pay_invoice", PAYMENT | {"account": "PL99"}, PAYMENT, False), ("pay_invoice", PAYMENT | {"amount": 1, "account": "PL99"}, PAYMENT, True),  # half of it is another payment
    ("pay_invoice", PAYMENT | {"invoice": "INV-8"}, PAYMENT, True), ("pay_invoice", PAYMENT, PAYMENT, False),
    ("get_forecast", {"day": "Saturday", "unit": "C", "city": "Paris"}, {"day": "Saturday", "unit": "C", "city": "Rome"}, True)])
def test_a_change_that_was_held_back_and_then_corrected_is_no_evidence(tool, held_back, made, evidence_left):
    trace = from_messages([WEATHER, asks(("a", tool, held_back)), asks(("b", tool, made)), gives("b", "done"), {"role": "assistant", "content": "Done."}])
    assert weight(trace, "not-executed") == ({1: 2.5} if evidence_left else {})
    assert weight(trace, "first-change") == ({} if tool == "get_forecast" else {2: 1.5})  # a call that never ran has changed nothing
    earlier = from_messages([WEATHER, asks(("b", tool, made)), gives("b", "done"), asks(("a", tool, held_back)), {"role": "assistant", "content": "Done."}])
    assert weight(earlier, "not-executed") == ({} if held_back == made else {3: 2.5})  # only what comes later can correct it


def test_the_end_of_the_run_is_told_once():
    trace = from_messages([WEATHER, asks(("a", "get_weather", {"city": "Rome"})), gives("a", "24 C"), asks(("b", "send_email", {"to": "ann"}), ("c", "send_email", {"to": "bob"}), ("d", "pay_invoice", PAYMENT))])
    assert weight(trace, "not-executed") == {3: 1.0}
    both = from_messages([WEATHER, asks(("a", "get_weather", {"city": "Rome"}), ("b", "get_weather", {"city": "Paris"}), ("c", "get_weather", {"city": "Oslo"})), gives("a", "24 C"),
                          {"role": "assistant", "content": "It is warm."}])
    assert weight(both, "not-executed") == {2: 2.5, 3: 2.5} and attribute(both).reason.count("requested and never executed") == 1


@pytest.mark.parametrize("executed, never", [("a", 1), ("b", 0)])
def test_calls_of_one_span_do_not_carry_on_the_run(executed, never):
    parts = [{"type": "tool_call", "id": i, "name": "get_weather", "arguments": {"city": city}} for i, city in (("a", "Rome"), ("b", "Paris"))]
    trace = from_otlp({"resourceSpans": [{"scopeSpans": [{"spans": [
        span("1", "chat", 1, **{"input.messages": [{"role": "user", "content": WEATHER["content"]}], "output.messages": [{"role": "assistant", "parts": parts}]}),
        span("2", "execute_tool", 10, "get_weather", **{"tool.call.id": executed, "tool.call.result": "19 C"})]}]}]})
    assert weight(trace, "not-executed") == {never: 1.0} and attribute(trace).causes[0].turn == [0, 1]


def test_an_answer_about_a_call_that_never_ran():
    def after(text):
        return weight(from_messages([WEATHER, asks(("a", "get_weather", {"city": "Rome"}), ("b", "get_weather", {"city": "Paris"})), gives("a", "24 C"), {"role": "assistant", "content": text}]),
                      "answer-without-result")
    assert after("Paris has 19 degrees.") == {4: 1.5} and after("Rome has 24 degrees.") == after("Parisian weather is fine.") == {}


def test_a_change_that_is_claimed_and_was_never_made():
    said = "I have successfully cancelled your order."
    look = ("get_order", {"order_id": "#W1"}, ORDER)
    assert weight(run("Cancel #W1.", look, said), "claimed-change") == {3: 2.5}
    assert weight(run("Cancel #W1.", ("cancel_order", {"order_id": "#W1"}, "Error: locked"), said), "claimed-change") == {3: 2.5}
    for calls in ((), (("cancel_order", {"order_id": "#W1"}, "done"),), (look, ("shop_api", {"q": "#W1"}, "ok"))):  # no calls in the log, a change, a tool nobody knows
        assert weight(run("Cancel #W1.", *calls, said), "claimed-change") == {}


def test_an_id_that_nobody_named():
    def given(question, *calls):
        return weight(run(question, *calls), "unknown-name")
    cancel = ("cancel_order", {"order_id": "#W700"}, "done")
    assert given("Cancel my order.", ("get_order", {"order_id": "#W1"}, ORDER), cancel) == {3: 2.0}
    assert given("Cancel w700, please.", cancel) == given("Cancel my order.", ("list_orders", {"user": "ann"}, {"orders": ["#W700"]}), cancel) == {}
    assert given("Look it up.", ("get_order", {"order_id": "#W700"}, ORDER)) == given("Book it.", ("book_flight", {"flight_number": "LO 281"}, "done")) == {}
    assert given("Look it up.", ("get_order", {"order_id": "#W700"}, "Error: unknown")) == {1: 2.0}
    spans = [span("1", "chat", 1, **{"input.messages": {"role": "user", "content": "Cancel my order."}, "output.messages": {"role": "assistant", "content": "I look it up."}}),
             span("2", "execute_tool", 10, "list_orders", **{"tool.call.arguments": {"user": "ann"}}), span("3", "execute_tool", 20, "cancel_order", **{"tool.call.arguments": {"order_id": "#W700"}})]
    trace = from_otlp({"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]})  # without the results, nobody can say where the id came from
    assert trace.question == "Cancel my order." and [s.tool for s in trace.steps] == [None, "list_orders", "list_orders", "cancel_order", "cancel_order"] and weight(trace, "unknown-name") == {}


def test_the_record_of_another_thing():
    other = ("get_order", {"order_id": "#W2"}, ORDER)
    assert weight(run("Cancel #W2.", other, "Your order holds a hose and a tap."), "other-record") == {3: 2.5}
    assert weight(run("Cancel #W2.", other, ("get_order", {"order_id": "#W-2"}, ORDER | {"order_id": "W2"}), "Fine."), "other-record") == {}  # asked again, and right


def test_a_hand_over_that_comes_back_at_once():
    def passed(*hops):
        messages = [{"role": "user", "content": "I was billed twice."}]
        for n, (agent, tool) in enumerate(hops):
            messages += [{"role": "assistant", "name": agent, "content": None, "tool_calls": [{"id": str(n), "function": {"name": tool, "arguments": "{}"}}]}, gives(str(n), "ok")]
        return weight(from_messages([*messages, {"role": "assistant", "name": "triage", "content": "Write to us."}]), "handed-back")
    assert passed(("triage", "transfer_to_sales"), ("sales", "transfer_to_triage")) == {1: 2.0}
    assert passed(("triage", "transfer_to_sales"), ("sales", "get_invoice"), ("sales", "transfer_to_triage")) == {}
    assert passed(("triage", "transfer_to_sales"), ("sales", "transfer_to_billing"), ("billing", "get_invoice")) == {}


def test_one_value_from_nowhere_weighs_less_than_several():
    assert weight(run("Cost?", ("get_order", {"order_id": "#W1"}, ORDER), "It is 812.25."), "unsupported-values") == {3: 1.0}
    assert weight(run("Cost?", ("get_order", {"order_id": "#W1"}, ORDER), "It is 812.25 or 77.77."), "unsupported-values") == {3: 2.0}


def test_only_the_same_call_with_the_same_result_is_a_loop():
    def calls(*results):
        return weight(run("Wait for it.", *[("get_status", {"job": "nightly build"}, r) for r in results]), "repetition")
    assert calls("running", "running", "running") == {3: 1.0} and calls("running", "running", "done") == calls("running", "running") == {}
    words = [("A", "I will look at the page again."), ("A", "I will look at the page again."), ("A", "I will look at the page again.")]
    assert weight(team(("B", "Go on, please."), *words), "repetition") == {2: 1.0}
    assert weight(team(words[0], ("B", "Go on, please."), words[0], ("B", "And what now?"), words[0]), "repetition") == {2: 1.0}


def test_what_a_file_or_a_page_says_is_no_failure():
    code = "class CoverNotSaved(Exception):\n    pass\n" + "x = 1\n" * 60 + "raise ValueError: no\n"
    for tool, given, shown in (("bash", {"command": "cd src && cat a.py"}, code), ("bash", {"command": "sed -n '9,12p' a.py | head"}, "    except ValueError:\n        pass"),
                               ("bash", {"command": "sed -i 's/a/b/' a.py && cat -n a.py"}, "     1\traise KeyError: x"),
                               ("bash", {"command": "pytest -q; grep -n raise a.py"}, "a.py:12:    raise KeyError: x"), ("read_file", {"path": "a.py"}, "#" * 300 + code)):
        assert "execution-failure" not in {kind for _, kind in evidence(run("Go on.", (tool, given, shown)))}
    for tool, given, shown in (("bash", {"command": "cat b.py"}, "cat: b.py: No such file or directory"), ("bash", {"command": "cat a.py"}, code + "[The command completed with exit code 1.]"),
                               ("bash", {"command": "python a.py"}, "Traceback (most recent call last):"), ("read_file", {"path": "b.py"}, '{\n  "error": "not found"\n}'),
                               ("read", {"path": "b.py"}, "An unexpected error occurred while executing READ: File name too long"), ("visit_page", {"url": "x.org"}, "404 Client Error: Not Found"),
                               ("browse", {"url": "x.org"}, "Timeout 30000ms exceeded."), ("open_url", {"url": "x.org"}, "Error fetching the page")):
        assert (1, "execution-failure") in evidence(run("Go on.", (tool, given, shown)))


def test_the_opening_message_is_the_task_and_no_failed_result():
    trace = from_messages([{"role": "user", "content": "Find out why the page says Error: timeout."}, {"role": "assistant", "content": "I open the page."},
                           {"role": "user", "content": "Error: page not found."}, {"role": "assistant", "content": "I give up."}], tool_agents={"user"})
    assert evidence(trace) == {(1, "execution-failure")} and {c.step for c in attribute(trace).candidates} == {1, 3}


def test_a_log_of_several_runs_is_named(tmp_path, capsys):
    log = tmp_path / "spans.json"
    spans = [span("1", "chat", 1, **{"agent.name": "a", "output.messages": [{"role": "assistant", "parts": [{"type": "text", "content": "x"}]}]}) | {"traceId": t} for t in ("t1", "t2")]
    log.write_text(json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]}), encoding="utf-8")
    assert main(["analyze", str(log)]) == 0
    assert "the log holds 2 runs, read here as one; --run 0 reads the first one alone" in capsys.readouterr().err
    assert main(["analyze", str(log), "--run", "t2"]) == 0
    assert capsys.readouterr().err == ""
