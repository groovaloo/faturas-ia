"""Invoice data model.

Money is always Decimal with two places; never float. Parsing is tolerant
(the model may return numbers as strings, with a comma, or with a euro sign)
but records every problem instead of guessing silently.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")


def money(value) -> Decimal | None:
    """Parse a money/number value into Decimal, or None if impossible."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip().replace("€", "").replace("EUR", "").replace(" ", "").replace(" ", "")
    if "," in text and "." in text:  # 1.234,56 (Portuguese) or 1,234.56
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    else:
        text = text.replace(",", ".")
    text = text.rstrip("%")
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def digits_only(value) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\D", "", str(value))  # "PT 123 456 789" -> "123456789"
    return text or None


@dataclass
class Line:
    description: str
    quantity: Decimal | None
    unit_price: Decimal | None
    vat_rate: Decimal | None  # percent, e.g. 23
    line_total: Decimal | None  # net amount of the line (without VAT)


@dataclass
class Invoice:
    supplier_name: str | None = None
    supplier_nif: str | None = None
    supplier_postcode: str | None = None
    customer_name: str | None = None
    customer_nif: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None  # ISO YYYY-MM-DD
    atcud: str | None = None
    lines: list[Line] = field(default_factory=list)
    net_total: Decimal | None = None
    vat_total: Decimal | None = None
    total: Decimal | None = None

    @classmethod
    def from_dict(cls, data: dict) -> tuple["Invoice", list[str]]:
        """Build an Invoice from untrusted JSON. Returns (invoice, parse_problems)."""
        problems: list[str] = []
        if not isinstance(data, dict):
            return cls(), ["extraction is not a JSON object"]

        def text(key):
            value = data.get(key)
            if value is None:
                return None
            value = str(value).strip()
            return value or None

        def number(key, source=data, where=""):
            raw = source.get(key)
            value = money(raw)
            if raw not in (None, "") and value is None:
                problems.append(f"{where}{key}: not a number ({raw!r})")
            return value

        lines = []
        raw_lines = data.get("lines") or []
        if not isinstance(raw_lines, list):
            problems.append("lines: not a list")
            raw_lines = []
        for i, item in enumerate(raw_lines, 1):
            if not isinstance(item, dict):
                problems.append(f"line {i}: not an object")
                continue
            where = f"line {i} "
            lines.append(Line(
                description=str(item.get("description") or "").strip(),
                quantity=number("quantity", item, where),
                unit_price=number("unit_price", item, where),
                vat_rate=number("vat_rate", item, where),
                line_total=number("line_total", item, where),
            ))

        invoice = cls(
            supplier_name=text("supplier_name"),
            supplier_nif=digits_only(text("supplier_nif")),
            supplier_postcode=text("supplier_postcode"),
            customer_name=text("customer_name"),
            customer_nif=digits_only(text("customer_nif")),
            invoice_number=text("invoice_number"),
            invoice_date=text("invoice_date"),
            atcud=text("atcud"),
            lines=lines,
            net_total=number("net_total"),
            vat_total=number("vat_total"),
            total=number("total"),
        )
        return invoice, problems

    def to_dict(self) -> dict:
        def plain(value):
            if isinstance(value, Decimal):
                return str(value)
            if isinstance(value, list):
                return [plain(v) for v in value]
            if isinstance(value, dict):
                return {k: plain(v) for k, v in value.items()}
            return value

        return plain(asdict(self))
