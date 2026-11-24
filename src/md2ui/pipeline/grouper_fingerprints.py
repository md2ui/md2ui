"""The fingerprint pass: what each node of a finished tree IS, structurally.

Phase 6.5 of the grouper, and run again by any stage that rebuilds a tree. One
post-order walk stamps every node's ``fingerprint_hash`` and ``kind_hash``, its
``node_id`` (its path of child indices), its sibling runs (``run_key``,
``repeated_children``, ``orphan_grid``), its child type counts, and how long its
text reads (``avg_word_count`` and the two length categories). The layout
generator reads these stamps and never recomputes them.

How long a node's text reads is decided here too: only text the page draws
counts as words. A picture draws none -- its alt text and URL never reach the
page -- while the Markdown in a photo card's alt slot is parsed into the card's
children and counts like any other text. The layout generator floors a column's
width by the bucket and never recounts.
"""

from md2ui.pipeline.grouper_glue import _is_datapoint_split_group
from md2ui.pipeline.grouper_kinds import _fnv1a_64, _tree_similar, kind_signatures
from md2ui.pipeline.grouper_types import MarkdownGroupNode, NodeType

_TEXT_LENGTH_CATEGORY_ORDER = {
    "one_word": 0,
    "very_short": 1,
    "short": 2,
    "medium": 3,
    "paragraph": 4,
    "long_paragraph": 5,
}


def _word_count_category(wc: float) -> str:
    """Bucket a word count into a text-length category (shared cutoffs)."""
    if wc <= 1:
        return "one_word"
    if wc <= 4:
        return "very_short"
    if wc <= 9:
        return "short"
    if wc <= 40:
        return "medium"
    if wc <= 100:
        return "paragraph"
    return "long_paragraph"


def drawn_word_count(node: MarkdownGroupNode) -> int:
    """The words *node*'s own content draws; a picture draws none."""
    return 0 if node.type == NodeType.IMAGE else len(node.content.split())


class ASTPatternAnalyzer:
    """Analyze repeated tree patterns in a MarkdownGroupNode AST.

    Stamps the tree in place: each node's fingerprint and kind hashes, its
    ``node_id`` (its path of child indices, ``"0.2.1"``), its sibling runs and
    its text-length categories.

    Complexity variables:
        K = total nodes in the AST
        D = max depth of the tree
    """

    def __init__(self, root: MarkdownGroupNode):
        self.root = root
        self._index: dict[str, MarkdownGroupNode] = {}
        # hash -> [leaf word counts per instance]
        self._hash_word_counts: dict[int, list[int]] = {}
        # The _line_kind_hash cache, keyed by id(node): alive only for the
        # duration of one fingerprints() call (see there).
        self._line_kinds: dict[int, int | None] = {}

    # ------------------------------------------------------------------
    # Approach 1 — Structural fingerprinting
    # ------------------------------------------------------------------

    def fingerprints(self) -> None:
        """Stamp every node's structural fingerprint, kind, id, runs and
        text-length categories.

        Time: O(K), Space: O(K).

        A fingerprint encodes ``label(child_fps...)`` recursively, e.g.
        ``"heading(paragraph(),list_item(),list_item())"``.
        """
        self._hash_word_counts = {}
        # The line-kind cache is keyed by id(node), and an id is only a
        # node's identity while that node is alive — so it lives exactly as
        # long as this call and is emptied on the way out, never carried to a
        # later call on a tree that may have changed.
        self._line_kinds = {}
        try:
            self._build_fingerprint(self.root, ())
        finally:
            self._line_kinds = {}
        self._annotate_text_lengths()

    def _annotate_orphans(self, node: MarkdownGroupNode) -> None:
        """Flag lone children that are single members of a KIND *node*'s sibling
        runs grid, so the layout can render them at the siblings' card width.

        For each contiguous same-kind run of *node*'s children (``repeated_children``),
        collect the kinds that appear as a repeated bucket inside any run member (i.e.
        kinds that DO grid somewhere in the run). Then, in any run member, a child
        whose ``kind_hash`` is one of those kinds and occurs exactly once among that
        member's children is an "orphaned repeated element" — mark it ``orphan_grid``.
        Strictly kind-gated, so unique content is never swept in.

        Operates on a SINGLE node: called from ``_build_fingerprint`` the moment
        ``node.repeated_children`` is assigned (its children's own buckets/kinds are
        already computed bottom-up), so no separate tree traversal is needed.
        """
        for run in (node.repeated_children or {}).values():
            repeated_kinds: set[int] = set()
            for m in run:
                for bucket in (m.repeated_children or {}).values():
                    if len(bucket) >= 2 and bucket[0].kind_hash is not None:
                        repeated_kinds.add(bucket[0].kind_hash)
            if not repeated_kinds:
                continue
            for m in run:
                counts: dict[int, int] = {}
                for c in m.children:
                    if c.kind_hash is not None:
                        counts[c.kind_hash] = counts.get(c.kind_hash, 0) + 1
                for c in m.children:
                    if c.kind_hash in repeated_kinds and counts.get(c.kind_hash) == 1:
                        c.orphan_grid = True

    def _build_fingerprint(
        self,
        node: MarkdownGroupNode,
        path: tuple[int, ...],
    ) -> tuple[str, int, str]:
        tag = node.type
        child_results = [
            self._build_fingerprint(child, path + (i,))
            for i, child in enumerate(node.children)
        ]
        # A spacer is blank space (ADR-203): indexed like any child, but
        # silenced — no part of what its parent matches.
        child_results = [
            r for r, c in zip(child_results, node.children) if c.type != NodeType.SPACER
        ]
        child_fps = [r[0] for r in child_results]
        child_wcs = [r[1] for r in child_results]
        child_kinds = [r[2] for r in child_results]

        # The "same-kind" signatures: what this node runs on, and what it
        # adds to its parent's (see kind_signatures).
        kind_sig, kind_up = kind_signatures(node, child_kinds)

        # Segment children into maximal contiguous "same-kind" RUNS, each
        # keyed by a unique run_key. A sibling extends the current run when it
        # is exact-kind equal to its predecessor OR — for multi-child groups
        # (cards) only — within the recursive tree-edit tolerance of the run's
        # SEED (_tree_similar). Anchoring every member to the seed (not the
        # previous member) bounds drift: A,B,C only co-run if each is within
        # budget of one reference card, so look-alikes can't chain apart.
        # Leaf/childless members (pills, KV lines, plain texts) only ever
        # match exactly. Runs stay contiguous and in document order — the layout
        # grid never pulls non-adjacent siblings together — and the generator
        # re-segments each run into columns at render time.
        # Spacers are silenced here too: a run reads straight past one.
        kids = [c for c in node.children if c.type != NodeType.SPACER]
        buckets: dict[int, list[MarkdownGroupNode]] = {}
        n_kids = len(kids)
        i = 0
        while i < n_kids:
            seed = kids[i]
            j = i + 1
            while j < n_kids:
                cur = kids[j]
                prev = kids[j - 1]
                joined = (
                    cur.kind_hash is not None and cur.kind_hash == prev.kind_hash
                ) or (
                    seed.children
                    and cur.children
                    and _tree_similar(seed, cur, self._line_kinds)
                )
                if not joined:
                    break
                j += 1
            run = kids[i:j]
            if len(run) >= 2 and all(m.kind_hash is not None for m in run):
                run_key = _fnv1a_64(run[0].node_id + "#run")
                for m in run:
                    m.run_key = run_key
                buckets[run_key] = list(run)
            i = j if j > i else i + 1
        node.repeated_children = buckets
        # Flag orphaned repeated elements now — children's buckets/kinds are
        # already computed (bottom-up), so no separate traversal is needed.
        self._annotate_orphans(node)

        # Cache the immediate children's type composition on the node so
        # consumers (e.g. layout rules) can ask "what types are here, and
        # how many of each?" in O(1) without re-walking children.
        node.child_types = [c.type for c in node.children]
        type_counts: dict[str, int] = {}
        for t in node.child_types:
            type_counts[t] = type_counts.get(t, 0) + 1
        node.child_type_counts = type_counts

        # Order- and count-preserving fingerprint: every child fingerprint
        # is included in document order, so [text, image, text] and
        # [image, text] produce distinct hashes.
        fp = tag + "(" + ",".join(child_fps) + ")"

        # Leaf word count: own content if leaf, else sum of children's counts
        if not node.children:
            leaf_wc = drawn_word_count(node)
        else:
            leaf_wc = sum(child_wcs)

        # A datapoint value fingerprints as plain TEXT so a stat block
        # matches structurally regardless of how the value ended up shaped:
        #   * a same-line datapoint SPLIT group (one value line shattered
        #     into datapoint/text pieces, e.g. "750/1800 Kcal", "75/100g"),
        #     which must collapse to a single TEXT leaf (not
        #     group(text(),text())) so it matches the unsplit value line; and
        #   * a pure DATAPOINT LEAF (a whole value like "$129,201.40" or
        #     "+$22,910"), so it matches a value that DID split (e.g.
        #     "+2,588" → text) — both read as "one value" for structure.
        # Only the emitted fingerprint changes; children still recurse above
        # (node_ids/index assigned) and the node type/data_points/rendering
        # are untouched.
        if _is_datapoint_split_group(node) or (
            not node.children and node.type == NodeType.DATAPOINT
        ):
            fp = NodeType.TEXT + "()"

        node.run_key, node.orphan_grid = None, False  # no earlier pass's run survives
        node.fingerprint_hash = _fnv1a_64(fp)
        node.kind_hash = _fnv1a_64(kind_sig)
        node.node_id = ".".join(str(i) for i in path)
        self._index[node.node_id] = node
        self._hash_word_counts.setdefault(node.fingerprint_hash, []).append(leaf_wc)
        return fp, leaf_wc, kind_up

    def _annotate_text_lengths(self) -> None:
        """Annotate every indexed node with avg_word_count and text_length_category.

        Called once after _build_fingerprint has populated _hash_word_counts.
        Each node receives the average leaf word count across all instances
        that share its fingerprint_hash.

        Time: O(K), Space: O(H) where H = distinct hashes.
        """
        avg_by_hash: dict[int, float] = {
            h: sum(counts) / len(counts) for h, counts in self._hash_word_counts.items()
        }
        for node in self._index.values():
            h = node.fingerprint_hash
            if h is None:
                continue
            avg = avg_by_hash.get(h)
            if avg is None:
                continue
            node.avg_word_count = round(avg, 2)
            node.text_length_category = _word_count_category(avg)

        # Per-node length: each leaf from its OWN word count (not the cluster
        # average), so a one-word leaf is one_word even when its fingerprint
        # cluster averages longer. Groups inherit the MAX below (widest line).
        for node in self._index.values():
            if node.content and not node.children:
                wc = drawn_word_count(node)
                node.content_length_category = _word_count_category(wc)

        def _propagate(node: MarkdownGroupNode) -> None:
            for c in node.children:
                _propagate(c)
            if not node.content and node.children:
                for attr in ("text_length_category", "content_length_category"):
                    cats = [
                        getattr(c, attr)
                        for c in node.children
                        if getattr(c, attr) is not None
                    ]
                    if cats:
                        setattr(
                            node,
                            attr,
                            max(
                                cats,
                                key=lambda cat: _TEXT_LENGTH_CATEGORY_ORDER.get(
                                    cat, -1
                                ),
                            ),
                        )

        _propagate(self.root)
