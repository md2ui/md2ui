#!/usr/bin/env python3
"""Rewrite each ``___`` stop as ``;;;``, and each ``;;;`` row chain as bracketed rows.

Until 2026-11-26 two marks split one job. ``___`` alone on its line was the
stop: an invisible break that ended the run, the row and, as a section's last
line, the section. ``;;;`` closed a ``|||`` row and kept the run going, so rows
closed by it gridded. Since then ``;;;`` is THE stop, with every job ``___``
had, ``___`` draws a line as ``---`` does, and rows that grid are each written
in brackets, ``[`` … ``|||`` … ``]``. A document written before reads
differently now, so this rewrites it to say what it said.

What each mark did is asked of the grouper of ``OLD_REV`` itself, not guessed
from the text: its `src/md2ui` is unpacked from git into a temporary directory
and run in a subprocess, which reads each line as that grouper's first phase
did (fenced code and HTML comments taken out, ``_break_node_type``) and groups
the document with and without each mark. Then:

- **a ``___`` stop** (a line the old grouper read as ``content_break``) becomes
  ``;;;``, its indentation kept: the same meaning, so the same grouping;
- **a ``___`` inside a line**, between `` : `` column cuts, becomes ``;;;`` too:
  the old grouper cut there with the same break;
- **an old ``;;;`` that did nothing** (its deletion leaves the old grouping
  unchanged) is deleted: it would now stop a run;
- **an old ``;;;`` that acted** closed a row. Each row it bounds is wrapped in
  ``[`` … ``]`` (a stretch of fewer than two cells is no row) and the ``;;;``
  lines go: a ``;;;`` between two rows becomes ``][``. A row's extent is read off the lines, at the bracket depth the
  ``;;;`` sits at: it runs from the ``;;;`` to the next ``;;;``, stop, bracket
  edge or heading. A row with no ``;;;`` on one side runs back to the heading
  that opens its section (included, as cell 1 holds it), or on to the next
  heading of that section's level or above. A heading right under a ``|||`` is
  a cell's and does not bound it, and a ``---`` alone after the last cell
  paints under the row, so it stays outside the brackets.

Two lists are reported for the owner, never resolved:

- **``___`` that did nothing**: a stop whose deletion leaves the old grouping
  unchanged (inert), or changes nothing but the break leaf itself (invisible:
  no run, row or section moved). Rewritten as ``;;;`` all the same, so the
  rewrite stays exact; the author may have meant a drawn line;
- **``___`` beside a ``---``**: the taught "a line, then a cut" pair. ``---``
  then ``;;;`` means what it meant; worth a look that it still reads so.

Every rewritten document is grouped with the code in this checkout and
compared with the old grouping of the original, tree and runs (a stop's
spelling aside); a mismatch is listed.

Usage:
    uv run python scripts/rewrite_semicolon_stops.py [--write] [--out DIR] [--report OUT.json] [path …]

With no path, the two fixture corpora (`data/markdown/tests`, `tests-render`).
Without `--write` nothing is written: it prints what it would rewrite, per file.
"""

from __future__ import annotations

import argparse
import hashlib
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

# The last commit at which ``___`` was the stop and ``;;;`` closed a row.
OLD_REV = "0c9aa42"

_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
# A list marker, which a fence may follow on its line (``- ```html``).
_ITEM_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
_HEADING_RE = re.compile(r"^(#{1,6})(?:[ \t]|$)")
_DIVIDER_RE = re.compile(r"^\|\|\|")
_RULE_RE = re.compile(r"^[ \t]*-(?:[ \t]*-){2,}[ \t]*$")
# A ``___`` piece between `` : `` column cuts, as the old separator split read
# it: the whole piece, nothing else in it.
_INLINE_RE = re.compile(r"(?<= : )_(?:[ \t]*_){2,}(?= : )")


# --- the grouping, either side ---------------------------------------------------

_KIT = None  # the grouping kit, built once per process


def grouping_key(text: str, strip: bool = False) -> str:
    """The grouping of *text* with the md2ui importable here, tree and runs: a
    ``content_break``'s spelling left out, glued-segment ids numbered in order
    of appearance. With *strip*, only its shape: the ``content_break`` leaves
    left out before the runs are read, and of each node only its type, its
    text and its flags (the counts, hashes and ids every node carries move
    with any leaf). Run in either checkout."""
    from grouper_snapshot import _runs

    from md2ui import session

    global _KIT
    _KIT = _KIT or session.load_grouping_kit()
    root = session.group_markdown(text, _KIT)
    if root is None:
        return "none"
    if strip:
        _strip_breaks(root)
    seen: dict[int, int] = {}

    def normal(node: dict) -> dict:
        if node["type"] == "content_break":
            node["content"] = "stop"
        if "glued_content_id" in node:
            node["glued_content_id"] = seen.setdefault(
                node["glued_content_id"], len(seen)
            )
        for child in node.get("children", []):
            normal(child)
        return node

    tree = normal(root.to_dict())
    payload = json.dumps([_shape(tree) if strip else tree, _runs(root)], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _shape(node: dict) -> dict:
    """*node*'s type, text, flags and children: what it is, not what it counts."""
    keep = {"type", "content", "children"}
    out = {k: v for k, v in node.items() if k in keep or v is True}
    out["children"] = [_shape(c) for c in node.get("children", [])]
    return out


def _strip_breaks(node) -> None:
    node.children = [c for c in node.children if c.type != "content_break"]
    for child in node.children:
        _strip_breaks(child)


def visible_lines(text: str) -> list[str]:
    """*text*'s lines with fenced code blanked (a fence may open a list item),
    then HTML comments emptied, newlines kept so the numbers hold: what a
    whole-line mark is read on."""
    out, fence = [], None
    for line in text.split("\n"):
        mark = _ITEM_RE.sub("", line).lstrip()[:3]
        if mark in ("```", "~~~"):
            fence = None if fence == mark else fence or mark
            out.append("")
        else:
            out.append("" if fence else line)
    bare = _COMMENT_RE.sub(lambda m: "\n" * m.group().count("\n"), "\n".join(out))
    return bare.split("\n")


def mark_report(text: str) -> list[list]:
    """``[line index, kind]`` for each line ``OLD_REV``'s grouper read as a
    break: ``stop`` (a ``___``), ``closer`` (a ``;;;``), ``section`` (a
    ``***``) or ``divider`` (a column-0 ``|||``). Run in the worker, with the
    old `src` first on the path."""
    from md2ui.pipeline.grouper_block_splits import _break_node_type

    # By value: the old grouper's ``row_closer`` type is gone from this one.
    kinds = {"content_break": "stop", "row_closer": "closer"}
    kinds |= {"section_stop": "section", "column_divider": "divider"}
    found = []
    for i, line in enumerate(visible_lines(text)):
        kind = kinds.get(str(getattr(_break_node_type(line), "value", "")))
        if kind and (kind != "divider" or _DIVIDER_RE.match(line)):
            found.append([i, kind])
    return found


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
    answers = {
        "key": grouping_key,
        "stripped": lambda t: grouping_key(t, strip=True),
        "marks": mark_report,
    }
    print("\n" + json.dumps([answers[what](t) for t in texts]))


# --- the rows an old ``;;;`` bounded ----------------------------------------------


def _depths(visible: list[str]) -> list[int]:
    """The bracket depth each line sits at: a ``[`` line opens one for the lines
    after it, a ``]`` (or ``](url)``) closes it, ``][`` does both. Column 0
    only, as the grouper matches them."""
    from md2ui.pipeline.grouper_groups import group_marks

    depth, out = 0, []
    for line in visible:
        closes, opens = group_marks(line)
        if closes:
            depth = max(depth - 1, 0)
        out.append(depth)
        if opens:
            depth += 1
    return out


def bracket_rows(
    source: list[str],
    visible: list[str],
    marks: dict[int, str],
    closers: set[int],
    inert: set[int],
) -> tuple[list[str], list[tuple[int, int]]]:
    """*source* with every row an acting ``;;;`` (*closers*) bounds wrapped in
    ``[`` … ``]`` and those lines replaced, and the *inert* closers' lines
    left out; the rows' line spans, for the report. *marks* is the old
    grouper's reading of every break line."""
    depth = _depths(visible)

    def nonblank(i: int, step: int, stop: int) -> int | None:
        while i != stop and not visible[i].strip():
            i += step
        return None if i == stop else i

    def cell_heading(i: int) -> bool:
        before = nonblank(i - 1, -1, -1)
        return before is not None and marks.get(before) == "divider"

    def level(i: int) -> int:
        m = _HEADING_RE.match(visible[i])
        return len(m.group(1)) if m else 0

    def bound(i: int, d: int) -> bool:
        # A bracket line of a group inside the row sits at the row's depth and
        # bounds nothing; the edge of the group holding the row is shallower.
        # A `***` closes a cell's section, not the row: its pass runs first.
        return depth[i] < d or (depth[i] == d and marks.get(i) in ("stop", "closer"))

    def cells(first: int, last: int, d: int) -> int:
        """How many cells the dividers at depth *d* make of the lines."""
        parts, filled = 0, False
        for i in range(first, last + 1):
            if depth[i] == d and marks.get(i) == "divider":
                parts, filled = parts + filled, False
            elif visible[i].strip():
                filled = True
        return parts + filled

    rows: list[tuple[int, int]] = []
    for k in sorted(closers):
        d = depth[k]
        # Above: back to the previous closer, stop or edge, or to the heading
        # that opens the section (included).
        a = k - 1
        while a >= 0 and not bound(a, d):
            if level(a) and depth[a] == d and not cell_heading(a):
                a -= 1
                break
            a -= 1
        above = (a + 1, k - 1)
        # Below: on to the next closer, stop or edge, or to the heading that
        # closes the section the row is in: the row's own first heading's, or
        # else the one the closer is written in.
        start = nonblank(k + 1, 1, len(visible))
        holder = (
            level(start)
            if start is not None and level(start)
            else next(
                (level(i) for i in range(k - 1, -1, -1) if level(i) and depth[i] == d),
                0,
            )
        )
        b = k + 1
        while b < len(visible) and not bound(b, d):
            closing = level(b) and depth[b] == d and not cell_heading(b)
            if closing and b != start and holder and level(b) <= holder:
                break
            b += 1
        below = (k + 1, b - 1)
        for first, last in (above, below):
            first = nonblank(first, 1, last + 1)
            last = nonblank(last, -1, first - 1) if first is not None else None
            if first is None or last is None or cells(first, last, d) < 2:
                continue
            dividers = [
                i
                for i in range(first, last + 1)
                if marks.get(i) == "divider" and depth[i] == d
            ]
            # Rules alone after the last cell paint under the row, outside it.
            while last > dividers[-1] and (
                _RULE_RE.match(visible[last]) or not visible[last].strip()
            ):
                last -= 1
            if (first, last) not in rows:
                rows.append((first, last))

    opens = {first for first, _ in rows}
    shuts = {last for _, last in rows}
    # A row's `]` / `[` lands on the closer it meets, so `;;;` between two rows
    # becomes `][`; one it does not meet gets a line of its own.
    marks_at: dict[int, str] = {}
    for k in sorted(closers):
        before, after = nonblank(k - 1, -1, -1), nonblank(k + 1, 1, len(visible))
        marks_at[k] = ("]" if before in shuts else "") + ("[" if after in opens else "")
        shuts.discard(before)
        opens.discard(after)
    out: list[str] = []
    for i, line in enumerate(source):
        if i in inert:
            continue
        if i in closers:
            if marks_at[i]:
                out.append(marks_at[i])
            continue
        if i in opens:
            out.append("[")
        out.append(line)
        if i in shuts:
            out.append("]")
    return out, sorted(rows)


# --- the rewrite -----------------------------------------------------------------


def respell(line: str) -> str:
    """*line*, a ``___`` stop, as ``;;;``: its indentation kept."""
    return line[: len(line) - len(line.lstrip(" \t"))] + ";;;"


def main() -> int:
    if sys.argv[1:2] == ["--worker"]:
        _worker(sys.argv[2])
        return 0
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--report", type=Path, help="write the per-document plan")
    parser.add_argument(
        "--out", type=Path, help="write each rewritten document under this directory"
    )
    args = parser.parse_args()
    roots = args.paths or [MARKDOWN / "tests", MARKDOWN / "tests-render"]
    # A THEME.md is a theme, not a document: it holds no stops.
    docs = sorted(
        p.resolve()
        for r in roots
        for p in ([r] if r.is_file() else r.rglob("*.md"))
        if not p.name.startswith("THEME")
    )
    texts = {d: d.read_text() for d in docs}

    old = OldGrouper()
    try:
        reports = old.ask("marks", [texts[d] for d in docs])
        marks = {d: {i: k for i, k in found} for d, found in zip(docs, reports)}
        # Each `___` and `;;;` taken out alone: what did it do?
        dropped = [
            (d, i)
            for d in docs
            for i, k in sorted(marks[d].items())
            if k in ("stop", "closer")
        ]
        without = [
            "\n".join(texts[d].split("\n")[:i] + texts[d].split("\n")[i + 1 :])
            for d, i in dropped
        ]
        old_keys = dict(zip(docs, old.ask("key", [texts[d] for d in docs])))
        old_stripped = dict(zip(docs, old.ask("stripped", [texts[d] for d in docs])))
        drop_keys = old.ask("key", without)
        drop_stripped = old.ask("stripped", without)
    finally:
        old.close()

    effect: dict[tuple[Path, int], str] = {}
    for (d, i), key, stripped in zip(dropped, drop_keys, drop_stripped):
        effect[d, i] = (
            "inert"
            if key == old_keys[d]
            else "invisible"
            if stripped == old_stripped[d]
            else "acting"
        )

    rows_out = []
    for d in docs:
        source = texts[d].split("\n")
        visible = visible_lines(texts[d])
        m = marks[d]
        stops = [i for i, k in sorted(m.items()) if k == "stop"]
        closers = {i for i, k in m.items() if k == "closer"}
        acting = {i for i in closers if effect[d, i] == "acting"}
        inline = [i for i, line in enumerate(visible) if _INLINE_RE.search(line)]
        out = list(source)
        for i in stops:
            out[i] = respell(source[i])
        for i in inline:
            out[i] = _INLINE_RE.sub(";;;", source[i])
        out, rows = bracket_rows(out, visible, m, acting, closers - acting)
        text = "\n".join(out)
        nearby = [
            i + 1
            for i in stops
            if any(
                _RULE_RE.match(visible[j])
                for j in (i - 1, i + 1, i - 2, i + 2)
                if 0 <= j < len(visible)
            )
        ]
        rows_out.append(
            {
                "file": str(d.relative_to(ROOT)),
                "stops": [i + 1 for i in stops],
                "inline": [i + 1 for i in inline],
                "stops_inert": [i + 1 for i in stops if effect[d, i] == "inert"],
                "stops_invisible": [
                    i + 1 for i in stops if effect[d, i] == "invisible"
                ],
                "stops_beside_rule": nearby,
                "closers": [i + 1 for i in sorted(closers)],
                "closers_inert": [i + 1 for i in sorted(closers - acting)],
                "rows": [[a + 1, b + 1] for a, b in rows],
                "text": text,
            }
        )

    for row, d in zip(rows_out, docs):
        row["equivalent"] = grouping_key(row["text"]) == old_keys[d]
        row["stripped_equivalent"] = (
            grouping_key(row["text"], strip=True) == old_stripped[d]
        )
        touched = row["stops"] or row["closers"] or row["inline"]
        if touched or not row["equivalent"]:
            print(
                f"{row['file']}: {len(row['stops'])} ___ -> ;;;"
                + (f", {len(row['inline'])} inline" if row["inline"] else "")
                + (
                    f"; {len(row['closers'])} ;;; ({len(row['closers_inert'])} inert)"
                    f" -> {len(row['rows'])} bracketed row(s)"
                    if row["closers"]
                    else ""
                )
                + (
                    f"; ___ that did nothing: {row['stops_inert'] + row['stops_invisible']}"
                    if row["stops_inert"] or row["stops_invisible"]
                    else ""
                )
                + ("" if row["equivalent"] else "; GROUPS DIFFERENTLY")
            )
        if args.write and touched:
            d.write_text(row["text"])
        if args.out:
            to = args.out / d.relative_to(MARKDOWN)
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_text(row["text"])
    if args.report:
        args.report.write_text(
            json.dumps([{k: v for k, v in r.items() if k != "text"} for r in rows_out])
        )
    touched = [r for r in rows_out if r["stops"] or r["closers"] or r["inline"]]
    differ = [r for r in rows_out if not r["equivalent"]]
    print(
        f"\n{len(docs)} documents, {len(touched)} rewritten; "
        f"{len(docs) - len(differ)} group as before, {len(differ)} differently"
        + ("" if args.write else " (dry run: nothing written)")
    )
    return 1 if differ else 0


if __name__ == "__main__":
    raise SystemExit(main())
