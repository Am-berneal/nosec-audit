"""
End-to-end tests: run the REAL bandit binary against the fixtures,
then confirm our post-processing produces the expected before/after.

These are the tests worth trusting most, since they exercise the
actual Bandit CLI rather than our model of it.
"""

import json
from pathlib import Path

from nosec_audit.cli import (
    _is_excluded,
    audit_results,
    filter_results,
    load_config,
    main,
    run_bandit_json,
)
from nosec_audit.sarif import to_sarif

FIXTURES = Path(__file__).parent.parent / "fixtures"


def test_bandit_itself_still_misses_the_nested_case():
    """Sanity check on our premise: confirm real, installed Bandit
    (current main, 1.9.5.dev27 at time of writing) still reports the
    nested-call finding despite the nosec comment being present. If
    this test ever starts failing, Bandit has fixed it upstream and
    this whole project's premise for this fixture needs revisiting.
    """
    report = run_bandit_json(str(FIXTURES / "nested_call_nosec.py"))
    test_ids = [r["test_id"] for r in report["results"]]
    assert "B311" in test_ids, (
        "Bandit no longer reports this finding -- its own nosec "
        "handling may have been fixed upstream; re-check before "
        "relying on this fixture."
    )


def test_cli_corrects_the_nested_case():
    report = run_bandit_json(str(FIXTURES / "nested_call_nosec.py"))
    kept, newly_suppressed = filter_results(report)

    assert len(newly_suppressed) == 1
    assert newly_suppressed[0]["test_id"] == "B311"
    assert kept == []


def test_cli_does_not_over_suppress_the_control():
    report = run_bandit_json(str(FIXTURES / "nested_call_no_nosec.py"))
    kept, newly_suppressed = filter_results(report)

    assert newly_suppressed == []
    assert len(kept) == 1
    assert kept[0]["test_id"] == "B311"


def test_cli_respects_specific_test_id_mismatch():
    report = run_bandit_json(str(FIXTURES / "nested_call_wrong_test_id.py"))
    kept, newly_suppressed = filter_results(report)

    assert newly_suppressed == []
    assert len(kept) == 1
    assert kept[0]["test_id"] == "B311"


def test_audit_flags_nested_case_as_ineffective_not_ambiguous():
    """Default (audit) mode: the #1033 reproduction is the sole
    finding in its statement, so it should be flagged ineffective_nosec
    (safe, one-line fix available) rather than ambiguous_nosec, and
    the finding itself must still be reported -- audit mode never
    silently drops anything.
    """
    report = run_bandit_json(str(FIXTURES / "nested_call_nosec.py"))
    audited = audit_results(report)

    assert len(audited) == 1
    result, advisory = audited[0]
    assert result["test_id"] == "B311"
    assert advisory is not None
    assert advisory.kind == "ineffective_nosec"
    assert advisory.conflicting_lines == frozenset()


def test_audit_flags_blast_radius_case_as_ambiguous():
    """The dangerous case: both the random.randint() and the
    subprocess findings share a statement with one bare nosec. Audit
    mode must flag both as ambiguous (not silently suppress either,
    and not claim either is a safe one-line fix).
    """
    report = run_bandit_json(str(FIXTURES / "blast_radius_control.py"))
    audited = audit_results(report)

    by_test_id = {r["test_id"]: a for r, a in audited}

    assert by_test_id["B311"] is not None
    assert by_test_id["B311"].kind == "ambiguous_nosec"
    assert by_test_id["B602"] is not None
    assert by_test_id["B602"].kind == "ambiguous_nosec"

    # The B404 (bare import) finding has no nearby nosec at all, so
    # it shouldn't be flagged as anything.
    assert by_test_id["B404"] is None


def test_cli_does_not_merge_same_line_siblings():
    """End-to-end: two genuinely different findings sharing one
    physical line (random.randint and random.choice, both single-line
    calls inside one wrapped statement) must both be flagged
    ambiguous_nosec, and --apply-fix must suppress NEITHER. Before the
    col_offset fix, both were wrongly classified ineffective_nosec and
    --apply-fix would have silently merged them under one bare nosec.
    """
    report = run_bandit_json(str(FIXTURES / "same_line_two_nodes.py"))

    audited = audit_results(report)
    assert len(audited) == 2
    for result, advisory in audited:
        assert advisory is not None
        assert advisory.kind == "ambiguous_nosec"

    kept, newly_suppressed = filter_results(report)
    assert newly_suppressed == []
    assert len(kept) == 2


def test_audit_never_drops_a_finding():
    """Whatever advisories come back, audit_results must report every
    single finding Bandit itself reported -- it only annotates.
    """
    for fixture in [
        "nested_call_nosec.py",
        "nested_call_no_nosec.py",
        "blast_radius_control.py",
        "single_line_ok.py",
        "same_line_two_nodes.py",
    ]:
        report = run_bandit_json(str(FIXTURES / fixture))
        audited = audit_results(report)
        assert len(audited) == len(report["results"])


def test_cli_preserves_existing_correct_suppression():
    """single_line_ok.py has two findings in real Bandit: B404 (the
    bare `import subprocess`, which has no nosec and is unrelated to
    this fix) and B602 (the Popen call, which Bandit ALREADY
    suppresses correctly on its own, single-line nosec). Only B404
    should remain, and our tool must not touch it or invent a
    "correction" for a case that was never broken.
    """
    report = run_bandit_json(str(FIXTURES / "single_line_ok.py"))
    kept, newly_suppressed = filter_results(report)

    assert newly_suppressed == []
    assert len(kept) == 1
    assert kept[0]["test_id"] == "B404"


def test_sarif_output_has_one_result_per_advisory_only():
    """SARIF output reports nosec-audit's own advisories, not a
    restatement of every Bandit finding -- a finding with no advisory
    (nothing suspicious about its nosec situation) produces zero SARIF
    results, since that's not something a security team needs to see
    in their Code Scanning tab.
    """
    report = run_bandit_json(str(FIXTURES / "same_line_two_nodes.py"))
    audited = audit_results(report)
    sarif = to_sarif(audited)

    assert sarif["version"] == "2.1.0"
    rule_ids = {r["id"] for r in sarif["runs"][0]["tool"]["driver"]["rules"]}
    assert rule_ids == {"ineffective_nosec", "ambiguous_nosec"}

    results = sarif["runs"][0]["results"]
    assert len(results) == len(audited)  # both findings got an advisory here
    assert all(r["ruleId"] == "ambiguous_nosec" for r in results)
    assert all(r["level"] == "error" for r in results)


def test_sarif_output_empty_for_findings_with_no_advisory():
    """Control: a finding nosec-audit has nothing to say about (its own
    nosec already correctly covers it, or there's no nearby nosec at
    all) must not appear in SARIF output.
    """
    report = run_bandit_json(str(FIXTURES / "single_line_ok.py"))
    audited = audit_results(report)
    sarif = to_sarif(audited)

    assert sarif["runs"][0]["results"] == []


def test_cli_exit_codes_reflect_severity(capsys):
    """CI needs a gate-able signal: clean -> 0, ineffective-only -> 1,
    any ambiguous -> 2 (the more dangerous case), and --exit-zero
    always wins regardless of findings.
    """
    clean = main(["--exit-zero", str(FIXTURES / "same_line_two_nodes.py")])
    assert clean == 0

    ineffective_only = main([str(FIXTURES / "nested_call_nosec.py")])
    assert ineffective_only == 1

    ambiguous_present = main([str(FIXTURES / "same_line_two_nodes.py")])
    assert ambiguous_present == 2

    genuinely_clean = main([str(FIXTURES / "single_line_ok.py")])
    assert genuinely_clean == 0


def test_cli_format_json_is_valid_and_matches_audit(capsys):
    report = run_bandit_json(str(FIXTURES / "same_line_two_nodes.py"))
    audited = audit_results(report)

    rc = main(["--format", "json", str(FIXTURES / "same_line_two_nodes.py")])
    assert rc == 2  # format doesn't change the exit-code contract

    out = capsys.readouterr().out
    payload = json.loads(out)
    assert len(payload) == len(audited)
    assert all(entry["advisory"]["kind"] == "ambiguous_nosec" for entry in payload)


def test_cli_format_sarif_is_valid_json(capsys):
    rc = main(["--format=sarif", str(FIXTURES / "same_line_two_nodes.py")])
    assert rc == 2
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["version"] == "2.1.0"


def test_cli_unknown_format_is_rejected():
    assert main(["--format", "yaml", str(FIXTURES / "single_line_ok.py")]) == 2


def test_run_bandit_json_passes_quiet_flag(monkeypatch):
    """Regression test for a real bug found by running nosec-audit
    against Bandit's own examples/ corpus (93 files): on a scan slow
    enough, Bandit 1.9.x prints a "Working... <bar> 100% ..." progress
    indicator onto *stdout*, ahead of the JSON, and
    json.loads(proc.stdout) then fails with "Expecting value: line 1
    column 1". The fix is passing -q, which suppresses that chrome
    without suppressing the JSON itself (confirmed separately: a
    clean, zero-issue scan with -q still emits full JSON). This test
    only checks the fix is actually wired in -- that -q is part of
    the invoked command -- since reliably reproducing the real
    progress bar needs a slow-enough scan to not be worth it as a
    fast unit test.
    """
    captured = {}

    class FakeCompletedProcess:
        stdout = '{"errors": [], "results": []}'
        stderr = ""

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return FakeCompletedProcess()

    monkeypatch.setattr("nosec_audit.cli.subprocess.run", fake_run)
    run_bandit_json(str(FIXTURES))
    assert "-q" in captured["cmd"]


def test_is_excluded_matches_glob_patterns():
    assert _is_excluded("vendor/thirdparty/x.py", ["vendor/*"])
    assert _is_excluded("/abs/path/migrations/0001.py", ["*/migrations/*"])
    assert _is_excluded("anything/skip_me.py", ["skip_me.py"])
    assert not _is_excluded("src/keep_me.py", ["vendor/*", "*/migrations/*"])


def test_load_config_finds_pyproject_searching_upward(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        "[tool.nosec-audit]\n"
        'exclude = ["*/skip_me.py"]\n'
        "exit_zero = true\n"
    )
    nested = tmp_path / "pkg" / "sub"
    nested.mkdir(parents=True)
    target_file = nested / "file.py"  # need not exist for load_config

    config = load_config(str(target_file))
    assert config["exclude"] == ["*/skip_me.py"]
    assert config["exit_zero"] is True


def test_load_config_returns_empty_without_tool_section(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname = \"x\"\n")
    assert load_config(str(tmp_path / "file.py")) == {}


def test_cli_exclude_config_drops_matching_findings(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.nosec-audit]\nexclude = ["*/skip_me.py"]\n'
    )
    flagged = tmp_path / "skip_me.py"
    flagged.write_text(
        "import subprocess\n"
        "subprocess.Popen('ls', shell=True)  # real B602 finding\n"
    )

    rc = main([str(tmp_path)])
    assert rc == 0  # the only finding was excluded, nothing left to flag


def test_cli_exit_zero_config_overrides_default_severity(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        "[tool.nosec-audit]\nexit_zero = true\n"
    )
    target = tmp_path / "same_line_two_nodes.py"
    target.write_text((FIXTURES / "same_line_two_nodes.py").read_text())

    rc = main([str(target)])
    assert rc == 0  # would be 2 (ambiguous) without exit_zero from config


def test_audit_results_handles_unreadable_source_without_crashing(capsys):
    fake_report = {
        "results": [
            {
                "filename": "/this/file/does/not/exist.py",
                "line_number": 1,
                "test_id": "B101",
                "test_name": "assert_used",
                "issue_text": "irrelevant for this test",
                "col_offset": 0,
            }
        ]
    }
    out = audit_results(fake_report)
    assert len(out) == 1
    result, advisory = out[0]
    assert advisory is None
    assert "could not read" in capsys.readouterr().err


def test_cli_surfaces_bandit_scan_errors_without_crashing(tmp_path, capsys):
    bad_file = tmp_path / "broken.py"
    bad_file.write_text("def f(:\n")  # deliberate syntax error

    rc = main([str(tmp_path)])
    assert rc == 0  # no valid findings; the syntax error is a warning, not a crash
    err = capsys.readouterr().err
    assert "could not parse" in err
    assert "broken.py" in err
