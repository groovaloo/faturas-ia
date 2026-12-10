"""Deterministic checks. The AI reads the invoice; this code decides if it adds up.

Every rule here is plain Python, so it is testable and explainable to an
auditor. Nothing in this module calls a model.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .model import Invoice, cents

# Portuguese VAT rates in force in 2026 (percent): reduced, intermediate, normal.
# Source: Autoridade Tributária, Ofício-Circulado 25045/2024; PwC tax guide 2026.
VAT_RATES = {
    "mainland": {Decimal(6), Decimal(13), Decimal(23)},
    "madeira": {Decimal(4), Decimal(12), Decimal(22)},
    "azores": {Decimal(4), Decimal(9), Decimal(16)},
}
EXEMPT = Decimal(0)  # 0% is allowed but needs an exemption reason on paper; flagged as warning
TOLERANCE = Decimal("0.01")
ATCUD_RE = re.compile(r"^[A-Z0-9]{8,}-\d+$")


@dataclass(frozen=True)
class Issue:
    code: str
    severity: str  # "error" blocks a plain approval; "warning" is informative
    message: str

    def to_dict(self) -> dict:
        return {"code": self.code, "severity": self.severity, "message": self.message}


def nif_valid(nif: str | None) -> bool:
    """Portuguese tax number (NIF/NIPC): 9 digits, known prefix, mod-11 check digit."""
    if not nif or not re.fullmatch(r"\d{9}", nif):
        return False
    if nif[0] not in "1235689" and nif[:2] not in {"45", "70", "71", "72", "74", "75", "77", "79"}:
        return False
    total = sum(int(d) * (9 - i) for i, d in enumerate(nif[:8]))
    remainder = total % 11
    check = 0 if remainder < 2 else 11 - remainder
    return int(nif[8]) == check


def region_from_postcode(postcode: str | None) -> str:
    """Madeira uses 9000-9399, the Azores 9500-9999; everything else is mainland."""
    match = re.search(r"\b(\d{4})-?\d{3}\b", postcode or "")
    if not match:
        return "mainland"
    first = int(match.group(1))
    if 9000 <= first <= 9399:
        return "madeira"
    if 9500 <= first <= 9999:
        return "azores"
    return "mainland"


def _close(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= TOLERANCE


def check(invoice: Invoice, today: date | None = None) -> list[Issue]:
    today = today or date.today()
    issues: list[Issue] = []

    def add(code, severity, message):
        issues.append(Issue(code, severity, message))

    # Required fields
    for name in ("supplier_name", "supplier_nif", "invoice_number", "invoice_date", "total"):
        if getattr(invoice, name) in (None, ""):
            add("missing_field", "error", f"Missing {name.replace('_', ' ')}.")

    # Tax numbers
    if invoice.supplier_nif and not nif_valid(invoice.supplier_nif):
        add("supplier_nif_invalid", "error", f"Supplier NIF {invoice.supplier_nif} fails the check digit.")
    if invoice.customer_nif and invoice.customer_nif != "999999990" and not nif_valid(invoice.customer_nif):
        add("customer_nif_invalid", "error", f"Customer NIF {invoice.customer_nif} fails the check digit.")

    # Date
    if invoice.invoice_date:
        try:
            issued = date.fromisoformat(invoice.invoice_date)
        except ValueError:
            add("date_invalid", "error", f"Date {invoice.invoice_date!r} is not a valid date.")
        else:
            if issued > today:
                add("date_in_future", "error", f"Invoice date {issued} is in the future.")

    # ATCUD (unique document code, mandatory on Portuguese invoices since 2023)
    if not invoice.atcud:
        add("atcud_missing", "warning", "No ATCUD code: mandatory on Portuguese invoices since 2023.")
    elif not ATCUD_RE.match(invoice.atcud):
        add("atcud_format", "warning", f"ATCUD {invoice.atcud!r} does not look like CODE-NUMBER.")

    # Lines
    region = region_from_postcode(invoice.supplier_postcode)
    allowed = VAT_RATES[region]
    if not invoice.lines:
        add("no_lines", "error", "No invoice lines were found.")
    by_rate: dict[Decimal, Decimal] = {}
    lines_ok = True
    for i, line in enumerate(invoice.lines, 1):
        if None in (line.quantity, line.unit_price, line.line_total, line.vat_rate):
            add("line_incomplete", "error", f"Line {i} is missing quantity, price, rate or total.")
            lines_ok = False
            continue
        if not _close(cents(line.quantity * line.unit_price), line.line_total):
            add("line_math", "error",
                f"Line {i}: {line.quantity} x {line.unit_price} = {cents(line.quantity * line.unit_price)}, "
                f"invoice says {line.line_total}.")
        if line.vat_rate == EXEMPT:
            add("vat_exempt", "warning", f"Line {i} has 0% VAT: confirm the exemption reason.")
        elif line.vat_rate not in allowed:
            add("vat_rate_invalid", "error",
                f"Line {i}: VAT {line.vat_rate}% is not a {region} rate "
                f"({', '.join(str(r) for r in sorted(allowed))}%).")
        by_rate[line.vat_rate] = by_rate.get(line.vat_rate, Decimal(0)) + line.line_total

    # Totals
    if invoice.lines and lines_ok:
        net = sum(by_rate.values(), Decimal(0))
        if invoice.net_total is not None and not _close(net, invoice.net_total):
            add("net_total_mismatch", "error", f"Lines add up to {cents(net)}, net total says {invoice.net_total}.")
        vat = sum((cents(amount * rate / 100) for rate, amount in by_rate.items()), Decimal(0))
        if invoice.vat_total is not None and not _close(vat, invoice.vat_total):
            add("vat_total_mismatch", "error", f"VAT should be {cents(vat)}, invoice says {invoice.vat_total}.")
    if None not in (invoice.net_total, invoice.vat_total, invoice.total):
        if not _close(invoice.net_total + invoice.vat_total, invoice.total):
            add("total_mismatch", "error",
                f"{invoice.net_total} + {invoice.vat_total} = {cents(invoice.net_total + invoice.vat_total)}, "
                f"total says {invoice.total}.")

    return issues


def has_errors(issues: list[Issue]) -> bool:
    return any(issue.severity == "error" for issue in issues)
