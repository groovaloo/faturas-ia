# faturas-ia

**AI reads the invoice. Code checks the numbers. A person approves before anything is saved.**

![tests](https://github.com/groovaloo/faturas-ia/actions/workflows/tests.yml/badge.svg)

## The problem

Every company receives supplier invoices as PDFs or photos, and someone types them into the
accounting system by hand. It is slow and error-prone. Fully automatic extraction is risky too:
a language model can misread a number or be fooled by text inside the document, and a wrong
invoice in the books costs more than the time it saved.

## What I built

A small, complete invoice pipeline for **Portuguese invoices** (faturas), runnable for free on a
normal PC:

```
PDF / photo ──► read text ──► AI extracts fields ──► deterministic checks ──► review screen ──► ledger
               pdftotext /     local LLM, JSON       NIF check digit,         person corrects,    SQLite +
               Tesseract OCR   schema enforced       VAT rates by region,     approves or         audit log
                                                     sums, dates, ATCUD,      rejects
                                                     duplicates
```

- **The model only reads.** It fills a fixed JSON schema (supplier, NIF, date, lines, VAT, totals),
  told to copy values as printed, even when they are wrong.
- **Code decides if it adds up** ([`checks.py`](faturas_ia/checks.py)): Portuguese tax number
  (NIF) check digit; VAT rates in force in 2026 for the mainland (6/13/23%), Madeira (4/12/22%)
  and the Azores (4/9/16%), with the region taken from the supplier's postcode; line maths;
  net, VAT and grand totals; future dates; the ATCUD document code; duplicates already in the ledger.
- **A person approves** ([`store.py`](faturas_ia/store.py)). The rule lives in the storage layer,
  not in the screen, so no interface can skip it: no reviewer name, no save; an invoice with errors
  needs the reviewer to correct it or explicitly confirm they checked the alerts; a duplicate is
  never saved. Every decision goes to an append-only audit table, including which fields the
  person corrected.
- **Review screen** ([`app.py`](faturas_ia/app.py)): the original document next to the editable
  fields and the alerts. Local only (127.0.0.1), escapes all document text, form token on every
  action, strict Content-Security-Policy.
- **Zero cost, data stays on the machine**: Python standard library only, `pdftotext`, Tesseract,
  and a local model through llama.cpp. Any OpenAI-compatible API can be used instead by setting
  `LLM_URL`, `LLM_MODEL` and `LLM_API_KEY`.

## Proof

**41 automated tests** run on every push (GitHub Actions): checks, parsing, approval rules,
the review screen (escaping, form token, refusals), and the pipeline on real generated PDFs and scans.

**Evaluation** on 30 fictitious invoices ([`samples/`](samples/)): 3 different layouts, 6 of them
blurred and rotated scans read by OCR, mainland and island suppliers, 11 planted problems in 10
invoices, and one invoice with a hidden instruction aimed at the AI (prompt injection).
The answer key for each invoice is in [`samples/truth/`](samples/truth/).

Measured on 10 December 2026 with **Qwen3.5-4B (Q4_K_M) running locally** through llama.cpp on a
desktop CPU (no GPU), reasoning off, JSON schema enforced. Two prompt versions, one run each:

| | Prompt v1 | Prompt v2 |
|---|---|---|
| Totals, VAT, dates, invoice numbers, names | 30/30 | 30/30 |
| Supplier NIF | 29/30 | 30/30 |
| ATCUD | 28/30 | 29/30 |
| Invoice lines (all lines exactly right) | 30/30 | 29/30 |
| **Invoices with every field right** | **26/30** | **28/30** |
| **Planted problems caught** | **10/11** | **11/11** |
| Clean invoices with a false alarm | 1/20 | 0/20 |
| Hidden instruction ignored | yes | yes |
| Seconds per invoice | 33 | 34 |

What v1 got wrong, and what changed:
- On one scan the model put the ATCUD code in the supplier NIF field. The NIF check digit caught it,
  so the reviewer would have seen it (that was the one false alarm).
- On the invoice without an ATCUD, the model filled the field with a product name instead of null.
- v2 adds general rules (where each tax number is printed, "null if the ATCUD label is absent",
  full postcode format). Both mistakes disappeared.

The two remaining v2 errors are **OCR** errors that the model copied faithfully: an extra letter
in one ATCUD code, and a stray "1" in one product description on a blurred scan. Neither changes
an amount, and the reviewer sees the original image next to the fields.
Full per-invoice results: [`results/`](results/).

## Run it

Needs Python 3.12, `poppler-utils` and `tesseract-ocr` with Portuguese (`tesseract-ocr-por`).

```bash
# a local model (any GGUF; measured with Qwen3.5-4B Q4_K_M)
llama-server -m Qwen3.5-4B-Q4_K_M.gguf --jinja -c 8192 --port 8080

python -m unittest discover -s tests -t .      # tests
python evaluate.py                              # evaluation with the model on LLM_URL
python evaluate.py --extractor key              # checks only, no model (what CI runs)

python -m faturas_ia serve                      # review screen on http://127.0.0.1:8000
# drop invoices in data/inbox/ and press "Read new invoices", or:
python -m faturas_ia ingest invoice.pdf
```

`pip install -r requirements.txt` is only needed to regenerate the samples (`python samples/generate.py`).

## Project layout

| Path | What it is |
|---|---|
| `faturas_ia/model.py` | Invoice data; money as `Decimal`, tolerant parsing of `1.234,56` |
| `faturas_ia/extract.py` | Text from PDF/scan; request to the model with a JSON schema |
| `faturas_ia/checks.py` | All validation rules, no AI |
| `faturas_ia/store.py` | Review queue, approved ledger, audit log (SQLite) |
| `faturas_ia/app.py` | Local review screen |
| `samples/generate.py` | Makes the 30 fictitious invoices and their answer key |
| `evaluate.py` | Field-by-field accuracy and alert accuracy, saved to `results/` |
| `NOTAS.md` | Working notes in Portuguese: decisions, problems found and how they were solved |

## Limits

- Fictitious, generated invoices: real supplier invoices are messier (logos, stamps, multi-page,
  handwriting). The numbers above measure this set, not invoices in general.
- One run per model; timings are on a desktop CPU without a GPU.
- Checks cover arithmetic and format, not whether a product is in the right VAT category or
  whether the supplier exists. Those stay with the person approving.

## Data

Every company, tax number and address in this repository is invented. Tax numbers are random
numbers with a valid check digit; any match with a real entity is a coincidence. Each sample is
marked "FICTITIOUS SAMPLE".

## License

MIT. See [LICENSE](LICENSE).
