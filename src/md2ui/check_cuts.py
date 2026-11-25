"""What `check` says about an element left inside a line's words, with no cut.

` | ` (and ` || `) is the only inline cut (ADR-205), so an element written beside
words any other way draws inside the text, not as a piece of its own. Each such
line is a note offering ` | ` at the spot, as its one replacement:

* ``dash-between-elements``: a ` - ` with an element (an emoji, a chip, a link)
  whole on one side: ` - ` is a dash, so `⭐ - Popular` draws its dash;
* ``glued-badge``: a badge chip glued to words by a space or a text dot
  (``Ann `Verified` ``, ``- `Love` Great build``): it draws as a marker in the
  line. Code in a sentence (``run `npm install` first``) and an emoji leading
  words (``🚀 Getting started``, a decoration far more often than a badge) are
  left alone.

A table row is left alone, where ` | ` divides cells. Each issue is
``(level, code, message, x, fix)``; ``x`` is always None, as a line is no target.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from md2ui.pipeline.grouper_block_splits import INLINE_CODE_RE
from md2ui.pipeline.grouper_inline_marks import _is_lone_element

# A line's block marker (quote, heading, list item), which no piece holds; the
# cuts a line is written with (` | `, ` || `, ` : `, a spring, a spacer), and a
# spaced dash between two words.
_LINE_PREFIX_RE = re.compile(r"^\s*(?:>\s*)*(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+)?")
_PIECE_GAP_RE = re.compile(r"(?<=\S) (?:\|\|?|-|:|\.\.\.|\+{3,5}) (?=\S)")
# A badge chip — a word or two, capitalised or a figure (`Verified`, `Sale 12%`),
# never code (`npm install`, `SchemaSyncer`, `54a59204`) — glued to a piece's words
# by a space or a text dot (an escaped `\-`, a heading's `{#id}` or an `@` token is
# not words).
# Words before it are a name's: no sentence end, no article, no element.
_BADGE = r"[*_~]*`(?:[A-Z]+|[A-Z][a-z]+|\d[\d.,%]*)(?: [\w%+.&]+){0,2}`[*_~]*"
_GLUE = r"( +(?:[·•—–] +)?)"
_GLUED_RE = re.compile(
    rf"^\s*{_BADGE}{_GLUE}(?=[^\s|{{@\\.-])|(?<=[^\s|\\-]){_GLUE}{_BADGE}\s*$"
)
_NOT_A_NAME_RE = re.compile(
    r"[.:;,!?)\]]$|\b(?:the|an?|of|to|in|on|with|for|is|run|use)$", re.I
)


def problems(lines: list[tuple[int, str]]) -> Iterator[tuple]:
    """Each note for *lines*, ``(line number, line)`` outside fenced code."""
    for number, line in lines:
        if line.lstrip().startswith("|"):
            continue
        start = _LINE_PREFIX_RE.match(line).end()  # type: ignore[union-attr]
        bare = INLINE_CODE_RE.sub(lambda m: "x" * len(m.group()), line)
        gaps = list(_PIECE_GAP_RE.finditer(bare, start))
        edges = [start] + [e for g in gaps for e in g.span()] + [len(line)]
        spans = list(zip(edges[::2], edges[1::2]))
        pieces = [line[a:b].strip().strip("*_~^") for a, b in spans]
        dashes = [
            (g.start(), g.end())
            for i, g in enumerate(gaps)
            if g.group() == " - "
            and (_is_lone_element(pieces[i]) or _is_lone_element(pieces[i + 1]))
        ]
        glued = [
            (a + joint[0], a + joint[1])
            for a, b in spans
            if (joint := _glued_joint(line[a:b]))
        ]
        for code, joints in (("dash-between-elements", dashes), ("glued-badge", glued)):
            if joints:
                fixed = line
                for a, b in reversed(joints):
                    fixed = fixed[:a] + " | " + fixed[b:]
                message = _UNCUT[code].format(line.strip())
                yield "note", code, message, None, (number, line, [fixed])


def _glued_joint(piece: str) -> tuple[int, int] | None:
    """Where a badge chip meets the words of *piece*, when nothing cuts them:
    a few words, not another chip or a lone element."""
    m = _GLUED_RE.search(piece)
    if m is None:
        return None
    lead = m.group(1) is not None
    words = (piece[m.end(1) :] if lead else piece[: m.start(2)]).strip(" *_~")
    if "`" in words or _is_lone_element(words) or len(words.split()) > 8:
        return None
    if not lead and _NOT_A_NAME_RE.search(words):
        return None
    return m.span(1 if lead else 2)


_UNCUT = {
    "dash-between-elements": "`{}` holds a ` - ` beside an element: it draws as a "
    "dash, and divides nothing. To cut the line there, did you mean ` | `?",
    "glued-badge": "`{}` holds a chip glued to words: it draws as a marker inside "
    "the text, not as a badge of its own. To set it off, did you mean ` | `?",
}
