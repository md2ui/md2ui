#!/usr/bin/env python3
"""Rewrite each ``***`` section closer as ``<<<``, and delete each one that did nothing.

Until 2026-11-26 a line of three stars (``***``, ``* * *``, ``* ***``, at any
indent) closed the heading section it was written in, one level per line.
Since then that is ``<<<``, alone in column 0, and ``***`` draws a line as
``---`` does. A document written before reads differently now, so this
rewrites it to say what it said.

What each ``***`` did is asked of the grouper of ``OLD_REV`` itself, not
guessed from the text: its `src/md2ui` is unpacked from git into a temporary
directory and run in a subprocess, which reads each line as that grouper's
first phase did (fenced code and HTML comments taken out, ``_break_node_type``)
and groups the document with and without each closer. The closers of a
document are tried in order, each on the document as the earlier tries left
it, so of two marks that do one job only one is kept. Then:

- **a closer whose deletion changes the old grouping acted**: it becomes
  ``<<<`` in column 0 (one level per line, as ``***`` was);
- **a closer whose deletion leaves the old grouping unchanged did nothing**: it
  is deleted, with one blank line of the two around it. It would now draw a
  line.

The deleted ones are reported by where they stood, for a reader to decide
whether a line was meant (then ``---``, which this never writes): ``between``
two blocks of content (the likeliest to have meant a line), ``before`` a
heading, ``beside`` another break line or a bracket line, or at the ``end`` of
the document.
``* ***`` and spaced spellings are counted apart; they follow the same rules.

Every rewritten document is grouped with the code in this checkout and
compared with the old grouping of the original, tree and runs; a mismatch is
listed.

Usage:
    uv run python scripts/rewrite_return_marks.py [--write] [--out DIR] [--report OUT.json] [path …]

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

# The last commit at which ``***`` closed a section.
OLD_REV = "70f8b0f"

_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
# A list marker, which a fence may follow on its line (``- ```html``).
_ITEM_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
_HEADING_RE = re.compile(r"^#{1,6}(?:[ \t]|$)")
_PLAIN_RE = re.compile(r"^\*\*\*$")


# --- the grouping, either side ---------------------------------------------------

_KIT = None  # the grouping kit, built once per process


def grouping_key(text: str) -> str:
    """The grouping of *text* with the md2ui importable here, tree and runs.
    Run in either checkout."""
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


def mark_report(text: str) -> list[list]:
    """``[line index, kind]`` for each line ``OLD_REV``'s grouper read as a
    break: ``closer`` (a ``***``) or ``other``. Run in the worker, with the old
    `src` first on the path."""
    from md2ui.pipeline.grouper_block_splits import _break_node_type

    found = []
    for i, line in enumerate(visible_lines(text)):
        kind = str(getattr(_break_node_type(line), "value", ""))
        if kind:
            found.append([i, "closer" if kind == "section_stop" else "other"])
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
        if not texts:
            return []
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
    answers = {"key": grouping_key, "marks": mark_report}
    print("\n" + json.dumps([answers[what](t) for t in texts]))


# --- the rewrite -----------------------------------------------------------------


def _without(source: list[str], dropped: set[int]) -> str:
    return "\n".join(line for i, line in enumerate(source) if i not in dropped)


def rewrite(source: list[str], acting: list[int], inert: list[int]) -> str:
    """*source* with each *acting* closer written ``<<<`` and each *inert* one
    gone, with the blank line after it when one stands on either side."""
    out = list(source)
    for i in acting:
        out[i] = "<<<"
    gone = set(inert)
    for i in inert:
        after = i + 1
        while after in gone:
            after += 1
        before = i - 1
        while before in gone:
            before -= 1
        if (
            0 <= before
            and after < len(out)
            and not out[before].strip()
            and not out[after].strip()
        ):
            gone.add(after)
    return _without(out, gone)


def where(visible: list[str], i: int, marks: dict[int, str]) -> str:
    """Where the closer on line *i* stood: ``between``, ``before``, ``beside``
    or ``end`` (see the module docstring)."""
    above = next((j for j in range(i - 1, -1, -1) if visible[j].strip()), None)
    below = next((j for j in range(i + 1, len(visible)) if visible[j].strip()), None)
    if below is None:
        return "end"
    from md2ui.pipeline.grouper_groups import group_marks

    if any(
        j in marks or any(group_marks(visible[j]))
        for j in (above, below)
        if j is not None
    ):
        return "beside"
    if _HEADING_RE.match(visible[below]):
        return "before"
    return "between"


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
    # A THEME.md is a theme, not a document: it holds no closers.
    docs = sorted(
        p.resolve()
        for r in roots
        for p in ([r] if r.is_file() else r.rglob("*.md"))
        if not p.name.startswith("THEME")
    )
    texts = {d: d.read_text() for d in docs}
    sources = {d: texts[d].split("\n") for d in docs}

    old = OldGrouper()
    try:
        reports = old.ask("marks", [texts[d] for d in docs])
        marks = {d: {i: k for i, k in found} for d, found in zip(docs, reports)}
        closers = {
            d: [i for i, k in sorted(marks[d].items()) if k == "closer"] for d in docs
        }
        old_keys = dict(zip(docs, old.ask("key", [texts[d] for d in docs])))
        # Each closer tried in order on what the earlier tries left: one batch
        # per position, across every document that has a closer there.
        dropped: dict[Path, set[int]] = {d: set() for d in docs}
        for k in range(max((len(c) for c in closers.values()), default=0)):
            batch = [(d, closers[d][k]) for d in docs if k < len(closers[d])]
            keys = old.ask(
                "key", [_without(sources[d], dropped[d] | {i}) for d, i in batch]
            )
            for (d, i), key in zip(batch, keys):
                if key == old_keys[d]:
                    dropped[d].add(i)
    finally:
        old.close()

    rows = []
    for d in docs:
        visible = visible_lines(texts[d])
        inert = sorted(dropped[d])
        acting = [i for i in closers[d] if i not in dropped[d]]
        rows.append(
            {
                "file": str(d.relative_to(ROOT) if d.is_relative_to(ROOT) else d),
                "acting": [i + 1 for i in acting],
                "inert": {str(i + 1): where(visible, i, marks[d]) for i in inert},
                "unusual": [
                    [i + 1, sources[d][i]]
                    for i in closers[d]
                    if not _PLAIN_RE.match(sources[d][i])
                ],
                "text": rewrite(sources[d], acting, inert),
            }
        )

    for row, d in zip(rows, docs):
        row["equivalent"] = grouping_key(row["text"]) == old_keys[d]
        touched = row["acting"] or row["inert"]
        if touched or not row["equivalent"]:
            print(
                f"{row['file']}: {len(row['acting'])} *** -> <<<"
                + (
                    f"; deleted {len(row['inert'])}: "
                    + ", ".join(f"{n} {w}" for n, w in row["inert"].items())
                    if row["inert"]
                    else ""
                )
                + (f"; spelled {row['unusual']}" if row["unusual"] else "")
                + ("" if row["equivalent"] else "; GROUPS DIFFERENTLY")
            )
        if args.write and touched:
            d.write_text(row["text"])
        if args.out:
            to = args.out / (
                d.relative_to(MARKDOWN) if d.is_relative_to(MARKDOWN) else d.name
            )
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_text(row["text"])
    if args.report:
        args.report.write_text(
            json.dumps([{k: v for k, v in r.items() if k != "text"} for r in rows])
        )
    touched = [r for r in rows if r["acting"] or r["inert"]]
    differ = [r for r in rows if not r["equivalent"]]
    print(
        f"\n{len(docs)} documents, {len(touched)} rewritten "
        f"({sum(len(r['acting']) for r in rows)} <<<, "
        f"{sum(len(r['inert']) for r in rows)} deleted); "
        f"{len(docs) - len(differ)} group as before, {len(differ)} differently"
        + ("" if args.write else " (dry run: nothing written)")
    )
    return 1 if differ else 0


if __name__ == "__main__":
    raise SystemExit(main())
