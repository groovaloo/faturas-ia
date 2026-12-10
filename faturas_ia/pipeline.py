"""One invoice in, one item in the review queue out. Nothing is approved here."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from .extract import read_text
from .model import Invoice
from .store import Store

# An extractor takes document text and returns (raw_dict, info). LLMExtractor is one.
Extractor = Callable[[str], tuple[dict, dict]]


def ingest(path: str | Path, extractor: Extractor, store: Store, extractor_name: str = "") -> str:
    text, method = read_text(path)
    try:
        raw, _info = extractor(text)
        problems: list[str] = []
    except Exception as error:  # a model failure must still reach a person, not vanish
        raw, problems = {}, [f"extraction failed: {error}"]
    invoice, parse_problems = Invoice.from_dict(raw)
    issues = store.review_issues(invoice)
    return store.add_pending(str(path), raw, problems + parse_problems, issues,
                             read_method=method, extractor=extractor_name)
