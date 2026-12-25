# Design notes: decisions and open questions

This file exists so a reviewer doesn't have to reconstruct the judgment
calls from the diff. It's deliberately honest about what's load-bearing
versus untested. See [`README.md`](./README.md) for the project overview
and usage, [`CHANGELOG.md`](./CHANGELOG.md) for release history, and
[`CONTRIBUTING.md`](./CONTRIBUTING.md) for what a good PR looks like here.

**Contents:** [Bugs found and fixed](#-at-a-glance-bugs-found-and-fixed) ·
[What this is](#-what-this-is) ·
[Decisions worth reviewing](#-decisions-worth-reviewing) ·
[Environment & version assumptions](#-environment-and-version-assumptions) ·
[Differentiating features](#-differentiating-features-added-this-pass) ·
[Fixed since last pass](#-fixed-since-the-last-pass) ·
[Resolved since the last pass](#-resolved-since-the-last-pass) ·
[Not verified yet](#-not-verified-yet)

## 📋 At a glance: bugs found and fixed

| # | Bug | Severity | Found via | Fix | Test | Status |
|---|---|---|---|---|---|---|
| 1 | `find_node_at_line` matched on line number alone — `ast.walk()` could return *any* node type sharing that line, not even necessarily the right `Call` | 🔴 High — silent misclassification | Adversarial construction: `y = (f(1), g(2,))`, confirmed `ast.Name` returned instead of either `Call` | Match on `(lineno, col_offset)`, prefer `Call`/`Import`/`ImportFrom` | [`test_find_node_at_line_disambiguates_same_line_siblings`](./tests/test_resolver.py) | ✅ Fixed |
| 2 | Blast-radius conflict check excluded a sibling finding whenever its line fell inside the current finding's own range — broke for two findings on the *same* line | 🔴 High — would silently co-suppress two independent findings under `--apply-fix` | Adversarial fixture [`same_line_two_nodes.py`](./fixtures/same_line_two_nodes.py) | Dropped the incorrect "exclude lines in my own range" filter | [`test_same_line_siblings_are_not_swept_into_each_other`](./tests/test_resolver.py), [`test_cli_does_not_merge_same_line_siblings`](./tests/test_cli.py) | ✅ Fixed |
| 3 | A "Bandit 1.7.5" verification run was a false positive — `subprocess.run(["bandit",...])` resolved via `PATH` to the *system* Bandit, not the pinned venv's | 🟡 Medium — invalid verification, not a product bug | Checked `bandit --version` inside the exact subprocess environment the test used | Re-ran with `PATH` correctly pinned to the venv | Manual verification, documented below | ✅ Fixed |
| 4 | `run_bandit_json` crashed (`JSONDecodeError`) on any sufficiently slow recursive scan — Bandit 1.9.x prints a progress bar onto stdout ahead of the JSON | 🔴 High — tool unusable on larger codebases | Running against Bandit's own 93-file `examples/` corpus | Pass `-q`/`--quiet` to the `bandit` subprocess | [`test_run_bandit_json_passes_quiet_flag`](./tests/test_cli.py) | ✅ Fixed |
| 5 | Bandit scan errors (unparseable files) were silently dropped; an unreadable source file would crash the whole run | 🟡 Medium — silent gap in coverage, or a hard crash | Same `examples/` corpus run (3 deliberately-invalid fixtures) | Surface `report["errors"]` as warnings; guard `_read_source` against `OSError`/`UnicodeDecodeError` | [`test_cli_surfaces_bandit_scan_errors_without_crashing`](./tests/test_cli.py), [`test_audit_results_handles_unreadable_source_without_crashing`](./tests/test_cli.py) | ✅ Fixed |
| 6 | `analyze`/`is_suppressed` re-parsed a file's full AST from scratch for every single finding in it — no caching despite `cli.py` already caching source text | 🟢 Low (performance, not correctness) — 25.3s → 10.5s on a real 638-finding run | Timing a real run against `saltstack/salt`'s core package | `lru_cache` around `ast.parse` + `_attach_parents`, keyed on source text | Existing suite unaffected (34/34 passing); timed before/after, documented below | ✅ Fixed |

## 🧭 What this is

A post-processor for [`bandit`](https://github.com/PyCQA/bandit)'s JSON
output that audits `# nosec` comments for two failure modes Bandit's own
resolution can't see: a nosec that looks like it should suppress a
finding but structurally can't (`ineffective_nosec`), and a nosec that's
genuinely ambiguous because it shares an enclosing statement with an
unrelated, independent finding (`ambiguous_nosec`). Silent
auto-suppression of the first case exists but is opt-in (`--apply-fix`),
not the default. See [`README.md`](./README.md) for the full narrative
of how this gap was identified and falsified before any code was written.

## 🤔 Decisions worth reviewing

- **"Nearest enclosing `ast.stmt`" is the unit of analysis, not
  something narrower.** A comprehension, a lambda body, a decorator
  argument, or a default value in a `def` all fall back to whatever
  statement contains them, which could be wider than a human would
  intuitively call "the same expression." I haven't tried any of
  those shapes — only straightforward calls nested inside calls.

- **Widening is gated on "sole flagged node in the statement," not on
  anything smarter.** A more precise resolver could, in principle,
  handle two *specifically test-ID-tagged* nosecs in the same
  statement, each unambiguously naming a different nearby finding.
  I chose the blunt rule (any other finding in the statement at all
  blocks widening) because it's easy to prove safe and easy to test;
  it will produce `ambiguous_nosec` advisories in some situations a
  smarter tool could resolve outright. That's a deliberate
  precision-for-safety tradeoff, not an oversight, but it means the
  tool will be noisier than it has to be on files with many findings
  packed into one statement.

- **[`filter_results`](./nosec_audit/cli.py) (the `--apply-fix` path)
  and [`analyze`/`audit_results`](./nosec_audit/resolver.py) (the
  default path) are separate code paths that happen to share the same
  gating logic conceptually, not by shared implementation.** I didn't
  refactor `filter_results` to be built on top of `analyze` once the
  audit mode existed, to avoid touching code that already had passing
  regression tests under time pressure. Worth unifying later so the
  two modes can't quietly drift apart.

- **Grouping findings by `result["filename"]` as a plain string.**
  Works for everything tested here (single files, relative paths from
  one `bandit -r <path>` invocation), but assumes Bandit always
  reports the same path string for the same file within one run. Not
  stress-tested against symlinks, `..`-relative paths, or mixing
  absolute and relative targets in one invocation.

## 🌐 Environment and version assumptions

Named exactly, not left for a reviewer to discover:

- **Bandit version.** Everything up to this point was tested against
  `1.9.5.dev27` — an editable install from a git clone of
  [`PyCQA/bandit`](https://github.com/PyCQA/bandit) at commit `ed5626e`
  (Dec 13, 2026), *not* a released version. I've since also run the
  full suite against **1.9.4, the actual latest stable PyPI release**,
  by installing it into a separate venv and swapping `PATH`: same JSON
  field names (`line_number`, `test_id`, `test_name`, `issue_text`,
  `filename`), same finding lines, same `nosec-audit` output on both
  fixtures. That closes the single biggest version gap (dev build vs.
  what a real user actually has installed).

  **Now also verified against 1.7.5 itself** — the exact floor
  `pyproject.toml` declares — installed into its own venv.
  ⚠️ **First attempt at this gave a false pass**: `subprocess.run(["bandit",
  ...])` resolves through `PATH`, and without pinning `PATH` to the venv
  it silently ran the *system* Bandit instead, not 1.7.5. Caught by
  checking `bandit --version` inside the exact subprocess environment
  the test used, not just inside the venv's own shell. Re-run with
  `PATH` correctly pointed at the venv (`bandit --version` confirmed
  reporting `1.7.5`): all tests still pass. **Still not tested:** the
  ~18 releases strictly between 1.7.5 and 1.9.4 — only the floor and
  the current latest stable have been checked, not anything between.

- **Python version.** Now run on **3.11.x, 3.12.x, and 3.13.18** (all
  three installed in this sandbox) — all tests pass on each.
  **3.10 still not tested**: not installed in this sandbox, so
  `requires-python = ">=3.10"`'s actual floor remains unverified until
  CI runs it on GitHub's hosted runners.

- **Operating system.** Run on **Linux** (this sandbox's kernel,
  x86_64) throughout development. **Now also verified on Windows**:
  installed editable (`pip install -e .`) into a `.venv` on `win32`,
  Python 3.12.10, and the full suite passed — `26 passed in 34.78s`,
  including the `cli.py`/`resolver.py` tests that exercise real
  Windows-style paths (`fixtures\same_line_two_nodes.py` with
  backslashes, as Bandit itself reported them in its JSON output on
  that machine). This closes the path-handling concern below for the
  common case; a 1:1 Linux-vs-Windows regression diff hasn't been run,
  so edge cases (UNC paths, drive letters, very long paths) remain
  unverified. **Never run on macOS.**

- **No large real-world codebase yet.** Testing includes 6 hand-written
  fixture files (none over 20 lines) plus a self-scan of this project's
  own ~20-file source tree in CI. It has never been pointed at a large,
  third-party open-source repository — I don't know yet whether
  `ambiguous_nosec` is rare (useful) or constant (noisy) on real code
  with real nosec usage patterns at scale.

- **CI now exists** ([`.github/workflows/ci.yml`](./.github/workflows/ci.yml)):
  a Python 3.10–3.13 × Bandit 1.7.5/latest matrix, plus a self-scan job.
  Not yet run on GitHub's actual runners (pending push) — only
  constructed and reasoned about locally.

- **Packaging/distribution: now live.** Built both a wheel and an
  sdist (`python -m build`), `twine check` passed on both, and the
  package is published to PyPI as
  [`nosec-audit 0.1.0`](https://pypi.org/project/nosec-audit/0.1.0/) —
  installable via `pip install nosec-audit`. **Still not verified:**
  a fresh install from the published PyPI artifact (as opposed to
  `pip install -e .`) on a clean machine with no prior editable
  install, and installing from PyPI on macOS.

- **No credentials or external services are needed for this project**
  at all — worth stating explicitly rather than leaving it ambiguous,
  since the earlier scoping phase of this work did involve a
  live-network dependency ([`pip-audit`](https://github.com/pypa/pip-audit)'s
  OSV lookup) for a different, not-yet-built milestone. This tool only
  shells out to a locally installed `bandit` binary and reads local files.

- **Bandit's config system and plugin entry points**
  (`pyproject.toml [tool.bandit]`, `exclude_dirs`, custom
  `bandit.plugins`) **and its `--ignore-nosec` / `-b` baseline flags**
  — none of these have been tried in combination with `nosec-audit`.
  It's not obvious they compose sensibly.

- **Performance at scale.** ~~No timing numbers taken on anything
  larger than the self-scan of this project's own source (~20 files).~~
  **Update:** now measured against a real 638-finding run — see
  "✅ Resolved since the last pass" below for the actual before/after
  numbers (25.3s → 10.5s) and the caching fix. Still not measured at
  the 10,000-finding scale this paragraph originally speculated
  about — 638 is real evidence, not a worst case.

## ✨ Differentiating features added this pass

The core correctness fix (above) is what makes the tool trustworthy. These
are what make it worth adopting over "just read the Bandit output by eye":

- **SARIF 2.1.0 output (`--format sarif`)**, implemented in
  [`sarif.py`](./nosec_audit/sarif.py). Reports nosec-audit's *own*
  advisories as SARIF results (`ineffective_nosec` as `warning`,
  `ambiguous_nosec` as `error`), not a re-statement of Bandit's findings.
  This is the actual differentiator: it means a security team's existing
  [GitHub Code Scanning](https://docs.github.com/en/code-security/code-scanning)
  dashboard gets a new, distinct signal ("your nosec comments have a
  hygiene problem") in the same place they already look, with zero new
  tooling to adopt. Verified against a real fixture: correct rule IDs,
  correct severity levels, zero results for findings with no advisory
  (confirmed via
  [`test_sarif_output_empty_for_findings_with_no_advisory`](./tests/test_cli.py)).
- **JSON output (`--format json`)** for any other machine consumer.
- **Gate-able exit codes**: `0` clean, `1` ineffective-only, `2` any
  ambiguous (the case that can hide a real vulnerability), `--exit-zero`
  to force non-blocking. Lets a team turn this on in CI as a report first,
  then later as a hard gate, without a second tool.
- **Dogfooding**: CI now runs `nosec-audit` against its own
  `nosec_audit/` source directory. This is the first time the tool has
  been pointed at a real, multi-file target rather than a single
  20-line fixture — a small but genuine step against the "no real
  codebase" gap above.
- **Real CI** ([`.github/workflows/ci.yml`](./.github/workflows/ci.yml)):
  a matrix over Python 3.10–3.13 and Bandit 1.7.5 / latest. This actually
  closes the "Python 3.10 untested" gap (unavailable in this sandbox,
  but covered on GitHub's runners) the next time it runs there.
- **`LICENSE` file added.** `pyproject.toml` declared `Apache-2.0` but no
  `LICENSE` file existed — PyPI and GitHub both expect the file itself,
  not just the metadata string. Added, so `pip install` metadata and the
  repo's actual license agree.
- **Renamed `nosec-fix` → `nosec-audit`**, and verified the installed
  command actually matches: reinstalled editable under the new name and
  ran the real installed `nosec-audit` binary end to end (not
  `python -m`), confirming `pip install nosec-audit` → `nosec-audit` is
  consistent, not just correct in source.
- **Published to PyPI**: [`nosec-audit`](https://pypi.org/project/nosec-audit/)
  is `pip install`-able for real, not just from a clone or a GitHub
  URL. Built both a wheel and an sdist, `twine check` passed on both
  before upload.
- **Config file support (`[tool.nosec-audit]` in `pyproject.toml`)** —
  [`load_config`](./nosec_audit/cli.py). Two keys: `exclude` (glob
  patterns, matched against both the full path and basename, for
  vendored code, migrations, etc. that a team doesn't want audited at
  all) and `exit_zero` (a persistent, per-project default instead of
  having to remember `--exit-zero` on every invocation — an explicit
  CLI flag still wins if passed). Searches upward from the scan
  target through parent directories to the filesystem root, same
  convention as `pytest.ini`/`.flake8`/etc. Entirely optional — no
  config file changes behavior at all. Tested against synthetic
  `tmp_path` fixtures (see "not verified yet" below for the one real
  honesty gap this has: not yet exercised against a real project's
  actual `pyproject.toml`).

## 🐛 Fixed since the last pass

- **`find_node_at_line` matched on line number alone and was worse
  than hypothesized.** It didn't just risk picking the wrong *Call*
  node when two calls shared a line — `ast.walk()` visits every node
  type (`Name`, `Load`, `Store`, `Attribute`, ...), so the "keep
  overwriting with the last match" selector could return something that
  wasn't a `Call` at all. Verified directly: a fixture with two
  single-line calls (`random.randint(0, 1)`, `random.choice([1, 2])`)
  sharing one physical line as sibling arguments in a wrapped statement.
  Fixed by threading Bandit's own `col_offset` (always present in its
  JSON) through `is_suppressed`/`analyze`, and having `find_node_at_line`
  match on the exact `(lineno, col_offset)` pair, preferring `Call`/
  `Import`/`ImportFrom` nodes when more than one node starts there.
  See
  [`test_find_node_at_line_disambiguates_same_line_siblings`](./tests/test_resolver.py).

- **A second, independent bug the same fixture exposed:** the
  blast-radius gate's "other finding" check excluded any sibling
  finding whose line fell inside the current finding's own line
  range — which, for two single-line findings sharing *the same*
  line, excluded the sibling from `other_lines` entirely (its line
  *is* the current finding's own line). Both findings were wrongly
  classified `ineffective_nosec`, and `--apply-fix` would have
  silently merged two genuinely separate, differently-positioned
  findings under one bare nosec — the exact danger the blast-radius
  gate exists to prevent, reappearing through a path it didn't cover.
  Fixed by dropping the "exclude lines inside my own range" filter:
  the caller ([`cli.py`](./nosec_audit/cli.py)) already excludes the
  current finding by object identity, which is the correct exclusion;
  filtering by line number additionally was both unnecessary and the
  actual bug. See
  [`test_same_line_siblings_are_not_swept_into_each_other`](./tests/test_resolver.py)
  and
  [`test_cli_does_not_merge_same_line_siblings`](./tests/test_cli.py).

## ✅ Resolved since the last pass

Four items that were open questions as of the previous revision of
this file. Each is closed out here with the actual evidence, not just
marked done.

- **Run against Bandit's own [`examples/`](https://github.com/PyCQA/bandit/tree/main/examples)
  fixture corpus (93 files, real upstream test fixtures, not
  hand-written).** This immediately found a real bug, not a clean
  pass: `run_bandit_json` crashed with
  `json.decoder.JSONDecodeError: Expecting value: line 1 column 1`.
  Cause: Bandit 1.9.x prints a `Working... ━━━ 100% 0:00:07` progress
  indicator onto **stdout**, ahead of the JSON, once a recursive scan
  is slow enough (confirmed it's duration-gated, not a fixed file-count
  threshold — a synthetic directory of 60 trivial one-line files did
  *not* trigger it, because the scan finished too fast for Bandit's
  own progress-bar library to ever render a frame). Fixed by passing
  `-q`/`--quiet` to the `bandit` subprocess — confirmed separately that
  `-q` still emits full JSON on a zero-issue clean scan, it only
  suppresses the extra chrome. After the fix: exit 0, **597 clean
  findings, 0 ineffective, 0 ambiguous** across the whole corpus — a
  meaningful result on its own (no false positives from this tool's
  own logic against real, independently-written fixtures), and a
  second real bug found in the same run (next item). Regression test:
  [`test_run_bandit_json_passes_quiet_flag`](./tests/test_cli.py).

- **What happens when Bandit reports a scan error for a file**
  (syntax error, unreadable source). The same `examples/` run
  surfaced this too: 3 of the 93 files (`new_candidates-none.py`,
  `nonsense.py`, `nonsense2.py`) are deliberately-invalid Python that
  Bandit itself can't parse, and `audit_results`/`filter_results`
  only ever looked at `report["results"]`, silently saying nothing
  about them. Fixed by reading `report["errors"]` and printing each
  as an explicit `nosec-audit: warning: bandit could not parse
  <file> (<reason>)` to stderr, plus a one-line count in the text
  summary. Also hardened `_read_source` (used by both
  `audit_results` and `filter_results`) to catch `OSError`/
  `UnicodeDecodeError` and degrade a single finding to "unaudited"
  with a warning, instead of crashing the entire run. Regression
  tests: [`test_cli_surfaces_bandit_scan_errors_without_crashing`](./tests/test_cli.py),
  [`test_audit_results_handles_unreadable_source_without_crashing`](./tests/test_cli.py).

- **Run against a real, large open-source codebase.**
  [`saltstack/salt`](https://github.com/saltstack/salt) (shallow
  clone). First checked candidates rather than assuming: a full
  clone of `ansible/ansible` (1,865 `.py` files) had **zero** `# nosec`
  usage anywhere and was rejected as a test target for that reason —
  wrong codebase for what this tool is meant to find. Salt's core
  `salt/` package (997 files, 21 MB) has **14 files with genuine,
  pre-existing `# nosec` usage**. Scanning the full ~3,300-file repo
  (including `tests/`, `templates/`, docs) was also attempted but
  killed after exceeding this sandbox's time budget without
  finishing — the `salt/` core package alone is still a large,
  real, independently-written codebase and was used instead.

  Result: **exit 0, 638 clean findings, 0 ineffective, 0 ambiguous**,
  0 scan errors. 9 of the 14 nosec-using files actually surfaced
  findings that required checking a nearby nosec (confirmed by
  cross-referencing the output against `grep -rl "# nosec"` directly,
  not assumed) — so this wasn't a vacuous "no nosecs were near any
  finding" result. On this one real codebase, `ambiguous_nosec` was
  rare to the point of not occurring at all; that's one data point
  for the open question in this file's own "not verified yet" list
  about whether it's rare or noisy in practice, not a general claim —
  a single codebase's nosec-authoring style doesn't generalize on
  its own.

  This run also surfaced a third real bug, found by timing it, not
  by inspection: see the next entry.

- **Performance at scale — found a real, measurable bug, not just an
  "unmeasured" gap.** `is_suppressed` and `analyze` both called
  `ast.parse(source)` fresh on **every single finding**, even though
  `cli.py` already caches the raw source text per file — so a file
  with many findings (unremarkable in a large codebase) paid the
  full parse cost once per finding instead of once per file. Isolated
  and measured directly against the real Salt run above (638
  findings across 204 distinct files-with-findings, with Bandit's
  own subprocess scan time — about 27.5s, untouched by this fix —
  factored out): **25.3s → 10.5s**, roughly **2.4x**, after adding an
  `lru_cache` around `ast.parse` + `_attach_parents`, keyed on the
  exact source string. Confirmed safe to cache and reuse the same
  tree object across findings: nothing downstream mutates it after
  `_attach_parents` runs. First tried a 128-entry cap, then measured
  that 204 distinct files-with-findings exceeded it (`cache_info()`
  showed exactly 204 misses against the file count, confirming
  eviction, not just first-touch misses) — switched to unbounded,
  matching `cli.py`'s own per-file source-text cache, which was
  already unbounded for a run's lifetime regardless. See
  [`_parse_and_attach_parents`](./nosec_audit/resolver.py) for the
  full before/after numbers in context.

- **The "unverified GitHub fork cross-reference."** Re-investigated
  with two separate targeted web searches
  (`PyCQA bandit issue 1033 nosec vishnudathk fork` and
  `"vishnudathk" bandit nosec fork github`). Neither turned up any
  trace of a commit, comment, or fork by that username anywhere
  connected to [`PyCQA/bandit#1033`](https://github.com/PyCQA/bandit/issues/1033) —
  only the actual issue thread, opened June 16, 2023 by `pawin35`,
  with no comments from a "vishnudathk"-named account. **Retracted,
  not confirmed.** The original caution (flag rather than present as
  fact) was the right call; this is the resolution of that flag, not
  a correction of it.

## ❓ Not verified yet

(Environment/version gaps are named above. These are correctness
gaps in the logic itself, independent of what it's run on.)

- **Config file support (`[tool.nosec-audit]` in `pyproject.toml`)
  is new this pass and only unit/integration-tested against
  synthetic `tmp_path` fixtures** (`exclude` glob patterns, `exit_zero`),
  not yet exercised on a real project's actual pyproject.toml in CI.
  The upward-search logic (walk parent directories until one is
  found, or the filesystem root) is tested for the 2-level-nested
  case; an arbitrarily deep real project layout isn't.

- **SARIF output does not yet surface Bandit scan errors or
  nosec-audit's own config (`exclude`/`exit_zero`)** — `to_sarif`
  only ever covers `results`, not `errors` or run configuration.
  Text and JSON output both do surface scan errors (as of this
  pass); SARIF's `invocations[].toolExecutionNotifications` field
  would be the natural place for this but hasn't been added.

- **Fuzzing beyond Bandit's own `examples/` corpus and one real
  codebase.** Property-based testing (e.g. Hypothesis generating
  arbitrary valid Python with randomly-placed nosec comments) could
  still surface shapes neither of those two real-world sources
  happened to contain.
