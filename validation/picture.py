"""Draws the measured figures for the README, from results.json: docs/measured-*.svg, and docs/measured-phone-*.svg for narrow screens.

    python validation/picture.py

The library has to be installed (pip install -e .). A test compares the pictures in docs with what this file draws.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, NamedTuple

from brillq_culprit._stage import Stage, text_width, wrap

ROOT = Path(__file__).resolve().parent.parent
RESULTS = json.loads((ROOT / "validation" / "results.json").read_text(encoding="utf-8"))


class Bar(NamedTuple):
    """A share in percent with its 95% confidence interval. The bars of others, for comparison, are grey."""

    label: str
    percent: float
    low: float
    high: float
    own: bool = True


class Group(NamedTuple):
    title: str
    about: str
    bars: list[Bar]


def share(rows: list[dict[str, Any]]) -> tuple[float, float, float]:
    """The share over several rows of results.json, in percent, with the interval by Wilson's formula. Several runs on
    one problem count as fewer."""
    part, cases, z = sum(row["hits"] for row in rows) / sum(row["n"] for row in rows), sum(row["counts_as"] for row in rows), 1.959964
    middle, spread = part + z * z / (2 * cases), z * math.sqrt(part * (1 - part) / cases + z * z / (4 * cases * cases))
    low, high = (100 * (middle + side * spread) / (1 + z * z / cases) for side in (-1, 1))
    return 100 * part, max(0.0, low), min(100.0, high)


NAME = "Culprit"
BLIND = RESULTS["blind"]["collections"]
ALL = RESULTS["blind"]["all"]
RULES = {"the longest steps": "the three longest steps", "the first steps after the opening one": "the first three steps",
         "the calls that changed something": "the first three changes"}


def three(title: str, rule: str, *parts: dict[str, Any], about: str = "", chance: bool = True) -> Group:
    """How often the marked step is among the three of Culprit, and of the best simple rule there."""
    rows = [part["first_three"] for part in parts]
    drawn = 100 * sum(row["random"]["share"] * row["random"]["n"] for row in rows) / sum(row["random"]["n"] for row in rows)
    return Group(title, f"{sum(part['runs'] for part in parts)} " + (about or f"runs, {parts[0]['steps_of_agents']['median']:g} steps at the median"), [
        Bar("brillQ Culprit", *share([row["brillQ Culprit"] for row in rows])), Bar(RULES[rule], *share([row[rule] for row in rows]), own=False),
        *([Bar("three steps drawn by chance", drawn, drawn, drawn, own=False)] if chance else [])])


TOLD = {row["from"]: row for row in ALL["said_and_true"]["first_three"][1:]}
GROUPS = [
    three("All kinds of work together", "the longest steps", ALL),
    three("Customer service in an airline", "the longest steps", BLIND["TrajErrBench, airline"]),
    three("Coding", "the longest steps", BLIND["TrajErrBench, coding"]),
    three("Research questions", "the first steps after the opening one", BLIND["AgentErrorBench, gaia"]),
    three("One-line actions in a game or a shop", "the first steps after the opening one", RESULTS["blind"]["other_kinds_of_work"]),
    Group("How sure it is, and how often it is right", f"the same {ALL['runs']} runs", [
        Bar(f"{words}, on average {100 * TOLD[low]['said']:.0f}%", *share([TOLD[low]]))
        for low, words in ((0.75, "it says 75% or more"), (0.5, "it says 50% to 75%"), (0.0, "it says less than 50%"))]),
    three("The wrong decision that worked", "the calls that changed something", *RESULTS["wrong_decisions_airline"].values(),
          about="failed airline runs; the wrong change went through", chance=False),
]
MARKED = f"{100 * ALL['first_three']['brillQ Culprit']['share']:.0f} of 100 runs"
VERDICT = f"In {MARKED} the step that people marked is among its three causes."
WHOSE = f"Without a language model, on {ALL['runs']} failed runs that no rule and no weight was chosen with."
WEAK = "Missed:"
MISSED = "mistakes in runs of one-line actions. There it is no better than chance."
SOURCE = ("Data and marks: TrajErrBench (2026) and AgentErrorBench (2025); for the last group tau-bench and tau2-bench, "
          "which were measured before. Measured by brillQ.")


def _bar(stage: Stage, bar: Bar, left: float, full: float, y: float, at: float) -> None:
    """A bar with its confidence interval and its figure."""
    colour, paint = ("ink", "mark") if bar.own else ("soft", "faint")
    stage.line((left, y), (left + full, y), "faint", 1.4, at)
    width = full * bar.percent / 100
    if width > 30:
        stage.highlight(left + 4, y - 12, width - 8, 24, paint, at + 0.2)
    elif width:
        stage.area([(left, y - 12), (left + width, y - 12), (left + width, y + 12), (left, y + 12)], paint, at + 0.2)
    if bar.low < bar.high:  # what chance can be expected to do has no interval
        stage.path(f"M{left + full * bar.low / 100:.1f} {y:.1f}H{left + full * bar.high / 100:.1f}", colour, 2.2, at + 0.6, 0.3)
        for edge in (bar.low, bar.high):
            stage.path(f"M{left + full * edge / 100:.1f} {y - 6:.1f}v12", colour, 2.2, at + 0.8, 0.1)
    stage.text(left + full + 24, y + 8, f"{bar.percent:.1f}%", 24 if bar.own else 21, colour=colour, at=at + 0.7)


def draw(phone: bool = False) -> Stage:
    """The verdict in large type, then a bar for every figure with its confidence interval. The picture for phones is
    half as wide: every label stands above its bar, so that the type stays large enough to read."""
    room, left, full = (520, 60.0, 400.0) if phone else (1080, 470.0, 530.0)
    stage = Stage(room + 120, 0, f"{NAME}: {VERDICT}", describe())
    y = stage.heading(NAME, VERDICT, MARKED, "" if phone else WHOSE, limit=room) + 46
    if phone:
        for line in wrap(WHOSE, room, 19, lines=9):
            stage.text(60, y - 34, line, 19, colour="soft", at=0.3)
            y += 26
        y += 6
    at = 0.5
    for group in GROUPS:
        stage.text(60, y, group.title, 24, at=at)
        if phone:
            for line in wrap(group.about, room, 19, lines=9):
                y += 26
                stage.text(60, y, line, 19, colour="soft", at=at)
        else:
            stage.text(60 + text_width(group.title, 24) + 14, y, group.about, 17, colour="soft", at=at)
        y += 40
        for bar in group.bars:
            colour = "ink" if bar.own else "soft"
            if phone:
                stage.text(60, y, bar.label, 19, colour=colour, at=at)
                y += 27
            else:
                stage.text(left - 18, y + 7, bar.label, 19, colour=colour, anchor="end", at=at)
            _bar(stage, bar, left, full, y, at)
            y, at = y + 42, at + 0.22
        y += 32 if not phone else 22
    stage.line((60, y - 24), (60 + room, y - 24), "faint", 1.4, at)
    margin = 60 + text_width(WEAK, 29, "hand") + 12
    stage.text(60, y + 14, WEAK, 29, "hand", "red", at=at + 0.2)
    for line in wrap(MISSED, 60 + room - margin, 29, "hand", lines=9):
        stage.text(margin, y + 14, line, 29, "hand", at=at + 0.3)
        y += 32
    size = 19 if phone else 16
    y += 8 if phone else 0
    for line in wrap(f"{SOURCE} The thin lines are 95% confidence intervals.", room, size, lines=9):
        stage.text(60, y + 18, line, size, colour="soft", at=at + 0.4)
        y += 26
    stage.height = round(y + 24)
    return stage


def describe() -> str:
    """The figures in words, for people who do not see the picture."""
    return " ".join(f"{group.title} ({group.about}): " + "; ".join(f"{bar.label}: {bar.percent:.1f}%" for bar in group.bars) + "."
                    for group in GROUPS) + f" {WEAK} {MISSED}"


if __name__ == "__main__":
    for theme in ("light", "dark"):
        for name, phone in (("measured", False), ("measured-phone", True)):
            (ROOT / "docs" / f"{name}-{theme}.svg").write_text(draw(phone).svg(theme), encoding="utf-8", newline="\n")
    print(describe())
