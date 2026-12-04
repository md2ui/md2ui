"""The link and image scanner: where each ``[label](url)`` / ``![alt](src)``
construct in a text starts and ends.

It finds the top-level constructs only, possibly spanning lines inside their
labels; what each one becomes (flattened, carded or discarded) is
:mod:`grouper_cards`' business.
"""

import re

from md2ui.pipeline.grouper_types import LINK_DESTINATION_RE, _BracketConstruct

# A candidate that runs past either bound is abandoned. They were added so a
# stray "[" could not walk to end-of-document; the scan no longer walks, but
# they still decide what is a construct, so they hold exactly.
_MAX_CONSTRUCT_LINES = 40


_MAX_CONSTRUCT_CHARS = 4000


def _scan_links(text: str) -> list[_BracketConstruct]:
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

    Time: O(N) — the brackets and parens are matched in one pass, so a
    candidate costs O(1) steps before the destination pattern reads its URL.
    Space: O(N).
    """
    out: list[_BracketConstruct] = []
    n = len(text)
    starts, closes, lines, parens = _construct_ends(text)
    i = 0
    for open_idx in starts:
        if open_idx < i:  # inside the construct found last
            continue
        is_image = text[open_idx] == "!"
        bracket_idx = open_idx + is_image
        limit = min(n, open_idx + _MAX_CONSTRUCT_CHARS)

        j = closes.get(bracket_idx, n)
        # "](" must be adjacent — a lone "[...]" is not a construct.
        if (
            j >= limit
            or lines[j] - lines[bracket_idx] > _MAX_CONSTRUCT_LINES
            or j + 1 >= n
            or text[j + 1] != "("
        ):
            continue

        # The URL runs to the ")" matching the "(", on the same line.
        k = parens.get(j + 1, n)
        if k >= limit or not LINK_DESTINATION_RE.fullmatch(text, j + 2, k):
            continue

        out.append(
            _BracketConstruct(
                start=open_idx,
                end=k + 1,
                is_image=is_image,
                inner=text[bracket_idx + 1 : j],
                url=text[j + 2 : k],
                raw=text[open_idx : k + 1],
            )
        )
        i = k + 1
    return out


# What the scan reads: an escape (a backslash and the character after it, a
# newline too), the "!" before a "[", a bracket, a paren, a newline.
_CONSTRUCT_MARK_RE = re.compile(r"\\.|!(?=\[)|[\[\]()\n]", re.DOTALL)


def _construct_ends(
    text: str,
) -> tuple[list[int], dict[int, int], dict[int, int], dict[int, int]]:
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
    return starts, closes, lines, parens
