"""What `check` says about the whole-line marks: a line that is a mark, and does
not mean what it was written for.

- **A divider whose options fell back**: a `:::` line made of the divider's own
  characters that is not a valid one is laid out as a bare `:::`.
- **An unmatched bracket**: a `[` line nothing closes, or a `]` line that closes
  nothing (ADR-2xx, brackets hold a group). It prints as text, and the group it
  was written for is not made.

Read off the lines, not the tree: a mark is gone by the time the tree exists.
Fenced code is skipped, where a line is only text.
"""

from __future__ import annotations

from md2ui.pipeline.grouper_block_splits import divider_fell_back
from md2ui.pipeline.grouper_cards import _scan_links
from md2ui.pipeline.grouper_groups import scan_groups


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


def _unmatched_brackets(markdown: str) -> list[tuple[int, str]]:
    """``(line number, mark)`` for each bracket line no other one matches."""
    lines = markdown.splitlines()
    shown = {number for number, _ in prose_lines(markdown)}
    text = "\n".join(line if n in shown else "" for n, line in enumerate(lines, 1))
    _, stray = scan_groups(text, _scan_links(text))
    return [
        (n, lines[n - 1].strip()) for n in (text.count("\n", 0, at) + 1 for at in stray)
    ]


def problems(markdown: str) -> list[tuple[str, str, str]]:
    """``(level, code, message)`` for each whole-line mark that does not do what
    it was written for."""
    found = [
        (
            "warning",
            "divider-fallback",
            f"`{line.strip()}` is not a valid divider, so it is laid out as `:::`. "
            "Write one number, two numbers (narrow, wide), or a number and "
            "`<` / `>`.",
        )
        for _, line in prose_lines(markdown)
        if divider_fell_back(line)
    ]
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
    return found
