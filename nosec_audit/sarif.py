"""
SARIF 2.1.0 output for nosec-audit's own findings.

This is deliberately narrow: it does not re-emit Bandit's findings (Bandit
already has its own SARIF support upstream in newer releases, or runs fine
in CI without it). It emits exactly the thing nosec-audit adds that nothing
else produces -- advisories about nosec suppression hygiene -- as SARIF
results, so they land in the same place a security team already looks:
GitHub's Code Scanning / Security tab, or any other SARIF viewer.

Kept dependency-free (no sarif-om / jschema-to-python) since the schema
surface we need is small and stable; see the SARIF 2.1.0 spec, section 3.
"""

from __future__ import annotations

from nosec_audit.resolver import Advisory

SCHEMA_URI = (
    "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/Schemata/"
    "sarif-schema-2.1.0.json"
)

_RULES = {
    "ineffective_nosec": {
        "id": "ineffective_nosec",
        "name": "IneffectiveNosec",
        "shortDescription": {
            "text": "A `# nosec` comment is present but will never "
            "suppress the finding it appears to target."
        },
        "fullDescription": {
            "text": "Bandit resolves `# nosec` only against the flagged "
            "node's own line span. A nosec on an enclosing statement's "
            "line does not apply to a shorter, single-line sub-expression "
            "nested inside it -- the suppression silently does nothing."
        },
        "defaultConfiguration": {"level": "warning"},
        "helpUri": "https://github.com/PyCQA/bandit/issues/1033",
    },
    "ambiguous_nosec": {
        "id": "ambiguous_nosec",
        "name": "AmbiguousNosec",
        "shortDescription": {
            "text": "A `# nosec` comment could cover this finding or an "
            "unrelated sibling finding in the same statement -- which one "
            "is not determinable from the file."
        },
        "fullDescription": {
            "text": "Two independent findings share an enclosing statement "
            "and a single bare nosec. Treating the nosec as covering one "
            "of them risks silently hiding the other, un-reviewed finding."
        },
        "defaultConfiguration": {"level": "error"},
        "helpUri": "https://github.com/PyCQA/bandit/issues/1033",
    },
}


def _result(
    filename: str, result: dict, advisory: Advisory
) -> dict:
    other = (
        ", ".join(str(l) for l in sorted(advisory.conflicting_lines))
        if advisory.conflicting_lines
        else None
    )
    if advisory.kind == "ineffective_nosec":
        message = (
            f"nosec on line {advisory.nosec_lineno} will not suppress the "
            f"{result['test_id']} finding on line {advisory.own_lineno} "
            f"(different line span). Move or add the nosec directly on "
            f"line {advisory.own_lineno}."
        )
    else:
        message = (
            f"nosec on line {advisory.nosec_lineno} could cover the "
            f"{result['test_id']} finding on line {advisory.own_lineno}, "
            f"but also shares its enclosing statement with finding(s) on "
            f"line(s) {other}. Add a specific test id to the nosec, or "
            f"split the statement."
        )

    return {
        "ruleId": advisory.kind,
        "level": _RULES[advisory.kind]["defaultConfiguration"]["level"],
        "message": {"text": message},
        "locations": [
            {
                "physicalLocation": {
                    "artifactLocation": {"uri": filename},
                    "region": {"startLine": advisory.nosec_lineno},
                }
            }
        ],
        "relatedLocations": [
            {
                "physicalLocation": {
                    "artifactLocation": {"uri": filename},
                    "region": {"startLine": advisory.own_lineno},
                },
                "message": {"text": f"the {result['test_id']} finding"},
            }
        ],
    }


def to_sarif(audited: list[tuple[dict, Advisory | None]]) -> dict:
    """Build a SARIF 2.1.0 log with one run, containing one result per
    advisory (findings with no advisory produce no SARIF result -- this
    is a report about nosec hygiene, not a re-statement of Bandit's own
    findings).
    """
    results = [
        _result(result["filename"], result, advisory)
        for result, advisory in audited
        if advisory is not None
    ]

    return {
        "$schema": SCHEMA_URI,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "nosec-audit",
                        "informationUri": "https://github.com/PyCQA/bandit/issues/1033",
                        "rules": list(_RULES.values()),
                    }
                },
                "results": results,
            }
        ],
    }
