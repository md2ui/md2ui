"""Link and image constructs, and the block-content cards they become.

Preprocessing scans every top-level ``[...](url)`` / ``![...](url)``, possibly
spanning lines, and gives each one of three outcomes: flattened onto one line,
discarded inside a construct of its own kind, or -- when its label holds block
Markdown -- planted as a one-line sentinel with its body stashed in a
:class:`CardContext`. Phase 2.13 expands each sentinel into the subtree of its
body, grouped as a little document of its own; a safety net puts back any
sentinel the expander missed.
"""

import re
import textwrap
from bisect import bisect_left
from dataclasses import dataclass, field

from md2ui.pipeline.grouper_block_ast import HEADING_PATTERN, _build_block_ast
from md2ui.pipeline.grouper_block_passes import (
    _prune_empty,
    _restructure_list_bodies,
    _stamp_list_ordinals,
    _subgroup_content,
    _subgroup_content_classified_multi,
)
from md2ui.pipeline.grouper_block_splits import (
    IMAGE_RE,
    _BLOCKQUOTE_LINE_RE,
    _LIST_MARKER_RE,
    _break_node_type,
    _split_all_lists,
    _split_blank_lines,
    _split_blockquote,
    _split_newlines,
    finish_lines,
    flat_label,
)
from md2ui.pipeline.grouper_escapes import BACKSLASH_ESCAPE_RE
from md2ui.pipeline.grouper_groups import heading_level, mark_group, scan_groups
from md2ui.pipeline.grouper_ids import IdMint, _inherit_glue
from md2ui.pipeline.grouper_link_scan import LinkTables, _construct_ends, _scan_links
from md2ui.pipeline.grouper_sliders import _SLIDER_RE
from md2ui.pipeline.grouper_tables import _subgroup_tables_walk
from md2ui.pipeline.grouper_types import (
    MarkdownGroupNode,
    NodeType,
    _BracketConstruct,
    _CardSpec,
)
from md2ui.utils.image_params import destination_url

# How many levels of *cards* may nest. An ordinary inline link inside a card is
# not a card and does not consume depth, so 2 covers the real shapes (a link
# card wrapping an image card). Past it a construct degrades to its label text.
_MAX_CARD_DEPTH = 2


# A block-content construct is swapped for this token while the document's
# block structure is built, so its own headings stay invisible to the
# document-level pass. Chosen to survive every line classifier: no leading
# "#"/"-"/"*"/"+"/digit-dot/">", no "|", never indented, not zero-width, and
# strip()-stable. It is expanded in Phase 2.13 and so never reaches the
# data-point detector.
_CARD_SENTINEL_FMT = "⟦md2ui-card-{}⟧"


_CARD_SENTINEL_RE = re.compile(r"⟦md2ui-card-(\d+)⟧")


_CARD_SENTINEL_MARK = "⟦"  # cheap "might contain one" pre-check


def _scan_bracket_constructs(
    text: str,
    groups_open: int = 0,
    tables: LinkTables | None = None,
    base: int = 0,
) -> list[_BracketConstruct]:
    """Every *top-level* construct in ``text``: the bracket groups
    (``grouper_groups``) and the link and image constructs outside them, in
    document order. *groups_open* groups already hold ``text``; *tables* and
    *base* are :func:`_scan_links`'."""
    links = _scan_links(text, tables, base)
    groups, _ = scan_groups(text, links, groups_open)
    links = [c for c in links if not any(g.start < c.start < g.end for g in groups)]
    return sorted(groups + links, key=lambda c: c.start)


@dataclass
class CardContext:
    """The document's card bodies, by sentinel id, and its id mint."""

    ids: IdMint
    specs: dict[int, _CardSpec] = field(default_factory=dict)

    def group_level(self, line: str) -> int | None:
        """The heading level of the bracket group *line* stands for, if it is
        one holding a heading (``_build_block_ast``)."""
        m = _CARD_SENTINEL_RE.fullmatch(line)
        return m and self.specs[int(m.group(1))].level


def _construct_is_inline_only(inner: str) -> bool:
    """True when a link/image label holds nothing but inline content.

    Inline-only labels can simply be flattened onto one line; anything
    block-level (a heading, a list, a quote, a rule, a table, or a nested
    link/image) needs a real sub-document and is left alone here.
    """
    # ``[[X]](/url)`` / ``[[ ]](/url)`` / ``[[65%]](/url)`` are the linked
    # control and slider spellings: the inner brackets are a token, not a
    # nested construct, so the link stays inline for the late control pass.
    # A label that is one picture (``[![alt](src)](url)``) is a picture that
    # is tapped, not a card: it stays on its line, and the image split, which
    # reads the line after its springs and separators, takes the link too.
    if (
        re.fullmatch(r"\[[ xX]\]", inner)
        or _SLIDER_RE.fullmatch(inner)
        or IMAGE_RE.fullmatch(inner)
    ):
        return True
    if "[" in inner:  # a nested link or image
        return False
    if "\n" not in inner:
        # Every other block form is line-level, so a label that is already
        # one line cannot be one. Checking anyway would misread ordinary
        # button labels — "[>](/next)" is a chevron, not a blockquote.
        return True
    for line in inner.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        if (
            HEADING_PATTERN.match(stripped)
            or _LIST_MARKER_RE.match(stripped)
            or _BLOCKQUOTE_LINE_RE.match(line)
            or _break_node_type(line) is not None
            or "|" in stripped
        ):
            return False
    return True


def _rewrite_constructs(
    text: str,
    ctx: CardContext,
    depth: int = 0,
    in_link: bool = False,
    in_image: bool = False,
    groups_open: int = 0,
    tables: LinkTables | None = None,
    base: int = 0,
) -> str:
    """Normalise every link / image construct in *text*. One scan, three
    outcomes per construct.

    **Flatten** — a label holding only inline content but spread over
    several lines. Some generators emit ::

        [
        Preview
        ](/team-hub)

    Phase 1 splits on blank lines and then on newlines *before* anything
    looks for links, so this would reach the detector as three unrelated
    leaves ("[", "Preview", "](/team-hub)"). Collapsing it to
    ``[Preview](/team-hub)`` hands the pipeline a shape it already handles
    end to end — variants, emoji badges and pill sizing all keep working.
    (Deliberately divergent from CommonMark, where a blank line terminates
    link text so the example above is *not* a link. Generators emit it and
    the intent is unambiguous.)

    **Card** — a label holding block markdown (a heading, a list, a nested
    construct, a lone link's glued lines). It is replaced by a one-line
    sentinel and its body stashed in ``ctx.specs``; ``to_ast`` then
    sees an opaque, non-heading line, so the body's headings cannot nest
    into, close, or open anything in the surrounding document. Phase 2.13
    expands the sentinel back into a real subtree.

    **Discard** — a construct whose kind already encloses it. A link inside
    a link is not a link, so it degrades to its label text; an image inside
    an image card is dropped outright (alt text is metadata, not display
    text). Enforced by *ancestor*, not by parent, so a link nested through
    an intervening image card is still caught. The same degradation applies
    past ``_MAX_CARD_DEPTH``.

    Single-line content that needs none of the above is returned byte for
    byte unchanged. *groups_open* is how many bracket groups hold *text*: a
    group may not nest past ``grouper_groups._MAX_GROUP_DEPTH``. *tables* and
    *base*, given, are ``_scan_links``': those of the text a card's body was
    cut from, which hold for the body as it stands (``_plant_card``).

    Time: O(N) Python steps — a discarded construct's label, and a card's body
    unchanged by its dedent, is scanned with the brackets matched in the text
    it came from (``_scan_links``' *tables*), so a nest of labels costs O(its
    constructs), not a scan of each label. Each label is still copied and its
    lines split once a level, in C. Space: O(N).

    The discard is a loop over a stack of texts, not a recursion: links nest
    once per four characters (``[[[x]()]()]()``), so a few kilobytes would
    otherwise exhaust Python's stack and fail the whole document.
    """
    if tables is None:
        tables, base = _construct_ends(text), 0
    found = _scan_bracket_constructs(text, groups_open, tables, base)
    frames = [_Frame(text, base, found)]
    while True:
        f = frames[-1]
        if f.next == len(f.constructs):
            f.out.append(f.text[f.prev :])
            done = "".join(f.out)
            frames.pop()
            if not frames:
                return done
            frames[-1].out.append(done)
            continue
        c = f.constructs[f.next]
        f.next += 1
        if c.url is None:
            # A group is always a card, and always on a line of its own: after
            # `][` the next one starts on the line the last one closed on.
            f.out.append(f.text[f.prev : c.start] or "\n" * bool(f.prev))
            f.prev = c.end
            f.out.append(
                _plant_card(
                    c, ctx, depth, in_link, in_image, groups_open, tables, f.base
                )
            )
            continue
        f.out.append(f.text[f.prev : c.start])
        f.prev = c.end

        same_kind = in_image if c.is_image else in_link
        block = not _construct_is_inline_only(c.inner) or c.is_group_link(
            f.text, *f.lines_around(c)
        )

        if (same_kind and block) or (block and depth >= _MAX_CARD_DEPTH):
            # Prohibited or too deep: keep a link's visible label, drop an
            # image entirely. The label may hold constructs of its own, so it
            # is rewritten next, in this same context, and its result takes
            # this construct's place in ``f.out``.
            # Only a same-kind *card* is prohibited. A plain one has no
            # block content, so it cannot nest any further — it passes
            # through below and becomes an ordinary LINK or IMAGE leaf: a
            # button drawn inside a link card, a photo inside an image
            # card. Such a button takes its own clicks and the card the
            # rest of its area (``render_actions.hit_region``, ADR-404).
            if not c.is_image:
                at = f.base + c.start + 1  # the label's offset in *text*
                frames.append(
                    _Frame(
                        c.inner,
                        at,
                        _scan_bracket_constructs(c.inner, groups_open, tables, at),
                    )
                )
            continue

        if block:
            # Flattening block content would mangle it: it becomes a card.
            f.out.append(
                _plant_card(
                    c, ctx, depth, in_link, in_image, groups_open, tables, f.base
                )
            )
            continue

        if "\n" in f.text[c.start : c.end]:
            f.out.append(f"{'!' * c.is_image}[{flat_label(c.inner)}]({c.url})")
        else:
            f.out.append(f.text[c.start : c.end])


@dataclass
class _Frame:
    """One text :func:`_rewrite_constructs` is rewriting: where it starts in
    the text the call was given, its constructs, the next one to take, where
    the text not yet copied starts, and the output."""

    text: str
    base: int
    constructs: list[_BracketConstruct]
    next: int = 0
    prev: int = 0
    out: list[str] = field(default_factory=list)
    newlines: list[int] | None = None  # where each "\n" is, once a line is asked

    def lines_around(self, c: _BracketConstruct) -> tuple[int, int]:
        """Where the line *c* starts on starts, and where the one it ends on
        ends: O(log lines), where a search from *c* would walk its lines."""
        if self.newlines is None:
            self.newlines = [m.start() for m in re.finditer("\n", self.text)]
        nl = self.newlines
        i, j = bisect_left(nl, c.start), bisect_left(nl, c.end)
        return nl[i - 1] + 1 if i else 0, nl[j] if j < len(nl) else len(self.text)


def _plant_card(
    c: "_BracketConstruct",
    ctx: CardContext,
    depth: int,
    in_link: bool,
    in_image: bool,
    groups_open: int,
    tables: LinkTables,
    base: int,
) -> str:
    """Stash a block-content construct and return its sentinel.

    The body is normalised in the same way as the document (so nested
    constructs inside it are flattened, carded or discarded) with this
    construct's kind added to the enclosing set. *tables* are those of the
    text that holds *c* at *base*: a body its dedent leaves as it stands is
    scanned with them (``_scan_links``), not matched again.
    """
    # Dedent first: a card written inside a list item carries that item's
    # continuation indent on every line, and an indented ``## Title`` does
    # not match HEADING_PATTERN — the body would parse as flat text. Only
    # the COMMON prefix goes, so nested indentation inside the card (a
    # sub-list, say) is preserved. A group (no URL) is neither a link nor an
    # image and takes no card depth, only a level of group depth.
    link = c.url is not None
    body = textwrap.dedent(c.inner)
    # Where the body starts in the tables' text: past a link's "[", or past a
    # group's "[" line; a group's "]" opens the line after the body.
    at = base + c.start + c.is_image + 1 if link else base + c.end - 1 - len(c.inner)
    same = body == c.inner
    inner = _rewrite_constructs(
        body,
        ctx,
        depth + link,
        in_link or (link and not c.is_image),
        in_image or c.is_image,
        groups_open + (not link),
        tables if same else None,
        at if same else 0,
    )
    inner = finish_lines(inner, HEADING_PATTERN, BACKSLASH_ESCAPE_RE)
    cid = len(ctx.specs)
    level = None if link else heading_level(inner)
    ctx.specs[cid] = _CardSpec(c.is_image, c.url, inner, c.raw, level)
    return _CARD_SENTINEL_FMT.format(cid)


def _expand_cards_walk(node: "MarkdownGroupNode", ctx: CardContext) -> None:
    """Replace every card sentinel with the subtree for its body.

    Runs as Phase 2.13 — after the list splitters have stripped markers
    (so ``- ⟦md2ui-card-3⟧`` is an item whose *body* is the sentinel, and
    expanding cannot destroy the marker) and before
    ``_assign_source_line_ids`` / ``_split_images`` / the whole of Phase 3+,
    which then treat a card's children as ordinary nodes. That is the point
    of the placement: the body is walked, detected and classified exactly
    once, like any other content — a nested ``process()`` would run the
    three most expensive phases over it twice.

    The whole walk is skipped when the document has no cards, so the common
    case costs one dict check.

    Time: O(K + body sizes), Space: O(depth).
    """
    for child in list(node.children):
        _expand_cards_walk(child, ctx)
    if node.content and _CARD_SENTINEL_MARK in node.content:
        _expand_cards_in(node, ctx)


def _expand_cards_in(node: "MarkdownGroupNode", ctx: CardContext) -> None:
    """Expand the sentinels held in ``node.content`` in place.

    A sentinel usually owns the whole content (its own source line, or a
    list item's body). When it is embedded in prose the surrounding text
    is kept as TEXT siblings, mirroring ``_split_inline``.
    """
    pieces = _CARD_SENTINEL_RE.split(node.content)
    if len(pieces) == 1:
        return

    new_children: list["MarkdownGroupNode"] = []
    for i, piece in enumerate(pieces):
        if i % 2 == 0:
            if piece.strip():
                new_children.append(
                    MarkdownGroupNode(type=NodeType.TEXT, content=piece.strip())
                )
            continue
        spec = ctx.specs.get(int(piece))
        if spec is None:  # unknown id — keep the token visible, not silent
            new_children.append(MarkdownGroupNode(type=NodeType.TEXT, content=piece))
            continue
        new_children.append(_build_card(spec, ctx))

    _inherit_glue(node, new_children, ctx.ids)
    if node.type == NodeType.TEXT:
        node.type = NodeType.GROUP
    node.content = ""
    node.children = new_children + node.children


def _build_card(spec: _CardSpec, ctx: CardContext) -> "MarkdownGroupNode":
    """Build the node for one card, body and all.

    The body is grouped as its own little document via
    :func:`_build_block_ast`, so its headings never nest into, close, or
    open a section in the surrounding document, and is then given the same
    block passes Phase 1 + 2 + 2.1 give the top level — scoped to this
    subtree, so the cost is O(body) and bodies are disjoint.

    An image card keeps its URL as ``card_bg_url`` (the renderer paints it
    behind the body). A link card is a plain GROUP carrying ``link_url``,
    so it cannot alter fingerprints — the renderer draws nothing for it.
    """
    if spec.is_image and spec.url is not None:
        card = MarkdownGroupNode(type=NodeType.IMAGE_CARD)
        card.card_bg_url = destination_url(spec.url)
    else:
        card = MarkdownGroupNode(type=NodeType.GROUP)
        card.link_url = spec.url

    sub = _build_block_ast(spec.inner, ctx.group_level, group=spec.url is None)
    if sub.children:
        card.children, card.valign_group = sub.children, sub.valign_group
    elif sub.content:
        card.children = [MarkdownGroupNode(type=NodeType.TEXT, content=sub.content)]
    # A card never keeps content of its own: _subgroup_content's absorb
    # branch would otherwise rewrite its type from under it.
    card.content = ""

    _subgroup_content(card, _split_blank_lines, ctx.ids, crosses_segments=True)
    _subgroup_tables_walk(card)
    _subgroup_content(card, _split_newlines, ctx.ids, mints_segments=True)
    _subgroup_content_classified_multi(
        card,
        [_split_all_lists, _split_blockquote],
        ctx.ids,
    )
    _prune_empty(card)
    _restructure_list_bodies(card, ctx.ids)
    _stamp_list_ordinals(card)
    mark_group(card, lambda line: _is_group_sentinel(line, ctx), ctx.ids)
    # A body may itself hold a card (a link card wrapping an image card).
    _expand_cards_walk(card, ctx)
    return card


def _is_group_sentinel(line: str, ctx: CardContext) -> bool:
    """Whether *line* is the sentinel of a group: a bracket group, or a link card,
    the same group made clickable. An image card is a picture with content."""
    m = _CARD_SENTINEL_RE.fullmatch(line)
    return bool(m) and not ctx.specs[int(m.group(1))].is_image


def _restore_unexpanded_sentinels(node: "MarkdownGroupNode", ctx: CardContext) -> None:
    """Put the original markdown back wherever a sentinel survived.

    Nothing should reach here, but a scanner/expander mismatch must
    degrade to that construct's markdown rather than painting
    ``⟦md2ui-card-7⟧`` on the page.
    """
    if node.content and _CARD_SENTINEL_MARK in node.content:

        def sub(m: re.Match) -> str:
            spec = ctx.specs.get(int(m.group(1)))
            return spec.raw if spec else m.group(0)

        node.content = _CARD_SENTINEL_RE.sub(sub, node.content)
    for child in node.children:
        _restore_unexpanded_sentinels(child, ctx)
