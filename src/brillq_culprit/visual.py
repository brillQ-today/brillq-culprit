"""The picture and the report of a failed run: who did what, and the step after which it was lost."""

from __future__ import annotations

from itertools import pairwise

from ._stage import Stage, cell, fit, grid, listing, page, section, text_width
from .attribute import Attribution
from .trace import Trace

_KINDS = {"unsupported-values": "values nobody had measured", "assumption": "goes on with an assumption",
          "execution-failure": "the call failed", "empty-result": "the call found nothing", "ignored-failure": "treats a failure as done",
          "cannot-access": "cannot get the information", "wrong-value-origin": "the wrong value starts here",
          "correct-value-lost": "the right value was at hand", "locked-out": "after this, the way was closed",
          "already-so": "asks for what is there already", "objection": "the user objects to this", "miscount": "more than the tools list",
          "not-available": "uses what is not available", "unexpected-call": "not the call that was expected",
          "missing-call": "the expected call is missing", "first-change": "the first change", "hand-over": "passed on to a person",
          "first-contribution": "its first contribution"}


def _has_evidence(result: Attribution) -> bool:
    return any(candidate.evidence for candidate in result.candidates)


def draw(result: Attribution, trace: Trace) -> Stage:
    """Draw the run as one line through the lanes of its agents; it turns red after the decisive step."""
    steps = trace.steps
    decisive = result.step
    if decisive is None:
        verdict, marked, under = "No responsible step found.", "", result.reason
    else:
        marked = f"Step {decisive}, {fit(result.agent or '', 420, 38)}"
        verdict = f"{marked}: " + ("this is where the run was lost." if result.confidence != "low"
                                   else "a possible cause. Nothing in the log shows a mistake." if result.method == "fallback"
                                   else "a possible cause. The evidence is weak.")
        under = result.reason
    lanes = list(dict.fromkeys(s.agent for s in steps))
    if len(lanes) > 7:
        busy = sorted(lanes, key=lambda a: (a != result.agent, -sum(s.agent == a for s in steps)))[:6]
        lanes = [a for a in lanes if a in busy]
    others = any(s.agent not in lanes for s in steps)
    rows = len(lanes) + others
    gap = min(74.0, 330 / max(1, rows))
    stage = Stage(1200, int(362 + gap * rows), f"brillQ Culprit: {verdict}", "The steps of the run in the lanes of its agents, with the evidence at each step.")
    top = stage.heading("Culprit", verdict, marked, under, "bad") + 34
    left, right = 262.0, 1120.0
    scores = {c.step: c.score for c in result.candidates}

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
        if step.error and step.index != decisive:
            stage.cross(x + radius + 7, y - radius - 3, 10, "red", at + 0.2)
    base = bottom + 122
    if scores:
        strongest = max(scores.values()) or 1.0
        stage.text(60, base - 8, "evidence" if _has_evidence(result) else "usual places", 16, colour="soft", at=1.2)
        stage.line((left - 10, base), (right + 14, base), "ink", 1.6, 1.2)
        wide = max(4.0, min(30.0, (right - left) / len(steps) * 0.5))
        for index, score in scores.items():
            tall = 52 * score / strongest
            stage.box(across(index) - wide / 2, base - tall, wide, tall, "ink", "red" if index == decisive else "gold", 1.4, 1.5)
    if decisive is not None:
        x, y = across(decisive), lane(steps[decisive].agent)
        stage.loop(x - radius - 13, y - radius - 12, 2 * radius + 26, 2 * radius + 24, "red", 1.9)
        chosen = next((c for c in result.candidates if c.step == decisive), None)
        kinds = [_KINDS.get(s.kind, s.kind.replace("-", " ")) for s in sorted(chosen.signals, key=lambda s: -s.weight)] if chosen else []
        words = list(dict.fromkeys(kinds))[:1] or ["the first mistake"]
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
            follows = "everything after it builds on the mistake" if result.confidence != "low" else "what follows may build on it"
            half = text_width(follows, 25, "hand") / 2
            stage.note(min(right - half, (across(decisive + 1) + right) / 2), bottom + 50, follows, 25, "red", 2.7, -1.5, "middle")
    return stage


def report(result: Attribution, trace: Trace) -> str:
    """The HTML report: the picture, the ranked candidates with their evidence and the whole run."""
    facts: list[tuple[str, object]] = [(result.label, "none" if result.step is None else result.step),
                                       ("Agent", result.agent or "none"),
                                       ("Confidence", "none" if result.step is None else f"{result.confidence}: {result.why_so_sure()}"),
                                       ("Steps in the run", len(trace)),
                                       ("Agents", len(trace.agents())), ("Method", result.method)]
    ranked = []
    for candidate in result.candidates:
        reasons = "<br>".join(cell(f"{s.reason} ({s.weight:g})") for s in candidate.signals)
        ranked.append([cell(candidate.step, "bad" if candidate.step == result.step else ""), cell(candidate.agent), cell(f"{candidate.score:.1f}"), reasons])
    sections = []
    if trace.question:
        sections.append(section("The task", f"<p>{cell(trace.question)}</p>"))
    if ranked:
        title = "Evidence, strongest first" if _has_evidence(result) else "The usual places, likeliest first"
        sections.append(section(title, grid(["Step", "Agent", "Score", "Why"], ranked)))
    if result.agent_shares:
        shares = sorted(result.agent_shares.items(), key=lambda kv: -kv[1])
        sections.append(section("Share of the evidence", grid(["Agent", "Share"], [[cell(a), cell(f"{v:.0%}")] for a, v in shares])))
    if result.step is not None and 0 <= result.step < len(trace):
        sections.append(section(f"Step {result.step} in full", listing(trace.steps[result.step].content)))
    run = [[cell(s.index, "bad" if s.index == result.step else ""), cell(s.agent), cell(fit(s.content, 5200, 15)),
            cell("failed", "bad") if s.error else ""] for s in trace.steps]
    sections.append(section("The run", grid(["Step", "Agent", "What it said", ""], run)))
    return page(draw(result, trace), facts, sections, "brillq-culprit")
