"""What `check` says about the whole-line marks: a line that is a mark, and does
not mean what it was written for.

- **A divider whose options fell back**: a `|||` line made of the divider's own
  characters that is not a valid one is laid out as a bare `|||`.
- **A leftover `:::`**: plain text, not a row divider. A line of colons shaped
  like a divider names `|||`, options kept.
- **An unmatched bracket**: a `[` line nothing closes, or a `]` line that closes
  nothing (brackets hold a group). It prints as text, and the group it
  was written for is not made.
- **A line before the next section**: in a group whose top rank holds several
  headings, a line written right above one of them, after the section before
  and with no ``<<<`` closing it, draws at the end of that section, not above
  the next heading. One group per card (``][``) was likely meant.
- **A return with nothing to leave**: a ``<<<`` where no heading section is
  open (at the page's top level or a group's, before any heading, or past the
  last one an earlier ``<<<`` left) does nothing.

Read off the lines, not the tree: a mark is gone by the time the tree exists.
Fenced code is skipped, where a line is only text.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import NamedTuple

from md2ui.pipeline.grouper_block_splits import SECTION_STOP_RE, divider_fell_back
from md2ui.pipeline.grouper_link_scan import _scan_links
from md2ui.pipeline.grouper_groups import scan_groups
from md2ui.pipeline.grouper_types import _BracketConstruct


def prose_lines(markdown: str) -> list[tuple[int, str]]:
    """``(line number, line)`` for each line outside fenced code, numbered from
    1 in the document as sent."""
    fence: str | None = None
    found = []
    for number, line in enumerate(markdown.splitlines(), 1):
        mark = line.lstrip()[:3]
        if mark in ("```", "~~~"):
            fence = None if fence == mark else fence or mark
        elif fence is None:
            found.append((number, line))
    return found


def _prose_text(markdown: str) -> str:
    """*markdown* with each line of fenced code blank, so lines keep their numbers."""
    shown = {number for number, _ in prose_lines(markdown)}
    lines = markdown.splitlines()
    return "\n".join(line if n in shown else "" for n, line in enumerate(lines, 1))


class Level(NamedTuple):
    """One level of ``[ ]`` groups: the page, or a group's inside."""

    first: int  # the line number of *body*'s first line
    body: str
    depth: int
    links: list[_BracketConstruct]  # the bracket links scanned in *body*
    groups: list[_BracketConstruct]  # the groups *body* holds at its top
    inside: list[Level]  # each group's own level, one per entry of *groups*


def _level(first: int, body: str, depth: int) -> Level:
    links = _scan_links(body)
    groups = scan_groups(body, links, depth)[0]
    inside = [
        _level(first + body.count("\n", 0, g.start) + 1, g.inner, depth + 1)
        for g in groups
    ]
    return Level(first, body, depth, links, groups, inside)


@lru_cache(maxsize=1)
def group_levels(markdown: str) -> Level:
    """The page's ``[ ]`` groups, nested ones too, each level scanned once.

    Three notes walk them (``_lines_before_sections``,
    ``_returns_with_nothing_open``, ``check_charts._group_spans``), on the same
    page within one check: each scan of a level reads all the text inside it, so
    one scan shared is a third of the cost on deep nesting. Kept for the last
    page only, by its text; the walks read it and never change it."""
    return _level(1, _prose_text(markdown), 0)


def _unmatched_brackets(markdown: str) -> list[tuple[int, str]]:
    """``(line number, mark)`` for each bracket line no other one matches."""
    lines = markdown.splitlines()
    text = _prose_text(markdown)
    _, stray = scan_groups(text, _scan_links(text))
    return [
        (n, lines[n - 1].strip()) for n in (text.count("\n", 0, at) + 1 for at in stray)
    ]


_HEADING_RE = re.compile(r"^(#{1,6})\s")

# The old divider's shape: three or more colons, spaced or not, then only
# options. ``::: note`` is not one: it was text then and is text now.
_COLON_DIVIDER_RE = re.compile(r"^[ \t]*:(?:[ \t]*:){2,}([ \t\d.<>]*)$")


def _lines_before_sections(markdown: str) -> list[tuple[int, str]]:
    """``(line number, line)`` for each line right above a top-rank heading of
    a group holding several, after the section before and no ``<<<``."""
    found: list[tuple[int, str]] = []

    def walk(level: Level) -> None:
        body_start, body, groups = level.first, level.body, level.groups
        inner = [(g.start, g.end) for g in groups]
        at, own = 0, []
        for i, line in enumerate(body.split("\n")):
            if not any(a <= at < b for a, b in inner):
                own.append((i, line))
            at += len(line) + 1
        heads = [
            (i, len(m.group(1))) for i, line in own if (m := _HEADING_RE.match(line))
        ]
        top = [
            i for i, level in heads if level == min((lv for _, lv in heads), default=0)
        ]
        rows = dict(own)
        for prev, head in zip(top, top[1:]):
            above = rows.get(head - 1, "")
            between = [rows.get(k, "") for k in range(prev + 1, head - 1)]
            if (
                above.strip()
                and not _HEADING_RE.match(above)
                and not any(SECTION_STOP_RE.match(x) for x in between + [above])
            ):
                found.append((body_start + head - 1, above))
        for inside in level.inside:
            walk(inside)

    for inside in group_levels(markdown).inside:
        walk(inside)
    return found


def _returns_with_nothing_open(markdown: str) -> list[int]:
    """The line number of each ``<<<`` no open heading section holds.

    Each group, and each link card's label, is a level of its own: a section
    inside one ends at its ``]``, and one outside does not reach in. A heading
    opens a section and closes those at its level or deeper; a ``<<<`` closes
    the innermost, as ``grouper_block_ast._apply_section_stops`` does."""
    found: list[int] = []

    def walk(level: Level) -> None:
        first, body = level.first, level.body
        cards = [c for c in level.links if "\n" in c.inner]
        inner = level.groups + cards
        at, levels = 0, []
        for i, line in enumerate(body.split("\n")):
            if any(c.start <= at < c.end for c in inner):
                pass
            elif m := _HEADING_RE.match(line):
                levels = [lv for lv in levels if lv < len(m.group(1))]
                levels.append(len(m.group(1)))
            elif SECTION_STOP_RE.match(line):
                if levels:
                    levels.pop()
                else:
                    found.append(first + i)
            at += len(line) + 1
        for inside in level.inside:
            walk(inside)
        for c in cards:
            # A link's label starts on its line, a level of the same depth.
            walk(_level(first + body.count("\n", 0, c.start), c.inner, level.depth))

    walk(group_levels(markdown))
    return sorted(found)


def problems(markdown: str) -> list[tuple]:
    """``(level, code, message)`` for each whole-line mark that does not do what
    it was written for, followed by ``(x, fix)`` where a fix is offered (the
    arguments of ``check._issue``)."""
    found: list[tuple] = [
        (
            "warning",
            "divider-fallback",
            f"`{line.strip()}` is not a valid divider, so it is laid out as `|||`. "
            "Write one number, two numbers (narrow, wide), or a number and "
            "`<` / `>`.",
        )
        for _, line in prose_lines(markdown)
        if divider_fell_back(line)
    ]
    for number, line in prose_lines(markdown):
        if m := _COLON_DIVIDER_RE.match(line):
            fix = "|||" + m.group(1).rstrip()
            found.append(
                (
                    "warning",
                    "colon-divider",
                    f"`{line.strip()}` on line {number} prints as text: `:::` no "
                    f"longer divides a row. Write `{fix}` to make the cells.",
                    None,
                    (number, line, [line[: len(line) - len(line.lstrip())] + fix]),
                )
            )
    for number, mark in _unmatched_brackets(markdown):
        opens = mark.endswith("[")
        found.append(
            (
                "warning",
                "unmatched-bracket",
                f"The `{mark}` on line {number} "
                + (
                    "opens a group no `]` line closes"
                    if opens
                    else "closes no group: no `[` line opens one before it"
                )
                + ", so it prints as text and groups nothing. A group is a `[` "
                "line and a `]` line, each alone in column 0.",
            )
        )
    for number in _returns_with_nothing_open(markdown):
        found.append(
            (
                "warning",
                "return-nothing-open",
                f"The `<<<` on line {number} leaves no section: none is open "
                "there, so it does nothing. A `<<<` leaves the heading section it "
                "is written in, one level per line; delete this one, or write "
                "`---` if a line was meant.",
            )
        )
    for number, line in _lines_before_sections(markdown):
        found.append(
            (
                "warning",
                "line-before-next-section",
                f"`{line.strip()}` on line {number} stands right above the next "
                "section's heading, but the section before has not ended, so it "
                "draws at the end of that one: did you mean `][`? One group per "
                "card puts it above its heading (`<<<` first also ends the one "
                "before).",
                None,
                (number, line, ["][\n" + line]),
            )
        )
    return found
