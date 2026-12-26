"""CLI entrypoint for on-demand or Windows Task Scheduler daily job discovery scans."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from src.config import DATA_DIR, ensure_runtime_dirs
from src.db import Database
from src.pipeline import run_discovery_scan


def run_scan_cli(sources: list[str], use_semantic_llm: bool = True, log_file: Path | None = None) -> dict:
    ensure_runtime_dirs()
    db = Database()
    summary = run_discovery_scan(db=db, sources=sources, use_semantic_llm=use_semantic_llm)

    log_path = log_file or (DATA_DIR / "scan_history.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = (
        f"[{stamp}] sources={','.join(sources)} fetched={summary['fetched_total']} "
        f"new={summary['inserted_new']} duplicates={summary['skipped_duplicates']} "
        f"warnings={len(summary['warnings'])}\n"
    )
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(line)
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="HireOps - Daily Job Discovery Scanner CLI")
    parser.add_argument(
        "--sources",
        default="bdjobs,linkedin,companies",
        help="Comma-separated sources to scan: bdjobs,linkedin,companies",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Skip semantic LLM classification and use fast deterministic role-alias matching only",
    )
    parser.add_argument("--json", action="store_true", help="Print full JSON summary to stdout")
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    sources = [s.strip().lower() for s in args.sources.split(",") if s.strip()]
    summary = run_scan_cli(sources=sources, use_semantic_llm=not args.no_llm)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"Scan complete: fetched={summary['fetched_total']}, "
            f"new={summary['inserted_new']}, duplicates={summary['skipped_duplicates']}"
        )
        if summary["warnings"]:
            print("Warnings:")
            for w in summary["warnings"]:
                print(f"  - {w}")


if __name__ == "__main__":
    main()
