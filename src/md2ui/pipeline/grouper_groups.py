"""Bracket groups: ``[`` and ``]``, each alone on its line, hold one group.

A newline groups nothing. What an author wants drawn as one unit, a card, a
label over its value, a picture with its text, is written between a ``[`` line
and a ``]`` line, and blank lines inside never split it. ``][`` closes one group
and opens the next. A group that ends in ``](url)`` instead of ``]`` is the same
group with a destination: today's multi-line link card, which
:mod:`grouper_cards` scans and builds. Both go down one path: the group is
planted as a card sentinel with no URL and its body grouped as a little
document of its own.

The rules a group follows, all of them here:

* **Matching is a stack over lines**, column 0 only (an indented ``[`` is text,
  so no group sits inside a list item), after code is taken out. ``]`` closes
  the nearest open ``[``; a ``](`` line closes it as a link card. An unmatched
  ``[`` or ``]`` is text (``md2ui check`` names it).
* **A group holding a heading is that heading's card**: lines written above the
  heading inside the group draw above its title, in its section.
* **A group holding content is a card**, the same kind as the glued block its
  lines once made (``glued_content_group``). **A group of groups is not**: it
  takes no padding and no style, but stays a node, so it bounds its runs. A
  group holding one line is that line.
* Groups do not count toward the card depth limit; they have a limit of their
  own, ``_MAX_GROUP_DEPTH``. A ``[`` line that would open a group deeper is
  text, and so is the ``]`` that closes it.
"""

import re
from collections.abc import Callable

from md2ui.pipeline.grouper_ids import IdMint
from md2ui.pipeline.grouper_types import MarkdownGroupNode, _BracketConstruct

_OPEN_RE = re.compile(r"\[[ \t]*")
_CLOSE_RE = re.compile(r"\][ \t]*")
_NEXT_RE = re.compile(r"\]\[[ \t]*")
_LINK_CLOSE = "]("
_HEADING_LINE_RE = re.compile(r"^(#{1,6})\s", re.M)

# How many levels of *groups* may nest, counted from the document, through any
# link card between them. The deepest real document nests 2 (corpus, skills and
# evals, 2026-12-04); every level costs the grouper about four Python frames
# (the card expander builds a group's subtree by recursion), and 249 levels
# exhausted the stack. 64 is far beyond any page and leaves most of the stack
# to the rest of the pipeline and to an embedding caller: grouping 64 levels
# needs a recursion limit of about 320, of Python's 1,000. Past it a `[` line
# and the `]` that closes it are written text, so the document always groups.
#
# An accepted cost, not a defect (owner, 2026-12-06): each level still walks
# the body it holds, so grouping a document nested to the cap costs at most
# about 3x grouping the same text flat (0.48 s against 0.17 s on a 25 KB probe
# of 64 groups holding link cards). It is a multiplier on size, not a ceiling,
# and only nesting past the 2 levels real documents use pays it.
_MAX_GROUP_DEPTH = 64


def group_marks(line: str) -> tuple[bool, bool]:
    """Whether *line* closes a group and whether it opens one: ``]``, ``[``,
    ``][``, or neither. A ``](url)`` line closes, as a link card (its own
    scanner reads it), and opens nothing."""
    if _NEXT_RE.fullmatch(line):
        return True, True
    if _CLOSE_RE.fullmatch(line) or line.startswith(_LINK_CLOSE):
        return True, False
    return False, bool(_OPEN_RE.fullmatch(line))


def scan_groups(
    text: str, links: list[_BracketConstruct], depth: int = 0
) -> tuple[list[_BracketConstruct], list[int]]:
    """The top-level bracket groups of *text*, and the offsets of the lines
    holding a bracket nothing matched.

    *depth* is how many groups already hold *text*. A ``[`` that would open
    group ``_MAX_GROUP_DEPTH + 1`` is text, and so is everything it would
    match: its ``]`` and the brackets between. They are matched on a stack of
    their own, above the groups', as they would be without the limit, and an
    unmatched one is still stray.

    *links* are the link and image constructs the character scanner found: the
    lines inside one are its label, never a group's marks at this level (a
    group inside a label is found when the label is rewritten). A group's
    ``url`` is ``None``: it has no destination.

    Time: O(N), Space: O(depth + groups).
    """
    spans = sorted((c.start, c.end) for c in links)
    groups: list[_BracketConstruct] = []
    stray: list[int] = []
    stack: list[tuple[int, int]] = []  # (where its "[" is, where its body starts)
    too_deep: list[int] = []  # where each "[" past the limit is, above the stack
    pos, k = 0, 0
    for line in text.split("\n"):
        start, end = pos, pos + len(line)
        pos = end + 1
        while k < len(spans) and spans[k][1] <= start:
            k += 1
        if k < len(spans) and spans[k][0] < end and start < spans[k][1]:
            continue  # a link's label, or the line it opens or closes on
        closes, opens = group_marks(line)
        if closes and too_deep:
            too_deep.pop()
        elif closes and stack:
            opened, body = stack.pop()
            # A `](` line the scanner did not take as a link closes its `[`
            # all the same, and makes nothing of it.
            if not stack and not line.startswith(_LINK_CLOSE):
                groups.append(
                    _BracketConstruct(
                        start=opened,
                        end=start + 1,  # just past this line's "]"
                        is_image=False,
                        inner=text[body:start],
                        url=None,
                        raw=text[opened : start + 1],
                    )
                )
        elif closes and not line.startswith(_LINK_CLOSE):
            stray.append(start)
        if opens:
            opened = end - len(line.lstrip("]"))
            if too_deep or depth + len(stack) >= _MAX_GROUP_DEPTH:
                too_deep.append(opened)
            else:
                stack.append((opened, end + 1))
    stray += [opened for opened, _ in stack] + too_deep
    return groups, sorted(stray)


def heading_level(body: str) -> int | None:
    """The rank of the highest-ranking heading (fewest ``#``) in a group's
    *body*, its nested groups already sentinels, or ``None``: the level of the
    section or sections the group is, among its siblings outside."""
    levels = [len(m.group(1)) for m in _HEADING_LINE_RE.finditer(body)]
    return min(levels) if levels else None


def mark_group(
    card: MarkdownGroupNode,
    is_group: Callable[[str], bool],
    ids: IdMint,
) -> None:
    """Give a group's built body the meaning a group has. A group is owned by
    its highest-ranking heading: with one at that rank, the group is that
    heading's section card (lines above the heading join it, deeper headings
    nest in it); with several, none owns it: they are sibling sections, each
    its heading's card, that may run by kind, bounded by the brackets. A line
    between two belongs to the one before, as on a page, unless a ``<<<``
    closed it. A group of other content is a card.

    Runs on the card's direct children while each nested group is still its
    sentinel line, the one moment "a group of groups" can be read off them:
    *is_group* says whether a child's content is a bracket group's sentinel.
    """
    kids = card.children
    # What stands above a section and in none (the group's first lines, or the
    # lines after a `<<<` closed the section before) opens it.
    loose: list[MarkdownGroupNode] = []
    for child in list(kids):
        if child.heading_group and loose:
            child.children[:0] = loose
            kids[:] = [k for k in kids if all(k is not x for x in loose)]
        loose = [] if child.heading_group else [*loose, child]
    if len(kids) == 1 and kids[0].heading_group:
        # The group is that section: its lines are the card's members, unless
        # it holds sections of its own, which are members of nothing.
        card, kids = kids[0], kids[0].children
        if any(c.heading_group for c in kids):
            return
    if len(kids) < 2 or any(is_group(c.content) for c in kids):
        return
    # Every line inside is a member, a list's items too: one card, not a card
    # holding a list card.
    gid = ids.next_glued()
    card.glued_content_id, card._glue_root = gid, True
    for child in kids:
        child.glued_content_id = gid
