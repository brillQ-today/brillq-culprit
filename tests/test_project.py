"""The documents of the repository: one version everywhere, and links that lead somewhere."""

import json
import re
import runpy
from html import unescape
from pathlib import Path
from urllib.parse import unquote

import pytest

import brillq_culprit
from brillq_culprit import attribute, load, visual
from brillq_culprit.cli import main

ROOT = Path(__file__).resolve().parent.parent


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_the_version_is_the_same_everywhere():
    stated = re.search(r'^version = "([^"]+)"', read("pyproject.toml"), re.M)[1]
    assert brillq_culprit.__version__ == stated
    assert f"\nversion: {stated}\n" in read("CITATION.cff")
    assert f"\n## {stated}" in read("CHANGELOG.md")


@pytest.mark.skipif(not (ROOT / ".github").is_dir(), reason="the source archive has no pictures")
@pytest.mark.parametrize("name", ["README.md", "SECURITY.md", "CONTRIBUTING.md", "CHANGELOG.md"])
def test_links_lead_somewhere(name):
    text = re.sub(r"(?ms)^```.*?^```", "", read(name))
    targets = [*re.findall(r"\]\(([^)\s]+)\)", text), *re.findall(r'(?:href|src|srcset)="([^"]+)"', text)]
    files = {unquote(target.split("#")[0]) for target in targets if not re.match(r"(https?|mailto):|#", target)}
    assert sorted(file for file in files if not (ROOT / file).exists()) == []
    headings = {re.sub(r"[^\w\- ]", "", line.lower()).replace(" ", "-") for line in re.findall(r"^#+ (.+)$", text, re.M)}
    assert {target[1:] for target in targets if target.startswith("#")} <= headings


def test_the_readme_shows_what_the_tool_prints(monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    shown = re.findall(r"(?m)^\$ brillq-culprit (analyze examples/.+)\n((?:(?!```|\$ ).*\n)+)", read("README.md"))
    assert len(shown) == 2
    for command, output in shown:  # the whole output, or the beginning of it
        assert main(command.split()) == 0
        assert capsys.readouterr().out.startswith(output)


@pytest.mark.skipif(not (ROOT / "docs").is_dir(), reason="the source archive has no pictures")
@pytest.mark.parametrize("name, run", [("result", "rainfall-run"), ("more", "two-cities-run")])
def test_the_pictures_of_the_examples_are_what_the_tool_draws(name, run):
    trace = load(ROOT / "examples" / f"{run}.json")
    for theme in ("light", "dark"):
        assert read(f"docs/{name}-{theme}.svg") == visual.draw(attribute(trace), trace).svg(theme)


@pytest.mark.skipif(not (ROOT / "validation").is_dir(), reason="the source archive has no measurement")
def test_the_measured_figures_are_shown_as_they_are():
    picture = runpy.run_path(str(ROOT / "validation" / "picture.py"))
    for theme in ("light", "dark"):
        for name, phone in (("measured", False), ("measured-phone", True)):
            assert read(f"docs/{name}-{theme}.svg") == picture["draw"](phone).svg(theme), "python validation/picture.py draws it again"
    means = json.loads(read("validation/results.json"))["blind"]
    for measure, by_method in means["mean_of_the_collections"].items():  # from hits and n, so that no share is rounded twice
        parts = [collection[measure]["brillQ Culprit"] for collection in means["collections"].values()]
        assert by_method["brillQ Culprit"] == pytest.approx(sum(part["hits"] / part["n"] for part in parts) / len(parts), abs=1e-6)
    section = unescape(re.search(r"(?s)## 📏 Measured on data made by others\n.*?(?=\n## )", read("README.md"))[0]).replace('width="100%"', "")
    assert f"{picture['VERDICT']} {picture['describe']()}" in section
    percentages = re.compile(r"\d+(?:\.\d+)?%")
    assert set(percentages.findall(section)) <= set(percentages.findall(picture["describe"]() + read("validation/README.md")))
