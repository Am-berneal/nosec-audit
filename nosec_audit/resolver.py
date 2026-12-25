"""
Corrected nosec resolution for Bandit findings.

Bandit resolves a `# nosec` comment against the *flagged node's own*
line range only (bandit/core/tester.py: _get_nosecs_from_contexts,
using bandit/core/utils.py: linerange, which spans node.lineno to
node.end_lineno). That is correct for a node that itself spans
multiple lines (e.g. a multi-line string), but it never walks up to
the *enclosing statement*. So a short, single-line sub-expression
nested inside a longer, Black-wrapped multi-line statement is
invisible to a `# nosec` placed on the enclosing statement's last
line.

Reproduces: https://github.com/PyCQA/bandit/issues/1033

This module re-resolves nosec suppression by walking up the AST
parent chain to the nearest enclosing statement and checking its
*full* line range too, before giving up -- but ONLY when doing so is
unambiguous.

Why the gate matters: naively widening to "the whole enclosing
statement" is unsafe on its own. A bare `# nosec` after a multi-line
list/dict containing two *unrelated* flagged calls would suppress
both, even though the author only reviewed one of them:

    stuff = [
        random.randint(0, 1),
        subprocess.Popen(cmd, shell=True),
    ]  # nosec

That directly undermines the reason Bandit's own docs recommend
naming specific test IDs on a nosec: so an unrelated issue sharing a
line (or, here, a statement) doesn't get silently swept up with it.
So before trusting the enclosing statement's nosec for a given
finding, the resolver must be told about every *other* finding in the
same file (see `is_suppressed`'s `other_lines`); if any of them also
falls inside this finding's enclosing statement, widening is refused
and the finding stays reported. The widening only fires when this
finding is the sole flagged node in its enclosing statement -- the
case #1033 actually describes.
"""

from __future__ import annotations

import ast
import re
import tokenize
from dataclasses import dataclass
from functools import lru_cache
from io import StringIO

# Same pattern Bandit itself uses (bandit/core/manager.py), so our
# nosec parsing stays compatible with real bandit files.
NOSEC_COMMENT = re.compile(r"#\s*nosec:?\s*(?P<tests>[^#]+)?#?")
NOSEC_COMMENT_TESTS = re.compile(r"(?:(B\d+|[a-z\d_]+),?)+", re.IGNORECASE)

# AST node types that count as a "statement" for the purpose of
# widening a nosec search. This mirrors what a human would consider
# "the line(s) this statement occupies".
_STATEMENT_TYPES = (ast.stmt,)


@dataclass(frozen=True)
class NosecEntry:
    """Tests suppressed on a given line. Empty set == blanket nosec."""

    test_ids: frozenset[str]


def parse_nosec_lines(source: str) -> dict[int, NosecEntry]:
    """Tokenize `source` and build {line_number: NosecEntry}.

    Mirrors bandit.core.manager.BanditManager._parse_file (the
    tokenize-based comment scan), kept intentionally compatible so
    real-world `# nosec` comments parse identically.
    """
    nosec_lines: dict[int, NosecEntry] = {}
    try:
        tokens = tokenize.generate_tokens(StringIO(source).readline)
        for toktype, tokval, (lineno, _), _, _ in tokens:
            if toktype != tokenize.COMMENT:
                continue
            match = NOSEC_COMMENT.search(tokval)
            if not match:
                continue
            tests_str = match.groupdict().get("tests")
            test_ids: set[str] = set()
            if tests_str:
                for m in NOSEC_COMMENT_TESTS.finditer(tests_str):
                    test_ids.add(m.group(1).upper())
            nosec_lines[lineno] = NosecEntry(frozenset(test_ids))
    except tokenize.TokenizeError:
        pass
    return nosec_lines


def _attach_parents(tree: ast.AST) -> None:
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            child._nf_parent = node  # type: ignore[attr-defined]


@lru_cache(maxsize=None)
def _parse_and_attach_parents(source: str) -> ast.AST:
    """Cached ast.parse + _attach_parents, keyed on the exact source
    text. A real performance bug, found by running nosec-audit
    against a real-world codebase (saltstack/salt's core `salt/`
    package, 997 files, 638 real Bandit findings across 204 distinct
    files): both is_suppressed and analyze re-parsed the FULL AST of
    a file from scratch for every single finding in it, even though
    cli.py already caches the raw source text per file. A file with
    many findings (common in a large codebase) paid the full
    ast.parse + parent-attachment cost once per finding instead of
    once per file. Measured impact on that exact run: 25.3s of
    pure post-processing time (ast.parse + node lookup, isolated
    from Bandit's own ~27.5s subprocess scan time, which this fix
    doesn't touch) dropped to 10.5s once cached -- roughly 2.4x on
    the part of the pipeline this project actually controls.

    Safe to cache and reuse the same tree object across multiple
    findings in the same file: nothing downstream mutates the tree
    after _attach_parents runs (only reads node.lineno/col_offset and
    the `_nf_parent` chain it attaches), and different findings in
    the same file only ever look up different nodes within the same
    unchanged tree. Unbounded on purpose, matching cli.py's own
    per-file source-text cache (source_cache), which is already
    unbounded for a single run's lifetime -- a size cap here (first
    tried at 128) just reintroduced misses once a codebase has more
    distinct files-with-findings than the cap (204 on the Salt run
    above), with no corresponding memory saving since the raw text
    those trees are parsed from is already held for the whole run
    either way.
    """
    tree = ast.parse(source)
    _attach_parents(tree)
    return tree


def _own_linerange(node: ast.AST) -> list[int]:
    if hasattr(node, "lineno") and hasattr(node, "end_lineno"):
        return list(range(node.lineno, node.end_lineno + 1))
    return []


def _enclosing_statement(node: ast.AST) -> ast.AST | None:
    """Walk up the parent chain to the nearest enclosing statement."""
    current = getattr(node, "_nf_parent", None)
    while current is not None:
        if isinstance(current, _STATEMENT_TYPES):
            return current
        current = getattr(current, "_nf_parent", None)
    return None


def find_node_at_line(
    tree: ast.AST, lineno: int, col_offset: int | None = None
) -> ast.AST | None:
    """Find the AST node Bandit actually flagged.

    Matching on `lineno` alone is unsound: `ast.walk()` visits every
    node type (Name, Load, Store, Attribute, Call, ...), and two
    *different* flagged calls commonly share a line (e.g. two
    single-line calls as sibling arguments in one wrapped statement).
    With `col_offset` given -- Bandit's own JSON always provides it --
    this matches the exact node Bandit's own `context["lineno"]` /
    `context["col_offset"]` came from, so two same-line findings
    resolve to two different nodes instead of silently sharing one.

    `col_offset=None` is a best-effort fallback for direct AST
    inspection with no finding to anchor to; it cannot disambiguate
    same-line siblings and should not be relied on when a Bandit
    result (and therefore its col_offset) is available.
    """
    candidates = [
        node
        for node in ast.walk(tree)
        if getattr(node, "lineno", None) == lineno
        and (col_offset is None or getattr(node, "col_offset", None) == col_offset)
    ]
    if not candidates:
        return None

    # Bandit's blacklist findings are always about a Call node (or,
    # for import-based checks, an Import/ImportFrom). Prefer those
    # over incidental Name/Attribute/Load nodes that share the same
    # (lineno, col_offset) starting position.
    for preferred in (ast.Call, ast.Import, ast.ImportFrom):
        for node in candidates:
            if isinstance(node, preferred):
                return node
    return candidates[-1]


def is_suppressed(
    source: str,
    lineno: int,
    test_id: str,
    col_offset: int | None = None,
    nosec_lines: dict[int, NosecEntry] | None = None,
    other_lines: frozenset[int] = frozenset(),
) -> bool:
    """Return True if `test_id` at `lineno` is suppressed by a nosec
    comment either on the flagged node's own lines (Bandit's existing
    behaviour) or, when unambiguous, on its enclosing statement's
    lines (the fix).

    `col_offset` should be Bandit's own `col_offset` for this finding
    whenever it's available, so the right AST node is matched when
    another, different finding shares the same line (see
    find_node_at_line). `other_lines` is the set of line numbers of
    every OTHER finding Bandit reported in this same file (any test
    id, any line, EXCLUDING this exact finding) -- how the caller
    (cli.py, which has the full report) tells the resolver about
    neighbors that could be confused with this one. Deliberately not
    filtered against this finding's own line range: two different
    findings sharing a single physical line (e.g. two single-line
    calls as sibling arguments) must still be able to conflict with
    each other -- only the current finding itself is excluded, by the
    caller, via object identity.
    """
    if nosec_lines is None:
        nosec_lines = parse_nosec_lines(source)

    tree = _parse_and_attach_parents(source)

    node = find_node_at_line(tree, lineno, col_offset)
    if node is None:
        # Fall back to Bandit's own behaviour: just check this line.
        return _matches(nosec_lines, [lineno], test_id)

    own = _own_linerange(node)

    # 1. Bandit's existing check: the flagged node's own span.
    if _matches(nosec_lines, own, test_id):
        return True

    # 2. The fix: the enclosing statement's full span -- but only if
    # no OTHER finding in the file also lives inside that span. If
    # one does, we can't tell which finding the nosec was meant for,
    # so the safe default is to leave both reported.
    stmt = _enclosing_statement(node)
    if stmt is None:
        return False

    stmt_range = _own_linerange(stmt)
    conflicting = other_lines & set(stmt_range)
    if conflicting:
        return False

    return _matches(nosec_lines, stmt_range, test_id)


@dataclass(frozen=True)
class Advisory:
    """A flag for a nosec comment that's worth a human looking at.

    kind == "ineffective_nosec": a nosec exists nearby, in the same
    enclosing statement, that was almost certainly meant for this
    finding -- but it won't ever apply, because the finding is not
    the sole thing in that statement (if it were, is_suppressed's
    widening would already have handled it silently). Point at the
    nosec and suggest moving/adding it on the finding's own line.

    kind == "ambiguous_nosec": a nosec exists nearby that COULD be
    meant for this finding, but it (or a blanket nosec) could just as
    plausibly be meant for one of the `conflicting_lines` instead --
    there is no way to tell from the file alone. This is the
    dangerous case: someone reading the diff may believe the nosec
    covers everything in that statement when it was reviewed for only
    one line of it.
    """

    kind: str
    own_lineno: int
    nosec_lineno: int
    conflicting_lines: frozenset[int] = frozenset()


def analyze(
    source: str,
    lineno: int,
    test_id: str,
    col_offset: int | None = None,
    nosec_lines: dict[int, NosecEntry] | None = None,
    other_lines: frozenset[int] = frozenset(),
) -> Advisory | None:
    """Audit-mode counterpart to is_suppressed: never changes whether
    a finding is reported, only flags a nearby nosec worth a second
    look. Call this on findings Bandit already decided to report.

    See is_suppressed for what `col_offset` and `other_lines` are and
    why `other_lines` is NOT filtered against this finding's own line
    range here either.
    """
    if nosec_lines is None:
        nosec_lines = parse_nosec_lines(source)

    tree = _parse_and_attach_parents(source)

    node = find_node_at_line(tree, lineno, col_offset)
    if node is None:
        return None

    own = _own_linerange(node)
    if _matches(nosec_lines, own, test_id):
        return None  # already correctly suppressed; nothing to flag

    stmt = _enclosing_statement(node)
    if stmt is None:
        return None
    stmt_range = _own_linerange(stmt)

    nearby_nosec_lines = [
        l for l in stmt_range if l not in own and l in nosec_lines
    ]
    if not nearby_nosec_lines:
        return None  # no nosec anywhere nearby; a genuine, unflagged finding

    # Only count a nosec as relevant if it's blanket or actually names
    # this test id -- a nosec naming only unrelated test ids is doing
    # exactly what it's supposed to and isn't worth flagging.
    relevant = [
        l
        for l in nearby_nosec_lines
        if not nosec_lines[l].test_ids or test_id.upper() in nosec_lines[l].test_ids
    ]
    if not relevant:
        return None

    nosec_lineno = relevant[0]
    conflicting = other_lines & set(stmt_range)

    if conflicting:
        return Advisory("ambiguous_nosec", lineno, nosec_lineno, conflicting)
    return Advisory("ineffective_nosec", lineno, nosec_lineno)


def _matches(
    nosec_lines: dict[int, NosecEntry], lines: list[int], test_id: str
) -> bool:
    for line in lines:
        entry = nosec_lines.get(line)
        if entry is None:
            continue
        if not entry.test_ids:  # blanket nosec
            return True
        if test_id.upper() in entry.test_ids:
            return True
    return False
