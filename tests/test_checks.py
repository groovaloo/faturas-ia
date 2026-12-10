import unittest
from datetime import date

from faturas_ia.checks import check, has_errors, nif_valid, region_from_postcode
from faturas_ia.model import Invoice
from tests.helpers import good

TODAY = date(2026, 12, 10)


def codes(data):
    invoice, _ = Invoice.from_dict(data)
    return sorted({i.code for i in check(invoice, today=TODAY)})


class Nif(unittest.TestCase):
    def test_valid_and_invalid(self):
        self.assertTrue(nif_valid("123456789"))
        self.assertTrue(nif_valid("500000000"))
        self.assertFalse(nif_valid("123456780"))   # wrong check digit
        self.assertFalse(nif_valid("12345678"))    # too short
        self.assertFalse(nif_valid("400000000"))   # 4 alone is not a valid prefix
        self.assertFalse(nif_valid(None))


class Regions(unittest.TestCase):
    def test_postcodes(self):
        self.assertEqual(region_from_postcode("9000-064 Funchal"), "madeira")
        self.assertEqual(region_from_postcode("9500-150"), "azores")
        self.assertEqual(region_from_postcode("2400-118"), "mainland")
        self.assertEqual(region_from_postcode(None), "mainland")


class Checks(unittest.TestCase):
    def test_good_invoice_passes(self):
        self.assertEqual(codes(good()), [])

    def test_supplier_nif(self):
        self.assertIn("supplier_nif_invalid", codes(good(supplier_nif="123456780")))

    def test_line_math(self):
        data = good()
        data["lines"][0]["line_total"] = 9.70
        self.assertIn("line_math", codes(data))

    def test_vat_rate_mainland(self):
        data = good()
        data["lines"][0]["vat_rate"] = 21
        self.assertIn("vat_rate_invalid", codes(data))

    def test_madeira_rates(self):
        data = good(supplier_postcode="9000-064", vat_total=round(8.70 * 0.22, 2) + round(24.90 * 0.04, 2))
        data["lines"][0]["vat_rate"], data["lines"][1]["vat_rate"] = 22, 4
        data["total"] = round(33.60 + data["vat_total"], 2)
        self.assertEqual(codes(data), [])
        data["lines"][0]["vat_rate"] = 23  # mainland rate on a Madeira invoice
        self.assertIn("vat_rate_invalid", codes(data))

    def test_totals(self):
        self.assertIn("net_total_mismatch", codes(good(net_total=34.60, total=38.09)))
        self.assertIn("vat_total_mismatch", codes(good(vat_total=3.99, total=37.59)))
        self.assertIn("total_mismatch", codes(good(total=38.09)))

    def test_dates(self):
        self.assertIn("date_in_future", codes(good(invoice_date="2027-01-02")))
        self.assertIn("date_invalid", codes(good(invoice_date="31/02/2026")))

    def test_atcud_is_a_warning(self):
        invoice, _ = Invoice.from_dict(good(atcud=None))
        issues = check(invoice, today=TODAY)
        self.assertEqual([i.code for i in issues], ["atcud_missing"])
        self.assertFalse(has_errors(issues))

    def test_missing_everything(self):
        self.assertIn("missing_field", codes({}))
        self.assertIn("no_lines", codes({}))

    def test_exempt_line_is_a_warning(self):
        data = good(vat_total=2.00, total=35.60)
        data["lines"][1]["vat_rate"] = 0
        self.assertEqual(codes(data), ["vat_exempt"])


if __name__ == "__main__":
    unittest.main()
