#!/usr/bin/env python3
"""Rewrite each group the old grouper glued as a ``[`` … ``]`` bracket group.

Until glue was removed (ADR-2xx, brackets hold a group), lines written with no
blank line between them were one group: one card, one label-over-value tile.
Since then a newline groups nothing, and a group is written between a ``[`` line
and a ``]`` line. A document written before reads differently now, so this
rewrites it to say what it said.

What was glued is asked of the grouper of ``OLD_REV`` itself, not guessed from
the text: its `src/md2ui` is unpacked from git into a temporary directory and
run in a subprocess, which preprocesses each document exactly as that grouper
did and reports, per block of text it grouped (the document and each multi-line
link or image label), the lines it glued (``glued_runs``), the ``---`` it kept
inside a run (``glued_rules``), and the runs it absorbed into the heading below
them (the heading peel). Those lines are then found in the source, and each
becomes a bracket group:

- **a glued run** of two or more lines is wrapped, ``---`` dividers and tight
  ``...`` springs inside it included. Not wrapped: a run that is all list or
  quote lines (a list is one block), and a run that starts at a heading (a
  section holds its body without one);
- **the heading peel**: the run above a heading, the heading and its section,
  up to the next heading of its level or above, are wrapped together, since a
  group holding a heading is that heading's card;
- **a link or image label** written on lines of its own (``[`` … ``](url)``) is
  read the same way, inside the label. A label that is one glued run needs
  nothing: a label of two lines is a card.

Every rewritten document is then grouped with the code in this checkout and
compared with the old grouping of the original (the tree with its ids numbered
in order of appearance, and the runs); a mismatch is listed with the rules that
touched it. Three things the grouping cannot decide are reported, never
resolved: a label with a blank line that ``OLD_REV`` drew as one pill (now a
card), a heading run followed in its section by more blocks (its old wrapper
has no spelling), and a peel whose section a ``***`` closes.

Usage:
    uv run python scripts/rewrite_bracket_groups.py [--write] [--report OUT.json] [path …]

With no path, the two fixture corpora (`data/markdown/tests`, `tests-render`).
Without `--write` nothing is written: it prints what it would rewrite, per file.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import importlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKDOWN = ROOT / "data" / "markdown"
SCRIPTS = Path(__file__).resolve().parent

# The last commit at which a newline glued two lines into one group.
OLD_REV = "e206985"

_SENTINEL_RE = re.compile(r"⟦md2ui-card-(\d+)⟧")
_CODE_RE = re.compile(r"⟦md2ui-code-(\d+)⟧")
_LIST_OR_QUOTE_RE = re.compile(r"^\s*(?:[-*+]\s|\d+[.)]\s|>)")
_HEADING_RE = re.compile(r"^#{1,6}\s")
_OPENER_RE = re.compile(r"!?\[[ \t]*")


# --- the grouping, either side ---------------------------------------------------

_KIT = None  # the grouping kit, built once per process


def grouping_key(text: str) -> str:
    """The grouping of *text* with the md2ui importable here, tree and runs, its
    glued-segment ids numbered in order of appearance (they are minted in a
    different order once a group is a bracket pair). Run in either checkout."""
    from grouper_snapshot import _runs

    from md2ui import session

    global _KIT
    _KIT = _KIT or session.load_grouping_kit()
    root = session.group_markdown(text, _KIT)
    if root is None:
        return "none"
    seen: dict[int, int] = {}

    def renumber(node: dict) -> dict:
        if "glued_content_id" in node:
            node["glued_content_id"] = seen.setdefault(
                node["glued_content_id"], len(seen)
            )
        for child in node.get("children", []):
            renumber(child)
        return node

    payload = json.dumps([renumber(root.to_dict()), _runs(root)], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def glue_report(text: str) -> dict:
    """What ``OLD_REV``'s grouper glued in *text*, in the lines it grouped. Run
    in the worker, with the old `src` first on the path."""
    from md2ui.pipeline.grouper_block_ast import HEADING_PATTERN
    from md2ui.pipeline.grouper_block_splits import (
        _break_node_type,
        scope_item_dividers,
    )

    # Only OLD_REV has these: they are gone from this checkout, so they are
    # looked up when the worker runs, never imported here.
    splits = importlib.import_module("md2ui.pipeline.grouper_block_splits")
    glued_rules, glued_runs = splits.glued_rules, splits.glued_runs
    _PARTITION_TYPES = splits._PARTITION_TYPES
    from md2ui.pipeline.grouper_spacers import strip_spacer_lines
    from md2ui.pipeline.markdown_grouper import MarkdownGrouper

    grouper = MarkdownGrouper(strip_spacer_lines(text) or text)
    grouper.preprocess()
    specs = grouper._cards.specs
    code = grouper._code_specs

    def expand(line: str) -> list[str]:
        """The source lines a grouped line stands for: a sentinel is the
        construct or code block it replaced, as written."""
        if m := _SENTINEL_RE.search(line):
            spec = specs.get(int(m.group(1)))
            if spec is not None:
                return [x for raw in spec.raw.split("\n") for x in expand(raw)]
        if m := _CODE_RE.search(line):
            spec = code.get(int(m.group(1)))
            if spec is not None:
                return spec.raw.rstrip("\n").split("\n")
        return [line]

    def block(body: str) -> dict:
        lines = scope_item_dividers(body.split("\n"))
        breaks = {i for i, line in enumerate(lines) if _break_node_type(line)}
        heads = [
            (i, len(m.group(1)))
            for i, line in enumerate(lines)
            if i not in breaks and (m := HEADING_PATTERN.match(line))
        ]
        at = {i for i, _ in heads}
        breaks -= glued_rules(lines, breaks, at)
        peels = []
        for line, level in heads:
            j, start = line - 1, line
            while j >= 0 and lines[j].strip() and j not in at:
                if j in breaks and _break_node_type(lines[j]) not in _PARTITION_TYPES:
                    break
                start, j = j, j - 1
            if start < line and not (j >= 0 and j in at):
                peels.append([start, line, level])
        cards = {}
        for i, line in enumerate(lines):
            if (m := _SENTINEL_RE.fullmatch(line.strip())) and int(m.group(1)) in specs:
                spec = specs[int(m.group(1))]
                cards[i] = block(spec.inner)
        return {
            "lines": lines,
            "expanded": [expand(line) for line in lines],
            "runs": glued_runs(lines, breaks),
            "peels": peels,
            "heads": heads,
            "stops": sorted(
                i for i in breaks if _break_node_type(lines[i]) == "section_stop"
            ),
            "cards": cards,
        }

    return block(grouper.text)


class OldGrouper:
    """``OLD_REV``'s grouper in a subprocess: a batch of texts in, answers out."""

    def __init__(self) -> None:
        self._dir = tempfile.TemporaryDirectory(prefix="md2ui-old-")
        archive = subprocess.run(
            ["git", "-C", str(ROOT), "archive", OLD_REV, "src/md2ui"],
            check=True,
            capture_output=True,
        ).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(self._dir.name, filter="data")

    def ask(self, what: str, texts: list[str]) -> list:
        out = subprocess.run(
            [sys.executable, __file__, "--worker", what],
            input=json.dumps(texts),
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "PYTHONPATH": f"{self._dir.name}/src:{SCRIPTS}"},
        ).stdout
        return json.loads(out.splitlines()[-1])

    def close(self) -> None:
        self._dir.cleanup()


def _worker(what: str) -> None:
    texts = json.loads(sys.stdin.read())
    answer = grouping_key if what == "key" else glue_report
    print("\n" + json.dumps([answer(t) for t in texts]))


# --- from the grouped lines back to the source -----------------------------------


def align(expanded: list[list[str]], source: list[str]) -> list[tuple[int, int]]:
    """For each grouped line, the source lines ``(first, last)`` it came from.

    *expanded* is each grouped line written back as the lines it stands for (a
    construct or a code block as its source), so the two sides differ only
    where preprocessing changed a line (an escape resolved, a comment taken
    out), joined two (a hard break) or dropped one (a spacer). Lines that match
    are paired one to one; a changed stretch is shared out in order, each line
    taking the source lines most like it."""
    # Blank lines are left out: they carry nothing to place, and pairing one
    # with a line beside it would shift a stretch by one.
    flat = [(i, x.strip()) for i, lines in enumerate(expanded) for x in lines]
    flat = [(i, x) for i, x in flat if x]
    owner = [i for i, _ in flat]
    a = [x for _, x in flat]
    keep = [j for j, x in enumerate(source) if x.strip()]
    b = [source[j].strip() for j in keep]
    at: list[tuple[int, int]] = [(-1, -1)] * len(a)
    ops = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    for op, i1, i2, j1, j2 in ops:
        if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                at[i1 + k] = (j1 + k, j1 + k)
        elif op == "replace":
            for k, span in enumerate(_share(a[i1:i2], b[j1:j2])):
                at[i1 + k] = (j1 + span[0], j1 + span[1])
    out: list[tuple[int, int]] = [(-1, -1)] * len(expanded)
    for k, (first, last) in enumerate(at):
        if first < 0:
            continue
        i, first, last = owner[k], keep[first], keep[last]
        out[i] = (first, last) if out[i][0] < 0 else (out[i][0], last)
    return out


def _share(grouped: list[str], source: list[str]) -> list[tuple[int, int]]:
    """Share *source* out over *grouped* in order, each grouped line one or more
    consecutive source lines, most alike (a small DP; stretches are short)."""
    n, m = len(grouped), len(source)
    if n == 1:
        return [(0, m - 1)]
    if m < n:
        return [(min(k, m - 1), min(k, m - 1)) for k in range(n)]

    def like(i: int, j: int, k: int) -> float:
        return difflib.SequenceMatcher(
            None, grouped[i], " ".join(source[j:k]), autojunk=False
        ).ratio()

    best = {(0, 0): (0.0, [])}
    for i in range(n):
        nxt: dict = {}
        for (_, j), (score, path) in best.items():
            for k in range(j + 1, m - (n - i - 1) + 1):
                cand = (score + like(i, j, k), [*path, (j, k - 1)])
                if (i + 1, k) not in nxt or cand[0] > nxt[(i + 1, k)][0]:
                    nxt[(i + 1, k)] = cand
        best = nxt
    return best[(n, m)][1]


# --- the rewrite -----------------------------------------------------------------


class Plan:
    """The bracket pairs to write into one document, and why."""

    def __init__(self) -> None:
        self.pairs: list[tuple[int, int, str]] = []  # (first, last, rule)
        self.drops: set[int] = set()  # lines the brackets make redundant
        self.review: list[str] = []

    def wrap(self, first: int, last: int, rule: str, whole=(-1, -1)) -> None:
        """Bracket ``first..last``, unless it is all of a label (*whole*): a
        label is a group already."""
        if 0 <= first < last and (first, last) != whole:
            self.pairs.append((first, last, rule))

    def apply(self, source: list[str]) -> list[str]:
        opens: dict[int, int] = {}
        closes: dict[int, int] = {}
        for first, last, _ in self.pairs:
            opens[first] = opens.get(first, 0) + 1
            closes[last] = closes.get(last, 0) + 1
        out: list[str] = []
        for i, line in enumerate(source):
            out += ["["] * opens.get(i, 0)
            if i not in self.drops:
                out.append(line)
            out += ["]"] * closes.get(i, 0)
        return out


def _trim(source: list[str], first: int, last: int) -> int:
    """*last* stepped back over blank lines and invisible breaks, which close a
    section from outside it."""
    while last > first and (
        not source[last].strip()
        or re.fullmatch(r"\s*([_*;])(\s*\1){2,}\s*", source[last])
    ):
        last -= 1
    return last


def _holds_partition(lines: list[str]) -> bool:
    """Whether a peeled run holds a ``:::`` or ``...`` partition, which the
    checkout after ``OLD_REV`` drew in the heading's section until 2026-11-26."""
    from md2ui.pipeline.grouper_block_splits import _break_node_type

    kinds = ("column_divider", "vertical_spring")
    return any(_break_node_type(line) in kinds for line in lines)


def _title(heading: str) -> str:
    """The visible title of a heading line: its words, without the marks and
    without a trailing ``{#id}``."""
    return re.sub(r"\{#[^{}\s]+\}\s*$", "", heading.lstrip("#")).strip()


def _one_block(lines: list[str]) -> bool:
    """Whether this checkout groups *lines* as one block with no bracket around
    them: a list, a quote or a table, a list's continuation lines included."""
    from md2ui.pipeline.grouper_block_passes import _block_piece
    from md2ui.pipeline.grouper_block_splits import _split_newlines

    pieces = _split_newlines("\n".join(lines)) or [("", "\n".join(lines))]
    return all(_block_piece(text) for _, text in pieces)


def plan_block(
    report: dict, source: list[str], lo: int, hi: int, plan: Plan, label: bool
) -> None:
    """Plan the brackets for one grouped block whose lines came from
    ``source[lo:hi]`` (the document, or a label between its bracket lines)."""
    lines = report["lines"]
    offset = lo
    where = align(report["expanded"], source[lo:hi])
    span = [(a + offset, b + offset) for a, b in where]
    heads = dict(report["heads"])
    content = [i for i, line in enumerate(lines) if line.strip()]
    whole = (-1, -1)
    if label:
        body = [k for k in range(lo, hi) if source[k].strip()]
        whole = (body[0], body[-1]) if body else whole

    for run in report["runs"]:
        if any(where[i][0] < 0 for i in run):
            plan.review.append(
                f"line {offset + 1}: a glued run not found in the source"
            )
            continue
        if run[0] in heads and not _title(lines[run[0]]) and len(run) > 2:
            # A section with no title, glued to its body, was that body's card.
            plan.wrap(span[run[1]][0], span[run[-1]][1], "untitled section body", whole)
            continue
        if run[0] in heads:
            # A heading glued to its first lines, with more blocks after a blank
            # line, drew those lines as an unflagged box under its title. No
            # bracket spells that box (a group is a card): listed, not written.
            tail = [i for i in content if i > run[-1]]
            if tail and tail[0] not in heads and _title(lines[run[0]]):
                plan.review.append(
                    f"line {span[run[0]][0] + 1}: a heading glued to its first lines"
                )
            continue
        if any(i in heads for i in run):
            continue  # the heading peel, below
        if _one_block(lines[run[0] : run[-1] + 1]):
            continue  # a list or a quote is one block without brackets
        plan.wrap(span[run[0]][0], span[run[-1]][1], "glued run", whole)

    for start, line, level in report["peels"]:
        if _holds_partition(lines[start:line]):
            continue  # a row's cells above its heading: still the section's
        after = [h for h, lv in report["heads"] if h > line and lv <= level]
        end = len(lines) - 1
        if after:
            nxt = after[0]
            nxt = min([s for s, h, _ in report["peels"] if h == nxt] + [nxt])
            end = nxt - 1
        stops = [s for s in report["stops"] if line < s <= end]
        if stops:
            # The `]` closes the section now: its `***` would close the one
            # around it.
            plan.drops.add(span[stops[0]][0])
            end = stops[0] - 1
        first = span[start][0]
        last = _trim(source, first, max(b for _, b in span[start : end + 1]))
        plan.wrap(first, last, "heading peel", whole)

    for i, card in report["cards"].items():
        first, last = span[int(i)]
        if first < 0 or last <= first + 1:
            continue
        if not (_OPENER_RE.fullmatch(source[first]) and source[last].startswith("](")):
            continue
        plan_block(card, source, first + 1, last, plan, True)


def _is_pill_reversal(source: list[str]) -> list[int]:
    """Lines opening a label of two lines or more with a blank line between them
    that holds only inline text: one pill before, a card now."""
    out = []
    for i, line in enumerate(source):
        if line.strip() != "[":
            continue
        for j in range(i + 1, min(i + 40, len(source))):
            if source[j].startswith("]("):
                body = [s for s in source[i + 1 : j] if s.strip()]
                inner = source[i + 1 : j]
                blank = any(not s.strip() for s in inner[1:-1])
                block = any(
                    _HEADING_RE.match(s) or "[" in s or _LIST_OR_QUOTE_RE.match(s)
                    for s in body
                )
                if len(body) >= 2 and blank and not block:
                    out.append(i + 1)
                break
            if source[j].strip() == "[":
                break
    return out


def main() -> int:
    if sys.argv[1:2] == ["--worker"]:
        _worker(sys.argv[2])
        return 0
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument(
        "--report", type=Path, help="write the per-document plan as JSON"
    )
    parser.add_argument(
        "--out", type=Path, help="write each rewritten document under this directory"
    )
    args = parser.parse_args()
    roots = args.paths or [MARKDOWN / "tests", MARKDOWN / "tests-render"]
    # A THEME.md is a theme, not a document: it holds no groups to write.
    docs = sorted(
        p.resolve()
        for r in roots
        for p in ([r] if r.is_file() else r.rglob("*.md"))
        if not p.name.startswith("THEME")
    )
    texts = {d: d.read_text() for d in docs}

    old = OldGrouper()
    try:
        reports = old.ask("glue", [texts[d] for d in docs])
        plans: dict[Path, Plan] = {}
        rewritten: dict[Path, str] = {}
        for d, report in zip(docs, reports):
            source = texts[d].split("\n")
            plan = Plan()
            plan_block(report, source, 0, len(source), plan, False)
            plan.review += [
                f"line {n}: a label with a blank line, one pill before, a card now"
                for n in _is_pill_reversal(source)
            ]
            plans[d] = plan
            rewritten[d] = "\n".join(plan.apply(source))
        old_keys = old.ask("key", [texts[d] for d in docs])
    finally:
        old.close()

    rows = []
    for d, old_key in zip(docs, old_keys):
        plan = plans[d]
        same = grouping_key(rewritten[d]) == old_key
        rules: dict[str, int] = {}
        for _, _, rule in plan.pairs:
            rules[rule] = rules.get(rule, 0) + 1
        rows.append(
            {
                "file": str(d.relative_to(ROOT)),
                "pairs": len(plan.pairs),
                "rules": rules,
                "lines_added": 2 * len(plan.pairs),
                "stops_dropped": len(plan.drops),
                "equivalent": same,
                "review": plan.review,
            }
        )
        if plan.pairs or not same or plan.review:
            notes = ", ".join(f"{n} {r}" for r, n in sorted(rules.items())) or "none"
            print(
                f"{d.relative_to(ROOT)}: {notes}"
                + ("" if same else "; GROUPS DIFFERENTLY")
                + "".join(f"\n    review: {r}" for r in plan.review)
            )
        if args.write and plan.pairs:
            d.write_text(rewritten[d])
        if args.out:
            to = args.out / d.relative_to(MARKDOWN)
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_text(rewritten[d])
    if args.report:
        args.report.write_text(json.dumps(rows, indent=2))
    touched = [r for r in rows if r["pairs"]]
    differ = [r for r in rows if not r["equivalent"]]
    print(
        f"\n{len(docs)} documents, {len(touched)} rewritten "
        f"({sum(r['pairs'] for r in rows)} groups); "
        f"{len(docs) - len(differ)} group as before, {len(differ)} differently"
        + ("" if args.write else " (dry run: nothing written)")
    )
    return 1 if differ else 0


if __name__ == "__main__":
    raise SystemExit(main())
