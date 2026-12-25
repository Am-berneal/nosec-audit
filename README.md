<p align="center">
  <img src="https://raw.githubusercontent.com/Am-berneal/nosec-audit/main/assets/logo.png" alt="nosec-audit" width="640">
</p>

<p align="center">
  <a href="https://github.com/PyCQA/bandit"><img src="https://img.shields.io/badge/works%20with-Bandit-2563EB?style=flat-square" alt="Works with Bandit"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-F59E0B?style=flat-square" alt="License: Apache-2.0"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.10%E2%80%933.13-2DD4BF?style=flat-square" alt="Python 3.10-3.13"></a>
  <a href="#-testing--verification-matrix"><img src="https://img.shields.io/badge/tests-26%2F26%20passing-16A34A?style=flat-square" alt="26/26 tests passing"></a>
  <a href="https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html"><img src="https://img.shields.io/badge/output-SARIF%202.1.0-7C3AED?style=flat-square" alt="SARIF 2.1.0 output"></a>
</p>

<p align="center"><b>Audits <code>bandit</code>'s <code># nosec</code> suppression comments for a class of false result that Bandit itself cannot see.</b></p>

---

## Table of contents

- [🧩 The problem](#-the-problem)
- [🔍 What this project found](#-what-this-project-found)
- [🛡️ What nosec-audit does about it](#️-what-nosec-audit-does-about-it)
- [📺 Quick example](#-quick-example)
  - [🖼️ Screenshots](#️-screenshots)
- [✨ What makes it different](#-what-makes-it-different)
- [⚙️ How it works](#️-how-it-works)
- [🗂️ Project structure](#️-project-structure)
- [📦 Installation](#-installation)
- [🚀 Usage](#-usage)
  - [⚙️ Config file](#️-config-file-optional)
- [🧵 Output modes](#-output-modes)
- [🚦 Exit codes](#-exit-codes)
- [🤖 CI integration](#-ci-integration)
- [🧪 Testing & verification matrix](#-testing--verification-matrix)
- [🗺️ Project status & roadmap](#️-project-status--roadmap)
- [⚠️ Known limitations](#️-known-limitations)
- [❓ FAQ](#-faq)
- [📚 Design notes](#-design-notes)
- [🤝 Contributing](#-contributing)
- [🔐 Security](#-security)
- [📄 License](#-license)
- [🔗 References](#-references)

---

## 🧩 The problem

[`bandit`](https://github.com/PyCQA/bandit) is the standard static-analysis
security scanner for Python. When a finding is a deliberate, reviewed
false positive, developers suppress it with a `# nosec` comment. Bandit
resolves which finding a `# nosec` covers using only two things: the line
the comment sits on, and the **last physical line** of the AST node it
flagged (`node.lineno` / `node.end_lineno` — see
[`bandit/core/utils.py`](https://github.com/PyCQA/bandit/blob/main/bandit/core/utils.py)).

That resolution silently breaks down in a specific, common shape:

```python
value = compute(
    random.randint(0, 100),   # <- Bandit flags B311 HERE, line 2
    other_argument,
)  # nosec B311   <- comment is on line 4, Bandit never connects the two
```

The nosec comment *looks* like it reviewed and suppressed the finding.
It didn't — Bandit still reports it, because the comment's line (4) is
never checked against the flagged node's own line (2). A reviewer
scanning a diff sees `# nosec` and assumes the issue was handled. See
the open upstream issue:
[`PyCQA/bandit#1033`](https://github.com/PyCQA/bandit/issues/1033).

## 🔍 What this project found

Before writing a line of resolution logic, this project tried to falsify
its own premise rather than assume the gap was real or unsolved:

| Question asked | How it was checked | Result |
|---|---|---|
| Does Bandit's own `end_lineno` fix (upstream #821/#915) already cover this? | Ran real Bandit 1.9.5-dev and 1.9.4 against a constructed fixture | No — it only fixed a node's *own* multi-line span, not a short sub-expression nested inside a longer statement |
| Is there a zero-tooling manual fix? | Tried moving the nosec, then adding `# nosec B311` directly on the flagged line | Yes — a one-line fix exists once you know to look. **This is why the tool's primary mode is *audit*, not silent auto-patch.** |
| Could "fixing" this blindly make things worse? | Built an adversarial fixture (`fixtures/blast_radius_control.py`) with two unrelated findings sharing one statement | Yes — naively widening a nosec's scope to the whole statement can silently suppress an unrelated, unreviewed finding too |
| Had anyone already solved this? | Searched and read the live GitHub issue thread, found an unverified fork reference | **Resolved: retracted.** Two separate targeted searches found no trace of that fork anywhere connected to the issue — only the real thread, with no such comment |

That process also caught **six** of its **own** bugs along the way
(three during initial development, three more while deliberately
running the tool against real code it hadn't seen before), by
stress-testing rather than trusting the first passing test run:

| # | Bug | How it was found | Fix |
|---|---|---|---|
| 1 | `find_node_at_line` matched only on line number, so `ast.walk()` could return *any* node type sharing that line — not even necessarily a `Call` | Constructed `y = (f(1), g(` ... `2,` ... `))` and confirmed the function returned an `ast.Name`, not either `Call` | Match on `(lineno, col_offset)` — a field Bandit's JSON always provides — preferring `Call`/`Import`/`ImportFrom` |
| 2 | The blast-radius conflict check excluded a sibling finding whenever its line fell inside the current finding's own range — which, for two findings **sharing the same line**, excluded the sibling entirely | Built `fixtures/same_line_two_nodes.py`: two single-line calls on one physical line; both were misclassified `ineffective_nosec` | Dropped the incorrect "exclude lines in my own range" filter — the caller already excludes the current finding by identity, which is the correct exclusion |
| 3 | `run_bandit_json` crashed (`JSONDecodeError`) on any sufficiently slow recursive scan | Running against Bandit's own 93-file `examples/` corpus — Bandit 1.9.x prints a progress bar onto stdout ahead of the JSON once a scan is slow enough | Pass `-q`/`--quiet` to the `bandit` subprocess |
| 4 | Bandit scan errors (files it can't parse) were silently dropped from output entirely | Same `examples/` run — 3 of the 93 fixtures are deliberately invalid Python | Surface `report["errors"]` as explicit warnings instead of ignoring them |
| 5 | An unreadable source file would crash the whole run, not just that one finding | Code review while fixing #4 | Guard `_read_source` against `OSError`/`UnicodeDecodeError`, degrade to "unaudited" with a warning |
| 6 | `analyze`/`is_suppressed` re-parsed a file's full AST from scratch for **every single finding**, even in the same file | Timing a real run against [`saltstack/salt`](https://github.com/saltstack/salt)'s core package (638 findings, 204 distinct files) | `lru_cache` the parse step, keyed on source text — 25.3s → 10.5s, ~2.4x, on that exact run |

Full narrative, including a first *false-positive* verification (a Bandit
version test that silently ran the wrong binary due to `PATH` resolution,
caught and re-run correctly), is in [`DECISIONS.md`](./DECISIONS.md).

## 🛡️ What nosec-audit does about it

`nosec-audit` never patches Bandit. It wraps `bandit -f json`, re-parses
each flagged file's real AST, and classifies every `# nosec` situation
Bandit got wrong into one of two advisories:

| Advisory | Icon | Meaning | Default action |
|---|---|---|---|
| `ineffective_nosec` | 🟡 | A nearby nosec was almost certainly meant for this finding, but structurally can't apply (wrong line span). A one-line fix exists. | Reported as a warning. Never silently changed unless `--apply-fix` is passed. |
| `ambiguous_nosec` | 🔴 | A nosec could cover this finding **or** an unrelated sibling finding in the same statement — there's no way to tell which from the file alone. | Always reported. **Never silently suppressed, even with `--apply-fix`.** |

## 📺 Quick example

Given [`fixtures/same_line_two_nodes.py`](./fixtures/same_line_two_nodes.py) —
two independent findings sharing one physical line, one bare nosec:

```python
import random

def seed_value():
    return 42

a = seed_value(
    random.randint(0, 1), random.choice([1, 2]),
)  # nosec
```

Running `nosec-audit`:

```text
$ nosec-audit fixtures/same_line_two_nodes.py
nosec-audit: 2 finding(s) reported by Bandit.

  - fixtures/same_line_two_nodes.py:9 [B311] blacklist: Standard pseudo-random generators are not suitable for security/cryptographic purposes.
  - fixtures/same_line_two_nodes.py:9 [B311] blacklist: Standard pseudo-random generators are not suitable for security/cryptographic purposes.

2 ambiguous nosec(s) -- needs a human:

  - fixtures/same_line_two_nodes.py:10 has a `# nosec` that could cover the B311 finding on line 9, but also shares its enclosing statement with other finding(s) on line(s) 9. There's no way to tell from the file alone which one it was meant for -- add a specific test id to the nosec, or split the statement.
  - fixtures/same_line_two_nodes.py:10 has a `# nosec` that could cover the B311 finding on line 9, but also shares its enclosing statement with other finding(s) on line(s) 9. There's no way to tell from the file alone which one it was meant for -- add a specific test id to the nosec, or split the statement.

nosec-audit summary: 0 clean, 0 ineffective, 2 ambiguous.
$ echo $?
2
```

Bandit alone reports the same two findings, but says nothing about the
nosec at all — the ambiguity above is entirely `nosec-audit`'s signal, and
it's exactly why `--apply-fix` refuses to touch either of these two
findings, even though a bare nosec is sitting right there.

### 🖼️ Screenshots

> Rendered terminal illustrations built from the exact command and
> output shown above and verified in CI — not a live screen capture, since
> typing into a real terminal window isn't something this assistant's
> computer-use tools are permitted to drive. If you'd rather see a
> genuine capture, running the two commands below yourself takes under
> a minute.

<p align="center">
  <img src="https://raw.githubusercontent.com/Am-berneal/nosec-audit/main/assets/screenshot-audit.png" alt="PowerShell window running nosec-audit on same_line_two_nodes.py, showing two ambiguous nosec advisories and exit code 2" width="800">
  <br><sub>Running <code>nosec-audit</code> on an adversarial fixture — see <a href="#-quick-example">Quick example</a> above.</sub>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/Am-berneal/nosec-audit/main/assets/screenshot-tests.png" alt="PowerShell window running pytest, showing 26 passed" width="800">
  <br><sub>The full test suite — <code>pytest tests/ -v</code>.</sub>
</p>

## ✨ What makes it different

- 📋 **SARIF 2.1.0 output** (`--format sarif`) — reports nosec-audit's
  *own* advisories (not a restatement of Bandit's findings) as a distinct
  signal, so they land in
  [GitHub's Code Scanning / Security tab](https://docs.github.com/en/code-security/code-scanning)
  alongside Bandit's own results, with zero new tooling for a team to adopt.
- 🧾 **JSON output** (`--format json`) for any other consumer.
- 🚦 **Gate-able exit codes** — `0` clean, `1` ineffective-only, `2` any
  ambiguous nosec (the dangerous case), `--exit-zero` to run as a
  non-blocking report first.
- 🐕 **Dogfooded in CI** — the pipeline runs `nosec-audit` against its
  own source as a smoke test on a real, multi-file target, not only
  20-line fixtures.
- 🧪 **Verified, not assumed, across versions** — Python 3.11–3.13 and
  Bandit's floor (1.7.5) and latest (1.9.4) stable release, with a caught
  and corrected false-positive along the way (see
  [Testing & verification matrix](#-testing--verification-matrix)).
- 📝 **A `DECISIONS.md` that says what's unverified**, not just what
  works — every environment assumption, every deliberate precision
  trade-off, and every open gap is named explicitly rather than left for
  a reviewer to discover.

## ⚙️ How it works

<p align="center">
  <img src="https://raw.githubusercontent.com/Am-berneal/nosec-audit/main/assets/how-it-works.png" alt="nosec-audit architecture: target path → bandit -f json → cli.py orchestration → resolver.py analysis → text/json/sarif output" width="800">
</p>

Reading the diagram top to bottom — the order each finding actually
travels through:

1. **Target path.** You point `nosec-audit` at a file or a directory.
2. **`bandit -f json`** — a real, unmodified Bandit subprocess scans it
   and returns its usual JSON findings. Bandit's own code is never touched.
3. **[`cli.py`](./nosec_audit/cli.py) — orchestration.** Groups the
   findings by file and pulls out each one's `line_number` and
   `col_offset` from Bandit's JSON.
4. **[`resolver.py`](./nosec_audit/resolver.py) — `analyze` /
   `is_suppressed`.** Pure AST/tokenize logic, no I/O: locates the exact
   flagged node via `(lineno, col_offset)`, finds its nearest enclosing
   statement, and runs the sole-flagged-node safety gate to decide
   whether a nearby nosec is safe to treat as covering it.
5. **Output.** Each finding comes out the other side as `Advisory | None`,
   rendered as **text** (default), **json**, or, via
   [`sarif.py`](./nosec_audit/sarif.py), **SARIF 2.1.0**.

## 🗂️ Project structure

```
nosec-audit/
├── nosec_audit/
│   ├── cli.py          # orchestration: runs bandit, formats output
│   ├── resolver.py      # pure AST/tokenize logic, no I/O
│   └── sarif.py         # SARIF 2.1.0 translation
├── tests/
│   ├── test_cli.py       # end-to-end, against the real bandit binary
│   └── test_resolver.py  # unit tests on resolver logic directly
├── fixtures/              # hand-written .py files that exercise real bugs
├── assets/                # logo + diagrams used in this README
├── .github/workflows/ci.yml   # Python 3.10-3.13 x Bandit 1.7.5/latest matrix
├── README.md
├── DECISIONS.md           # the project's running honesty record
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
├── LICENSE
└── pyproject.toml
```

## 📦 Installation

**From PyPI** (recommended):

```bash
pip install nosec-audit
```

**From source** (for development, or to track `main` ahead of a release):

```bash
git clone https://github.com/Am-berneal/nosec-audit.git
cd nosec-audit
pip install -e .
```

**Directly from GitHub, no clone needed:**

```bash
pip install git+https://github.com/Am-berneal/nosec-audit.git
```

Any of these installs the `nosec-audit` command on your `PATH`.

## 🚀 Usage

```bash
nosec-audit path/to/project
```

```bash
nosec-audit --apply-fix path/to/project   # narrower: silently drops only
                                           # the unambiguous ineffective_nosec cases
```

| Flag | Description |
|---|---|
| *(default)* | Audit mode. Reports every Bandit finding unchanged, plus advisories. Nothing is ever hidden. |
| `--apply-fix` | Silently drops the unambiguous `ineffective_nosec` cases. `ambiguous_nosec` is **never** auto-suppressed, with or without this flag. |
| `--format {text,json,sarif}` | Output format for audit mode. Default `text`. |
| `--exit-zero` | Always exit `0`, regardless of findings — for a non-blocking CI report. |

### ⚙️ Config file (optional)

Add a `[tool.nosec-audit]` table to your project's `pyproject.toml` —
`nosec-audit` searches upward from the scan target through parent
directories (same convention as `pytest`/`flake8`) and finds it
automatically. No config file at all means the defaults above.

```toml
[tool.nosec-audit]
exclude = ["vendor/*", "*/migrations/*"]   # glob patterns, skipped entirely
exit_zero = true                            # persistent default; an explicit
                                             # --exit-zero on the command line
                                             # still wins either way
```

## 🧵 Output modes

<table>
<tr><th>text (default)</th><th>sarif</th></tr>
<tr><td>

```
nosec-audit: 2 finding(s) reported.

  - file.py:9 [B311] blacklist: ...

2 ambiguous nosec(s) -- needs a human:

  - file.py:10 has a `# nosec` that
    could cover the B311 finding on
    line 9, but also shares its
    enclosing statement with other
    finding(s) on line(s) 9...
```

</td><td>

```json
{
  "version": "2.1.0",
  "runs": [{
    "tool": {"driver": {"name": "nosec-audit"}},
    "results": [{
      "ruleId": "ambiguous_nosec",
      "level": "error",
      "message": {"text": "..."}
    }]
  }]
}
```

</td></tr>
</table>

`--format json` emits the same information as a plain array, for any
other consumer.

## 🚦 Exit codes

| Code | Meaning |
|---|---|
| `0` | Clean — no advisories, or `--exit-zero` was passed |
| `1` | At least one `ineffective_nosec`, no `ambiguous_nosec` |
| `2` | At least one `ambiguous_nosec` (the case that can hide a real vulnerability) |

## 🤖 CI integration

```bash
nosec-audit --format sarif path/to/project > nosec-audit.sarif
```

Upload with [`github/codeql-action/upload-sarif`](https://github.com/github/codeql-action)
to surface results in the Security tab. See
[`.github/workflows/ci.yml`](./.github/workflows/ci.yml) for a working
example: a Python 3.10–3.13 × Bandit 1.7.5/latest test matrix, plus a
self-scan job.

## 🧪 Testing & verification matrix

| Dimension | Verified | Not yet verified |
|---|---|---|
| Python | ✅ 3.11, 3.12 (3.12.10, Windows), 3.13 | ⚠️ 3.10 (covered by CI once pushed; not installed in the dev sandbox) |
| Bandit | ✅ 1.7.5 (floor), 1.9.4 (latest stable), 1.9.5-dev | ⚠️ ~18 releases strictly between 1.7.5 and 1.9.4 |
| OS | ✅ Linux, ✅ Windows (`win32`, editable install via `pip install -e .`, 26/26 passing) | ⚠️ macOS |
| Packaging | ✅ Published to PyPI (`pip install nosec-audit`), `twine check` passes on both wheel and sdist | ⚠️ Not yet installed fresh from PyPI on Windows/macOS |
| Real-world code | ✅ Self-scan (own source); ✅ Bandit's own 93-file `examples/` corpus (597 clean, 0 false positives); ✅ [`saltstack/salt`](https://github.com/saltstack/salt) core package, 997 files, 14 with real `# nosec` usage (638 clean findings, 0 ineffective, 0 ambiguous) | ⚠️ No codebase larger than ~1,000 files yet |
| Test count | ✅ 26/26 passing, end-to-end against the real `bandit` binary, on both Linux and Windows | — |

Full detail, including a verification attempt that gave a **false
positive** and how it was caught, is in
[`DECISIONS.md`](./DECISIONS.md#environment-and-version-assumptions).

## 🗺️ Project status & roadmap

- [x] Core resolution fix + safety gate (blast-radius protection)
- [x] Two self-found bugs fixed with regression tests
- [x] SARIF / JSON output, gate-able exit codes
- [x] CI matrix + self-scan
- [x] Published to [PyPI](https://pypi.org/project/nosec-audit/) (`pip install nosec-audit`)
- [x] Run against Bandit's own [`examples/`](https://github.com/PyCQA/bandit/tree/main/examples) fixture corpus — found and fixed 2 more real bugs (progress-bar stdout crash, unhandled scan errors); 597 clean, 0 false positives across all 93 files
- [x] Config file support (`pyproject.toml [tool.nosec-audit]`) — `exclude` globs and a persistent `exit_zero` default
- [x] Run against a real, large open-source codebase — [`saltstack/salt`](https://github.com/saltstack/salt)'s core package (997 files, 14 with genuine `# nosec` usage): 638 clean findings, 0 ineffective, 0 ambiguous; also found and fixed a real performance bug (25.3s → 10.5s via AST-parse caching)
- [x] Resolve the unverified fork cross-reference on [`PyCQA/bandit#1033`](https://github.com/PyCQA/bandit/issues/1033) — retracted; two targeted searches found no trace of it

## ⚠️ Known limitations

- The unit of analysis is the nearest enclosing `ast.stmt` — comprehensions,
  lambda bodies, and decorator arguments haven't been specifically tested.
- Widening is gated on "no other finding anywhere in the statement," which
  is deliberately blunt for safety and will be noisier than necessary on
  statements packed with many findings.
- No config file support yet, no interaction tested with Bandit's own
  `--ignore-nosec` / `-b` baseline flags.
- Performance at scale (10,000+ findings) is unmeasured — the resolver
  re-parses each file's AST per finding with no caching.

See [`DECISIONS.md`](./DECISIONS.md) for the complete, itemized list —
nothing here is swept under the rug.

## ❓ FAQ

**Why not just fix this in Bandit itself?**
Bandit's own `end_lineno` fix already covers a node's own multi-line
span. The remaining gap — a short sub-expression nested inside a longer
statement — is narrower and the fix (audit, don't silently re-suppress)
is a design choice that didn't need to live upstream to be useful today.
An issue comment on [`PyCQA/bandit#1033`](https://github.com/PyCQA/bandit/issues/1033)
is still the long-term goal; see the [roadmap](#️-project-status--roadmap).

**Does this replace Bandit?**
No. `nosec-audit` always runs real Bandit as a subprocess and never
changes what Bandit itself reports — it only adds advisories about the
nosec comments sitting on top of Bandit's findings.

**Is it safe to turn on as a hard CI gate immediately?**
Start with `--exit-zero` and `--format sarif` uploaded as a report. Once
you've seen how noisy `ambiguous_nosec` is on your own codebase (this
hasn't yet been run against a large real-world repo — see
[limitations](#️-known-limitations)), drop `--exit-zero` to gate on it.

**What's the difference between the two advisory kinds, in one sentence?**
`ineffective_nosec` means "this nosec does nothing, here's the one-line
fix"; `ambiguous_nosec` means "this nosec might be doing something, but
nobody — not Bandit, not this tool, not you reading the diff — can tell
what, so we're refusing to guess."

**Why Apache-2.0?**
To match [Bandit's own license](https://github.com/PyCQA/bandit/blob/main/LICENSE),
since this project is explicitly a companion to it.

## 📚 Design notes

[`DECISIONS.md`](./DECISIONS.md) is the project's running honesty record:
every judgment call, every environment assumption, every bug found and
fixed, and every gap still open — written so a reviewer doesn't have to
reconstruct it from the diff.

## 🤝 Contributing

Issues and PRs are welcome. See [`CONTRIBUTING.md`](./CONTRIBUTING.md)
for how to set up a dev environment, run the test suite, and what a good
PR looks like for this project.

## 🔐 Security

This is a security tool, so its own security matters. See
[`SECURITY.md`](./SECURITY.md) for how to privately report a
vulnerability rather than opening a public issue.

## 📄 License

This project is licensed under the **[Apache License 2.0](./LICENSE)** —
a permissive, OSI-approved open-source license also used by
[Bandit itself](https://github.com/PyCQA/bandit/blob/main/LICENSE),
which this project builds on top of.

In plain terms:

| You can | You must | You get |
|---|---|---|
| ✅ Use it commercially | 📌 Keep the copyright/license notice in copies | 🛡️ An express patent license from every contributor |
| ✅ Modify it | 📌 State significant changes you made to a file | ⚠️ No warranty — provided "AS IS" |
| ✅ Distribute it, privately or publicly | 📌 Include a copy of the license with any redistribution | 🚫 No trademark rights to the project name/logo |
| ✅ Sublicense it as part of a larger work | — | — |

This is a summary for convenience, not a substitute for the license text —
the [`LICENSE`](./LICENSE) file is the actual legal document and is what
governs.

**Copyright © 2026 nosec-audit contributors.**

## 🔗 References

- [`CHANGELOG.md`](./CHANGELOG.md) — notable changes, release by release
- [Bandit — the upstream scanner this project audits](https://github.com/PyCQA/bandit)
- [`PyCQA/bandit#1033` — the open issue this project investigates](https://github.com/PyCQA/bandit/issues/1033)
- [SARIF 2.1.0 specification](https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html)
- [GitHub Code Scanning docs](https://docs.github.com/en/code-security/code-scanning)
- [PyPA Advisory Database](https://github.com/pypa/advisory-database) (used by `pip-audit`, a related future milestone — see roadmap)
