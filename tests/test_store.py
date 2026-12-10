"""The core promise: nothing reaches the ledger without a person approving it."""
import unittest

from faturas_ia.model import Invoice
from faturas_ia.store import ApprovalRefused, Store
from tests.helpers import good


def queue(store, data):
    invoice, problems = Invoice.from_dict(data)
    return store.add_pending("invoice.pdf", data, problems, store.review_issues(invoice), "pdftotext", "test")


class Approval(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")

    def test_extraction_alone_saves_nothing(self):
        queue(self.store, good())
        self.assertEqual(self.store.ledger(), [])
        self.assertEqual(len(self.store.pending()), 1)

    def test_approve_saves_and_audits(self):
        pid = queue(self.store, good())
        self.store.approve(pid, "Ana Revisora")
        ledger = self.store.ledger()
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger[0]["approved_by"], "Ana Revisora")
        self.assertEqual(self.store.pending(), [])
        self.assertEqual([a["action"] for a in self.store.audit_log()], ["extracted", "approved"])

    def test_reviewer_name_required(self):
        pid = queue(self.store, good())
        with self.assertRaises(ApprovalRefused):
            self.store.approve(pid, "  ")
        self.assertEqual(self.store.ledger(), [])

    def test_errors_need_acknowledgement(self):
        pid = queue(self.store, good(total=99))
        with self.assertRaises(ApprovalRefused):
            self.store.approve(pid, "Ana")
        self.store.approve(pid, "Ana", acknowledge_errors=True)
        self.assertEqual(len(self.store.ledger()), 1)

    def test_correction_fixes_errors_and_is_recorded(self):
        pid = queue(self.store, good(total=99))
        self.store.approve(pid, "Ana", reviewed=good())
        row = self.store.ledger()[0]
        self.assertEqual(row["total"], "37.09")
        self.assertIn("total", row["fields_corrected_json"])

    def test_unparseable_correction_refused(self):
        pid = queue(self.store, good())
        with self.assertRaises(ApprovalRefused):
            self.store.approve(pid, "Ana", reviewed=good(total="abc"), acknowledge_errors=True)

    def test_duplicate_is_flagged_and_refused(self):
        self.store.approve(queue(self.store, good()), "Ana")
        pid = queue(self.store, good())
        codes = [i["code"] for i in self.store.get_pending(pid)["issues"]]
        self.assertIn("duplicate", codes)
        with self.assertRaises(ApprovalRefused):
            self.store.approve(pid, "Ana", acknowledge_errors=True)
        self.assertEqual(len(self.store.ledger()), 1)

    def test_reject_saves_nothing(self):
        pid = queue(self.store, good())
        self.store.reject(pid, "Ana", "not ours")
        self.assertEqual(self.store.ledger(), [])
        self.assertEqual(self.store.pending(), [])
        self.assertEqual(self.store.audit_log()[-1]["action"], "rejected")

    def test_cannot_approve_twice(self):
        pid = queue(self.store, good())
        self.store.approve(pid, "Ana")
        with self.assertRaises(ApprovalRefused):
            self.store.approve(pid, "Ana")


if __name__ == "__main__":
    unittest.main()
