# Security Policy

`nosec-audit` is a security-adjacent tool — it audits suppression
comments in a security scanner's output. We take its own security
seriously.

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x (current) | ✅ |

This project is pre-1.0; there is no long-term support branch yet. The
latest released version is always the one to report against.

## Reporting a vulnerability

**Please do not open a public GitHub issue for a security vulnerability.**

Instead, use GitHub's private vulnerability reporting:
[open a draft security advisory](https://github.com/Am-berneal/nosec-audit/security/advisories/new)
on this repository. If that's unavailable, contact the maintainer
directly through their GitHub profile.

Please include:

- A description of the issue and its potential impact.
- Steps to reproduce (a minimal fixture file, if applicable — this
  project's own [`fixtures/`](./fixtures) directory shows the expected
  format for a reproduction case).
- The `nosec-audit`, Bandit, and Python versions involved
  (`nosec-audit` has no `--version` flag yet — note this as a gap if it
  affects your report).

We'll acknowledge reports within a reasonable time and credit reporters
in the fix's release notes unless anonymity is requested.

## Scope

In scope:

- Any input that causes `nosec-audit` to silently suppress a finding it
  shouldn't (a false negative in `is_suppressed`/`filter_results`) —
  this is the highest-severity class of bug for this project, since it
  is exactly the failure mode the tool exists to prevent.
- Any crash or hang on untrusted/adversarial Python source passed as a
  scan target.
- Supply-chain concerns in the packaging/release process itself.

Out of scope:

- Vulnerabilities in Bandit itself — please report those to
  [`PyCQA/bandit`](https://github.com/PyCQA/bandit/security) directly.
- Findings that `nosec-audit` correctly reports (i.e. Bandit's own
  detection gaps, not this tool's).
