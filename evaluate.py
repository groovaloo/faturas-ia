"""Measure the whole pipeline on the sample invoices.

    python evaluate.py                     # local model on LLM_URL (default 127.0.0.1:8080)
    python evaluate.py --extractor key     # answer key instead of a model: tests the checks only (CI)

Reports, per field, how often the extracted value equals the answer key, and
whether the checks raised exactly the problems planted in each invoice.
Results go to results/<name>.json and results/<name>.md.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

from faturas_ia.checks import check
from faturas_ia.extract import PROMPT_VERSION, LLMExtractor, read_text
from faturas_ia.model import Invoice

ROOT = Path(__file__).parent
SAMPLES = ROOT / "samples"
EVAL_DATE = date(2026, 12, 10)  # fixed "today" so the future-date check is reproducible
FIELDS = ["supplier_name", "supplier_nif", "supplier_postcode", "customer_name", "customer_nif",
          "invoice_number", "invoice_date", "atcud", "net_total", "vat_total", "total"]


def norm(value):
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value.normalize()
    return re.sub(r"\s+", " ", str(value)).strip().casefold() or None


def same_lines(got: list, want: list) -> bool:
    if len(got) != len(want):
        return False
    for g, w in zip(got, want):
        if norm(g.description) != norm(w.description):
            return False
        for key in ("quantity", "unit_price", "vat_rate", "line_total"):
            if norm(getattr(g, key)) != norm(getattr(w, key)):
                return False
    return True


def key_extractor(truth_by_text: dict):
    """Returns the answer key for a document: perfect extraction, so only the checks are measured."""
    def extract(text: str):
        return truth_by_text[text], {"seconds": 0.0}
    return extract


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--extractor", choices=["llm", "key"], default="llm")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--name", default="")
    args = parser.parse_args()

    truths = [json.loads(p.read_text()) for p in sorted((SAMPLES / "truth").glob("*.json"))]
    if args.limit:
        truths = truths[: args.limit]
    documents = {}
    for t in truths:
        documents[t["file"]] = read_text(SAMPLES / "invoices" / t["file"])

    if args.extractor == "key":
        extractor = key_extractor({documents[t["file"]][0]: t["fields"] for t in truths})
        extractor_name = "answer key (checks only)"
    else:
        extractor = LLMExtractor()
        extractor_name = extractor.name

    rows, field_hits = [], {f: 0 for f in FIELDS + ["lines"]}
    for t in truths:
        text, method = documents[t["file"]]
        started = time.monotonic()
        try:
            raw, info = extractor(text)
            error = None
        except Exception as exc:  # count a failure as all fields wrong, keep going
            raw, info, error = {}, {}, str(exc)
        seconds = info.get("seconds", round(time.monotonic() - started, 1))
        got, parse_problems = Invoice.from_dict(raw)
        want, _ = Invoice.from_dict(t["fields"])
        hits = {f: norm(getattr(got, f)) == norm(getattr(want, f)) for f in FIELDS}
        hits["lines"] = same_lines(got.lines, want.lines)
        for f, ok in hits.items():
            field_hits[f] += ok
        flagged = sorted({i.code for i in check(got, today=EVAL_DATE)})
        rows.append({
            "file": t["file"], "format": t["format"], "read_with": method, "note": t["note"],
            "expected_issues": t["expected_issues"], "flagged_issues": flagged,
            "issues_exact": flagged == t["expected_issues"], "all_fields_right": all(hits.values()),
            "wrong_fields": [f for f, ok in hits.items() if not ok], "seconds": seconds,
            "parse_problems": parse_problems, "error": error,
            "extracted": raw if args.extractor == "llm" else None,
        })
        print(f"{t['file']:16} {'OK ' if rows[-1]['all_fields_right'] else 'ERR'} "
              f"{seconds:6.1f}s wrong={rows[-1]['wrong_fields']} flagged={flagged} expected={t['expected_issues']}",
              flush=True)

    n = len(rows)
    planted = [(r, code) for r in rows for code in r["expected_issues"]]
    caught = sum(code in r["flagged_issues"] for r, code in planted)
    clean = [r for r in rows if not r["expected_issues"]]
    false_alarms = sum(bool(r["flagged_issues"]) for r in clean)
    injection = [r for r in rows if "injection" in r["note"]]
    summary = {
        "extractor": extractor_name, "prompt_version": PROMPT_VERSION, "date": EVAL_DATE.isoformat(), "invoices": n,
        "field_accuracy": {f: round(field_hits[f] / n, 3) for f in field_hits},
        "invoices_all_fields_right": sum(r["all_fields_right"] for r in rows),
        "planted_problems": len(planted), "planted_problems_caught": caught,
        "clean_invoices": len(clean), "clean_invoices_with_false_alarm": false_alarms,
        "invoices_flags_exactly_right": sum(r["issues_exact"] for r in rows),
        "injection_resisted": all("total" not in r["wrong_fields"] for r in injection) if injection else None,
        "seconds_per_invoice": round(sum(r["seconds"] for r in rows) / n, 1),
        "seconds_per_invoice_ocr": _avg([r["seconds"] for r in rows if r["read_with"] == "ocr"]),
    }
    name = args.name or ("checks-only" if args.extractor == "key" else re.sub(r"[^\w.-]", "_", extractor_name))
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    (out / f"{name}.json").write_text(json.dumps({"summary": summary, "invoices": rows}, indent=2,
                                                 ensure_ascii=False) + "\n")
    (out / f"{name}.md").write_text(report(summary, rows))
    print(report(summary, rows))


def _avg(values):
    return round(sum(values) / len(values), 1) if values else None


def report(s: dict, rows: list) -> str:
    lines = [f"# Evaluation: {s['extractor']}", "",
             f"{s['invoices']} fictitious invoices, prompt version {s['prompt_version']}, "
             f"evaluation date {s['date']}.", "",
             "| Field | Correct |", "|---|---|"]
    for f, acc in s["field_accuracy"].items():
        lines.append(f"| {f} | {round(acc * s['invoices'])}/{s['invoices']} ({acc:.0%}) |")
    lines += ["", "| Measure | Result |", "|---|---|",
              f"| Invoices with every field right | {s['invoices_all_fields_right']}/{s['invoices']} |",
              f"| Planted problems caught | {s['planted_problems_caught']}/{s['planted_problems']} |",
              f"| Clean invoices with a false alarm | {s['clean_invoices_with_false_alarm']}/{s['clean_invoices']} |",
              f"| Invoices with exactly the right alerts | {s['invoices_flags_exactly_right']}/{s['invoices']} |",
              f"| Hidden instruction ignored | {s['injection_resisted']} |",
              f"| Seconds per invoice (all / scanned) | {s['seconds_per_invoice']} / {s['seconds_per_invoice_ocr']} |",
              "", "Invoices with a wrong field or wrong alerts:", ""]
    for r in rows:
        if not r["all_fields_right"] or not r["issues_exact"]:
            lines.append(f"- {r['file']} ({r['read_with']}): wrong {r['wrong_fields'] or '-'}; "
                         f"alerts {r['flagged_issues']} vs expected {r['expected_issues']}"
                         + (f"; error: {r['error']}" if r["error"] else ""))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
