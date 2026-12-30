"""The picture and the report of this library, drawn from ordinary, empty, large and hostile data."""

import json

from test_report import EVIL, check

from brillq_culprit import visual
from brillq_culprit.attribute import attribute
from brillq_culprit.cli import main
from brillq_culprit.demo import RUN
from brillq_culprit.trace import from_data


def both(history):
    trace = from_data({"question": "q", "history": history})
    result = attribute(trace)
    stage, html = visual.draw(result, trace), visual.report(result, trace)
    check(stage, html)
    return stage.svg("light"), html


def test_the_decisive_step_is_named_and_what_follows_is_marked():
    picture, html = both(RUN["history"])
    assert "Step 3, DataResearcher" in picture and "everything after it" in picture
    assert "<td" in html and "Computer_terminal" in html


def test_a_run_without_evidence():
    picture, _ = both([{"name": "a", "content": "hi"}])
    assert "No responsible step found" in picture


def test_a_long_run_with_many_agents_and_hostile_names():
    both([{"name": f"Agent{i % 12}{EVIL}", "content": EVIL + ("Let's assume 5551, 7772" if i == 200 else "")} for i in range(300)])


def test_analyze_saves_the_report(tmp_path, capsys):
    run = tmp_path / "run.json"
    run.write_text(json.dumps(RUN), encoding="utf-8")
    assert main(["analyze", str(run), "--json", "--report", str(tmp_path / "r.html")]) == 0
    assert json.loads(capsys.readouterr().out)["step"] == 3
    assert "Step 3, DataResearcher" in (tmp_path / "r.html").read_text(encoding="utf-8")
