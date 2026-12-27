import datetime
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

import supplier_register_check as src

TODAY = datetime.date(2026, 12, 27)


def supplier(name="acme", criticality="medium", access="read", review="2026-06-01",
             contract="2027-06-01", data=None, interval=None):
    item = {
        "name": name,
        "criticality": criticality,
        "access_level": access,
        "last_review": review,
        "contract_end": contract,
        "data_categories": ["customer"] if data is None else data,
    }
    if interval is not None:
        item["review_interval_days"] = interval
    return item


def checks(findings):
    return sorted(f["check"] for f in findings)


class Reviews(unittest.TestCase):
    def test_clean_supplier(self):
        self.assertEqual(src.check([supplier()], TODAY), [])

    def test_never_reviewed(self):
        findings = src.check([supplier(review=None)], TODAY)
        self.assertEqual(checks(findings), ["never-reviewed"])
        self.assertEqual(findings[0]["severity"], "high")

    def test_overdue_review_is_medium_for_medium_criticality(self):
        findings = src.check([supplier(review="2025-01-01")], TODAY)
        self.assertEqual(checks(findings), ["review-overdue"])
        self.assertEqual(findings[0]["severity"], "medium")

    def test_overdue_review_is_high_for_critical(self):
        findings = src.check([supplier(criticality="critical", review="2025-01-01")], TODAY)
        self.assertEqual(findings[0]["severity"], "high")

    def test_custom_interval(self):
        findings = src.check([supplier(review="2026-11-01", interval=30)], TODAY)
        self.assertEqual(checks(findings), ["review-overdue"])

    def test_default_interval_argument(self):
        findings = src.check([supplier(review="2026-11-01")], TODAY, default_review_days=30)
        self.assertEqual(checks(findings), ["review-overdue"])

    def test_zero_interval_falls_back(self):
        findings = src.check([supplier(review="2026-11-01", interval=0)], TODAY)
        self.assertEqual(findings, [])

    def test_future_review_date(self):
        findings = src.check([supplier(review="2027-01-01")], TODAY)
        self.assertEqual(checks(findings), ["review-dated-in-future"])


class Contracts(unittest.TestCase):
    def test_expired_contract(self):
        findings = src.check([supplier(contract="2026-12-01")], TODAY)
        self.assertEqual(checks(findings), ["contract-expired"])
        self.assertEqual(findings[0]["severity"], "high")

    def test_contract_expiring_soon(self):
        findings = src.check([supplier(contract="2027-01-15")], TODAY)
        self.assertEqual(checks(findings), ["contract-expiring"])

    def test_contract_warning_window_argument(self):
        findings = src.check([supplier(contract="2027-01-15")], TODAY, contract_warning_days=5)
        self.assertEqual(findings, [])

    def test_missing_contract_end(self):
        findings = src.check([supplier(contract=None)], TODAY)
        self.assertEqual(checks(findings), ["missing-contract-end"])


class AccessAndData(unittest.TestCase):
    def test_high_access_without_review_is_critical(self):
        findings = src.check([supplier(access="admin", review=None)], TODAY)
        self.assertEqual(checks(findings), ["high-access-without-review", "never-reviewed"])
        self.assertEqual(findings[0]["severity"], "critical")

    def test_high_access_with_review_is_fine(self):
        self.assertEqual(src.check([supplier(access="write")], TODAY), [])

    def test_missing_data_categories(self):
        findings = src.check([supplier(data=[])], TODAY)
        self.assertEqual(checks(findings), ["missing-data-categories"])

    def test_string_data_category(self):
        self.assertEqual(src.check([supplier(data="customer")], TODAY), [])

    def test_blank_data_category_is_missing(self):
        findings = src.check([supplier(data=["  "])], TODAY)
        self.assertEqual(checks(findings), ["missing-data-categories"])


class Ordering(unittest.TestCase):
    def test_duplicate_supplier(self):
        findings = src.check([supplier(), supplier()], TODAY)
        self.assertEqual(checks(findings), ["duplicate-supplier"])

    def test_critical_first(self):
        findings = src.check([supplier(name="a", review="2025-01-01"), supplier(name="b", access="admin", review=None)], TODAY)
        self.assertEqual(findings[0]["severity"], "critical")

    def test_summary_counts(self):
        findings = src.check([supplier(review=None)], TODAY)
        self.assertEqual(src.summarize(findings)["high"], 1)


class Loading(unittest.TestCase):
    def write(self, payload):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        handle.write(json.dumps(payload))
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_loads(self):
        path = self.write({"suppliers": []})
        self.assertEqual(src.load_input(path), [])

    def test_missing_key(self):
        path = self.write({"vendors": []})
        with self.assertRaises(ValueError):
            src.load_input(path)

    def test_non_object(self):
        path = self.write([1])
        with self.assertRaises(ValueError):
            src.load_input(path)


class CommandLine(unittest.TestCase):
    def setUp(self):
        payload = {"suppliers": [supplier(), supplier(name="beta", review=None)]}
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        handle.write(json.dumps(payload))
        handle.close()
        self.path = handle.name
        self.addCleanup(os.unlink, self.path)

    def test_exit_one_on_never_reviewed(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(src.main([self.path, "--as-of", "2026-12-27"]), 1)

    def test_fail_on_never(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(src.main([self.path, "--as-of", "2026-12-27", "--fail-on", "never"]), 0)

    def test_json_output(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            src.main([self.path, "--as-of", "2026-12-27", "--json", "--fail-on", "never"])
        payload = json.loads(buffer.getvalue())
        self.assertEqual(payload["suppliers"], 2)
        self.assertEqual(payload["findings"][0]["check"], "never-reviewed")

    def test_bad_date_exits_two(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(src.main([self.path, "--as-of", "27-12-2026"]), 2)

    def test_missing_file_exits_two(self):
        self.assertEqual(src.main(["/nonexistent/suppliers.json"]), 2)


if __name__ == "__main__":
    unittest.main()
