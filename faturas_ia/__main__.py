"""Command line.

    python -m faturas_ia ingest invoice.pdf [more files...]
    python -m faturas_ia serve            # review screen on http://127.0.0.1:8000
    python -m faturas_ia list

Data lives in ./data (ledger.db, inbox/, processed/), or FATURAS_DATA.
"""
from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

from .extract import IMAGE_SUFFIXES, LLMExtractor
from .pipeline import ingest
from .store import Store

SUPPORTED = IMAGE_SUFFIXES | {".pdf"}


def data_dir() -> Path:
    path = Path(os.environ.get("FATURAS_DATA", "data"))
    for sub in ("inbox", "processed"):
        (path / sub).mkdir(parents=True, exist_ok=True)
    return path


def scan_inbox(inbox: Path, processed: Path, store: Store, extractor: LLMExtractor) -> int:
    """Move each new file out of the inbox, then queue it for review."""
    count = 0
    for path in sorted(inbox.iterdir()):
        if path.suffix.lower() not in SUPPORTED:
            continue
        target = processed / path.name
        if target.exists():
            target = processed / f"{path.stem}-{os.urandom(3).hex()}{path.suffix}"
        shutil.move(str(path), target)
        ingest(target, extractor, store, extractor.name)
        count += 1
    return count


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="faturas_ia", description="AI invoice extraction with human approval.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_ingest = sub.add_parser("ingest", help="extract invoices and put them in the review queue")
    p_ingest.add_argument("files", nargs="+")
    p_serve = sub.add_parser("serve", help="open the review screen")
    p_serve.add_argument("--port", type=int, default=8000)
    sub.add_parser("list", help="show the review queue and the ledger")
    args = parser.parse_args(argv)

    data = data_dir()
    store = Store(data / "ledger.db")
    extractor = LLMExtractor()

    if args.command == "ingest":
        for name in args.files:
            pending_id = ingest(Path(name).resolve(), extractor, store, extractor.name)
            item = store.get_pending(pending_id)
            alerts = [i["code"] for i in item["issues"]] + item["parse_problems"]
            print(f"{name}: queued for review ({pending_id}); alerts: {', '.join(alerts) or 'none'}")
    elif args.command == "list":
        for item in store.pending():
            print("pending ", item["id"], Path(item["source_file"]).name, item["extracted"].get("total"))
        for row in store.ledger():
            print("approved", row["id"], row["supplier_nif"], row["invoice_number"], row["total"], row["approved_by"])
    else:
        from .app import serve
        server = serve(store, args.port, inbox=data / "inbox",
                       ingest_file=lambda inbox: scan_inbox(inbox, data / "processed", store, extractor))
        print(f"Review screen: http://127.0.0.1:{args.port}  (drop invoices in {data / 'inbox'})")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
