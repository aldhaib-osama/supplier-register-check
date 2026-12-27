# supplier-register-check

An offline check of a supplier register for the entries that need attention.

Most third-party registers are a list of companies with a review date column that
nobody updates. The risk sits in the entries that have gone stale: a supplier with
admin access and no review, a contract that ended last quarter with the account
still active, a review that is three years old because the owner left.

Educational prototype by Dahoba. Initial code is AI-assisted. It reads a JSON
export and has not been run against a real supplier register.

## What it reports

| Check | Severity | Meaning |
| --- | --- | --- |
| `high-access-without-review` | critical | Holds admin/write/api/production access and has never been reviewed |
| `never-reviewed` | high | No security review date recorded |
| `review-overdue` | high for critical suppliers, medium otherwise | Last review older than the interval |
| `contract-expired` | high | Contract end date has passed but the supplier is still listed |
| `contract-expiring` | medium | Contract ends inside the warning window |
| `review-dated-in-future` | medium | Review date is after the review date being used |
| `missing-contract-end` | low | No contract end date |
| `missing-data-categories` | low | No data categories recorded |
| `duplicate-supplier` | low | Same supplier appears twice |

High access means `admin`, `administrator`, `write`, `api`, `production` or
`root`. Critical suppliers are `critical`, `high`, `tier1`, `tier-1` or `tier 1`.

## Input format

```json
{
  "suppliers": [
    {"name": "cloud-support-partner", "criticality": "critical", "access_level": "admin",
     "last_review": "2026-09-10", "contract_end": "2027-09-30",
     "data_categories": ["customer", "logs"], "review_interval_days": 180}
  ]
}
```

`sample-suppliers.json` has five suppliers: one healthy, one with a review nearly
two years old and a contract ending in days, one never reviewed, one with a
contract expiring soon and no data categories, and one whose contract has already
ended but is still in the register.

## Usage

```
python3 supplier_register_check.py sample-suppliers.json --as-of 2026-12-27
```

Output on the sample file:

```
supplier-register-check: 5 supplier(s), 7 finding(s), as of 2026-12-27
  critical 0 | high 3 | medium 3 | low 1

HIGH     marketing-agency     never-reviewed     no security review date recorded
HIGH     old-backup-vendor    contract-expired   contract ended 2026-10-01 and the supplier is still in the register
HIGH     payroll-provider     review-overdue     last review 2025-02-01, 694 days ago, interval 365
```

Options:

```
--as-of YYYY-MM-DD           review date (default: today)
--review-days N              default review interval (default: 365)
--contract-warning-days N    warn this many days before contract end (default: 60)
--json                       findings as JSON
--fail-on {low,medium,high,critical,never}
                             exit 1 when a finding at or above this severity exists
                             (default: high)
```

Exit codes: `0` clean or below the threshold, `1` findings at or above the
threshold, `2` the input or the date could not be read.

## Where it fits

Run it monthly against the register export and give each finding to the supplier
owner. The two checks that earn their place are the access-without-review one and
the expired-contract one, because both describe access that still exists after
the reason for it has gone.

`[TO FILL: where the register lives and who owns the supplier relationships]`

## Limits

- It checks the register, not reality. A supplier can hold access that the
  register does not list.
- It does not read contracts, so it cannot tell a renewal from an expiry.
- Criticality and access level are whatever the register says. If those columns
  are wrong, the priorities are wrong.
- A clean report means the dates are current, not that the suppliers are safe.

## Tests

```
python3 -m unittest -v test_supplier_register_check
```

CI runs the tests and the sample check on every push
(`.github/workflows/tests.yml`). `[VERIFY: test count and local run result]`
`[VERIFY: CI run status]`

## Related

- `control-evidence-map` tracks evidence per control, including third-party ones.
- `backup-coverage-check` looks at coverage gaps rather than suppliers.
- `mfa-coverage-check` covers identity risk inside the organisation.
