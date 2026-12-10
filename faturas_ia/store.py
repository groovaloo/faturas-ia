"""Review queue and the approved ledger.

Rule enforced here, not in the interface: nothing reaches the ledger
(the SQLite table `invoices`) without a named person approving it. An invoice
with errors needs that person to also confirm they checked the alerts.
Every decision is written to an append-only audit table.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .checks import Issue, check, has_errors
from .model import Invoice

SCHEMA = """
CREATE TABLE IF NOT EXISTS pending (
    id TEXT PRIMARY KEY,
    source_file TEXT NOT NULL,
    read_method TEXT,
    extractor TEXT,
    extracted_json TEXT NOT NULL,
    parse_problems_json TEXT NOT NULL,
    issues_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS invoices (
    id TEXT PRIMARY KEY,
    supplier_nif TEXT,
    invoice_number TEXT,
    invoice_date TEXT,
    total TEXT,
    data_json TEXT NOT NULL,
    source_file TEXT NOT NULL,
    approved_by TEXT NOT NULL,
    approved_at TEXT NOT NULL,
    issues_acknowledged_json TEXT NOT NULL,
    fields_corrected_json TEXT NOT NULL,
    UNIQUE (supplier_nif, invoice_number)
);
CREATE TABLE IF NOT EXISTS audit (
    at TEXT NOT NULL,
    pending_id TEXT NOT NULL,
    action TEXT NOT NULL,
    reviewer TEXT,
    detail_json TEXT NOT NULL
);
"""


class ApprovalRefused(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # ---- queue -------------------------------------------------------------
    def add_pending(self, source_file: str, extracted: dict, parse_problems: list[str],
                    issues: list[Issue], read_method: str = "", extractor: str = "") -> str:
        pending_id = uuid.uuid4().hex[:12]
        with self.db:
            self.db.execute(
                "INSERT INTO pending VALUES (?,?,?,?,?,?,?,?)",
                (pending_id, source_file, read_method, extractor, json.dumps(extracted),
                 json.dumps(parse_problems), json.dumps([i.to_dict() for i in issues]), _now()))
            self._audit(pending_id, "extracted", None, {"source_file": source_file, "extractor": extractor})
        return pending_id

    def pending(self) -> list[dict]:
        rows = self.db.execute("SELECT * FROM pending ORDER BY created_at").fetchall()
        return [self._pending_row(r) for r in rows]

    def get_pending(self, pending_id: str) -> dict | None:
        row = self.db.execute("SELECT * FROM pending WHERE id = ?", (pending_id,)).fetchone()
        return self._pending_row(row) if row else None

    @staticmethod
    def _pending_row(row) -> dict:
        return {
            "id": row["id"], "source_file": row["source_file"], "read_method": row["read_method"],
            "extractor": row["extractor"], "extracted": json.loads(row["extracted_json"]),
            "parse_problems": json.loads(row["parse_problems_json"]),
            "issues": json.loads(row["issues_json"]), "created_at": row["created_at"],
        }

    def is_duplicate(self, supplier_nif: str | None, invoice_number: str | None) -> bool:
        if not supplier_nif or not invoice_number:
            return False
        row = self.db.execute("SELECT 1 FROM invoices WHERE supplier_nif = ? AND invoice_number = ?",
                              (supplier_nif, invoice_number)).fetchone()
        return row is not None

    def review_issues(self, invoice: Invoice) -> list[Issue]:
        """Checks plus the one that needs the ledger: was this invoice already approved?"""
        issues = check(invoice)
        if self.is_duplicate(invoice.supplier_nif, invoice.invoice_number):
            issues.append(Issue("duplicate", "error",
                                f"Invoice {invoice.invoice_number} from NIF {invoice.supplier_nif} "
                                f"is already in the ledger."))
        return issues

    # ---- decisions ---------------------------------------------------------
    def approve(self, pending_id: str, reviewer: str, reviewed: dict | None = None,
                acknowledge_errors: bool = False) -> str:
        """Write the (possibly corrected) invoice to the ledger. Returns its id."""
        reviewer = (reviewer or "").strip()
        if not reviewer:
            raise ApprovalRefused("A reviewer name is required.")
        item = self.get_pending(pending_id)
        if item is None:
            raise ApprovalRefused("This invoice is not waiting for review.")
        data = reviewed if reviewed is not None else item["extracted"]
        invoice, problems = Invoice.from_dict(data)
        if problems:
            raise ApprovalRefused("Fix these values first: " + "; ".join(problems))
        issues = self.review_issues(invoice)
        if any(i.code == "duplicate" for i in issues):
            raise ApprovalRefused("This invoice is already in the ledger.")
        if has_errors(issues) and not acknowledge_errors:
            raise ApprovalRefused("This invoice has errors. Correct them, or confirm you checked them.")
        corrected = changed_fields(item["extracted"], invoice.to_dict())
        with self.db:
            self.db.execute(
                "INSERT INTO invoices VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (pending_id, invoice.supplier_nif, invoice.invoice_number, invoice.invoice_date,
                 str(invoice.total) if invoice.total is not None else None,
                 json.dumps(invoice.to_dict()), item["source_file"], reviewer, _now(),
                 json.dumps([i.to_dict() for i in issues]), json.dumps(corrected)))
            self.db.execute("DELETE FROM pending WHERE id = ?", (pending_id,))
            self._audit(pending_id, "approved", reviewer,
                        {"fields_corrected": corrected, "issues": [i.code for i in issues]})
        return pending_id

    def reject(self, pending_id: str, reviewer: str, reason: str = "") -> None:
        reviewer = (reviewer or "").strip()
        if not reviewer:
            raise ApprovalRefused("A reviewer name is required.")
        if self.get_pending(pending_id) is None:
            raise ApprovalRefused("This invoice is not waiting for review.")
        with self.db:
            self.db.execute("DELETE FROM pending WHERE id = ?", (pending_id,))
            self._audit(pending_id, "rejected", reviewer, {"reason": reason})

    def ledger(self) -> list[dict]:
        rows = self.db.execute("SELECT * FROM invoices ORDER BY approved_at").fetchall()
        return [dict(r) for r in rows]

    def audit_log(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM audit ORDER BY rowid").fetchall()]

    def _audit(self, pending_id: str, action: str, reviewer: str | None, detail: dict) -> None:
        self.db.execute("INSERT INTO audit VALUES (?,?,?,?,?)",
                        (_now(), pending_id, action, reviewer, json.dumps(detail)))


def changed_fields(before: dict, after: dict) -> list[str]:
    """Names of the fields the reviewer changed (compared after normalising)."""
    normalised, _ = Invoice.from_dict(before)
    old = normalised.to_dict()
    changed = [k for k in after if k != "lines" and old.get(k) != after.get(k)]
    if old.get("lines") != after.get("lines"):
        changed.append("lines")
    return changed
