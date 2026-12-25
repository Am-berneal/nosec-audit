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
[Not verified yet](#-not-verified-yet)

## 📋 At a glance: bugs found and fixed

| # | Bug | Severity | Found via | Fix | Test | Status |
|---|---|---|---|---|---|---|
| 1 | `find_node_at_line` matched on line number alone — `ast.walk()` could return *any* node type sharing that line, not even necessarily the right `Call` | 🔴 High — silent misclassification | Adversarial construction: `y = (f(1), g(2,))`, confirmed `ast.Name` returned instead of either `Call` | Match on `(lineno, col_offset)`, prefer `Call`/`Import`/`ImportFrom` | [`test_find_node_at_line_disambiguates_same_line_siblings`](./tests/test_resolver.py) | ✅ Fixed |
| 2 | Blast-radius conflict check excluded a sibling finding whenever its line fell inside the current finding's own range — broke for two findings on the *same* line | 🔴 High — would silently co-suppress two independent findings under `--apply-fix` | Adversarial fixture [`same_line_two_nodes.py`](./fixtures/same_line_two_nodes.py) | Dropped the incorrect "exclude lines in my own range" filter | [`test_same_line_siblings_are_not_swept_into_each_other`](./tests/test_resolver.py), [`test_cli_does_not_merge_same_line_siblings`](./tests/test_cli.py) | ✅ Fixed |
| 3 | A "Bandit 1.7.5" verification run was a false positive — `subprocess.run(["bandit",...])` resolved via `PATH` to the *system* Bandit, not the pinned venv's | 🟡 Medium — invalid verification, not a product bug | Checked `bandit --version` inside the exact subprocess environment the test used | Re-ran with `PATH` correctly pinned to the venv | Manual verification, documented below | ✅ Fixed |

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

- **Performance at scale.** No timing numbers taken on anything
  larger than the self-scan of this project's own source (~20 files).
  `analyze`/`is_suppressed` re-parses the whole file's AST per finding
  with no caching; whether that's noticeable at 10,000 findings is
  unmeasured.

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

## ❓ Not verified yet

(Environment/version gaps are named above. These are correctness
gaps in the logic itself, independent of what it's run on.)

- **Not fuzzed or run against Bandit's own
  [`examples/`](https://github.com/PyCQA/bandit/tree/main/examples)
  fixture corpus**, which would likely surface shapes the hand-written
  fixtures here don't (comprehensions, decorators, multi-target
  assignment, f-strings, nested comprehensions).

- **What happens when Bandit reports a scan error for a file**
  (syntax error, unreadable/non-UTF-8 source) rather than a clean
  result. `audit_results`/`filter_results` only look at
  `report["results"]`; `Path(fname).read_text()` isn't guarded against
  failing on a file Bandit itself couldn't fully parse.

- **The unverified GitHub fork cross-reference** found while reading
  the live [`PyCQA/bandit#1033`](https://github.com/PyCQA/bandit/issues/1033)
  thread (a "vishnudathks fork" commit claiming to fix the same class of
  bug). Multiple targeted searches failed to independently corroborate
  it. Flagged rather than presented as fact — resolve before posting
  anything further to that issue.
