"""Shared test data: a correct mainland invoice, as a model would return it."""
import copy

GOOD = {
    "supplier_name": "Papelaria Exemplo do Norte, Lda.",
    "supplier_nif": "123456789",
    "supplier_postcode": "4700-321",
    "customer_name": "Consumidor final",
    "customer_nif": "999999990",
    "invoice_number": "FT 2026/10",
    "invoice_date": "2026-03-15",
    "atcud": "ABCD2345-10",
    "lines": [
        {"description": "Resma papel A4", "quantity": 2, "unit_price": 4.35, "vat_rate": 23, "line_total": 8.70},
        {"description": "Livro técnico", "quantity": 1, "unit_price": 24.90, "vat_rate": 6, "line_total": 24.90},
    ],
    "net_total": 33.60,
    "vat_total": 3.49,   # 8.70 x 23% = 2.00 ; 24.90 x 6% = 1.49
    "total": 37.09,
}


def good(**changes):
    data = copy.deepcopy(GOOD)
    data.update(changes)
    return data
