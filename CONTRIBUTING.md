# Contributing to nosec-audit

Thanks for considering a contribution. This project is young and the bar
is simple: **every change should be verified, not just plausible.**

## Setting up

```bash
git clone https://github.com/Am-berneal/nosec-audit.git
cd nosec-audit
pip install -e . pytest
pytest tests/ -v
```

26 tests should pass. If any fail on a clean clone, that's a bug in the
project, not in your setup — please open an issue with your Python and
Bandit versions (`python --version`, `bandit --version`).

## Project layout

See the [Project structure](./README.md#️-project-structure) section of
the README. In short: [`resolver.py`](./nosec_audit/resolver.py) is pure
logic with no I/O, [`cli.py`](./nosec_audit/cli.py) is orchestration, and
[`sarif.py`](./nosec_audit/sarif.py) is output translation.

## What a good PR looks like here

This project's own [`DECISIONS.md`](./DECISIONS.md) sets the bar: every
bug fixed here so far was found by **constructing an adversarial
fixture and running real Bandit against it**, not by reasoning about the
code in the abstract. If you're fixing a bug:

1. Add a fixture under [`fixtures/`](./fixtures) that reproduces it
   against the *real* `bandit` binary (confirm with
   `bandit -f json fixtures/your_fixture.py` first).
2. Add a regression test in `tests/test_resolver.py` (unit-level) and/or
   `tests/test_cli.py` (end-to-end) that fails before your fix and
   passes after.
3. If the fix changes a documented assumption or closes a gap listed in
   [`DECISIONS.md`](./DECISIONS.md), update that file in the same PR —
   don't let it drift out of sync with reality.

If you're adding a feature, the same spirit applies: show it working
against a real, constructed example, not just unit tests on synthetic
inputs.

## Running the full version matrix locally

```bash
# Python versions (if installed locally)
for py in python3.10 python3.11 python3.12 python3.13; do
  $py -m venv /tmp/venv-$py && /tmp/venv-$py/bin/pip install -e . pytest
  /tmp/venv-$py/bin/pytest tests/ -q
done

# A specific Bandit version — note PATH must point at the right venv,
# since nosec-audit shells out to whatever `bandit` resolves to on PATH
python3 -m venv /tmp/venv-bandit175
/tmp/venv-bandit175/bin/pip install -e . pytest "bandit==1.7.5"
PATH=/tmp/venv-bandit175/bin:$PATH /tmp/venv-bandit175/bin/pytest tests/ -q
```

That `PATH` caveat isn't hypothetical — it caused a real false-positive
verification earlier in this project's history. See
[`DECISIONS.md`](./DECISIONS.md#-at-a-glance-bugs-found-and-fixed), bug #3.

## Code style

No formatter/linter config exists yet (contributions welcome). Match the
existing style: type hints on function signatures, docstrings that
explain *why* a check exists rather than only *what* it does, and small,
focused functions in `resolver.py` with no side effects.

## Reporting a security issue

Please don't open a public issue for a security vulnerability — see
[`SECURITY.md`](./SECURITY.md).
