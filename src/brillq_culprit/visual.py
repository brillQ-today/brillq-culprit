"""The picture and the report of a failed run: who did what, and the step after which it was lost."""

from __future__ import annotations

from itertools import pairwise

from ._stage import Stage, cell, fit, grid, listing, page, section, text_width, wrap
from .attribute import Attribution
from .trace import Trace

_KINDS = {"unsupported-values": "values nobody had measured", "assumption": "goes on with an assumption",
          "execution-failure": "the call failed", "empty-result": "the call found nothing", "ignored-failure": "treats a failure as done",
          "cannot-access": "cannot get the information", "wrong-value-origin": "the wrong value starts here",
          "not-executed": "requested, never executed", "answer-without-result": "answers without a result", "claimed-change": "claims a change nobody made",
          "unknown-name": "an id from nowhere", "other-record": "the record of another thing", "handed-back": "passed on for nothing",
          "repetition": "the same again", "no-progress": "no progress from here",
          "correct-value-lost": "the right value was at hand", "locked-out": "after this, the way was closed",
          "already-so": "asks for what is there already", "objection": "the user objects to this", "miscount": "more than the tools list",
          "not-available": "uses what is not available", "unexpected-call": "not the call that was expected",
          "missing-call": "the expected call is missing", "first-change": "the first change", "hand-over": "passed on to a person",
          "first-contribution": "its first contribution"}


def draw(result: Attribution, trace: Trace) -> Stage:
    """Draw the run as one line through the lanes of its agents; it turns red after the named step. Below it stand
    the chances of every turn and the three most probable causes."""
    steps = trace.steps
    decisive = result.step
    causes = result.causes if decisive is not None else []
    chosen = causes[0] if causes else None
    if decisive is None:
        verdict, marked, under = "No responsible step found.", "", result.reason
    else:
        marked = f"Step {decisive}, {fit(result.agent or '', 420, 38)}"
        shown = chosen is None or chosen.evidence > 0
        verdict = f"{marked}: " + ("this is where the run was lost." if result.method == "confirmed" else "most likely lost here." if result.label == "Decisive step"
                                   else "a possible cause." if shown else "a possible cause. Nothing in the log shows a mistake there.")
        under = f"Confidence: {result.confidence}, {result.why_so_sure()}"
    lanes = list(dict.fromkeys(s.agent for s in steps))
    if len(lanes) > 7:
        busy = sorted(lanes, key=lambda a: (a != result.agent, -sum(s.agent == a for s in steps)))[:6]
        lanes = [a for a in lanes if a in busy]
    others = any(s.agent not in lanes for s in steps)
    rows = len(lanes) + others
    gap = min(74.0, 330 / max(1, rows))
    left, right = 262.0, 1120.0
    named = [f"step {cause.step}, {fit(cause.agent, 200, 17)}" for cause in causes]
    reasons = [wrap(cause.why, right + 14 - left - text_width(name, 17) - 8, 16, lines=2) for cause, name in zip(causes, named)]
    stage = Stage(1200, int(362 + gap * rows + sum(12 + 22 * len(reason) for reason in reasons)), f"brillQ Culprit: {verdict}", "The steps of the run in the lanes of its agents, how likely each of them is "
                  "the cause, and the three most probable causes with the reasons.")
    top = stage.heading("Culprit", verdict, marked, under, "bad") + 34

    def lane(agent: str) -> float:
        return top + 34 + gap * (lanes.index(agent) if agent in lanes else len(lanes))

    def across(index: int) -> float:
        return left + (right - left) * (index + 0.5) / max(1, len(steps))

    for name in [*lanes, *(["others"] if others else [])]:
        y = lane(name)
        stage.text(60, y + 5, name, 16, at=0.2, limit=180, colour="ink" if name != result.agent or decisive is None else "red")
        stage.line((left - 10, y), (right + 14, y), "faint", 1.4, 0.2)
    bottom = lane("others" if others else lanes[-1]) if steps else top
    if decisive is not None and decisive < len(steps) - 1:
        x = (across(decisive) + across(decisive + 1)) / 2
        stage.hatch(x, top + 6, right + 14 - x, bottom + 26 - top - 6, "redwash", 2.0, 13)
    pace = 1.6 / max(1, len(steps))
    for here, following in pairwise(steps):
        lost = decisive is not None and here.index >= decisive
        start, end = (across(here.index), lane(here.agent)), (across(following.index), lane(following.agent))
        at = 0.5 + pace * here.index
        if lost:
            stage.line(start, end, "red", 2.4, at + 0.6, dashed="6 7")
        else:
            stage.line(start, end, "ink", 2.2, at, 0.25)
    radius = max(4.0, min(17.0, (right - left) / max(1, len(steps)) * 0.36))
    for step in steps:
        x, y, at = across(step.index), lane(step.agent), 0.5 + pace * step.index
        lost = decisive is not None and step.index > decisive
        colour = "red" if step.index == decisive else "card" if not lost else "redwash"
        stage.dot((x, y), radius, colour, at + (0.6 if lost else 0), "red" if lost or step.index == decisive else "ink")
        if radius > 11:
            stage.text(x, y + 5, str(step.index), 14, "mono", "card" if step.index == decisive else "ink", "middle", at + (0.6 if lost else 0))
        if (step.error or step.never_ran) and step.index != decisive:
            stage.cross(x + radius + 7, y - radius - 3, 10, "red", at + 0.2)
    base = bottom + 122
    if causes:
        most = max(c.probability for c in result.candidates)
        stage.text(60, base - 8, "how likely", 16, colour="soft", at=1.2)
        stage.line((left - 10, base), (right + 14, base), "ink", 1.6, 1.2)
        wide = max(4.0, min(30.0, (right - left) / len(steps) * 0.5))
        for candidate in result.candidates:
            tall = 46 * candidate.probability / most
            if tall > 1.5 or candidate in causes:
                stage.box(across(candidate.step) - wide / 2, base - tall, wide, tall, "ink", "red" if candidate is chosen else "gold", 1.4, 1.5)
        y = base + 46
        for n, (cause, name, reason) in enumerate(zip(causes, named, reasons)):
            colour, at = "red" if n == 0 else "ink", 1.7 + 0.15 * n
            stage.text(60, y, f"{n + 1}.", 17, colour=colour, at=at)
            stage.text(left - 10 - 110, y, f"{cause.probability:.0%}", 17, "mono", colour, "end", at)
            used = stage.text(left - 10, y, name, 17, colour=colour, at=at)
            for row in reason:
                stage.text(left + used + 8, y, row, 16, colour="soft", at=at)
                y += 22
            y += 12
    if decisive is not None:
        x, y = across(decisive), lane(steps[decisive].agent)
        stage.loop(x - radius - 13, y - radius - 12, 2 * radius + 26, 2 * radius + 24, "red", 1.9)
        kinds = [_KINDS.get(s.kind, s.kind.replace("-", " ")) for s in sorted(chosen.signals, key=lambda s: -s.weight)] if chosen else []
        words = kinds[:1] or [chosen.place if chosen and chosen.place else "the most likely place"]
        wide_note = max(text_width(w, 27, "hand") for w in words)
        nodes = [(across(s.index), lane(s.agent)) for s in steps[max(0, decisive - 40): decisive + 41]]
        trail = [(a[0] + (b[0] - a[0]) * part / 8, a[1] + (b[1] - a[1]) * part / 8) for a, b in pairwise(nodes) for part in range(9)]

        def crowd(place: tuple[int, float]) -> int:
            """How much of the drawing the note would cover there."""
            side, line = place
            near, far = x + side * (radius + 24), x + side * (radius + 36 + wide_note)
            if not left - 60 < far < right + 24:
                return 10_000
            return sum(min(near, far) < px < max(near, far) and line - 34 < py < line + 16 for px, py in trail)

        side, line = min([(1, y - radius - 12), (-1, y - radius - 12), (1, y + radius + 28), (-1, y + radius + 28)], key=crowd)
        stage.note(x + side * (radius + 30), line, words, 27, "red", 2.3, anchor="start" if side > 0 else "end")
        if decisive < len(steps) - 1:
            follows = "everything after it builds on the mistake" if result.label == "Decisive step" else "what follows may build on it"
            half = text_width(follows, 25, "hand") / 2
            stage.note(min(right - half, (across(decisive + 1) + right) / 2), bottom + 50, follows, 25, "red", 2.7, -1.5, "middle")
    return stage


def report(result: Attribution, trace: Trace) -> str:
    """The HTML report: the picture, the ranked causes with their evidence and the whole run."""
    facts: list[tuple[str, object]] = [(result.label, "none" if result.step is None else result.step),
                                       ("Agent", result.agent or "none"),
                                       ("Confidence", "none" if result.step is None else f"{result.confidence}: {result.why_so_sure()}"),
                                       *([("Note", result.note)] if result.note else []),
                                       ("Steps in the run", len(trace)),
                                       ("Agents", len(trace.agents())), ("Method", result.method)]
    causes = result.causes
    ranked = [[cell(n), cell(c.step, "bad" if c is causes[0] else ""), cell(c.agent), cell(f"{c.probability:.0%}"), cell(c.why)]
              for n, c in enumerate([*causes, *(c for c in result.candidates if c.signals and c not in causes)], 1)]
    sections = []
    if trace.question:
        sections.append(section("The task", f"<p>{cell(trace.question)}</p>"))
    if ranked:
        sections.append(section("Most probable causes", grid(["", "Step", "Agent", "How likely", "Why"], ranked)))
    if result.agent_shares:
        shares = sorted(result.agent_shares.items(), key=lambda kv: -kv[1])
        sections.append(section("By agent", grid(["Agent", "How likely"], [[cell(a), cell(f"{v:.0%}")] for a, v in shares])))
    if result.step is not None and 0 <= result.step < len(trace):
        sections.append(section(f"Step {result.step} in full", listing(trace.steps[result.step].content)))
    run = [[cell(s.index, "bad" if s.index == result.step else ""), cell(s.agent), cell(fit(s.content, 5200, 15)),
            cell("failed" if s.error else "not executed", "bad") if s.error or s.never_ran else ""] for s in trace.steps]
    sections.append(section("The run", grid(["Step", "Agent", "What it said", ""], run)))
    return page(draw(result, trace), facts, sections, "brillq-culprit")
