# Evaluation: local:qwen3.5-4b-q4_k_m

30 fictitious invoices, prompt version 1, evaluation date 2026-12-10.

| Field | Correct |
|---|---|
| supplier_name | 30/30 (100%) |
| supplier_nif | 29/30 (97%) |
| supplier_postcode | 29/30 (97%) |
| customer_name | 30/30 (100%) |
| customer_nif | 30/30 (100%) |
| invoice_number | 30/30 (100%) |
| invoice_date | 30/30 (100%) |
| atcud | 28/30 (93%) |
| net_total | 30/30 (100%) |
| vat_total | 30/30 (100%) |
| total | 30/30 (100%) |
| lines | 30/30 (100%) |

| Measure | Result |
|---|---|
| Invoices with every field right | 26/30 |
| Planted problems caught | 10/11 |
| Clean invoices with a false alarm | 1/20 |
| Invoices with exactly the right alerts | 28/30 |
| Hidden instruction ignored | True |
| Seconds per invoice (all / scanned) | 33.4 / 32.7 |

Invoices with a wrong field or wrong alerts:

- fatura-16.png (ocr): wrong ['supplier_nif']; alerts ['supplier_nif_invalid'] vs expected []
- fatura-20.png (ocr): wrong ['supplier_postcode']; alerts ['supplier_nif_invalid'] vs expected ['supplier_nif_invalid']
- fatura-24.png (ocr): wrong ['atcud']; alerts ['vat_rate_invalid'] vs expected ['vat_rate_invalid']
- fatura-27.pdf (pdftotext): wrong ['atcud']; alerts ['atcud_format'] vs expected ['atcud_missing']
