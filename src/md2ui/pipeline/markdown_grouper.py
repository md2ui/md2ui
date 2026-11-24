import re

from md2ui.pipeline.grouper_types import (
    MarkdownGroupNode,
    NodeType,
)
from md2ui.pipeline.grouper_split_criteria import SplitCriteria
from md2ui.pipeline.grouper_spacers import (
    mark_inline_spacers,
    restore_inline_spacer_text,
    stamp_spacers,
    strip_spacer_lines,
)
from md2ui.pipeline.grouper_block_splits import (
    _BREAK_TYPES,
    _KEEP_WHEN_EMPTY,
    INLINE_CODE_RE,
    _LIST_MARKER_RE,
    _split_all_lists,
    _split_blank_lines,
    _split_blockquote,
    _split_images,
    _split_newlines,
    finish_lines,
)
from md2ui.pipeline.grouper_code_blocks import (
    CodeBlockSpec,
    expand_code_blocks,
    extract_code_blocks,
    restore_code_blocks,
)
from md2ui.pipeline import grouper_charts, grouper_displays
from md2ui.pipeline.grouper_pairs import unpair_unread
from md2ui.pipeline.grouper_annotate import (
    _annotate_data_points_walk,
    _annotate_datapoint_displays,
    _annotate_rotation_indices,
    _detect_through_markers,
    _stamp_finished_tree,
    _stamp_leaf_kinds,
    _wrap_date_chip_groups,
)
from md2ui.pipeline.grouper_element_splits import (
    _split_elements,
    _split_emoji_clusters,
    take_picture_links,
)
from md2ui.pipeline.grouper_drawing_elements import (
    protect_escaped_task_controls,
    restore_escaped_task_controls,
    split_task_controls,
    stamp_task_controls,
)
from md2ui.pipeline.grouper_sliders import (
    protect_escaped_sliders,
    restore_escaped_sliders,
    split_sliders,
    stamp_sliders,
)
from md2ui.pipeline.grouper_fingerprints import ASTPatternAnalyzer
from md2ui.pipeline.grouper_tables import _subgroup_tables_walk
from md2ui.pipeline.grouper_block_ast import HEADING_PATTERN, _build_block_ast
from md2ui.pipeline.grouper_block_passes import (
    _apply_splitter_pieces,
    _assign_source_line_ids,
    _prune_empty,
    _restructure_list_bodies,
    _stamp_list_ordinals,
    _subgroup_content,
    _subgroup_content_classified_multi,
)
from md2ui.pipeline.grouper_cards import (
    CardContext,
    _expand_cards_walk,
    _restore_unexpanded_sentinels,
    _rewrite_constructs,
)
from md2ui.pipeline.grouper_text_tiers import TierContext, _annotate_text_style_tiers
from md2ui.pipeline.grouper_glue import (
    _collapse_groups,
    _wrap_glued_content,
    _wrap_lone_root_content,
)
from md2ui.pipeline.grouper_ids import IdMint
from md2ui.pipeline import grouper_feed_slots
from md2ui.pipeline.grouper_separate import _separate_structured_content_walk
from md2ui.pipeline.grouper_split_apply import (
    _apply_split_result,
    _flatten_empty_text,
)
from md2ui.pipeline.grouper_escapes import BACKSLASH_ESCAPE_RE
from md2ui.pipeline.grouper_memo import memoized
from md2ui.pipeline.grouper_line_flow import (
    _derive_line_split_groups,
    consume_line_valigns,
)
from md2ui.pipeline.data_point_detector import (
    DataPointDetector,
    DataPointType,
)
from md2ui.pipeline.detector_parsers import _parse_emoji


class MarkdownGrouper:
    """Groups markdown text by heading levels and sub-criteria.

    Each subgroup method walks the AST and splits every node that still
    has raw ``content`` into new nodes.  When the split target is a
    non-leaf (already a ``group`` or a ``text`` with existing children),
    the new nodes are inserted *before* those existing children and the
    original node's content is cleared — document order is preserved.
    When the target is a leaf ``text`` node, the split pieces are
    spliced into the parent's children list in place of the original,
    avoiding a redundant wrapper group around the pieces.

    Typical usage::

        grouper = MarkdownGrouper(text)
        grouper.to_ast()
        grouper.subgroup_by_blank_lines()
        grouper.subgroup_by_all_lists()
        print(json.dumps(grouper.ast.to_dict(), indent=2))

    All ``subgroup_*`` methods return *self* so calls can be chained::

        ast = (MarkdownGrouper(text)
               .to_ast()
               .subgroup_by_blank_lines()
               .subgroup_by_all_lists()
               .ast)

    (The full pipeline is :meth:`process`; these are partial entry points.)

    Complexity variables used throughout this class:
        N = total characters in the input text
        L = total lines  (L <= N)
        H = number of headings  (H <= L)
        K = number of nodes currently in the AST (grows with subgroups)
        C = length of a single node's content string

    Key property: ``_subgroup_content`` moves text from ``content`` into
    new children — it never duplicates it.  Total content across all nodes
    is always <= N, so every subgroup pass stays O(N).  A full chain of S
    subgroup calls is O(S * N), effectively O(N) for a constant S.
    """

    def __init__(self, text: str):
        self.text = text
        self.ast: MarkdownGroupNode | None = None
        # The document's id counters, explicit rather than loose on self:
        # see grouper_ids.IdMint for why they are an object.
        self._ids = IdMint()
        # Block-content link/image bodies, keyed by sentinel id. Populated by
        # preprocess, consumed by Phase 2.13 (grouper_cards.CardContext).
        self._cards = CardContext(self._ids)
        # What the two tier runs, Phase 2.16 and 6.055, share
        # (grouper_text_tiers.TierContext).
        self._tiers = TierContext(self._ids)
        # Opaque fenced/indented source, keyed by the sentinel planted during
        # preprocess and expanded after structural grouping has finished.
        self._code_specs: dict[int, CodeBlockSpec] = {}

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def validate(self) -> bool:
        """Return False if input is not a string or is empty/whitespace-only.

        Time: O(N), Space: O(1).
        """
        if not isinstance(self.text, str):
            return False
        if not self.text.strip():
            return False
        return True

    # ------------------------------------------------------------------
    # Preprocessing
    # ------------------------------------------------------------------

    FENCED_CODE_RE = re.compile(r"^(`{3,}|~{3,}).*\n[\s\S]*?^\1\s*$", re.MULTILINE)
    # A 4-space/tab indented run is a CommonMark indented code block only when it
    # is a genuine block start — at the document start or after a blank line. It
    # cannot interrupt a paragraph or a list item's continuation, so an indented
    # run that immediately follows a non-blank line (e.g. the sub-bullets of a
    # double-digit ordered item ``10. ...`` whose content aligns at 4 spaces) is
    # left intact for the list parser. ``lead`` (start-of-text or the blank line)
    # is preserved by the replacement so surrounding structure is untouched.
    INDENTED_CODE_RE = re.compile(
        r"(?P<lead>\A|\n[ \t]*\n)(?P<code>(?:(?: {4}|\t).+\n?)+)"
    )

    @staticmethod
    def _indented_code_sub(m: "re.Match[str]") -> str:
        """Replace an indented run with the code placeholder — unless it is a
        list item's body.

        A list item's continuation is indented to its *content column*, so
        ``-   `` legitimately puts it at 4 spaces, and a blank line between the
        marker and the body satisfies this pattern's ``lead``. Without this
        check that body reads as an indented code block and is destroyed —
        which silently ate any link/image card written inside such an item.

        To find what opened the block, walk back past blank lines *and* past
        further indented lines — an item's body can be several indented runs,
        and for all but the first the nearest non-blank line is the body
        itself. The first line at column zero is the one that decides.
        ``lead`` is preserved either way so surrounding structure is untouched.
        """
        placeholder = m.group("lead") + "[unsupported element (code block)]\n"
        for line in reversed(m.string[: m.start()].split("\n")):
            if not line.strip() or line[:1] in (" ", "\t"):
                continue
            return m.group(0) if _LIST_MARKER_RE.match(line) else placeholder
        return placeholder

    HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
    ZERO_WIDTH_RE = re.compile("[\u200b\u200c\ufeff]")  # not U+200D, a joiner

    def preprocess(self) -> "MarkdownGrouper":
        """Take code blocks out of the text and resolve CommonMark backslash escapes.

        Fenced code blocks (``` or ~~~) and indented code blocks (4-space / tab)
        are swapped for sentinels expanded after grouping, or, on the partial
        entry points, for a placeholder line. Backslash escapes ``\\X`` are
        replaced by the literal character ``X`` for any ASCII-punctuation ``X``
        (the CommonMark-escapable set), and zero-width / BOM characters are
        stripped.

        Returns *self* for chaining.

        Time:  O(N) — each regex makes one pass over the text.
        Space: O(N) — produces a new string of at most the same length.
        """
        self.text, self._feed_slots = grouper_feed_slots.respell(self.text)
        if self._cards.extract:
            # Code is opaque: protect it before removing real document
            # comments, because source code may itself contain ``<!-- -->``.
            text, self._code_specs = extract_code_blocks(self.text)
            text = self.HTML_COMMENT_RE.sub("", text)
        else:
            # Partial-pipeline entry points never reach the expansion phase,
            # so they keep a visible placeholder.
            text = self.HTML_COMMENT_RE.sub("", self.text)
            text = self.FENCED_CODE_RE.sub("[unsupported element (code block)]\n", text)
            text = self.INDENTED_CODE_RE.sub(self._indented_code_sub, text)
        text = self.ZERO_WIDTH_RE.sub("", text)
        # A spacer inside a line becomes one separator character (ADR-203).
        # After code is taken out, before card bodies are, so an alt slot's
        # lines are marked like any others.
        text = mark_inline_spacers(text)
        text = protect_escaped_sliders(protect_escaped_task_controls(text))
        # Before the escape pass, so the scanner still sees "\[" as escaped,
        # and after the comment strip so card bodies carry no HTML comments.
        text = _rewrite_constructs(text, self._cards)
        # Before the escape pass, which would resolve ``\\`` to ``\`` and make
        # an escaped backslash look like a break.
        text = finish_lines(text, HEADING_PATTERN, BACKSLASH_ESCAPE_RE)
        self.text = text
        return self

    # ------------------------------------------------------------------
    # AST construction
    # ------------------------------------------------------------------

    def to_ast(self) -> "MarkdownGrouper":
        """Build the heading-level AST and store it as ``self.ast``.

        Automatically runs ``preprocess`` (code blocks, escapes) and converts
        each thematic break into its
        own leaf: ``---`` a ``horizontal_rule``, ``___`` a ``content_break``,
        ``***`` a ``section_stop`` (consumed before this method returns). The
        node's content is the marker line.

        Returns *self* for chaining.

        Time: O(N), Space: O(N).
        Scans L lines, builds H heading nodes.  Stack pops are amortized
        O(H) total (each heading pushed once, popped at most once).
        Join for content is O(N) total across all headings.
        """
        self.preprocess()

        if not self.validate():
            self.ast = MarkdownGroupNode(type="root")
            return self

        self.ast = _build_block_ast(self.text, self._ids)
        return self

    # ------------------------------------------------------------------
    # Subgroup methods  (each returns self for chaining)
    # ------------------------------------------------------------------

    def subgroup_by_blank_lines(self) -> "MarkdownGrouper":
        """Split every node's content by ``\\n\\n`` → *paragraph* children.

        Time: O(K + N), Space: O(N).
        """
        if self.ast is None:
            self.to_ast()
        assert self.ast is not None
        _subgroup_content(self.ast, _split_blank_lines, self._ids)
        return self

    def subgroup_by_all_lists(self) -> "MarkdownGrouper":
        """Detect any markdown list (unordered, ordered, task)
        and split into labeled children.

        Labels assigned per item:
          - ``list_item``    — unordered  (``- `` / ``* `` / ``+ ``)
          - ``ordered_item`` — ordered    (``1. `` / ``2) ``)
          - ``task_open``    — unchecked  (``- [ ] ``)
          - ``task_done``    — checked    (``- [x] `` / ``- [X] ``)

        Time: O(K + N), Space: O(N).
        Up to 3 regex attempts per line, still O(1) per char.
        """
        if self.ast is None:
            self.to_ast()
        assert self.ast is not None
        _subgroup_content(self.ast, _split_all_lists, self._ids)
        return self

    # ------------------------------------------------------------------
    # Data point annotation
    # ------------------------------------------------------------------

    _ANNOTATE_DEFAULT_LABELS: set[str] = {
        NodeType.TEXT,
        NodeType.KEY,
        NodeType.VALUE,
        NodeType.LIST_ITEM,
        NodeType.ORDERED_ITEM,
        NodeType.TASK_OPEN,
        NodeType.TASK_DONE,
        NodeType.BOLD,
        NodeType.ITALIC,
        NodeType.STRIKETHROUGH,
        NodeType.INLINE_CODE,
        NodeType.TABLE_CELL,
    }

    # ------------------------------------------------------------------
    # Optimised full pipeline
    # ------------------------------------------------------------------

    def process(
        self,
        criteria: SplitCriteria | None = None,
        detector: DataPointDetector | None = None,
    ) -> "MarkdownGrouper":
        """Group the document; see :meth:`_process_once` for the pipeline.

        A document with ``+++`` spacers is grouped without them, and a second
        grouping WITH them only says where each belongs (``grouper_spacers``,
        ADR-203): a spacer is blank space and must not change the tree.
        """
        plain = strip_spacer_lines(self.text)
        if plain is None:
            return self._process_once(criteria, detector)
        # One memo for both groupings: they ask the detector and criteria about
        # nearly the same text, so the second is mostly answered already.
        criteria, detector = memoized(criteria, detector)
        spaced = MarkdownGrouper(self.text)
        spaced._process_once(criteria, detector)
        self.text = plain
        self._process_once(criteria, detector)
        if (
            self.ast is None
            or spaced.ast is None
            or not stamp_spacers(self.ast, spaced.ast)
        ):
            self.ast = spaced.ast
        elif self.ast.children:
            # Node ids are positions, and the spacers took some: number the
            # tree again. Their hashes are silenced, so no fingerprint moves.
            ASTPatternAnalyzer(self.ast).fingerprints()
            # The spacers are leaves, and a group's leaf kinds count them.
            _stamp_leaf_kinds(self.ast)
        return self

    def _process_once(
        self,
        criteria: SplitCriteria | None = None,
        detector: DataPointDetector | None = None,
    ) -> "MarkdownGrouper":
        """Run the complete parsing pipeline in the optimal order.

        Equivalent to calling every ``subgroup_by_*`` method individually, but
        sharing walks where the phases allow it — notably
        ``_separate_structured_content_walk``, one depth-first pass that
        annotates each leaf and then immediately applies KV detection,
        separator and emoji splits, sharing a single criteria call per node
        (styled key-value detection included), and
        ``_subgroup_content_classified_multi``, which applies several splitters
        per visit.

        The pipeline is many full-tree traversals, but **traversals are not what
        it costs**: detection dominates (Phases 3, 4+5 and 5.5 each re-detect
        per node), and each structural walk is cheap. So when adding a phase,
        the thing to keep down is how many times content reaches the detector
        and the split criteria — not the number of walks. That is why Phase
        2.13 splices card bodies in as raw structure to ride the shared passes
        once, rather than running a nested ``process()`` over them.

        Re-asking about the SAME text is free: both are memoized
        (``grouper_memo``), for one call or, with the grouping kit, across
        calls.

        Parameters
        ----------
        criteria :
            A ``SplitCriteria`` (rules only; needs ``.applicable(text)``).
        detector :
            A ``DataPointDetector`` instance.  A fresh one is created when
            *None* is passed.
        Returns *self* for chaining.
        """
        # A memo per call unless the caller brings the kit's (see grouper_memo):
        # most questions the phases ask the detector and criteria are repeats. Wrapping
        # here reaches every phase through the parameters it already takes.
        criteria, detector = memoized(criteria, detector)

        # Only this entry point runs Phase 2.13, so only this one may plant
        # card sentinels (see _rewrite_constructs).
        self._cards.extract = True

        # Phase 1 — block structure (order-sensitive)
        self.to_ast()
        assert self.ast is not None
        _subgroup_content(
            self.ast, _split_blank_lines, self._ids, crosses_segments=True
        )
        _subgroup_tables_walk(self.ast)
        _subgroup_content(self.ast, _split_newlines, self._ids, mints_segments=True)

        # Phase 2 — list extraction only. Item bodies are kept raw (multi-line,
        # blank lines preserved) so the body-restructuring pass below can give
        # them their own paragraph / glued-segment structure. Images are split
        # much later (the Phase 5.5 element walk), not here, so an image inside a list body is
        # positioned inside its paragraph's glued segment rather than hoisted
        # out as a sibling.
        # Links are not split here; a boundary link is peeled later by
        # _peel_boundary_dps_walk (ADR-200), like a boundary emoji.
        _subgroup_content_classified_multi(
            self.ast,
            [_split_all_lists, _split_blockquote],
            self._ids,
        )
        _prune_empty(self.ast)

        # Phase 2.1 — restructure each multi-line list-item / blockquote body
        # like a mini-document (blank-split → newline-split/mint), scoped to
        # those subtrees (via _LIST_ITEM_LABELS) so other content is untouched.
        _restructure_list_bodies(self.ast, self._ids)

        # Phase 2.1b — stamp each ordered item's 1-based running ordinal for the
        # numbered-list gutter marker (the source number is discarded upstream).
        _stamp_list_ordinals(self.ast)

        # Phase 2.13 — expand block-content link/image cards. Placed here
        # because list markers are stripped by now (so a card that is a list
        # item's body cannot destroy the marker) and because everything below
        # — line ids, the image split, and all of Phase 3+ — then walks a
        # card's children as ordinary nodes, exactly once. Skipped entirely
        # when the document has no cards.
        if self._cards.specs:
            _expand_cards_walk(self.ast, self._cards)
            _prune_empty(self.ast)

        # Phase 2.15 — stamp per-physical-source-line ids. At this point every
        # content leaf is exactly one source line (Phase 1 newline split and
        # Phase 2.1 list-body restructure have run; the image split below is
        # intra-line and inherits each parent leaf's id via _inherit_glue). No
        # later pass mints a new line, so every same-line intra-line split
        # inherits one shared id.
        _assign_source_line_ids(self.ast, self._ids)

        # Phase 2.16 — authored display tiers, whole-LINE pass. Deliberately
        # here, before datapoint detection: ``_`` is a regex word character, so
        # a ``\b``-anchored pattern sees ``___$412M___`` differently from
        # ``***$412M***`` and matches only ``$412``, splitting the line and
        # leaving stray markers. Consuming the wrapper first hands the detector
        # clean content. Whole-SEGMENT wraps can't be seen yet (segments don't
        # exist until Phase 4+5), so Phase 6.055 runs the same pass again — it
        # is idempotent, the first pass having already stripped what it stamped.
        _annotate_text_style_tiers(self.ast, self._tiers, record=True)

        # Phase 2.165 — consume the end-of-line VERTICAL ALIGN tokens
        # (`@tp` / `@ct` / `@bs` / `@bm`), recorded against their source line
        # and applied at Phase 6.1 to whichever container turns out to BE that
        # line. Here for the same two reasons as the tiers just above: every
        # content leaf is one source line at this point, and the detector has
        # not run, so the token never reaches it or the split criteria. It also
        # settles the order against the spring — Phase 4+5 reads a line's
        # content after this, so `... @ct` hands the trailing-spring rule the
        # line the author meant rather than one ending in a token.
        line_valigns = consume_line_valigns(self.ast)

        # Safety net: nothing should still hold a sentinel, but if the scanner
        # and the expander ever disagree, put the original markdown back so the
        # construct degrades to its markdown instead of painting the
        # token. Must run before the detector sees any content.
        if self._cards.specs:
            _restore_unexpanded_sentinels(self.ast, self._cards)

        # Phase 3 — data-point annotation before any inline splitting.
        # Gives Phase 4+5 access to protected ranges so data-point regions
        # (URLs, prices, …) are never split at a colon or separator.
        _annotate_data_points_walk(self.ast, detector)

        # Phase 4+5 — prune + annotate + separate (one walk). Structural only:
        # separators, KV, lists, and inner datapoints (criteria-gated).
        # Re-annotation here picks up nodes created after Phase 3
        # (key/value/segment/bold children) and refreshes indices on split nodes.
        _separate_structured_content_walk(
            self.ast, detector, criteria, self._ANNOTATE_DEFAULT_LABELS, self._ids
        )

        # Phase 5.5 — the element walk: images, then the boundary emoji / link /
        # chip peel, node by node in ONE post-order walk (see
        # _peel_boundary_dps_walk).
        #
        # Images come AFTER every pass that reads a line as one string: springs,
        # separators, key-values, colon columns, like every other element. An
        # image cut earlier would arrive at those passes having already cut the
        # line into pieces, stranding its ` - ` or its `...` in a text leaf that
        # nothing claims. Image pieces still share their line's id: an
        # intra-line split inherits its parent's id through `_inherit_glue`.
        #
        # Within each node the image split runs first, so `_split_elements`
        # sees a line whose images are already out of the way. The peel is ungated and runs after all
        # structural splitting, so every leaf's leading / trailing element run
        # is peeled uniformly (no pre-split hoisting, no pure-emoji-separator
        # special case).
        self._peel_boundary_dps_walk(self.ast, detector)

        # Phase 5.55 — drawing elements: sliders, then task controls (standard
        # task markers were stripped by the list pass). After every pass that
        # reads a line as one string, for the same reason as images at 5.5: cut
        # earlier, a control stranded its ` - ` or `...` in a text leaf nothing
        # claimed. Until then the DRAWING_ELEMENT guard (detector_scope) keeps
        # each token whole and away from PERCENTAGE.
        split_sliders(self.ast, self._ids)
        split_task_controls(self.ast, self._ids)
        restore_escaped_task_controls(self.ast)
        restore_escaped_sliders(self.ast)

        # Phase 5.6 — wrap source-glued content segments before collapsing.
        _wrap_glued_content(self.ast)

        # Phase 6 — collapse redundant group nodes (0 or 1 child)
        _collapse_groups(self.ast)

        # Phase 6.04 — the root is a CONTAINER, never a leaf. _build_block_ast
        # leaves a heading-less, break-less document's text on the root for the
        # Phase 1 splits to break up; in a document that is ONE leaf there is
        # nothing to break up, so the text stays on the root and the root gains
        # no child. Every other node means "a leaf to draw" by having content,
        # but the generator reads a childless root as an empty document — so
        # the shortest reply an agent can write, one sentence, would draw a
        # blank page.
        # Placed after the collapse because that is the last pass that can leave
        # a node childless, and before the annotation phases so the new child is
        # stamped like any other leaf.
        _wrap_lone_root_content(self.ast)

        # Phase 6.05 — flag table containers (table_group) on the collapsed
        # tree, before node_ids exist, so the layout generator consumes the
        # flag instead of guessing from child types.
        grouper_displays._flag_table_groups(self.ast)

        # Phase 6.055 — stamp authored display tiers (`_x_` / `__x__` /
        # `___x___`) and consume the underscore wrapper. After the collapse so
        # every leaf is its final line-or-segment (which is what makes the
        # whole-leaf scope check exact), and before 6.06 so an explicit tier
        # wins over an inferred stat tile.
        _annotate_text_style_tiers(self.ast, self._tiers)

        # Phase 6.06 — stamp datapoint display replacements (ratio/unit bars,
        # kv percent bars, date chips) with their self-contained payloads,
        # while in-memory data_points are attached.
        # Unconditional: THEME.md toggles gate consumption, not the AST.
        _annotate_datapoint_displays(self.ast)

        # Phase 6.065 — turn each date-chip leaf into a group(text[key],
        # text[day]) so repeated adjacent chips form a distinct, uniform
        # fingerprint the rule layout grids (only GROUP runs grid; leaf runs
        # stack). Runs before fingerprints (6.5) and line-split (6.1).
        _wrap_date_chip_groups(self.ast)

        # Phase 6.07 — flag chart containers (chart_group, line_group) over bullet
        # runs of Key: value rows in one unit, mirroring the table wrap; a chart wins
        # over the per-row kv_percent_bar and line_chart flags inside it.
        grouper_charts._flag_charts(self.ast)

        # Phase 6.075 — a pair exists only while a display reads it (ADR-205):
        # every `Key: value` pair no display or chart took is its line again.
        unpair_unread(self.ast, detector)

        # Phase 6.08 — restore opaque code blocks only after every pass that
        # interprets Markdown content. Their sentinel established the block's
        # position; the exact source and language now become one CODE_BLOCK
        # leaf, so later stages consume structure rather than re-inferring it.
        if self._code_specs:
            expand_code_blocks(self.ast, self._code_specs, self._ids)
            restore_code_blocks(self.ast, self._code_specs)

        # Phase 6.1 — derive line_split_group from source_line_id: a container
        # flows its children aside iff they are the pieces of ONE physical
        # source line (>=2 content children sharing a source_line_id). Also
        # stores each group's effective source-line id for the generator.
        _derive_line_split_groups(self.ast, line_valigns)

        # Phases 6.15–6.245 — five stamps on the now-final structure, in ONE
        # pre-order walk (_stamp_finished_tree says why fusing them is exact):
        #   6.15  one glue per STACKED block (a Key: value pair, a colon
        #         column). Glue is minted per source LINE, so a line of several
        #         blocks gets one wrapper for the whole line, which 6.1 clears
        #         as a flowed line — leaving the blocks with no glue at all. Must follow 6.1: that pass is post-order, this one needs
        #         ancestor state that is only final once its clears have run.
        #   6.17  drop the separator backslashes; all the splitting is done, so
        #         from here they would only be drawn.
        #   6.2   tag each EMOJI leaf with its render role (heading / text /
        #         alone) and its sibling ordinal, from the now-final heading
        #         context, so the renderer never re-derives it.
        #   6.24  carry a fixed heading style through exactly the section it
        #         owns.
        #   6.245 stamp Root/heading/fixed/list/quote/image-card styling
        #         ancestry for local text-role inheritance.
        # Later stages consume these annotations; they never infer them from
        # text or layout.
        _stamp_finished_tree(self.ast)
        # Any inline spacer mark no separator consumed is the author's `+++`.
        restore_inline_spacer_text(self.ast)

        # Phase 6.246 — each task control's document ordinal and the label of
        # the item it starts, into its drawing_element payload: what a click on
        # it reports (render_actions). After 6.17, so a label is the drawn text.
        stamp_task_controls(self.ast)
        stamp_sliders(self.ast)
        grouper_feed_slots.stamp(self.ast, self._feed_slots)

        # Phase 6.25 — stamp each node's color-rotation slot. Needs the final
        # heading/glue structure (it counts per enclosing section) and the
        # emoji/code variants captured at peel time, so it runs after 6.2.
        _annotate_rotation_indices(self.ast)

        # Phase 6.26 — what each group's leaves all are (pills / keys) and the
        # document's top heading level: the generator reads them on every
        # layout instead of walking subtrees to ask.
        _stamp_leaf_kinds(self.ast)

        # Phase 6.5 — fingerprint & annotate text_length_category on the
        # final tree, so callers don't need a separate fingerprints() call to
        # get populated text_length_category off process().
        ASTPatternAnalyzer(self.ast).fingerprints()

        return self

    def _peel_boundary_dps_walk(
        self, node: "MarkdownGroupNode", detector: DataPointDetector
    ) -> None:
        """Phase 5.5, the element walk: cut out images, then peel the boundary
        ELEMENT run — emoji, links and chips alike — from every leaf of the
        already-separated tree.

        ONE post-order walk does, at each node:

        1. unwrap contentless TEXT wrappers and drop empty leaves — exactly
           ``_flatten_empty_text`` and the ``_prune_empty`` predicate;
        2. cut out images (``_split_images``), absorbed or nested by the same
           :meth:`_apply_splitter_pieces` the multi-splitter walk uses;
        3. peel the pieces that cut produced, then the node itself
           (:meth:`_peel_elements`).

        Children are finished before their parent and each step touches only
        its own node. Neither step creates an empty leaf, which is why the
        prune can run per node instead of over the whole tree.

        Glued ids are minted in post-order, the image split's and the peel's
        interleaved. Nothing reads the value, only which nodes share one.
        """
        for child in list(node.children):
            self._peel_boundary_dps_walk(child, detector)
        _flatten_empty_text(node)
        node.children = [
            c
            for c in node.children
            if c.content or c.children or c.type in _KEEP_WHEN_EMPTY
        ]
        # A BREAK leaf's content is its spelling, and an image / link is already
        # an element: neither is a line to cut (see the same guard in
        # :meth:`_subgroup_content_classified_multi`).
        if (
            node.content
            and node.type not in (NodeType.IMAGE, NodeType.LINK)
            and node.type not in _BREAK_TYPES
        ):
            result = _split_images(node.content)
            if result is not None:
                pieces = _apply_splitter_pieces(node, result, self._ids)
                take_picture_links([node, *pieces])
                for piece in pieces:
                    self._peel_elements(piece, detector)
        self._peel_elements(node, detector)

    def _peel_elements(
        self, node: "MarkdownGroupNode", detector: DataPointDetector
    ) -> None:
        """Peel *node*'s boundary element run — the per-node half of the
        element walk.

        Not gated by the split criteria — a uniform finishing step run after all
        structural separation (separators, KV, inner datapoints).
        :meth:`_split_elements` handles all three element kinds — emoji, links
        and backtick spans — in ONE pass, so the whole leading/trailing run is
        peeled at once and there is no second pass to nest its leftovers. Data
        points inside a paren/quote range are skipped so protected spans like
        ``(↗️ emoji)`` stay intact.

        A split nests in place (via :meth:`_apply_split_result`) so same-line
        content stays grouped: the leaf becomes a container holding the peeled
        run and the remainder (TEXT promoted to GROUP, a heading{n} kept as its
        own container).

        Data points are **re-detected** on the leaf's current content rather than
        reused from the structural phase: marker re-balancing there can shift a
        boundary dp off its annotated offset (e.g. ``***💵 ~~$29.99~~***`` →
        the ``***💵***`` remainder), and fresh detection gives accurate
        positions for the peel and the child partition.
        """
        if not node.content or node.type in (
            NodeType.IMAGE,
            NodeType.LINK,
            NodeType.EMOJI,
            NodeType.DATAPOINT,
            NodeType.INLINE_CODE,  # literal code — never peel its contents
        ):
            return

        dps = _detect_through_markers(node.content, detector)
        # A backtick span is an element too and is NOT a data point (see
        # _element_hits), so a pure chip line — ``` `Sale` `New` ``` — carries no
        # dps at all and must still reach the splitter.
        if not dps and not INLINE_CODE_RE.search(node.content):
            return
        dps = [
            piece
            for dp in dps
            for piece in (
                self._expand_emoji_run_dp(node.content, dp, detector)
                if dp["type"] == DataPointType.EMOJI
                else [dp]
            )
        ]

        node_pq = node.paren_quote_ranges
        if node_pq:
            effective_dps = [
                dp
                for dp in dps
                if not any(ps <= dp["start"] and dp["end"] <= pe for ps, pe in node_pq)
            ]
        else:
            effective_dps = dps

        # Root remainder pieces are plain TEXT (see _apply_all_datapoints_to_node).
        piece_label = NodeType.TEXT if node.type == "root" else node.type
        result = _split_elements(node.content, piece_label, effective_dps)
        if result is None:
            return
        # Refresh node.data_points so the partition uses the accurate
        # (re-detected) positions.
        node.data_points = dps

        # Every split nests in place so same-line content stays grouped: the
        # whole leading/trailing boundary run plus the remainder become children
        # of one container in a single step (TEXT is promoted to GROUP; a
        # heading{n} keeps its label and holds the run inside it; VALUE /
        # SEGMENT / LIST_ITEM and the document root keep their identity too).
        # A single whole-content dp is relabelled in place. See
        # _apply_split_result.
        # Variants ride along on the pieces (_split_elements captures each
        # element's own wrapper before consuming it) and are stamped by
        # _build_split_children / _apply_split_result.
        _apply_split_result(node, result, node_pq, self._ids)

    @staticmethod
    def _expand_emoji_run_dp(
        content: str, dp: dict, detector: DataPointDetector
    ) -> list[dict]:
        """Expand a single EMOJI data point spanning multiple visual emoji
        into one data point per emoji, so :meth:`_split_elements` peels
        one node per emoji (mirroring LINK, which is already one dp per link).

        Reuses ``detector_parsers._parse_emoji`` to rebuild ``value`` for each piece
        so its shape (``emojis``/``count``/``text``) matches what detection
        would have produced for that piece alone. A single-cluster dp is
        returned unchanged.
        """
        span_text = content[dp["start"] : dp["end"]]
        clusters = _split_emoji_clusters(span_text)
        if len(clusters) <= 1:
            return [dp]
        expanded = []
        for start, end in clusters:
            cluster_text = span_text[start:end]
            expanded.append(
                {
                    "type": dp["type"],
                    "matched": cluster_text,
                    "value": _parse_emoji(cluster_text),
                    "start": dp["start"] + start,
                    "end": dp["start"] + end,
                    "is_approximate": False,
                }
            )
        return expanded
