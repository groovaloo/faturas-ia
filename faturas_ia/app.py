"""Local review screen (standard library only, bound to 127.0.0.1).

A person sees the original document next to the extracted fields and the
alerts, can correct any field, and approves or rejects. Approval rules live in
store.py, so this screen cannot bypass them.
"""
from __future__ import annotations

import html
import mimetypes
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlparse

from .extract import IMAGE_SUFFIXES
from .model import Invoice
from .store import ApprovalRefused, Store

FIELDS = [
    ("supplier_name", "Supplier"), ("supplier_nif", "Supplier NIF"), ("supplier_postcode", "Supplier postcode"),
    ("customer_name", "Customer"), ("customer_nif", "Customer NIF"), ("invoice_number", "Invoice number"),
    ("invoice_date", "Date (YYYY-MM-DD)"), ("atcud", "ATCUD"),
    ("net_total", "Net total"), ("vat_total", "VAT total"), ("total", "Total"),
]
LINE_FIELDS = ["description", "quantity", "unit_price", "vat_rate", "line_total"]

CSS = """
body{font:16px/1.5 system-ui,sans-serif;margin:0;color:#1d1d1f;background:#f6f6f4}
header{background:#1d3557;color:#fff;padding:12px 24px}header a{color:#fff}
main{padding:24px;max-width:1400px;margin:auto}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:24px}
iframe,img.doc{width:100%;height:80vh;border:1px solid #ccc;background:#fff;object-fit:contain}
table{border-collapse:collapse;width:100%;background:#fff}td,th{border:1px solid #ddd;padding:6px;text-align:left}
input[type=text]{width:100%;box-sizing:border-box;font:inherit;padding:4px}
.issue{padding:8px 12px;margin:6px 0;border-left:6px solid}
.error{background:#fdecea;border-color:#c62828}.warning{background:#fff8e1;border-color:#f9a825}
.ok{background:#e8f5e9;border-left:6px solid #2e7d32;padding:8px 12px}
button{font:inherit;padding:8px 18px;margin-right:8px;cursor:pointer}
.approve{background:#2e7d32;color:#fff;border:0}.reject{background:#fff;border:1px solid #c62828;color:#c62828}
.flash{background:#e3f2fd;padding:10px;border-left:6px solid #1565c0}
"""


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def page(title: str, body: str, flash: str = "") -> bytes:
    note = f'<p class="flash">{esc(flash)}</p>' if flash else ""
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><title>{esc(title)}</title>"
            f"<style>{CSS}</style></head><body><header><a href=/>faturas-ia</a> · review queue · "
            f"<a href=/ledger>approved ledger</a></header><main>{note}{body}</main></body></html>").encode()


def make_handler(store: Store, inbox: Path | None, ingest_file, token: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the terminal quiet
            pass

        def send(self, status: int, body: bytes, content_type="text/html; charset=utf-8", extra=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                             "img-src 'self'; frame-src 'self'; object-src 'self'; form-action 'self'")
            self.send_header("X-Content-Type-Options", "nosniff")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def redirect(self, where: str):
            self.send(303, b"", extra={"Location": where})

        # ---- GET -----------------------------------------------------------
        def do_GET(self):
            url = urlparse(self.path)
            flash = parse_qs(url.query).get("msg", [""])[0]
            parts = [p for p in url.path.split("/") if p]
            if not parts:
                return self.send(200, self.queue_page(flash))
            if parts == ["ledger"]:
                return self.send(200, self.ledger_page())
            if len(parts) == 2 and parts[0] == "review":
                item = store.get_pending(parts[1])
                if item is None:
                    return self.redirect("/?msg=That+invoice+is+no+longer+in+the+queue.")
                return self.send(200, self.review_page(item, flash))
            if len(parts) == 2 and parts[0] == "file":
                item = store.get_pending(parts[1])
                if item is None or not Path(item["source_file"]).is_file():
                    return self.send(404, page("Not found", "<p>File not found.</p>"))
                path = Path(item["source_file"])
                kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                return self.send(200, path.read_bytes(), kind)
            return self.send(404, page("Not found", "<p>Not found.</p>"))

        def queue_page(self, flash: str) -> bytes:
            rows = []
            for item in store.pending():
                data = item["extracted"]
                errors = sum(1 for i in item["issues"] if i["severity"] == "error") + len(item["parse_problems"])
                warnings = sum(1 for i in item["issues"] if i["severity"] == "warning")
                rows.append(f"<tr><td><a href=/review/{esc(item['id'])}>{esc(Path(item['source_file']).name)}</a></td>"
                            f"<td>{esc(data.get('supplier_name'))}</td><td>{esc(data.get('total'))}</td>"
                            f"<td>{errors} errors, {warnings} warnings</td></tr>")
            table = ("<table><tr><th>File</th><th>Supplier</th><th>Total</th><th>Alerts</th></tr>"
                     + "".join(rows) + "</table>") if rows else "<p>Nothing waiting for review.</p>"
            scan = ""
            if inbox is not None:
                scan = (f'<form method=post action=/scan><input type=hidden name=token value="{token}">'
                        f"<p>Inbox folder: <code>{esc(inbox)}</code> "
                        "<button>Read new invoices from the inbox</button></p></form>")
            return page("Review queue", f"<h1>Waiting for review</h1>{scan}{table}", flash)

        def ledger_page(self) -> bytes:
            rows = "".join(
                f"<tr><td>{esc(r['invoice_date'])}</td><td>{esc(r['supplier_nif'])}</td>"
                f"<td>{esc(r['invoice_number'])}</td><td>{esc(r['total'])}</td><td>{esc(r['approved_by'])}</td>"
                f"<td>{esc(r['approved_at'])}</td><td>{esc(r['fields_corrected_json'])}</td></tr>"
                for r in store.ledger())
            return page("Ledger", "<h1>Approved invoices</h1><table><tr><th>Date</th><th>Supplier NIF</th>"
                        "<th>Number</th><th>Total</th><th>Approved by</th><th>When</th><th>Fields corrected</th></tr>"
                        + rows + "</table>")

        def review_page(self, item: dict, flash: str, reviewer: str = "") -> bytes:
            data = item["extracted"]
            source = Path(item["source_file"])
            if source.suffix.lower() in IMAGE_SUFFIXES:
                viewer = f'<img class=doc src="/file/{esc(item["id"])}" alt="original invoice">'
            else:
                viewer = f'<iframe src="/file/{esc(item["id"])}" title="original invoice"></iframe>'
            alerts = "".join(f'<div class="issue error">{esc(p)}</div>' for p in item["parse_problems"])
            alerts += "".join(f'<div class="issue {esc(i["severity"])}">{esc(i["message"])}</div>'
                              for i in item["issues"])
            alerts = alerts or '<div class=ok>All checks passed.</div>'
            fields = "".join(f"<tr><th>{esc(label)}</th><td><input type=text name={key} "
                             f'value="{esc(data.get(key))}"></td></tr>' for key, label in FIELDS)
            lines = list(data.get("lines") or []) + [{}]  # one empty row to add a missing line
            line_rows = "".join(
                "<tr>" + "".join(f'<td><input type=text name="line-{n}-{f}" value="{esc(line.get(f))}"></td>'
                                 for f in LINE_FIELDS) + "</tr>"
                for n, line in enumerate(lines))
            form = (f'<form method=post action="/review/{esc(item["id"])}">'
                    f'<input type=hidden name=token value="{token}">'
                    f"<h2>Alerts</h2>{alerts}<h2>Fields</h2><table>{fields}</table>"
                    "<h2>Lines</h2><table><tr><th>Description</th><th>Qty</th><th>Unit price</th>"
                    f"<th>VAT %</th><th>Net</th></tr>{line_rows}</table>"
                    "<p><label>Your name: <input type=text name=reviewer required style=width:auto "
                    f'value="{esc(reviewer)}"></label></p>'
                    "<p><label><input type=checkbox name=acknowledge value=yes> I checked the alerts above "
                    "and approve anyway</label></p>"
                    "<p><button class=approve name=action value=approve>Approve and save</button>"
                    "<button class=reject name=action value=reject>Reject</button></p></form>")
            meta = (f"<p>Read with <b>{esc(item['read_method'])}</b>, extracted by "
                    f"<b>{esc(item['extractor'])}</b>. The model's values are a proposal until you approve.</p>")
            return page("Review", f"<h1>{esc(source.name)}</h1>{meta}<div class=cols><div>{viewer}</div>"
                        f"<div>{form}</div></div>", flash)

        # ---- POST ----------------------------------------------------------
        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            form = parse_qs(self.rfile.read(length).decode(), keep_blank_values=True)
            value = lambda key: form.get(key, [""])[0]
            if not secrets.compare_digest(value("token"), token):
                return self.send(403, page("Refused", "<p>Invalid form token. Reload the page.</p>"))
            parts = [p for p in urlparse(self.path).path.split("/") if p]
            if parts == ["scan"] and inbox is not None:
                done = ingest_file(inbox)
                return self.redirect(f"/?msg=Read+{done}+new+invoice(s).")
            if len(parts) == 2 and parts[0] == "review":
                pending_id = parts[1]
                try:
                    if value("action") == "reject":
                        store.reject(pending_id, value("reviewer"))
                        return self.redirect("/?msg=Rejected.+Nothing+was+saved.")
                    store.approve(pending_id, value("reviewer"), form_to_invoice(form),
                                  acknowledge_errors=value("acknowledge") == "yes")
                    return self.redirect("/?msg=Approved+and+saved+to+the+ledger.")
                except ApprovalRefused as refusal:
                    item = store.get_pending(pending_id)
                    if item is None:
                        return self.redirect("/?msg=" + quote_plus(str(refusal)))
                    # Show the reviewer's own edits, with the alerts recomputed for them.
                    edited = form_to_invoice(form)
                    invoice, problems = Invoice.from_dict(edited)
                    issues = [i.to_dict() for i in store.review_issues(invoice)]
                    item = dict(item, extracted=edited, parse_problems=problems, issues=issues)
                    return self.send(422, self.review_page(item, f"Not saved: {refusal}", value("reviewer")))
            return self.send(404, page("Not found", "<p>Not found.</p>"))

    return Handler


def form_to_invoice(form: dict) -> dict:
    value = lambda key: form.get(key, [""])[0].strip() or None
    data = {key: value(key) for key, _ in FIELDS}
    lines, n = [], 0
    while f"line-{n}-description" in form:
        line = {f: value(f"line-{n}-{f}") for f in LINE_FIELDS}
        if any(line.values()):
            line["description"] = line["description"] or ""
            lines.append(line)
        n += 1
    data["lines"] = lines
    return data


def serve(store: Store, port: int = 8000, inbox: Path | None = None, ingest_file=None) -> HTTPServer:
    token = secrets.token_urlsafe(16)
    # One request at a time: a single local reviewer, and SQLite stays on one thread.
    server = HTTPServer(("127.0.0.1", port), make_handler(store, inbox, ingest_file, token))
    server.token = token
    return server
