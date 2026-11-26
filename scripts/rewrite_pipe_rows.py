#!/usr/bin/env python3
"""Rewrite each ``:::`` row divider the old grouper read as ``|||``.

Until 2026-11-25 a line of three colons divided a row into cells (``:::``,
``:::2``, ``::: 1 >``). Since then that is ``|||``, with the same options, and a
leftover ``:::`` prints as text. A document written before reads differently
now, so this rewrites it to say what it said.

Which lines were dividers is asked of the grouper of ``OLD_REV`` itself, not
guessed from the text: its `src/md2ui` is unpacked from git into a temporary
directory and run in a subprocess, which reads each line as that grouper's
first phase did (HTML comments taken out, list items given their own indented
dividers, ``_break_node_type``). A line it read as a divider becomes ``|||``
followed by what came after its colons (options and a trailing comment kept); a
top-level one loses its indentation, since ``|||`` is a column-0 mark and an
indented one belongs to a list item. Every other ``:::`` line (``::: note``, a
line of prose) stays as written and is listed. Fenced code is never touched.

Two more lists are reported, never resolved:

- **inert dividers**: a divider whose deletion leaves the old grouping
  unchanged. It is rewritten all the same (a leftover ``:::`` would now print),
  but the author may have meant nothing by it;
- **mismatches**: every rewritten document is grouped with the code in this
  checkout and compared with the old grouping of the original (tree and runs).

Usage:
    uv run python scripts/rewrite_pipe_rows.py [--write] [--out DIR] [--report OUT.json] [path …]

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

# The last commit at which ``:::`` divided a row.
OLD_REV = "9bbd02b"

_COLONS_RE = re.compile(r"^([ \t]*):(?:[ \t]*:){2,}")
_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
# A list marker, which a fence may follow on its line (``- ```html``).
_ITEM_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")


# --- the grouping, either side ---------------------------------------------------

_KIT = None  # the grouping kit, built once per process


def grouping_key(text: str) -> str:
    """The grouping of *text* with the md2ui importable here, tree and runs. Run
    in either checkout."""
    from grouper_snapshot import _runs

    from md2ui import session

    global _KIT
    _KIT = _KIT or session.load_grouping_kit()
    root = session.group_markdown(text, _KIT)
    if root is None:
        return "none"
    payload = json.dumps([root.to_dict(), _runs(root)], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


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


def divider_report(text: str) -> list[list]:
    """``[line index, scoped]`` for each line ``OLD_REV``'s grouper read as a
    ``:::`` divider; *scoped* when it was a list item's. Run in the worker, with
    the old `src` first on the path."""
    from md2ui.pipeline.grouper_block_splits import (
        COLUMN_DIVIDER_RE,
        DIVIDER_SHAPED_RE,
        _break_node_type,
        scope_item_dividers,
    )
    from md2ui.pipeline.grouper_types import ITEM_DIVIDER, NodeType

    lines = visible_lines(text)
    scoped = scope_item_dividers(lines)
    found = []
    for i, (raw, line) in enumerate(zip(lines, scoped)):
        if not _COLONS_RE.match(raw):
            continue
        if ITEM_DIVIDER in line:
            if DIVIDER_SHAPED_RE.match(line.split(ITEM_DIVIDER, 1)[1]):
                found.append([i, True])
        elif _break_node_type(line) == NodeType.COLUMN_DIVIDER:
            assert DIVIDER_SHAPED_RE.match(line) or COLUMN_DIVIDER_RE.match(line)
            found.append([i, False])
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
    answer = grouping_key if what == "key" else divider_report
    print("\n" + json.dumps([answer(t) for t in texts]))


# --- the rewrite -----------------------------------------------------------------


def respell(line: str, scoped: bool) -> str:
    """*line*, a divider, as ``|||``: what followed its colons kept, its
    indentation kept only for a list item's."""
    m = _COLONS_RE.match(line)
    assert m is not None
    return (m.group(1) if scoped else "") + "|||" + line[m.end() :]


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
    # A THEME.md is a theme, not a document: it holds no rows.
    docs = sorted(
        p.resolve()
        for r in roots
        for p in ([r] if r.is_file() else r.rglob("*.md"))
        if not p.name.startswith("THEME")
    )
    texts = {d: d.read_text() for d in docs}

    old = OldGrouper()
    try:
        reports = old.ask("dividers", [texts[d] for d in docs])
        rewritten: dict[Path, str] = {}
        kept: dict[Path, list[int]] = {}
        dropped: list[tuple[Path, int, str]] = []
        for d, found in zip(docs, reports):
            source = texts[d].split("\n")
            visible = visible_lines(texts[d])
            out = list(source)
            for i, scoped in found:
                out[i] = respell(source[i], scoped)
                dropped.append((d, i, "\n".join(source[:i] + source[i + 1 :])))
            at = {i for i, _ in found}
            kept[d] = [
                i + 1
                for i, line in enumerate(visible)
                if _COLONS_RE.match(line) and i not in at
            ]
            rewritten[d] = "\n".join(out)
        old_keys = old.ask("key", [texts[d] for d in docs])
        drop_keys = old.ask("key", [t for _, _, t in dropped])
    finally:
        old.close()

    key_of = dict(zip(docs, old_keys))
    inert: dict[Path, list[int]] = {}
    for (d, i, _), key in zip(dropped, drop_keys):
        if key == key_of[d]:
            inert.setdefault(d, []).append(i + 1)

    rows = []
    for d, found in zip(docs, reports):
        same = grouping_key(rewritten[d]) == key_of[d]
        row = {
            "file": str(d.relative_to(ROOT)),
            "lines": [i + 1 for i, _ in found],
            "scoped": sum(1 for _, s in found if s),
            "kept": kept[d],
            "inert": inert.get(d, []),
            "equivalent": same,
        }
        rows.append(row)
        if found or kept[d] or not same:
            print(
                f"{row['file']}: {len(found)} divider(s)"
                + (f", {row['scoped']} in list items" if row["scoped"] else "")
                + (f"; kept as text: lines {kept[d]}" if kept[d] else "")
                + (f"; inert: lines {row['inert']}" if row["inert"] else "")
                + ("" if same else "; GROUPS DIFFERENTLY")
            )
        if args.write and found:
            d.write_text(rewritten[d])
        if args.out:
            to = args.out / d.relative_to(MARKDOWN)
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_text(rewritten[d])
    if args.report:
        args.report.write_text(json.dumps(rows, indent=2))
    touched = [r for r in rows if r["lines"]]
    differ = [r for r in rows if not r["equivalent"]]
    print(
        f"\n{len(docs)} documents, {len(touched)} rewritten "
        f"({sum(len(r['lines']) for r in rows)} lines); "
        f"{len(docs) - len(differ)} group as before, {len(differ)} differently"
        + ("" if args.write else " (dry run: nothing written)")
    )
    return 1 if differ else 0


if __name__ == "__main__":
    raise SystemExit(main())
