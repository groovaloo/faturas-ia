"""Every sample's answer key must raise exactly its planted problems (and clean ones none)."""
import json
import unittest
from datetime import date
from pathlib import Path

from faturas_ia.checks import check
from faturas_ia.model import Invoice

TRUTH = Path(__file__).parent.parent / "samples" / "truth"


class Samples(unittest.TestCase):
    def test_answer_keys(self):
        files = sorted(TRUTH.glob("*.json"))
        self.assertEqual(len(files), 30)
        for path in files:
            key = json.loads(path.read_text())
            with self.subTest(sample=path.name):
                invoice, problems = Invoice.from_dict(key["fields"])
                self.assertEqual(problems, [])
                codes = sorted({i.code for i in check(invoice, today=date(2026, 12, 10))})
                self.assertEqual(codes, key["expected_issues"])


if __name__ == "__main__":
    unittest.main()
