"""CLI helper: seed a sample baseline CV or run CV tailoring from the terminal."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.config import APPLICATIONS_DIR, ensure_runtime_dirs, get_default_role_slug, load_settings
from src.cv_library import RoleCVLibrary
from src.cv_tailor import build_demo_baseline_payload, compile_payload_with_guardrails
from src.db import Database
from src.llm import create_llm_provider


def cmd_seed_demo() -> None:
    ensure_runtime_dirs()
    settings = load_settings()
    lib = RoleCVLibrary()
    role_slug = get_default_role_slug()
    out_dir = APPLICATIONS_DIR / "_baseline_demo_smoke"
    compiled = compile_payload_with_guardrails(
        payload=build_demo_baseline_payload(),
        output_dir=out_dir,
        settings=settings,
    )
    cached = lib.save_role_cv(
        role_slug=role_slug,
        compiled=compiled,
        source_job_title="Backend Software Engineer",
        source_company="Demo Baseline",
    )
    print(f"Compiled & verified ATS PDF: {cached.pdf_path}")
    print(f"Page count: {compiled.ats_check.page_count} (ATS passed: {compiled.ats_check.passed})")


def cmd_tailor(args: argparse.Namespace) -> None:
    ensure_runtime_dirs()
    settings = load_settings()
    db = Database()
    llm = create_llm_provider(settings, db=db)
    lib = RoleCVLibrary()
    jd_text = Path(args.jd_file).read_text(encoding="utf-8") if args.jd_file else args.jd
    out_dir = APPLICATIONS_DIR / f"cli_{args.role_slug}"
    res = lib.resolve_for_job(
        role_slug=args.role_slug,
        job_title=args.title,
        company=args.company,
        job_description=jd_text,
        key_requirements=[k.strip() for k in args.keywords.split(",") if k.strip()],
        archive_dir=out_dir,
        llm=llm,
        force_regenerate=args.force,
        user_hint=args.hint,
        save_as_role_default=args.save_default,
        settings=settings,
    )
    print(f"CV Source: {res.cv_source} (LLM cost saved: {res.llm_cost_saved})")
    print(f"PDF: {res.pdf_path}")
    print(f"Keyword Gap: {res.keyword_gap.summary_badge}")


def main() -> None:
    parser = argparse.ArgumentParser(description="HireOps ATS LaTeX CV Tailor CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("seed-demo", help="Compile the sample CV template and seed the default role in cv_library/")

    t = sub.add_parser("tailor", help="Resolve or tailor a CV for a job description")
    t.add_argument("--role-slug", required=True, help="Role slug, e.g. backend_engineer or qa_automation_engineer")
    t.add_argument("--title", required=True, help="Job title")
    t.add_argument("--company", required=True, help="Company name")
    t.add_argument("--jd", default="", help="Job description text")
    t.add_argument("--jd-file", default="", help="Path to a text file containing the job description")
    t.add_argument("--keywords", default="", help="Comma-separated key requirements for keyword gap badge")
    t.add_argument("--force", action="store_true", help="Force regenerate even if cached CV exists")
    t.add_argument("--hint", default="", help="Optional regeneration hint")
    t.add_argument("--save-default", action="store_true", help="Save regenerated CV as new role default")

    args = parser.parse_args()
    if args.command == "seed-demo":
        cmd_seed_demo()
    elif args.command == "tailor":
        cmd_tailor(args)


if __name__ == "__main__":
    main()
