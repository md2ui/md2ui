"""``finditer`` for a bracket pattern, each start tried once per closing bracket.

A bracket pattern is one whose every match opens with a label ``[^\\]]*`` after
its ``[``: a link ``[label](url)``, an image ``![alt](src)``, a linked picture
``[![alt](src)](url)``. Searched whole, the regex engine tries every start, and
from each one the label runs to the next ``]`` — or to the end of the text when
none comes. A line of *n* unclosed ``[`` or ``![`` therefore cost *n* times its
length.

The label cannot hold a ``]``, so it closes at the first ``]`` after its ``[``
and cannot close anywhere shorter; what follows depends on that ``]`` alone.
Two starts of one shape whose labels close at the same ``]`` both match or both
fail, so once one fails the others are skipped. Every start the engine would
have matched is still tried, in the same order, with the same compiled regex:
the matches are ``finditer``'s, and each ``]`` is reached at most once a shape.
"""

import re
from collections.abc import Callable, Sequence

# Where a match may start, given the ``[`` that opens its label: each start with
# its shape, leftmost first. Two shapes differ in what stands before the label.
Openings = Callable[[str, int], Sequence[tuple[int, int]]]


def link_openings(text: str, label: int) -> Sequence[tuple[int, int]]:
    """A link's label opens at its ``[``, unless an image's ``!`` stands before
    it (the pattern's ``(?<!!)``)."""
    return () if label >= 1 and text[label - 1] == "!" else ((label, 0),)


def image_openings(text: str, label: int) -> Sequence[tuple[int, int]]:
    """An image's label opens after ``!`` (shape 0); a linked picture's,
    ``[![``, after ``[!`` (shape 1), which the pattern tries first, one
    character earlier."""
    if label < 1 or text[label - 1] != "!":
        return ()
    if label >= 2 and text[label - 2] == "[":
        return ((label - 2, 1), (label - 1, 0))
    return ((label - 1, 0),)


def bracket_matches(
    regex: re.Pattern[str], text: str, openings: Openings
) -> list[re.Match[str]]:
    """``regex.finditer(text)``, for a pattern every match of which starts at
    one of *openings*. Time: O(C) label characters read, Space: O(M) matches."""
    matches: list[re.Match[str]] = []
    failed: dict[int, int] = {}  # by shape: the `]` its last failed start closed at
    close = -1  # the first `]` at or after `label`
    resume = 0  # where the next match may start, as in finditer
    label = text.find("[")
    while label != -1:
        if close < label:
            close = text.find("]", label)
            if close == -1:
                break  # no label closes from here on
        for start, shape in openings(text, label):
            if start < resume or failed.get(shape) == close:
                continue
            match = regex.match(text, start)
            if match is None:
                failed[shape] = close
            else:
                matches.append(match)
                resume = match.end()
                break
        label = text.find("[", label + 1)
    return matches
