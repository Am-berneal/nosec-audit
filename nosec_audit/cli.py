"""
Run real Bandit, then audit its findings for two things nobody else
checks for:

  1. ineffective_nosec -- a nearby `# nosec` that was almost certainly
     meant for this finding but will never apply to it, because
     Bandit only resolves nosec against a flagged node's own line
     span (see nosec_audit.resolver for the full explanation). The
     actual fix here is a one-line edit in the source (move/add the
     nosec onto the flagged line) -- there is no tooling gap once you
     know to look, so this is surfaced as a suggestion, not silently
     applied.

  2. ambiguous_nosec -- a nearby `# nosec` that could just as
     plausibly cover a *different*, unrelated finding sharing the
     same statement. This is the one nobody can fix by eye, because
     it looks identical to an intentional, reviewed suppression; it's
     the actual novel contribution here.

By default this tool changes nothing about what Bandit reports -- it
only adds advisories. Pass --apply-fix to additionally auto-suppress
the unambiguous ineffective_nosec cases (the original, narrower
behavior), which is opt-in because even an "unambiguous" case is
still a silent change to a security tool's output.

This never touches Bandit's source. It only post-processes its JSON
output, which is why it works today without any upstream change.
"""

from __future__ import annotations

import fnmatch
import json
import subprocess
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib  # type: ignore[no-redef]

from nosec_audit.resolver import Advisory, analyze, is_suppressed
from nosec_audit.sarif import to_sarif


def run_bandit_json(target: str) -> dict:
    proc = subprocess.run(
        # -q ("quiet"/"silent") suppresses bandit's own-progress-bar
        # chrome ("Working... <bar> 100% 0:00:07"), which newer Bandit
        # versions print to *stdout* ahead of the JSON itself once a
        # recursive scan crosses an internal file-count threshold.
        # Without it, json.loads(proc.stdout) fails with
        # "Expecting value: line 1 column 1" on any sufficiently large
        # directory -- confirmed against Bandit's own examples/ corpus
        # (93 files), not just a theoretical concern. -q does not
        # suppress the JSON itself, on a clean scan or otherwise: it
        # only means "no *extra chrome* unless bandit itself errors".
        ["bandit", "-f", "json", "-q", "-r", target],
        capture_output=True,
        text=True,
    )
    # bandit exits non-zero when it finds issues; that's expected.
    if not proc.stdout.strip():
        print(proc.stderr, file=sys.stderr)
        raise RuntimeError("bandit produced no output")
    return json.loads(proc.stdout)


def load_config(target: str) -> dict:
    """Look for a `[tool.nosec-audit]` table in the nearest
    pyproject.toml, searching upward from `target` (file or
    directory) to the filesystem root. Returns {} if none exists or
    it has no such table -- config is entirely optional.

    Recognized keys:
      - exclude: list[str] of glob patterns (matched against both the
        full reported path and its basename) to drop from the audit
        entirely, e.g. ["vendor/*", "*/migrations/*"].
      - exit_zero: bool, equivalent to always passing --exit-zero.
        An explicit --exit-zero on the command line still wins either
        way; this only changes the default.
    """
    start = Path(target).resolve()
    directory = start if start.is_dir() else start.parent
    for candidate_dir in (directory, *directory.parents):
        candidate = candidate_dir / "pyproject.toml"
        if candidate.is_file():
            try:
                data = tomllib.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, tomllib.TOMLDecodeError):
                return {}
            return data.get("tool", {}).get("nosec-audit", {})
    return {}


def _is_excluded(filename: str, patterns: list[str]) -> bool:
    normalized = filename.replace("\\", "/")
    basename = Path(normalized).name
    return any(
        fnmatch.fnmatch(normalized, pattern) or fnmatch.fnmatch(basename, pattern)
        for pattern in patterns
    )


def _read_source(fname: str, cache: dict[str, str | None]) -> str | None:
    """Read a source file for analysis, returning None (rather than
    raising) on any failure -- a file Bandit itself could still
    report findings for in rare edge cases, but that this process
    can no longer read (deleted/moved mid-run, permissions, or an
    encoding this reader can't handle) should degrade to "unaudited",
    not crash the whole run.
    """
    if fname not in cache:
        try:
            cache[fname] = Path(fname).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            print(
                f"nosec-audit: warning: could not read {fname} for audit "
                f"({exc.__class__.__name__}); its finding(s) are reported "
                f"unaudited.",
                file=sys.stderr,
            )
            cache[fname] = None
    return cache[fname]


def _group_by_file(results: list[dict]) -> dict[str, list[dict]]:
    by_file: dict[str, list[dict]] = {}
    for result in results:
        by_file.setdefault(result["filename"], []).append(result)
    return by_file


def _other_lines(result: dict, by_file: dict[str, list[dict]]) -> frozenset[int]:
    siblings = by_file[result["filename"]]
    return frozenset(r["line_number"] for r in siblings if r is not result)


def audit_results(report: dict) -> list[tuple[dict, Advisory | None]]:
    """Return (result, advisory_or_None) for every finding Bandit
    reported, unchanged. Nothing is suppressed here.
    """
    results = report.get("results", [])
    by_file = _group_by_file(results)
    source_cache: dict[str, str | None] = {}
    out = []

    for result in results:
        fname = result["filename"]
        source = _read_source(fname, source_cache)
        if source is None:
            out.append((result, None))
            continue

        advisory = analyze(
            source,
            result["line_number"],
            result["test_id"],
            col_offset=result.get("col_offset"),
            other_lines=_other_lines(result, by_file),
        )
        out.append((result, advisory))

    return out


def filter_results(report: dict) -> tuple[list[dict], list[dict]]:
    """Original, narrower behavior: silently drop findings where
    is_suppressed finds an unambiguous enclosing-statement nosec.
    Kept for --apply-fix and for the existing regression tests.
    """
    kept = []
    newly_suppressed = []

    source_cache: dict[str, str | None] = {}
    results = report.get("results", [])
    by_file = _group_by_file(results)

    for result in results:
        fname = result["filename"]
        source = _read_source(fname, source_cache)
        if source is None:
            kept.append(result)
            continue

        lineno = result["line_number"]
        test_id = result["test_id"]
        other_lines = _other_lines(result, by_file)

        if is_suppressed(
            source,
            lineno,
            test_id,
            col_offset=result.get("col_offset"),
            other_lines=other_lines,
        ):
            newly_suppressed.append(result)
        else:
            kept.append(result)

    return kept, newly_suppressed


def _advisory_to_json(result: dict, advisory: Advisory | None) -> dict:
    entry = {
        "filename": result["filename"],
        "line_number": result["line_number"],
        "test_id": result["test_id"],
        "test_name": result["test_name"],
        "issue_text": result["issue_text"],
        "advisory": None,
    }
    if advisory is not None:
        entry["advisory"] = {
            "kind": advisory.kind,
            "nosec_lineno": advisory.nosec_lineno,
            "own_lineno": advisory.own_lineno,
            "conflicting_lines": sorted(advisory.conflicting_lines),
        }
    return entry


_USAGE = (
    "usage: nosec-audit [--apply-fix] [--format {text,json,sarif}] "
    "[--exit-zero] <path>"
)


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print(_USAGE, file=sys.stderr)
        return 2

    apply_fix = "--apply-fix" in argv
    exit_zero = "--exit-zero" in argv
    fmt = "text"
    positional = []
    skip_next = False
    for i, a in enumerate(argv):
        if skip_next:
            skip_next = False
            continue
        if a in ("--apply-fix", "--exit-zero"):
            continue
        if a == "--format":
            if i + 1 >= len(argv):
                print(f"{_USAGE}\n--format requires a value", file=sys.stderr)
                return 2
            fmt = argv[i + 1]
            skip_next = True
            continue
        if a.startswith("--format="):
            fmt = a.split("=", 1)[1]
            continue
        positional.append(a)

    if fmt not in ("text", "json", "sarif"):
        print(f"{_USAGE}\nunknown format: {fmt!r}", file=sys.stderr)
        return 2
    if not positional:
        print(_USAGE, file=sys.stderr)
        return 2
    target = positional[0]

    config = load_config(target)
    exclude_patterns = config.get("exclude", [])
    config_exit_zero = bool(config.get("exit_zero", False))

    report = run_bandit_json(target)

    scan_errors = report.get("errors", [])
    for err in scan_errors:
        print(
            f"nosec-audit: warning: bandit could not parse "
            f"{err.get('filename', '<unknown>')} ({err.get('reason', 'unknown error')})",
            file=sys.stderr,
        )

    if exclude_patterns:
        report = dict(report)
        report["results"] = [
            r
            for r in report.get("results", [])
            if not _is_excluded(r["filename"], exclude_patterns)
        ]

    if apply_fix:
        kept, newly_suppressed = filter_results(report)
        if newly_suppressed:
            print(
                f"nosec-audit: auto-suppressed {len(newly_suppressed)} "
                f"unambiguous finding(s):\n"
            )
            for r in newly_suppressed:
                print(
                    f"  - {r['filename']}:{r['line_number']} "
                    f"[{r['test_id']}] {r['test_name']} "
                    f"(nosec on its enclosing statement applies)"
                )
            print()
        print(f"nosec-audit: {len(kept)} finding(s) remain:\n")
        for r in kept:
            print(
                f"  - {r['filename']}:{r['line_number']} "
                f"[{r['test_id']}] {r['test_name']}: {r['issue_text']}"
            )
        return 0

    audited = audit_results(report)
    ineffective = [(r, a) for r, a in audited if a and a.kind == "ineffective_nosec"]
    ambiguous = [(r, a) for r, a in audited if a and a.kind == "ambiguous_nosec"]

    if fmt == "json":
        print(
            json.dumps(
                [_advisory_to_json(r, a) for r, a in audited], indent=2
            )
        )
    elif fmt == "sarif":
        print(json.dumps(to_sarif(audited), indent=2))
    else:
        print(f"nosec-audit: {len(audited)} finding(s) reported by Bandit.\n")

        for r, a in audited:
            print(
                f"  - {r['filename']}:{r['line_number']} "
                f"[{r['test_id']}] {r['test_name']}: {r['issue_text']}"
            )

        if ineffective:
            print(f"\n{len(ineffective)} likely-ineffective nosec(s):\n")
            for r, a in ineffective:
                print(
                    f"  - {r['filename']}:{a.nosec_lineno} has a `# nosec` "
                    f"that won't suppress the {r['test_id']} finding on "
                    f"line {a.own_lineno} (different line span). Move or "
                    f"add the nosec directly on line {a.own_lineno}, or "
                    f"run with --apply-fix to suppress it as-is."
                )

        if ambiguous:
            print(f"\n{len(ambiguous)} ambiguous nosec(s) -- needs a human:\n")
            for r, a in ambiguous:
                other = ", ".join(str(l) for l in sorted(a.conflicting_lines))
                print(
                    f"  - {r['filename']}:{a.nosec_lineno} has a `# nosec` "
                    f"that could cover the {r['test_id']} finding on line "
                    f"{a.own_lineno}, but also shares its enclosing "
                    f"statement with other finding(s) on line(s) {other}. "
                    f"There's no way to tell from the file alone which one "
                    f"it was meant for -- add a specific test id to the "
                    f"nosec, or split the statement."
                )

        clean = len(audited) - len(ineffective) - len(ambiguous)
        print(
            f"\nnosec-audit summary: {clean} clean, {len(ineffective)} "
            f"ineffective, {len(ambiguous)} ambiguous."
        )
        if scan_errors:
            print(
                f"{len(scan_errors)} file(s) bandit could not parse "
                f"(see stderr) -- their findings, if any, are not included above."
            )

    if exit_zero or config_exit_zero:
        return 0
    if ambiguous:
        return 2
    if ineffective:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
