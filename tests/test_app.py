"""The review screen: escapes untrusted text, needs the form token, follows the store's rules."""
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

from faturas_ia.app import serve
from faturas_ia.model import Invoice
from faturas_ia.store import Store
from tests.helpers import GOOD, good


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class App(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.server = serve(self.store, port=0)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.opener = urllib.request.build_opener(NoRedirect)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def queue(self, data):
        invoice, problems = Invoice.from_dict(data)
        return self.store.add_pending("x.pdf", data, problems, self.store.review_issues(invoice), "pdftotext", "t")

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return r.read().decode()

    def post(self, path, fields):
        data = urllib.parse.urlencode(fields).encode()
        try:
            with self.opener.open(self.base + path, data) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    def form(self, data, **extra):
        fields = {k: v for k, v in data.items() if k != "lines" and v is not None}
        for n, line in enumerate(data["lines"]):
            for k, v in line.items():
                fields[f"line-{n}-{k}"] = v
        fields["token"] = self.server.token
        fields.update(extra)
        return fields

    def test_hostile_text_is_escaped(self):
        pid = self.queue(good(supplier_name='<script>alert(1)</script>'))
        page = self.get(f"/review/{pid}")
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;", page)

    def test_token_required(self):
        pid = self.queue(good())
        status = self.post(f"/review/{pid}", self.form(GOOD, token="wrong", reviewer="Ana", action="approve"))
        self.assertEqual(status, 403)
        self.assertEqual(self.store.ledger(), [])

    def test_approve_through_the_screen(self):
        pid = self.queue(good())
        status = self.post(f"/review/{pid}", self.form(GOOD, reviewer="Ana", action="approve"))
        self.assertEqual(status, 303)
        self.assertEqual(self.store.ledger()[0]["approved_by"], "Ana")

    def test_errors_without_checkbox_are_not_saved(self):
        pid = self.queue(good(total=99))
        status = self.post(f"/review/{pid}", self.form(good(total=99), reviewer="Ana", action="approve"))
        self.assertEqual(status, 422)
        self.assertEqual(self.store.ledger(), [])

    def test_corrected_value_is_rechecked(self):
        pid = self.queue(good(total=99))
        status = self.post(f"/review/{pid}", self.form(GOOD, reviewer="Ana", action="approve"))
        self.assertEqual(status, 303)  # the person fixed the total, so no acknowledgement needed
        self.assertIn("total", self.store.ledger()[0]["fields_corrected_json"])

    def test_reject(self):
        pid = self.queue(good())
        self.post(f"/review/{pid}", self.form(GOOD, reviewer="Ana", action="reject"))
        self.assertEqual(self.store.ledger(), [])
        self.assertEqual(self.store.pending(), [])


if __name__ == "__main__":
    unittest.main()
