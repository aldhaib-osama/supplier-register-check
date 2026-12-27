#!/usr/bin/env python3
"""Check a supplier register for missing reviews, expiring contracts and stale access.

Input is a JSON file with a list of suppliers. Each one carries its criticality,
the access it holds, when it was last security-reviewed, when its contract ends,
and what data it touches. The tool reports the entries that need attention,
offline and without a procurement integration.

Standard library only. Educational prototype, not a third-party risk platform.
"""

import argparse
import datetime
import json
import sys

SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
DEFAULT_REVIEW_DAYS = 365
DEFAULT_CONTRACT_WARNING_DAYS = 60
HIGH_ACCESS = {"admin", "administrator", "write", "api", "production", "root"}
CRITICALITY_HIGH = {"critical", "high", "tier1", "tier-1", "tier 1"}


def parse_date(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def load_input(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("input must be a JSON object")
    suppliers = data.get("suppliers")
    if not isinstance(suppliers, list):
        raise ValueError("input needs a 'suppliers' list")
    return suppliers


def normalise(value):
    return str(value or "").strip().lower()


def check(suppliers, as_of, default_review_days=DEFAULT_REVIEW_DAYS,
          contract_warning_days=DEFAULT_CONTRACT_WARNING_DAYS):
    findings = []
    seen = set()
    for index, supplier in enumerate(suppliers):
        if not isinstance(supplier, dict):
            continue
        name = str(supplier.get("name") or "supplier-%d" % (index + 1))
        if name in seen:
            findings.append(
                {
                    "check": "duplicate-supplier",
                    "severity": "low",
                    "supplier": name,
                    "detail": "the same supplier appears more than once in the register",
                }
            )
        seen.add(name)

        criticality = normalise(supplier.get("criticality"))
        is_critical = criticality in CRITICALITY_HIGH
        access = normalise(supplier.get("access_level"))
        has_high_access = access in HIGH_ACCESS

        review = parse_date(supplier.get("last_review"))
        interval = supplier.get("review_interval_days", default_review_days)
        if not isinstance(interval, int) or interval <= 0:
            interval = default_review_days

        if review is None:
            findings.append(
                {
                    "check": "never-reviewed",
                    "severity": "high",
                    "supplier": name,
                    "detail": "no security review date recorded",
                }
            )
        else:
            age = (as_of - review).days
            if age < 0:
                findings.append(
                    {
                        "check": "review-dated-in-future",
                        "severity": "medium",
                        "supplier": name,
                        "detail": "last review date %s is after the review date %s" % (review, as_of),
                    }
                )
            elif age > interval:
                findings.append(
                    {
                        "check": "review-overdue",
                        "severity": "high" if is_critical else "medium",
                        "supplier": name,
                        "detail": "last review %s, %d days ago, interval %d" % (review, age, interval),
                    }
                )

        contract_end = parse_date(supplier.get("contract_end"))
        if contract_end is None:
            findings.append(
                {
                    "check": "missing-contract-end",
                    "severity": "low",
                    "supplier": name,
                    "detail": "no contract end date, so renewal and exit dates are unknown",
                }
            )
        else:
            days_left = (contract_end - as_of).days
            if days_left < 0:
                findings.append(
                    {
                        "check": "contract-expired",
                        "severity": "high",
                        "supplier": name,
                        "detail": "contract ended %s and the supplier is still in the register" % contract_end,
                    }
                )
            elif days_left <= contract_warning_days:
                findings.append(
                    {
                        "check": "contract-expiring",
                        "severity": "medium",
                        "supplier": name,
                        "detail": "contract ends in %d days (%s)" % (days_left, contract_end),
                    }
                )

        if has_high_access and review is None:
            findings.append(
                {
                    "check": "high-access-without-review",
                    "severity": "critical",
                    "supplier": name,
                    "detail": "holds %s access and has never been security-reviewed" % access,
                }
            )

        data_categories = supplier.get("data_categories") or []
        if isinstance(data_categories, str):
            data_categories = [data_categories]
        if not [d for d in data_categories if str(d).strip()]:
            findings.append(
                {
                    "check": "missing-data-categories",
                    "severity": "low",
                    "supplier": name,
                    "detail": "no data categories recorded, so the data protection impact is unknown",
                }
            )

    findings.sort(key=lambda f: (-SEVERITY_ORDER[f["severity"]], f["supplier"], f["check"]))
    return findings


def summarize(findings):
    counts = {name: 0 for name in ("critical", "high", "medium", "low")}
    for finding in findings:
        counts[finding["severity"]] += 1
    return counts


def render_text(suppliers, findings, as_of):
    counts = summarize(findings)
    lines = ["supplier-register-check: %d supplier(s), %d finding(s), as of %s" % (len(suppliers), len(findings), as_of)]
    lines.append(
        "  critical %d | high %d | medium %d | low %d"
        % (counts["critical"], counts["high"], counts["medium"], counts["low"])
    )
    if findings:
        lines.append("")
        for finding in findings:
            lines.append(
                "%-8s %-28s %-32s %s"
                % (finding["severity"].upper(), finding["supplier"], finding["check"], finding["detail"])
            )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check a supplier register for overdue reviews, expiring contracts and stale access."
    )
    parser.add_argument("path", help="JSON file with a suppliers list")
    parser.add_argument("--as-of", default=None, help="review date, YYYY-MM-DD (default: today)")
    parser.add_argument(
        "--review-days",
        type=int,
        default=DEFAULT_REVIEW_DAYS,
        help="default review interval in days (default: 365)",
    )
    parser.add_argument(
        "--contract-warning-days",
        type=int,
        default=DEFAULT_CONTRACT_WARNING_DAYS,
        help="days before contract end to warn (default: 60)",
    )
    parser.add_argument("--json", action="store_true", help="print findings as JSON")
    parser.add_argument(
        "--fail-on",
        default="high",
        choices=["low", "medium", "high", "critical", "never"],
        help="exit 1 when a finding at or above this severity exists (default: high)",
    )
    args = parser.parse_args(argv)

    if args.as_of:
        as_of = parse_date(args.as_of)
        if as_of is None:
            print("error: --as-of must be YYYY-MM-DD", file=sys.stderr)
            return 2
    else:
        as_of = datetime.date.today()

    try:
        suppliers = load_input(args.path)
    except (OSError, ValueError) as error:
        print("error: %s" % error, file=sys.stderr)
        return 2

    findings = check(suppliers, as_of, args.review_days, args.contract_warning_days)
    if args.json:
        print(
            json.dumps(
                {
                    "suppliers": len(suppliers),
                    "as_of": as_of.isoformat(),
                    "findings": findings,
                    "summary": summarize(findings),
                },
                indent=2,
            )
        )
    else:
        print(render_text(suppliers, findings, as_of))

    if args.fail_on == "never":
        return 0
    threshold = SEVERITY_ORDER[args.fail_on]
    if any(SEVERITY_ORDER[f["severity"]] >= threshold for f in findings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
