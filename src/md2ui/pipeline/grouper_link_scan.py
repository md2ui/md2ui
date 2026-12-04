"""The link and image scanner: where each ``[label](url)`` / ``![alt](src)``
construct in a text starts and ends.

It finds the top-level constructs only, possibly spanning lines inside their
labels; what each one becomes (flattened, carded or discarded) is
:mod:`grouper_cards`' business.
"""

from md2ui.pipeline.grouper_types import LINK_DESTINATION_RE, _BracketConstruct

# A candidate that runs past either bound is abandoned. Without them a stray
# "[" scans to end-of-document before failing, making N stray brackets O(N^2).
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

    Time: O(N) amortised — each candidate is bounded by _MAX_CONSTRUCT_CHARS /
    _MAX_CONSTRUCT_LINES, so a failed scan cannot walk the whole document.
    Space: O(number of constructs).
    """
    out: list[_BracketConstruct] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        is_image = ch == "!" and i + 1 < n and text[i + 1] == "["
        if not is_image and ch != "[":
            i += 1
            continue

        open_idx = i
        bracket_idx = i + 1 if is_image else i
        limit = min(n, open_idx + _MAX_CONSTRUCT_CHARS)

        # Walk the label, counting nested brackets.
        j = bracket_idx + 1
        depth = 1
        lines = 0
        while j < limit:
            c = text[j]
            if c == "\\":
                j += 2
                continue
            if c == "\n":
                lines += 1
                if lines > _MAX_CONSTRUCT_LINES:
                    break
            elif c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        # "](" must be adjacent — a lone "[...]" is not a construct.
        if depth != 0 or j + 1 >= n or text[j] != "]" or text[j + 1] != "(":
            i += 1
            continue

        # Walk the URL, counting nested parens. A URL never spans lines.
        k = j + 2
        pdepth = 1
        while k < limit:
            c = text[k]
            if c == "\\":
                k += 2
                continue
            if c == "\n":
                break
            if c == "(":
                pdepth += 1
            elif c == ")":
                pdepth -= 1
                if pdepth == 0:
                    break
            k += 1
        if pdepth or k >= n or not LINK_DESTINATION_RE.fullmatch(text, j + 2, k):
            i += 1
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
