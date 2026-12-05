"""The link and image scanner: where each ``[label](url)`` / ``![alt](src)``
construct in a text starts and ends.

It finds the top-level constructs only, possibly spanning lines inside their
labels; what each one becomes (flattened, carded or discarded) is
:mod:`grouper_cards`' business.
"""

import re
from bisect import bisect_left
from typing import NamedTuple

from md2ui.pipeline.grouper_types import LINK_DESTINATION_RE, _BracketConstruct

# A candidate that runs past either bound is abandoned. They were added so a
# stray "[" could not walk to end-of-document; the scan no longer walks, but
# they still decide what is a construct, so they hold exactly.
_MAX_CONSTRUCT_LINES = 40


_MAX_CONSTRUCT_CHARS = 4000


class LinkTables(NamedTuple):
    """What :func:`_construct_ends` finds in a text, by offset in that text."""

    starts: list[int]  # every unescaped "[", and every "!" before one, in order
    closes: dict[int, int]  # each "[" that closes, to its "]"
    lines: dict[int, int]  # each bracket, to the newlines before it
    parens: dict[int, int]  # each "(" that closes on its line, to its ")"


def _scan_links(
    text: str, tables: LinkTables | None = None, base: int = 0
) -> list[_BracketConstruct]:
    """Find every *top-level* link / image construct in ``text``.

    A balanced scanner rather than a regex: the label may itself contain
    brackets (``[![](icon.svg)](/x)``), which ``\\[[^\\]]*\\]`` cannot count.
    Nested constructs are deliberately *not* returned — they live inside the
    enclosing construct's ``inner`` and are the caller's business.

    Backslash-escaped characters are skipped, so ``\\[not a link\\](x)`` is not
    reported. A construct may span lines inside its label; its destination is
    a link's (``LINK_DESTINATION``), so ``[card](/my file)`` is not one.

    Each ``[`` is tried in turn, and one that fails is given up for the next.
    Its label runs to its matching ``]`` and its destination to the matching
    ``)`` (:func:`_construct_ends`), both under _MAX_CONSTRUCT_CHARS from the
    construct's start, and the label within _MAX_CONSTRUCT_LINES newlines.

    *tables*, when given, are those of a text that holds *text* at offset
    *base*, cut where no escape spans the cut and no ``[`` follows it: a
    label (just past an unescaped ``[``, up to its ``]``) or a group's body
    (from a line's start to the ``]`` line). Escapes then pair as from the
    cut, and a pair of brackets or of parens both inside is matched as it
    would be in *text* alone: whatever is open outside lies below it on the
    stack. A match at or past the end is no match, so the tables hold as they
    stand, and a nest of labels or groups is matched once, not once a level.

    Time: O(N) — the brackets and parens are matched in one pass, so a
    candidate costs O(1) steps before the destination pattern reads its URL,
    and the scan jumps over each construct it finds. Given *tables*, O(the
    candidates outside the constructs found). Space: O(N).
    """
    out: list[_BracketConstruct] = []
    if tables is None:
        tables, base = _construct_ends(text), 0
    starts, closes, lines, parens = tables
    end = base + len(text)  # every offset below is one in the tables' text
    x, last = bisect_left(starts, base), bisect_left(starts, end)
    while x < last:
        open_idx = starts[x]
        x += 1
        is_image = text[open_idx - base] == "!"
        bracket_idx = open_idx + is_image
        limit = min(end, open_idx + _MAX_CONSTRUCT_CHARS)

        j = closes.get(bracket_idx, end)
        # "](" must be adjacent — a lone "[...]" is not a construct.
        if (
            j >= limit
            or lines[j] - lines[bracket_idx] > _MAX_CONSTRUCT_LINES
            or j + 1 >= end
            or text[j + 1 - base] != "("
        ):
            continue

        # The URL runs to the ")" matching the "(", on the same line.
        k = parens.get(j + 1, end)
        if k >= limit or not LINK_DESTINATION_RE.fullmatch(
            text, j + 2 - base, k - base
        ):
            continue

        out.append(
            _BracketConstruct(
                start=open_idx - base,
                end=k + 1 - base,
                is_image=is_image,
                inner=text[bracket_idx + 1 - base : j - base],
                url=text[j + 2 - base : k - base],
                raw=text[open_idx - base : k + 1 - base],
            )
        )
        if x < last and starts[x] <= k:  # past the construct's own brackets
            x = bisect_left(starts, k + 1, x, last)
    return out


# What the scan reads: an escape (a backslash and the character after it, a
# newline too), the "!" before a "[", a bracket, a paren, a newline.
_CONSTRUCT_MARK_RE = re.compile(r"\\.|!(?=\[)|[\[\]()\n]", re.DOTALL)


def _construct_ends(text: str) -> LinkTables:
    """Where a construct may start, where each label and destination ends, in
    one pass.

    Returns the offsets of every unescaped ``[`` and every ``!`` before one,
    in order; each unescaped ``[`` that closes, mapped to its ``]``; for every
    bracket, the count of newlines before it; and each unescaped ``(`` that
    closes on its own line, mapped to its ``)``.

    A ``]`` closes the nearest ``[`` still open, which is where a walk from
    that ``[`` counting brackets would end; parens likewise, except that a
    newline ends every walk, so it drops the ``(`` still open. Escapes pair
    from the start of the text, and every walk starts just past an unescaped
    character, so a walk pairs them the same way. Time: O(N), Space: O(N).
    """
    starts: list[int] = []
    closes: dict[int, int] = {}
    lines: dict[int, int] = {}
    parens: dict[int, int] = {}
    stack: list[int] = []
    open_parens: list[int] = []
    newlines = 0
    for m in _CONSTRUCT_MARK_RE.finditer(text):
        mark, at = m.group(), m.start()
        if mark == "\n":
            newlines += 1
            open_parens.clear()
        elif mark == "[":
            starts.append(at)
            stack.append(at)
            lines[at] = newlines
        elif mark == "]":
            lines[at] = newlines
            if stack:
                closes[stack.pop()] = at
        elif mark == "(":
            open_parens.append(at)
        elif mark == ")":
            if open_parens:
                parens[open_parens.pop()] = at
        elif mark == "!":
            starts.append(at)
    return LinkTables(starts, closes, lines, parens)
