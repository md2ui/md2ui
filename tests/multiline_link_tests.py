"""
Unit tests for multi-line link / image constructs.

Some markdown generators emit a link with its label on its own lines::

    [
    Preview
    ](/team-hub)

The grouper splits on blank lines and then on newlines before anything looks
for links, so such a construct would reach the detector as three unrelated
leaves ("[", "Preview", "](/team-hub)"). MarkdownGrouper's preprocess
flattens the inline-only ones onto a single line, which hands
the rest of the pipeline a shape it already handles.

The contract these tests pin down: a flattened construct is *byte-identical*
to the hand-written single-line form, so every downstream behaviour (variant,
emoji badge, pill sizing) follows for free.

Run with: uv run python tests/multiline_link_tests.py
"""

import sys

from md2ui.pipeline import grouper_cards, grouper_groups, grouper_link_scan
from md2ui.pipeline.markdown_grouper import MarkdownGrouper
from md2ui.pipeline.grouper_cards import (
    _CARD_SENTINEL_RE,
    CardContext,
    _rewrite_constructs,
    _scan_bracket_constructs,
)
from md2ui.pipeline.grouper_ids import IdMint
from md2ui.pipeline.grouper_types import _classify_link_content

URL = "/@codatemplates/team-hub-quick-start"


def _flatten(text: str) -> str:
    """The flatten-only half of _rewrite_constructs.

    A block-content construct is planted as a card sentinel instead; see
    test_block_content_becomes_a_card.
    """
    return _rewrite_constructs(text, CardContext(IdMint()))


# ---------------------------------------------------------------------------
# Scanner
# ---------------------------------------------------------------------------


def test_scanner_counts_nested_brackets():
    """The label may hold a whole image; [^\\]]* cannot count that."""
    (c,) = _scan_bracket_constructs("[![alt](i.svg)](/x)")
    assert not c.is_image, "outer construct is a link"
    assert c.inner == "![alt](i.svg)", c.inner
    assert c.url == "/x", c.url
    print("  ✓  scanner counts nested brackets")


def test_scanner_returns_top_level_only():
    """A nested construct belongs to its parent's label, not the top level."""
    found = _scan_bracket_constructs("a [![](i.svg)](/x) b ![](j.png) c")
    assert len(found) == 2, [f.inner for f in found]
    assert found[0].url == "/x" and found[1].url == "j.png"
    print("  ✓  scanner returns top-level constructs only")


def test_scanner_skips_escapes_and_bare_brackets():
    assert _scan_bracket_constructs(r"\[not a link\](x)") == []
    assert _scan_bracket_constructs("[unsupported element (code block)]") == []
    assert _scan_bracket_constructs("[label] (spaced)") == []
    print("  ✓  scanner skips escapes and bare brackets")


def test_scanner_balances_parens_in_url():
    (c,) = _scan_bracket_constructs("[a](/b(c)d)")
    assert c.url == "/b(c)d", c.url
    print("  ✓  scanner balances parens inside the URL")


def test_scanner_reads_a_links_destination():
    """A card's destination follows the link grammar: a bare space ends it, so
    a spaced one is no card and its brackets stay text, not a card to ``/my``.
    Angle brackets carry the space, and a title may follow."""
    card = "[![](a.png) Caption\non two lines]"
    found = _scan_bracket_constructs(card + "(/my file)")
    assert [c.url for c in found] == ["a.png"], [c.url for c in found]
    for dest in ("</my file>", '/x "A title"'):
        (c,) = _scan_bracket_constructs(f"{card}({dest})")
        assert c.url == dest and not c.is_image, c.url
    tree = str(_processed(card + "(/my file)").to_dict())
    assert "link_url" not in tree, "a spaced destination makes no card"
    print("  ✓  scanner reads a card's destination as a link's")


def test_scanner_abandons_runaway_candidate():
    """A stray "[" must not scan to end-of-document (O(N^2) guard)."""
    assert _scan_bracket_constructs("[" + "x\n" * 200 + "](/y)") == []
    print("  ✓  scanner abandons a runaway candidate")


def _nested_links(depth: int) -> str:
    """Links nested *depth* deep with empty destinations, four bytes a level:
    ``[[[x]()]()]()``. About 1,000 levels fit in one 4,000-character label."""
    return "[" * depth + "x" + "]()" * depth + "\n"


def test_deeply_nested_links_group():
    """A link inside a link is discarded to its label, level after level. That
    once recursed once per level and raised RecursionError near 990 levels
    (4 KB), failing the whole document."""
    for depth in (1_000, 10_000):
        tree = str(_processed(_nested_links(depth)).to_dict())
        assert "'[x]()'" in tree, f"depth {depth}: the innermost link is lost"
    print("  ✓  links nested 1,000 and 10,000 deep group")


def test_deeply_nested_link_reads_as_its_innermost_label():
    """However deep, the links around a link read as nothing but its label: 990
    levels, the most one 4,000-character label holds, group as 3 do."""
    assert _processed(_nested_links(990)).to_dict() == (
        _processed(_nested_links(3)).to_dict()
    )
    print("  ✓  990 nested links read as 3 do")


def _steps(call, *modules) -> int:
    """The lines of *modules* executed by *call*: its work, counted the same on
    any machine at any load, as a clock cannot be."""
    files = {m.__file__ for m in modules}
    steps = 0

    def count(frame, event, arg):
        nonlocal steps
        steps += event == "line"
        return count

    def enter(frame, event, arg):
        return count if frame.f_code.co_filename in files else None

    sys.settrace(enter)
    try:
        call()
    finally:
        sys.settrace(None)
    return steps


def _scan_steps(text: str) -> int:
    """The lines of ``grouper_link_scan`` executed to scan *text*."""
    return _steps(lambda: grouper_link_scan._scan_links(text), grouper_link_scan)


def _assert_linear(shape, n: int) -> None:
    """Twice the input costs at most twice the steps, and few steps a byte."""
    text = shape(2 * n)
    small, large = _scan_steps(shape(n)), _scan_steps(text)
    assert large <= 2.1 * small, f"{small} steps, then {large} for twice the input"
    assert large <= 20 * len(text), f"{large} steps for {len(text)} bytes"


def test_nested_links_rewrite_in_linear_steps():
    """Each discarded label was scanned afresh, its brackets matched again once
    a level, so a nest 990 deep took 0.5 s: twice the depth cost four times the
    steps. Every level reads the brackets matched in the whole text."""

    def rewrite_steps(depth: int) -> int:
        text = _nested_links(depth)
        return _steps(
            lambda: _rewrite_constructs(text, CardContext(IdMint())),
            grouper_link_scan,
            grouper_cards,
            grouper_groups,
        )

    small, large = rewrite_steps(250), rewrite_steps(500)
    assert large <= 2.1 * small, f"{small} steps, then {large} for twice the depth"
    assert large <= 200 * 500, f"{large} steps for 500 levels"
    print("  ✓  nested links rewrite in linear steps")


def test_unclosed_brackets_scan_in_linear_steps():
    """Each "[" that never closed once walked up to 4,000 characters before it
    was given up, so 6,400 of them took 1.9 s."""
    _assert_linear(lambda n: "[" * n + "x", 800)
    print("  ✓  unclosed brackets scan in linear steps")


def test_unclosed_destinations_scan_in_linear_steps():
    """Each "(" after a closed label once walked to the end of its line, or
    4,000 characters, counting parens: "[a](" 3,200 times took 1.3 s."""
    _assert_linear(lambda n: "[a](" * n, 400)
    print("  ✓  unclosed destinations scan in linear steps")


class _CountingText(str):
    """A text that counts the characters sliced out of it."""

    read = 0

    def __getitem__(self, key):
        part = str.__getitem__(self, key)
        _CountingText.read += len(part)
        return part


def _rewrite_reads(n: int) -> int:
    """The characters of a line of n row links the rewrite slices out."""
    text = _CountingText(" ".join(f"[a ... b{i}](/u{i})" for i in range(n)) + "\n")
    _CountingText.read = 0
    _rewrite_constructs(text, CardContext(IdMint()))
    return _CountingText.read


def test_a_line_of_links_is_read_in_linear_characters():
    """Whether a link stands alone on its line was read by copying the line
    before it and the whole text after it, once a link: twice the links on one
    line cost four times the characters."""
    small, large = _rewrite_reads(400), _rewrite_reads(800)
    assert large <= 2.1 * small, f"{small} characters, then {large} for twice the links"
    print("  ✓  a line of links is read in linear characters")


# ---------------------------------------------------------------------------
# Flattening
# ---------------------------------------------------------------------------


def test_flatten_matches_single_line_form():
    """Every wrapper x label combination flattens to the written-out form."""
    labels = ["Preview", "❤️", "❤️ Preview", "`Preview`", "`❤️`"]
    wraps = ["", "*", "**", "***"]
    for label in labels:
        for w in wraps:
            multi = f"{w}[\n\n{label}\n\n]({URL}){w}"
            expected = f"{w}[{label}]({URL}){w}"
            assert _flatten(multi) == expected, (multi, _flatten(multi))
    print(f"  ✓  {len(labels) * len(wraps)} wrapper/label combinations flatten")


def test_flatten_preserves_variant_and_emoji():
    """The flattened form classifies exactly like the single-line one."""
    for label, wrap in [
        ("Preview", ""),
        ("Preview", "*"),
        ("Preview", "**"),
        ("Preview", "***"),
        ("`Preview`", "***"),
        ("❤️", ""),
        ("❤️", "***"),
        ("`❤️`", "***"),
        ("❤️ Preview", "**"),
    ]:
        multi = f"{wrap}[\n{label} \n]({URL}){wrap}"
        assert _classify_link_content(_flatten(multi)) == _classify_link_content(
            f"{wrap}[{label}]({URL}){wrap}"
        ), multi
    print("  ✓  flattened links classify like single-line links")


def test_trailing_space_still_reads_as_pure_emoji():
    """ "[\\n❤️ \\n](/x)" must reach the emoji-badge path, not mixed content."""
    variant, label, is_emoji, _, _ = _classify_link_content(
        _flatten(f"[\n❤️ \n]({URL})")
    )
    assert (variant, label, is_emoji) == ("primary", "❤️", True)
    print("  ✓  a trailing space still reads as a pure-emoji label")


def test_multiline_image_alt_flattens():
    assert _flatten("![\nplain alt text\n](u.png)") == "![plain alt text](u.png)"
    print("  ✓  a multi-line image alt flattens")


def test_single_line_content_is_untouched():
    """Only constructs that actually span lines may be rewritten."""
    for text in [
        "See [this](/url) now.",
        "a  b [x](/y)  c",
        "![alt  text](u.png)",
        "[![](i.svg)](/x)",
    ]:
        assert _flatten(text) == text, text
    print("  ✓  single-line content is untouched byte for byte")


def test_block_content_becomes_a_card():
    """Block labels need a sub-document, not a flatten: each is stashed whole
    as a card body and replaced by one sentinel line."""
    for text in [
        "![\n## Payday\ntext\n](u.png)",  # heading
        "[\n![](i.svg)\n](/x)",  # nested image
        "[\n- one\n- two\n](/x)",  # list
        "[\n> quoted\n](/x)",  # blockquote
        "[\n| a | b |\n](/x)",  # table
        "[\n---\n](/x)",  # rule
    ]:
        ctx = CardContext(IdMint())
        out = _rewrite_constructs(text, ctx)
        assert _CARD_SENTINEL_RE.fullmatch(out), (text, out)
        (spec,) = ctx.specs.values()
        assert spec.raw == text, (text, spec)
    print("  ✓  block-content labels become cards, never flattened")


# ---------------------------------------------------------------------------
# End to end
# ---------------------------------------------------------------------------


def _processed(text: str):
    from md2ui.pipeline.data_point_detector import DataPointDetector

    g = MarkdownGrouper(text)
    g.process(criteria=None, detector=DataPointDetector())
    assert g.ast is not None
    return g.ast


def test_multiline_link_becomes_one_link_node():
    """A lone link becomes one LINK leaf under the root — same as the
    single-line form does.

    Absorbed into the root itself, it would leave the document childless and
    non-empty: the shape the generator reads as an empty document.
    """
    ast = _processed(f"[\n\nPreview\n\n]({URL})")
    assert ast.type == "root" and len(ast.children) == 1, (ast.type, ast.children)
    leaf = ast.children[0]
    assert leaf.type == "link" and not leaf.children, (leaf.type, leaf.children)
    d = leaf.to_dict()
    assert d["link_variant"] == "primary" and d["link_label"] == "Preview"
    print("  ✓  a multi-line link becomes exactly one link node")


def test_multiline_matches_single_line_end_to_end():
    """The whole AST is identical to the hand-written single-line document."""
    for wrap in ["", "*", "**", "***"]:
        for label in ["Preview", "❤️", "`❤️ Preview`"]:
            multi = f"Before\n\n{wrap}[\n{label}\n]({URL}){wrap}\n\nAfter"
            single = f"Before\n\n{wrap}[{label}]({URL}){wrap}\n\nAfter"
            assert _processed(multi).to_dict() == _processed(single).to_dict(), multi
    print("  ✓  multi-line and single-line produce identical ASTs")


def test_multiline_link_does_not_disturb_neighbours():
    ast = _processed(f"Before\n\n[\nPreview\n]({URL})\n\nAfter")
    kinds = [c.type for c in ast.children]
    assert kinds == ["text", "link", "text"], kinds
    print("  ✓  a multi-line link does not disturb its neighbours")


TESTS = [
    test_scanner_counts_nested_brackets,
    test_scanner_returns_top_level_only,
    test_scanner_skips_escapes_and_bare_brackets,
    test_scanner_balances_parens_in_url,
    test_scanner_reads_a_links_destination,
    test_scanner_abandons_runaway_candidate,
    test_deeply_nested_links_group,
    test_deeply_nested_link_reads_as_its_innermost_label,
    test_nested_links_rewrite_in_linear_steps,
    test_a_line_of_links_is_read_in_linear_characters,
    test_unclosed_brackets_scan_in_linear_steps,
    test_unclosed_destinations_scan_in_linear_steps,
    test_flatten_matches_single_line_form,
    test_flatten_preserves_variant_and_emoji,
    test_trailing_space_still_reads_as_pure_emoji,
    test_multiline_image_alt_flattens,
    test_single_line_content_is_untouched,
    test_block_content_becomes_a_card,
    test_multiline_link_becomes_one_link_node,
    test_multiline_matches_single_line_end_to_end,
    test_multiline_link_does_not_disturb_neighbours,
]

if __name__ == "__main__":
    print("Multiline Link Tests")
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
