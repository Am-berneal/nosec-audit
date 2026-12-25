from pathlib import Path

from nosec_audit.resolver import is_suppressed, parse_nosec_lines
from nosec_audit.cli import filter_results, run_bandit_json

FIXTURES = Path(__file__).parent.parent / "fixtures"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text()


def test_parse_nosec_lines_blanket():
    source = "x = 1  # nosec\n"
    lines = parse_nosec_lines(source)
    assert 1 in lines
    assert lines[1].test_ids == frozenset()


def test_parse_nosec_lines_with_ids():
    source = "x = 1  # nosec B101 B602\n"
    lines = parse_nosec_lines(source)
    assert lines[1].test_ids == frozenset({"B101", "B602"})


def test_nested_call_nosec_is_now_suppressed():
    """The core fix: nosec on the enclosing statement's last line
    must suppress a finding on a nested, single-line sub-expression.

    Line numbers below are taken from real `bandit -f json` output
    against the fixture (see test_cli.py), not counted by hand --
    the fixture's finding is on the `random.randint(0, 1),` line,
    one line *before* the `# nosec B311` comment on the closing paren.
    """
    source = _read("nested_call_nosec.py")
    assert is_suppressed(source, lineno=15, test_id="B311", col_offset=4) is True


def test_nested_call_without_nosec_is_not_suppressed():
    """Control: same shape, no nosec comment anywhere -> must still
    be reported. Guards against over-suppression / false negatives.
    """
    source = _read("nested_call_no_nosec.py")
    assert is_suppressed(source, lineno=13, test_id="B311", col_offset=4) is False


def test_nested_call_with_wrong_test_id_is_not_suppressed():
    """Control: nosec present but names a different test id -> must
    still be reported for the test id that actually fired.
    """
    source = _read("nested_call_wrong_test_id.py")
    assert is_suppressed(source, lineno=13, test_id="B311", col_offset=4) is False


def test_single_line_nosec_still_works():
    """Regression control: a plain single-line nosec, which already
    worked under Bandit's own unmodified behaviour, must keep working
    after this fix (the fix must be additive, not disruptive).
    """
    source = _read("single_line_ok.py")
    assert is_suppressed(source, lineno=7, test_id="B602", col_offset=0) is True


def test_blast_radius_is_not_swept_without_other_lines():
    """Unit-level check: is_suppressed's caller is responsible for
    passing `other_lines`. If it doesn't (e.g. a caller that ignores
    siblings entirely), the enclosing-statement widening alone would
    happily suppress the random.randint() finding even though a
    completely unrelated subprocess finding shares the statement --
    this is exactly why cli.py MUST pass other_lines (see
    test_cli.py::test_cli_does_not_sweep_unrelated_findings).
    """
    source = _read("blast_radius_control.py")
    # Without telling the resolver about the sibling finding, it has
    # no way to know widening is unsafe here.
    assert is_suppressed(source, lineno=16, test_id="B311", col_offset=4) is True


def test_blast_radius_is_not_swept_with_other_lines():
    """The actual fix: once told about the sibling subprocess finding
    (line 17), the resolver refuses to widen and leaves the
    random.randint() finding (line 16) reported.
    """
    source = _read("blast_radius_control.py")
    assert (
        is_suppressed(
            source,
            lineno=16,
            test_id="B311",
            col_offset=4,
            other_lines=frozenset({2, 17}),
        )
        is False
    )


def test_find_node_at_line_disambiguates_same_line_siblings():
    """The bug this guards against: `ast.walk()` visits every node
    type at a given line (Name, Load, Attribute, Call, ...), so a
    naive "keep overwriting with the last match" selector can return
    something that isn't even the Call Bandit flagged -- let alone the
    *right* Call, when two different calls share a line. Verified
    directly against the fixture's real AST shape: two single-line
    calls, `random.randint(0, 1)` and `random.choice([1, 2])`, both
    starting on line 9 at different columns.
    """
    import ast as _ast

    from nosec_audit.resolver import _attach_parents, find_node_at_line

    source = _read("same_line_two_nodes.py")
    tree = _ast.parse(source)
    _attach_parents(tree)

    randint_node = find_node_at_line(tree, 9, col_offset=4)
    choice_node = find_node_at_line(tree, 9, col_offset=26)

    assert isinstance(randint_node, _ast.Call)
    assert isinstance(choice_node, _ast.Call)
    assert randint_node is not choice_node
    assert randint_node.func.attr == "randint"
    assert choice_node.func.attr == "choice"


def test_same_line_siblings_are_not_swept_into_each_other():
    """The real-world consequence of the bug above: two distinct
    single-line findings sharing a physical line must each see the
    other as a conflicting sibling (ambiguous), not be silently
    suppressed together by one bare nosec on a later line.
    """
    source = _read("same_line_two_nodes.py")
    # Each finding's "other_lines" includes the sibling's line (9) --
    # the same line as itself, which is exactly the case that used to
    # be filtered out by mistake.
    assert (
        is_suppressed(
            source,
            lineno=9,
            test_id="B311",
            col_offset=4,
            other_lines=frozenset({9}),
        )
        is False
    )
    assert (
        is_suppressed(
            source,
            lineno=9,
            test_id="B311",
            col_offset=26,
            other_lines=frozenset({9}),
        )
        is False
    )


def test_cli_does_not_sweep_unrelated_findings():
    """End-to-end: run real Bandit on the blast-radius fixture and
    confirm nosec-audit leaves every finding reported -- it must not
    "correct" a case where doing so would hide an unrelated,
    un-reviewed command-injection finding.
    """
    report = run_bandit_json(str(FIXTURES / "blast_radius_control.py"))
    kept, newly_suppressed = filter_results(report)

    assert newly_suppressed == []
    assert {(r["line_number"], r["test_id"]) for r in kept} == {
        (2, "B404"),
        (16, "B311"),
        (17, "B607"),
        (17, "B602"),
    }
