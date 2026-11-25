#!/usr/bin/env python3
"""Rewrite each ` - ` the old grouper cut a line at as ` | `.

Until ` - ` was retired as a cut (ADR-205, amended 2026-11-25), a spaced dash
divided a line exactly as ` | ` does. Since then it is a dash. A document written
before reads differently now, so this rewrites it to say what it said: every
` - ` the grouper of ``OLD_REV`` cut at becomes ` | `, and every other ` - ` (a
sentence's dash, a date or time range a value covered, a list marker, code)
stays as written.

Which dashes were cuts is asked of that grouper itself, not guessed from the
text. ``OLD_REV``'s `src/md2ui` is unpacked from git into a temporary directory
and run in a subprocess. A spaced dash was a cut when writing ` | ` in its place
leaves that grouping unchanged (tree and runs, reading each recorded `-` gap as
`|`), and was text when it changes it. A document's dashes are tried all at
once first and one by one only when that fails; the chosen set is grouped again
as a whole and must still match.

Two things the grouping cannot decide are reported, never resolved:

- **The dashes the author meant as prose** (`--keep`): a JSON file of verdicts,
  `{"candidates": [{"file", "line", "dash_on_line", "verdict"}, …]}`, `file`
  repo-relative. A candidate whose verdict is not `cut` (`prose`, or `hand` for a
  line the owner rewrites by hand) keeps its ` - `. `dash_on_line` counts the
  line's spaced dashes from 1, list markers included. A kept dash no longer
  cuts, so its document is an intended difference.
- **A cut a ` | ` draws a line at**: a `THEME.md` beside the document with
  `## Vertical Rule` `Draw: yes` draws one at every ` | `, and drew none at a
  ` - `.

Every rewritten document is then grouped with the code in this checkout and
compared with the old grouping of the original; a mismatch is listed.

Usage:
    uv run python scripts/rewrite_dash_cuts.py [--keep VERDICTS.json] [--write] [path …]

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

# The last commit at which a spaced ` - ` cut a line.
OLD_REV = "c6633f3"

_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
_DRAWS_RE = re.compile(
    r"^## Vertical Rule\s*$(?:\n(?!## ).*)*?\n\s*-?\s*Draw:\s*yes", re.M
)


# --- the grouping, either side ---------------------------------------------------


def grouping_key(text: str) -> str:
    """The grouping of *text* with the md2ui importable here, tree and runs, a
    recorded `-` gap read as `|`. Run in either checkout: the worker below
    imports this module with the old `src` first on its path."""
    from grouper_snapshot import _runs

    from md2ui.pipeline.data_point_detector import DataPointDetector
    from md2ui.pipeline.grouper_split_criteria import SplitCriteria
    from md2ui.pipeline.markdown_grouper import MarkdownGrouper

    grouper = MarkdownGrouper(text)
    grouper.process(SplitCriteria(), DataPointDetector())
    if grouper.ast is None:
        return "none"

    def gaps_as_pipes(node: dict) -> dict:
        if "separator_chars" in node:
            node["separator_chars"] = [
                g.replace("-", "|") for g in node["separator_chars"]
            ]
        for child in node.get("children", []):
            gaps_as_pipes(child)
        return node

    tree = gaps_as_pipes(grouper.ast.to_dict())
    payload = json.dumps([tree, _runs(grouper.ast)], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


class OldGrouper:
    """``OLD_REV``'s grouper in a subprocess: a batch of texts in, keys out."""

    def __init__(self) -> None:
        self._dir = tempfile.TemporaryDirectory(prefix="md2ui-old-")
        archive = subprocess.run(
            ["git", "-C", str(ROOT), "archive", OLD_REV, "src/md2ui"],
            check=True,
            capture_output=True,
        ).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(self._dir.name, filter="data")

    def keys(self, texts: list[str]) -> list[str]:
        out = subprocess.run(
            [sys.executable, __file__, "--worker"],
            input=json.dumps(texts),
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "PYTHONPATH": f"{self._dir.name}/src:{SCRIPTS}"},
        ).stdout
        return json.loads(out.splitlines()[-1])

    def close(self) -> None:
        self._dir.cleanup()


def _worker() -> None:
    texts = json.loads(sys.stdin.read())
    keys = [grouping_key(t) for t in texts]
    print("\n" + json.dumps(keys))


# --- the text ------------------------------------------------------------------


def spaced_dashes(line: str) -> list[int]:
    """The columns of *line*'s spaced dashes, list markers included: what
    `(dash k/n)` counts."""
    return [
        i
        for i in range(1, len(line) - 1)
        if line[i] == "-" and line[i - 1] == " " and line[i + 1] == " "
    ]


def candidates(text: str) -> list[tuple[int, int]]:
    """``(line index, column)`` of every spaced dash outside fenced code and
    HTML comments, which draw nothing to cut."""
    hidden = [m.span() for m in _COMMENT_RE.finditer(text)]
    found, fence, at = [], None, 0
    for n, line in enumerate(text.split("\n")):
        if m := _FENCE_RE.match(line):
            fence = None if fence == m.group(1) else fence or m.group(1)
        elif fence is None:
            found += [
                (n, col)
                for col in spaced_dashes(line)
                if not any(a <= at + col < b for a, b in hidden)
            ]
        at += len(line) + 1
    return found


def respell(
    text: str, at: list[tuple[int, int]] | set[tuple[int, int]], to: str
) -> str:
    """*text* with the dash at each ``(line index, column)`` written *to*."""
    lines = text.split("\n")
    for n, col in sorted(at, reverse=True):
        lines[n] = lines[n][:col] + to + lines[n][col + 1 :]
    return "\n".join(lines)


def read_keep(path: Path) -> dict[Path, set[tuple[int, int]]]:
    """The dashes *path* says to keep, as ``{document: {(line index, column)}}``."""
    keep: dict[Path, set[tuple[int, int]]] = {}
    for c in json.loads(path.read_text())["candidates"]:
        if c["verdict"] == "cut":
            continue
        doc = (ROOT / c["file"]).resolve()
        n, k = c["line"] - 1, c["dash_on_line"]
        dashes = spaced_dashes(doc.read_text().split("\n")[n])
        if k > len(dashes):
            sys.exit(
                f"{c['file']}:{c['line']} has {len(dashes)} spaced dash(es), not {k}"
            )
        keep.setdefault(doc, set()).add((n, dashes[k - 1]))
    return keep


def draws_at_pipes(doc: Path) -> bool:
    theme = doc.parent / "THEME.md"
    return theme.is_file() and bool(_DRAWS_RE.search(theme.read_text()))


# --- the run -------------------------------------------------------------------


def find_cuts(
    docs: list[Path], old: OldGrouper
) -> tuple[dict[Path, list[tuple[int, int]]], list[str]]:
    """Each document's dashes the old grouper cut at, and the dashes a ` | `
    left the grouping alone at that were no cut either: escaped, they group
    the same, so they divide nothing that draws."""
    texts = {d: d.read_text() for d in docs}
    cands = {d: c for d in docs if (c := candidates(texts[d]))}
    first = old.keys(
        [t for d in cands for t in (texts[d], respell(texts[d], cands[d], "|"))]
    )
    base = {d: first[2 * i] for i, d in enumerate(cands)}
    cuts = {d: cands[d] for i, d in enumerate(cands) if first[2 * i + 1] == base[d]}
    mixed = [d for d in cands if d not in cuts]
    it = iter(old.keys([respell(texts[d], [c], "|") for d in mixed for c in cands[d]]))
    for d in mixed:
        cuts[d] = [c for c in cands[d] if next(it) == base[d]]
    it = iter(old.keys([respell(texts[d], [c], "\\-") for d in cuts for c in cuts[d]]))
    inert = []
    for d in cuts:
        kept = [(c, next(it) != base[d]) for c in cuts[d]]
        inert += [
            f"{d.relative_to(ROOT)}:{n + 1}:{col}" for (n, col), cut in kept if not cut
        ]
        cuts[d] = [c for c, cut in kept if cut]
    chosen = [d for d in cuts if cuts[d]]
    for d, key in zip(
        chosen, old.keys([respell(texts[d], cuts[d], "|") for d in chosen])
    ):
        if key != base[d]:
            sys.exit(f"{d}: its cuts, each alone the old grouping, differ together")
    return {d: c for d, c in cuts.items() if c}, inert


def main() -> int:
    if sys.argv[1:] == ["--worker"]:
        _worker()
        return 0
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument(
        "--keep", type=Path, help="JSON verdicts naming the dashes to keep"
    )
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    roots = args.paths or [MARKDOWN / "tests", MARKDOWN / "tests-render"]
    docs = sorted(
        p.resolve() for r in roots for p in ([r] if r.is_file() else r.rglob("*.md"))
    )
    keep = read_keep(args.keep) if args.keep else {}

    old = OldGrouper()
    try:
        cuts, inert = find_cuts(docs, old)
        for where in inert:
            print(f"  ! a dash no cut and no text, left as written: {where}")
        for doc, kept in keep.items():
            for n, col in sorted(kept - set(cuts.get(doc, []))):
                print(
                    f"  ! kept dash was not a cut: {doc.relative_to(ROOT)}:{n + 1}:{col}"
                )
        plan = {
            d: [c for c in cs if c not in keep.get(d, set())] for d, cs in cuts.items()
        }
        rewritten = {d: respell(d.read_text(), cs, "|") for d, cs in plan.items()}
        # A kept dash is text now, as an escaped one was then.
        old_keys = old.keys(
            [respell(d.read_text(), keep.get(d, set()), "\\-") for d in rewritten]
        )
    finally:
        old.close()
    mismatched = [
        d for d, k in zip(rewritten, old_keys) if grouping_key(rewritten[d]) != k
    ]

    lines = dashes = 0
    for doc in sorted(cuts):
        rel = doc.relative_to(ROOT)
        n_lines = len({n for n, _ in plan[doc]})
        lines, dashes = lines + n_lines, dashes + len(plan[doc])
        notes = []
        if kept := keep.get(doc, set()) & set(cuts[doc]):
            notes.append(
                f"{len(kept)} kept as prose: lines {sorted({n + 1 for n, _ in kept})}"
            )
        if plan[doc] and draws_at_pipes(doc):
            notes.append("its THEME.md draws a line at every ` | `")
        if doc in mismatched:
            notes.append("GROUPS DIFFERENTLY on this checkout")
        print(
            f"{rel}: {n_lines} lines, {len(plan[doc])} dashes"
            + "".join(f"; {x}" for x in notes)
        )
        if args.write and plan[doc]:
            doc.write_text(rewritten[doc])
    print(
        f"\n{len(cuts)} documents cut at a ` - `, {sum(bool(p) for p in plan.values())} "
        f"rewritten: {lines} lines, {dashes} dashes"
        f"; {sum(len(keep.get(d, set()) & set(cuts[d])) for d in cuts)} dashes kept as prose"
        f"; {len(mismatched)} group differently here"
        + ("" if args.write else " (dry run: nothing written)")
    )
    return 1 if mismatched else 0


if __name__ == "__main__":
    raise SystemExit(main())
