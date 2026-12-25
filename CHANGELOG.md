# Changelog

All notable changes to this project are documented here. Format loosely
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); this
project does not yet follow strict [Semantic Versioning](https://semver.org/)
guarantees (pre-1.0).

## [0.1.1] — 2026-12-25 (unreleased)

### Added

- Config file support: `[tool.nosec-audit]` in `pyproject.toml`,
  with `exclude` (glob patterns) and `exit_zero` (persistent default).
  Searches upward from the scan target, same convention as
  `pytest.ini`/`.flake8`.

### Fixed

- `run_bandit_json` crashed with `JSONDecodeError` on any
  sufficiently slow recursive scan: Bandit 1.9.x prints a progress
  bar onto stdout ahead of the JSON once a scan is slow enough. Fixed
  by passing `-q`/`--quiet` to the `bandit` subprocess. Found by
  running against Bandit's own 93-file `examples/` corpus.
- Bandit scan errors (files it can't parse) were silently dropped
  from output. Fixed by surfacing `report["errors"]` as explicit
  warnings. Found in the same `examples/` run (3 deliberately-invalid
  fixtures among the 93).
- An unreadable source file (deleted mid-run, bad encoding) would
  crash the entire audit rather than degrading just that one finding.
  Fixed by guarding `_read_source` against `OSError`/`UnicodeDecodeError`.
- `analyze`/`is_suppressed` re-parsed a file's full AST from scratch
  for every single finding in it, even in the same file. Fixed with
  an `lru_cache` around the parse step. Measured on a real 638-finding
  run against [`saltstack/salt`](https://github.com/saltstack/salt)'s
  core package: 25.3s → 10.5s (~2.4x) for the post-processing step,
  isolated from Bandit's own subprocess scan time.

### Verified

- Ran against Bandit's own [`examples/`](https://github.com/PyCQA/bandit/tree/main/examples)
  fixture corpus (93 real upstream test files): 597 clean findings,
  0 ineffective, 0 ambiguous, 0 crashes (after the fixes above).
- Ran against a real, large open-source codebase for the first time:
  `saltstack/salt`'s core `salt/` package (997 files, 14 with genuine
  pre-existing `# nosec` usage, chosen after `ansible/ansible` was
  checked and rejected for having zero `# nosec` usage at all): 638
  clean findings, 0 ineffective, 0 ambiguous.
- Resolved the previously-flagged, unverified GitHub fork
  cross-reference on [`PyCQA/bandit#1033`](https://github.com/PyCQA/bandit/issues/1033):
  retracted after two targeted searches found no trace of it.

See [`DECISIONS.md`](./DECISIONS.md) for the full narrative behind
each of these.

## [0.1.0] — 2026-12-25

### Released

- Published to PyPI: [`nosec-audit 0.1.0`](https://pypi.org/project/nosec-audit/0.1.0/),
  installable via `pip install nosec-audit`. Verified with `twine check`
  on both the wheel and sdist before upload.
- Verified on Windows (`win32`, Python 3.12.10): editable install via
  `pip install -e .`, full suite `26 passed in 34.78s` — the first
  confirmation outside the Linux sandbox this project was built in.

### Added

- Core resolver: `ineffective_nosec` and `ambiguous_nosec` advisories
  for `# nosec` comments Bandit's own resolution can't correctly handle.
- Blast-radius safety gate: a nosec only widens to an enclosing
  statement when the finding is the sole flagged node in it.
- `--apply-fix` for narrow, opt-in silent auto-suppression of the
  unambiguous case.
- `--format {text,json,sarif}` output modes; SARIF 2.1.0 results are
  nosec-audit's own advisories, not a restatement of Bandit's findings.
- Gate-able exit codes (`0`/`1`/`2`) and `--exit-zero`.
- CI: Python 3.10–3.13 × Bandit 1.7.5/latest test matrix, plus a
  self-scan job against the project's own source.
- `LICENSE` (Apache-2.0), `DECISIONS.md`, `CONTRIBUTING.md`,
  `SECURITY.md`.
- Project renamed from the working title `nosec-fix` to `nosec-audit`.

### Fixed

- `find_node_at_line` matched only on line number; `ast.walk()` could
  return any node type sharing that line, not necessarily the flagged
  `Call`. Fixed by matching on `(lineno, col_offset)`.
- The blast-radius conflict check excluded a sibling finding whenever
  its line fell inside the current finding's own range, which broke for
  two independent findings sharing the exact same line. Fixed by
  removing the incorrect filter.
- A Bandit-1.7.5 verification run was a false positive due to `PATH`
  resolving to the system Bandit instead of the pinned venv's. Caught
  and re-verified correctly.

See [`DECISIONS.md`](./DECISIONS.md) for the full narrative behind each
of these.
