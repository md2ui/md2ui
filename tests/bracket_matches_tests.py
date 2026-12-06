"""
Unit tests for ``bracket_matches``: a bracket pattern's ``finditer``, each start
tried once per closing bracket.

A pattern such as an image's opens with a label ``[^\\]]*`` that runs to the next
``]``. Searched whole, the engine tries every start, and each one reads to that
``]`` or, when none comes, to the end of the text: a line of n unclosed ``![``
cost n times its length. The driver finds the same matches, but once one start
fails at a ``]`` the later starts of its shape that close there are skipped.

The cost tests count the characters each tried start's label may read, never
time: ``_CountedPattern`` charges a whole search for every start in it, and a
``match`` for its one.

Run with: uv run tests/bracket_matches_tests.py
"""

import re

from md2ui.pipeline import grouper_block_splits
from md2ui.pipeline.bracket_matches import bracket_matches, image_openings
from md2ui.pipeline.data_point_detector import (
    _BRACKET_OPENINGS,
    DataPointDetector,
    DataPointType,
)
from md2ui.pipeline.grouper_types import NodeType


class _CountedPattern:
    """A compiled pattern that adds up the characters its labels may read.

    From a start, a label ``[^\\]]*`` reads to the next ``]``, or to the end of
    the text. A search may try every ``[`` and ``!`` after its position; a
    ``match`` tries the one start it is given.
    """

    def __init__(self, regex: re.Pattern[str]) -> None:
        self.regex = regex
        self.pattern, self.flags = regex.pattern, regex.flags  # for the guards
        self.read = 0

    def _charge(self, text: str, start: int) -> None:
        close = text.find("]", start)
        self.read += (len(text) if close == -1 else close) - start

    def _charge_all(self, text: str, pos: int = 0) -> None:
        for start in range(pos, len(text)):
            if text[start] in "[!":
                self._charge(text, start)

    def match(self, text: str, pos: int = 0) -> re.Match[str] | None:
        self._charge(text, pos)
        return self.regex.match(text, pos)

    def split(self, text: str) -> list[str]:
        self._charge_all(text)
        return self.regex.split(text)

    def finditer(self, text: str, pos: int = 0):
        self._charge_all(text, pos)
        return self.regex.finditer(text, pos)


def _split_images_counted(content: str):
    real = grouper_block_splits._PICTURE_RE
    counted = _CountedPattern(real)
    grouper_block_splits._PICTURE_RE = counted  # pyright: ignore[reportAttributeAccessIssue]
    try:
        return grouper_block_splits._split_images(content), counted.read
    finally:
        grouper_block_splits._PICTURE_RE = real


def test_a_line_of_unclosed_images_splits_in_one_reading():
    """2,000 unclosed ``![`` on one line, with and without a ``]`` at its end:
    the labels read the line about once, not once per opener (finding
    a-line-of-unclosed-images-splits-quadratically, 2026-12-06)."""
    for line in ("![a " * 2000, "![a " * 2000 + "] (u)", "[![a " * 2000 + "]"):
        pieces, read = _split_images_counted(line)
        assert pieces is None, pieces
        assert read <= 2 * len(line), (line[:12], read)


def test_closed_images_between_unclosed_ones_are_still_cut():
    line = ("![a " * 50 + "] ![b](b.png) [![c](c.png)](u) ") * 20
    pieces, read = _split_images_counted(line)
    assert pieces is not None
    images = [text for kind, text in pieces if kind == NodeType.IMAGE]
    assert images == ["![b](b.png)", "[![c](c.png)](u)"] * 20, images[:4]
    assert read <= 2 * len(line), read


def _detected_counted(text: str):
    """The pipeline's detection of *text*, its LINK and IMAGE patterns counted."""
    detector = DataPointDetector()
    counted: list[_CountedPattern] = []
    entries = []
    for regex, kind, parse in detector._pipeline_patterns:
        if kind in (DataPointType.LINK, DataPointType.IMAGE):
            counted.append(_CountedPattern(regex))
            regex = counted[-1]
        entries.append((regex, kind, parse))
    detector._pipeline_patterns = entries
    found = [(p["type"], p["matched"]) for p in detector.detect_pipeline(text)]
    return found, sum(c.read for c in counted)


def test_a_line_of_unclosed_links_detects_in_one_reading():
    """2,000 unclosed ``[`` or ``![`` before one ``]``: the guard that skips a
    pattern when the text holds no ``]`` cannot help, and the labels still read
    the line about once each (finding detector-link-pattern-quadratic-past-its-
    guard, 2026-12-06)."""
    for line in ("[a " * 2000 + "] (u)", "![a " * 2000 + "] (u)"):
        found, read = _detected_counted(line)
        assert found == [], found[:3]
        assert read <= 4 * len(line), (line[:12], read)
    line = "[a " * 2000 + "](u)"
    found, read = _detected_counted(line)
    assert found == [(DataPointType.LINK, line)], found[:3]
    assert read <= 4 * len(line), read


def test_the_matches_are_finditers():
    """Every start the engine would match is tried, leftmost first, so the
    driver's matches are ``finditer``'s, spans and all."""
    picture = grouper_block_splits._PICTURE_RE
    detector = DataPointDetector()
    for text in (
        "",
        "no brackets",
        "![a](b.png)",
        "![a [![b](c)](d) ![e](f)",
        "[![a](b)](c)[![d](e)",
        "![x] ![y](z) [!](a) !![b](c) [![![d](e)](f)",
        '![a\n](b) ![c `d` ](e "t") ![](<a b>)',
        "![a] (b) ![c]] ![d](e)",
        "[a [b](c) ![d](e) [f] [g](h)",
        "[a] (b) [c [d] e](f) !![g](h)",
    ):
        got = [m.span() for m in bracket_matches(picture, text, image_openings)]
        assert got == [m.span() for m in picture.finditer(text)], text
        for regex, kind, _ in detector.patterns:  # the LINK and IMAGE patterns
            openings = _BRACKET_OPENINGS.get(kind)
            if openings is not None:
                got = [m.span() for m in bracket_matches(regex, text, openings)]
                assert got == [m.span() for m in regex.finditer(text)], text


TESTS = [
    test_a_line_of_unclosed_images_splits_in_one_reading,
    test_closed_images_between_unclosed_ones_are_still_cut,
    test_a_line_of_unclosed_links_detects_in_one_reading,
    test_the_matches_are_finditers,
]

if __name__ == "__main__":
    print("Bracket Match Tests")
    print("=" * 50)
    failed = 0
    for test in TESTS:
        try:
            test()
        except Exception as e:
            print(f"  ✗  {test.__name__}: {e}")
            failed += 1
    print("=" * 50)
    if failed:
        print(f"{failed} test(s) FAILED.")
        raise SystemExit(1)
    print(f"All {len(TESTS)} tests passed.")
