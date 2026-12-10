import unittest
from decimal import Decimal

from faturas_ia.model import Invoice, money
from tests.helpers import good


class MoneyParsing(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(money("1.234,56"), Decimal("1234.56"))
        self.assertEqual(money("1,234.56"), Decimal("1234.56"))
        self.assertEqual(money("12,5 €"), Decimal("12.5"))
        self.assertEqual(money(37.09), Decimal("37.09"))
        self.assertEqual(money("23%"), Decimal("23"))

    def test_rejects(self):
        self.assertIsNone(money("abc"))
        self.assertIsNone(money(True))
        self.assertIsNone(money(None))


class FromDict(unittest.TestCase):
    def test_good_invoice(self):
        invoice, problems = Invoice.from_dict(good(supplier_nif="PT 123 456 789"))
        self.assertEqual(problems, [])
        self.assertEqual(invoice.supplier_nif, "123456789")
        self.assertEqual(invoice.lines[1].line_total, Decimal("24.9"))

    def test_bad_values_are_reported_not_guessed(self):
        invoice, problems = Invoice.from_dict(good(total="cento e dez"))
        self.assertIsNone(invoice.total)
        self.assertTrue(any("total" in p for p in problems))

    def test_not_an_object(self):
        _, problems = Invoice.from_dict(["nope"])
        self.assertTrue(problems)


if __name__ == "__main__":
    unittest.main()
