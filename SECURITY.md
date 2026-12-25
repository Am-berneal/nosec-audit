<p align="center">
  <img src="https://raw.githubusercontent.com/Am-berneal/nosec-audit/main/assets/security-shield.png" alt="Security" width="140">
</p>

<h1 align="center">Security Policy</h1>

<p align="center">
  <a href="#-reporting-a-vulnerability"><img src="https://img.shields.io/badge/responsible%20disclosure-welcome-F59E0B?style=flat-square" alt="Responsible disclosure welcome"></a>
  <a href="#-supported-versions"><img src="https://img.shields.io/badge/supported-0.1.x-16A34A?style=flat-square" alt="Supported: 0.1.x"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-2563EB?style=flat-square" alt="License: Apache-2.0"></a>
</p>

`nosec-audit` is a **security-adjacent tool** — it audits suppression
comments in a security scanner's output, and teams may wire its exit
code into a CI gate. We take its own security at least as seriously as
the findings it reports on.

## Table of contents

- [📦 Supported versions](#-supported-versions)
- [🚨 Reporting a vulnerability](#-reporting-a-vulnerability)
- [⏱️ What happens after you report](#️-what-happens-after-you-report)
- [🎯 Scope](#-scope)
- [🛡️ Security-relevant design choices](#️-security-relevant-design-choices)
- [⚠️ Responsible-use notes](#️-responsible-use-notes)
- [🏆 Acknowledgments](#-acknowledgments)
- [📬 Contact](#-contact)

---

## 📦 Supported versions

| Version | Supported | Notes |
|---|---|---|
| 0.1.x (current) | ✅ | Pre-1.0 — the only line being actively developed |
| < 0.1.0 | ❌ | Never publicly released |

This project is pre-1.0, so there's no separate long-term-support
branch yet. **Always report against the latest released version** —
check with `pip show nosec-audit`.

## 🚨 Reporting a vulnerability

> ⚠️ **Please do not open a public GitHub issue for a security
> vulnerability.** Public issues are for everything else — see
> [`CONTRIBUTING.md`](./CONTRIBUTING.md) for those.

**Steps to report privately:**

1. 🔒 Open a [draft security advisory](https://github.com/Am-berneal/nosec-audit/security/advisories/new)
   on this repository (GitHub's private reporting flow — only
   maintainers see it until you both agree to publish).
2. ✉️ If that's unavailable to you, contact the maintainer directly
   through their GitHub profile ([@Am-berneal](https://github.com/Am-berneal)).
3. 📝 Include, where you can:
   - A clear description of the issue and its **potential impact**.
   - **Steps to reproduce** — ideally a minimal fixture file; see
     [`fixtures/`](./fixtures) for the format this project already uses
     for reproduction cases.
   - The exact **`nosec-audit`, Bandit, and Python versions** involved.
     (`nosec-audit` doesn't have a `--version` flag yet — note that gap
     in your report if it's relevant.)
   - Whether you'd like to be credited, and how, if the report is
     accepted.

We'll acknowledge every report and keep you updated as it's triaged.

## ⏱️ What happens after you report

| Stage | Target timeframe |
|---|---|
| 🟢 Acknowledgment | Within a few days |
| 🔍 Triage & severity assessment | Within ~1–2 weeks |
| 🛠️ Fix developed & verified | Varies by severity — see note below |
| 📢 Coordinated disclosure | After a fix is released, or by mutual agreement |

This is a small, pre-1.0 project maintained outside of working hours —
these are targets, not contractual SLAs. A report that falls into the
**highest-severity class below** (silent false-negative suppression)
will be prioritized ahead of anything else in the project's backlog,
consistent with how [`DECISIONS.md`](./DECISIONS.md) treats that failure
mode as the project's core reason to exist.

## 🎯 Scope

**✅ In scope:**

- 🔴 **Silent false-negative suppression** — any input that causes
  `nosec-audit` to report `ineffective_nosec` or clean when it should
  report `ambiguous_nosec`, or that causes `--apply-fix` to drop a
  finding it shouldn't. This is the highest-severity class of bug for
  this project: it's exactly the failure mode the tool exists to catch,
  so a bug here is worse than useless — it's actively misleading.
- 💥 **Crashes or hangs** on untrusted/adversarial Python source passed
  as a scan target (e.g. a crafted file causing a `resolver.py` infinite
  loop or unbounded memory use).
- 📦 **Supply-chain concerns** in the packaging or release process
  itself (e.g. a compromised build step, a typosquatted dependency).

**🚫 Out of scope:**

- Vulnerabilities in **Bandit itself** — report those to
  [`PyCQA/bandit`](https://github.com/PyCQA/bandit/security) directly;
  `nosec-audit` never modifies Bandit's code or detection logic.
- **Findings `nosec-audit` correctly reports** — if Bandit missed
  something and `nosec-audit` faithfully passed that through unchanged,
  that's Bandit's detection gap, not this tool's bug.
- Issues that require `--apply-fix` to already be misused against
  advice in the README (see [Responsible-use notes](#️-responsible-use-notes)).

## 🛡️ Security-relevant design choices

A few properties of the design are directly relevant to assessing risk
here, documented in full in [`DECISIONS.md`](./DECISIONS.md):

- 🧩 **No code execution.** `nosec-audit` only *parses* the AST of
  scanned files (`ast.parse`) — it never executes, imports, or evals
  any part of the target codebase.
- 🌐 **No network access and no credentials.** The only subprocess it
  shells out to is a locally installed `bandit` binary; it reads local
  files and nothing else.
- 🙈 **`ambiguous_nosec` is never silently resolved**, by design, even
  under `--apply-fix` — when the tool genuinely cannot tell which
  finding a nosec covers, it always surfaces that to a human rather
  than guessing in either direction.

## ⚠️ Responsible-use notes

These aren't vulnerabilities in the tool, but they affect how safely
you use it:

- 🚫 Don't run `--apply-fix` unreviewed in CI without first running in
  default audit mode and reading the `ambiguous_nosec` output on your
  codebase — see the [FAQ](./README.md#-faq) on rolling this out gradually.
- 🧪 This hasn't yet been run against a large, real-world codebase (see
  [`DECISIONS.md`](./DECISIONS.md)) — treat early results on unfamiliar
  code with appropriate caution, the same way you would a new linter.
- 📌 Pin your `nosec-audit` and `bandit` versions in CI until both have
  stable releases you trust, given the version-matrix gaps noted in
  [`DECISIONS.md`](./DECISIONS.md#-environment-and-version-assumptions).

## 🏆 Acknowledgments

No vulnerabilities have been reported yet. Reporters who request credit
will be listed here and in the relevant [`CHANGELOG.md`](./CHANGELOG.md)
entry.

## 📬 Contact

- Private vulnerability reports: [GitHub security advisories](https://github.com/Am-berneal/nosec-audit/security/advisories/new)
- Everything else (bugs, questions, feature requests): [open an issue](https://github.com/Am-berneal/nosec-audit/issues) or see [`CONTRIBUTING.md`](./CONTRIBUTING.md)
