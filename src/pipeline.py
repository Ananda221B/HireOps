"""Central agent pipeline orchestrating discovery scans, Stage 1 Greenlight, and Stage 2 CV Regeneration."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from src.appliers.gmail_draft import create_or_update_gmail_draft
from src.appliers.ready_pack import generate_ready_pack
from src.collectors.bdjobs import collect_bdjobs
from src.collectors.company_pages import collect_watched_companies
from src.collectors.linkedin_alerts import collect_linkedin_alerts
from src.collectors.linkedin_public import collect_linkedin_public
from src.config import (
    APPLICATIONS_DIR,
    ensure_runtime_dirs,
    get_default_role_slug,
    load_priorities,
    load_profile,
    load_settings,
)
from src.cv_library import RoleCVLibrary
from src.db import Database
from src.llm import BaseLLMProvider, create_llm_provider
from src.ranker import rank_job


def get_optional_llm(db: Database | None = None) -> BaseLLMProvider | None:
    """Instantiate the configured LLM provider if an API key is present, else return None cleanly."""
    settings = load_settings()
    try:
        return create_llm_provider(settings, db=db)
    except ValueError:
        return None


def _slugify(text: str, max_len: int = 32) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")[:max_len] or "job"


def _build_default_email_subject(job: dict[str, Any], full_name: str) -> str:
    req = (job.get("required_subject") or "").strip()
    if req:
        return (
            req.replace("[Your Name]", full_name)
            .replace("[Name]", full_name)
            .replace("<Your Name>", full_name)
        )
    return f"Application for {job['title']} - {full_name}"


def _build_default_cover_letter(job: dict[str, Any], profile: dict[str, Any]) -> str:
    identity = profile.get("identity", {})
    links = profile.get("links", {})
    education = profile.get("education", {})
    status = profile.get("current_status", {})

    name = identity.get("full_name", "Candidate")
    phone = identity.get("phone", "")
    linkedin = links.get("linkedin", "")
    github = links.get("github", "")
    company = job.get("company", "your team")
    title = job.get("title", "the open role")

    degree = education.get("degree", "")
    university = education.get("university", "")
    current_title = status.get("current_title", "")
    current_company = status.get("current_company", "")

    background_parts: list[str] = []
    if degree and university:
        background_parts.append(f"a {degree} from {university}")
    if current_title and current_company:
        background_parts.append(f"experience as a {current_title} at {current_company}")

    if background_parts:
        intro = (
            f"I am writing to apply for the {title} role at {company}. "
            f"With {' and '.join(background_parts)}, I would be glad to contribute to your team."
        )
    else:
        intro = f"I am writing to apply for the {title} role at {company}."

    contact_lines = [name]
    if phone:
        contact_lines.append(f"Phone: {phone}")
    if linkedin:
        contact_lines.append(f"LinkedIn: {linkedin}")
    if github:
        contact_lines.append(f"GitHub: {github}")

    return (
        f"Dear Hiring Team at {company},\n\n"
        f"{intro}\n\n"
        f"I have attached my tailored CV for your review and would welcome a chance to discuss "
        f"how my background fits {company}.\n\n"
        f"Best regards,\n" + "\n".join(contact_lines)
    )


def run_discovery_scan(
    db: Database,
    sources: list[str] | None = None,
    use_semantic_llm: bool = True,
) -> dict[str, Any]:
    """Run polite job discovery across selected sources (bdjobs, linkedin, companies), rank, and deduplicate."""
    ensure_runtime_dirs()
    selected = set(sources or ["bdjobs", "linkedin", "companies"])
    priorities = load_priorities()
    llm = get_optional_llm(db=db)

    raw_jobs = []
    warnings: list[str] = []
    per_source: dict[str, int] = {}

    if "bdjobs" in selected:
        bd_jobs, bd_warn = collect_bdjobs(max_pages=1, fetch_details=True)
        raw_jobs.extend(bd_jobs)
        warnings.extend(bd_warn)
        per_source["bdjobs"] = len(bd_jobs)

    if "linkedin" in selected:
        li_pub_jobs, li_pub_warn = collect_linkedin_public(priorities=priorities)
        li_alert_jobs, li_alert_warn = collect_linkedin_alerts()
        raw_jobs.extend(li_pub_jobs)
        raw_jobs.extend(li_alert_jobs)
        warnings.extend(li_pub_warn)
        warnings.extend(li_alert_warn)
        per_source["linkedin_public"] = len(li_pub_jobs)
        per_source["linkedin_alert"] = len(li_alert_jobs)

    if "companies" in selected:
        watched = db.list_companies(active_only=True)
        if watched:
            comp_jobs, updates, c_warn = collect_watched_companies(watched, llm=llm)
            raw_jobs.extend(comp_jobs)
            warnings.extend(c_warn)
            per_source["companies"] = len(comp_jobs)
            now_iso = datetime.now(timezone.utc).isoformat()
            for comp_id, upd in updates.items():
                upd["last_checked_at"] = now_iso
                db.update_company(comp_id, upd)
        else:
            per_source["companies"] = 0

    inserted = 0
    duplicates = 0
    for rj in raw_jobs:
        rank = rank_job(
            company=rj.company,
            title=rj.title,
            description=rj.description,
            location=rj.location,
            deadline=rj.deadline,
            priorities=priorities,
            llm=llm,
            use_semantic_llm=use_semantic_llm,
        )
        payload = rj.to_db_dict()
        payload.update(
            {
                "matched_tier": rank.matched_tier,
                "matched_role_slug": rank.matched_role_slug,
                "matched_seed_title": rank.matched_seed_title,
                "match_score": rank.match_score,
                "match_reason": rank.match_reason,
                "deal_breaker_flags": rank.deal_breaker_flags,
                "key_requirements": rank.key_requirements,
            }
        )
        _, created = db.upsert_job(payload)
        if created:
            inserted += 1
        else:
            duplicates += 1

    summary = {
        "fetched_total": len(raw_jobs),
        "inserted_new": inserted,
        "skipped_duplicates": duplicates,
        "per_source": per_source,
        "warnings": warnings,
        "llm_active": llm is not None,
    }
    db.log_event("scan_completed", details=summary)
    return summary


def greenlight_and_prepare_job(
    db: Database,
    job_id: int,
    force_regenerate: bool = False,
    user_hint: str = "",
    save_as_role_default: bool = False,
    llm_override: BaseLLMProvider | None = None,
) -> dict[str, Any]:
    """
    Stage 1 Greenlight (or Stage 2 Regenerate):
    1. Checks Role CV Library cache first ($0 cost on cache hit).
    2. On cache miss or force_regenerate -> calls LLM + ATS LaTeX guardrails.
    3. Saves archive snapshot folder + cover letter + email subject into applications table.
    """
    ensure_runtime_dirs()
    job = db.get_job(job_id)
    if not job:
        raise KeyError(f"Job {job_id} not found.")

    profile = load_profile()
    full_name = profile.get("identity", {}).get("full_name", "Candidate")
    role_slug = job.get("matched_role_slug") or get_default_role_slug()
    llm = llm_override or get_optional_llm(db=db)
    lib = RoleCVLibrary()

    folder_name = f"{date.today().isoformat()}_{job_id}_{_slugify(job['company'], 20)}_{_slugify(job['title'], 24)}"
    archive_dir = APPLICATIONS_DIR / folder_name
    archive_dir.mkdir(parents=True, exist_ok=True)

    # Save immutable job description snapshot for audit trail
    (archive_dir / "job_snapshot.json").write_text(json.dumps(job, indent=2), encoding="utf-8")

    resolution = lib.resolve_for_job(
        role_slug=role_slug,
        job_title=job["title"],
        company=job["company"],
        job_description=job.get("description") or job["title"],
        key_requirements=job.get("key_requirements") or [],
        archive_dir=archive_dir,
        llm=llm,
        force_regenerate=force_regenerate,
        user_hint=user_hint,
        save_as_role_default=save_as_role_default,
    )

    email_subject = _build_default_email_subject(job, full_name)
    cover_letter = _build_default_cover_letter(job, profile)
    (archive_dir / "cover_letter.txt").write_text(
        f"Subject: {email_subject}\n\n{cover_letter}\n",
        encoding="utf-8",
    )

    existing_app = db.get_application_by_job(job_id)
    if existing_app:
        updated = db.update_application(
            int(existing_app["id"]),
            {
                "role_slug": role_slug,
                "cv_source": resolution.cv_source,
                "cv_tex_path": resolution.tex_path,
                "cv_pdf_path": resolution.pdf_path,
                "archive_dir": archive_dir,
                "keyword_coverage": resolution.keyword_gap.to_dict(),
                "cover_letter": cover_letter,
                "email_subject": email_subject,
                "status": "PREPARED",
            },
        )
        app_id = int(existing_app["id"])
    else:
        app_id = db.record_application(
            {
                "job_id": job_id,
                "role_slug": role_slug,
                "cv_source": resolution.cv_source,
                "cv_tex_path": resolution.tex_path,
                "cv_pdf_path": resolution.pdf_path,
                "archive_dir": archive_dir,
                "keyword_coverage": resolution.keyword_gap.to_dict(),
                "cover_letter": cover_letter,
                "email_subject": email_subject,
                "status": "PREPARED",
            }
        )
        updated = db.get_application(app_id)

    # Always generate/refresh the local Ready Pack (PDF + cover letter + quick-copy Q&A + ZIP)
    if updated:
        generate_ready_pack(updated, profile=profile)

    # If regenerating CV for an application that already has a Gmail Draft, auto-refresh that draft's PDF
    gmail_draft_refreshed = False
    if force_regenerate and updated and updated.get("gmail_draft_id") and updated.get("hr_email"):
        try:
            refreshed = create_or_update_gmail_draft(
                to_email=updated["hr_email"],
                subject=updated["email_subject"],
                body_text=updated["cover_letter"],
                pdf_path=Path(updated["cv_pdf_path"]),
                existing_draft_id=updated["gmail_draft_id"],
            )
            updated = db.update_application(app_id, {"gmail_draft_id": refreshed.draft_id})
            gmail_draft_refreshed = True
        except Exception:
            gmail_draft_refreshed = False

    db.update_job_status(job_id, "PREPARED")
    db.log_event(
        "job_regenerated" if force_regenerate else "job_greenlit",
        entity_id=str(job_id),
        details={
            "app_id": app_id,
            "cv_source": resolution.cv_source,
            "llm_cost_saved": resolution.llm_cost_saved,
            "gmail_draft_refreshed": gmail_draft_refreshed,
        },
    )
    return {
        "application": updated,
        "llm_cost_saved": resolution.llm_cost_saved,
        "gmail_draft_refreshed": gmail_draft_refreshed,
        "recent_company_warnings": db.check_recent_company_application(
            job["company"], hr_email=job.get("hr_email", "")
        ),
    }
