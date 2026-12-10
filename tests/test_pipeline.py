"""End to end on a generated sample: real text reading, fake model, real checks, real store."""
import json
import shutil
import unittest
from pathlib import Path

from faturas_ia.extract import read_text
from faturas_ia.pipeline import ingest
from faturas_ia.store import Store

SAMPLES = Path(__file__).parent.parent / "samples"


def answer_key(name):
    return json.loads((SAMPLES / "truth" / f"{name}.json").read_text())


@unittest.skipUnless(shutil.which("pdftotext") and shutil.which("tesseract"), "needs poppler-utils and tesseract")
class Pipeline(unittest.TestCase):
    def test_pdf_text_contains_the_numbers(self):
        key = answer_key("fatura-01")
        text, method = read_text(SAMPLES / "invoices" / key["file"])
        self.assertEqual(method, "pdftotext")
        self.assertIn(key["fields"]["supplier_nif"], text)

    def test_scan_goes_through_ocr(self):
        key = answer_key("fatura-04")
        text, method = read_text(SAMPLES / "invoices" / key["file"])
        self.assertEqual(method, "ocr")
        self.assertIn(key["fields"]["supplier_nif"], text)

    def test_planted_error_reaches_the_reviewer(self):
        key = answer_key("fatura-22")  # total 1.00 too high
        store = Store(":memory:")
        pid = ingest(SAMPLES / "invoices" / key["file"], lambda text: (key["fields"], {}), store, "key")
        item = store.get_pending(pid)
        self.assertIn("total_mismatch", [i["code"] for i in item["issues"]])
        self.assertEqual(store.ledger(), [])

    def test_model_failure_still_queued(self):
        def broken(text):
            raise TimeoutError("model did not answer")
        store = Store(":memory:")
        pid = ingest(SAMPLES / "invoices" / "fatura-01.pdf", broken, store, "broken")
        item = store.get_pending(pid)
        self.assertTrue(any("model did not answer" in p for p in item["parse_problems"]))


if __name__ == "__main__":
    unittest.main()
