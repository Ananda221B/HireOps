"""FastAPI backend powering the personal Bangladesh Tech Job-Hunting AI Agent web GUI."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.appliers.gmail_draft import (
    authorize_gmail_interactive,
    create_or_update_gmail_draft,
    get_gmail_connection_status,
)
from src.appliers.google_form import launch_google_form_prefill
from src.appliers.ready_pack import generate_ready_pack
from src.collectors.common import detect_application_details
from src.collectors.company_pages import test_company_url
from src.collectors.linkedin_public import canonicalize_linkedin_url
from src.collectors.manual_intake import parse_manual_circular
from src.ranker import rank_job
from src.config import (
    PRIORITIES_PATH,
    PROFILE_PATH,
    ROOT_DIR,
    SKILL_WHITELIST_PATH,
    ensure_runtime_dirs,
    load_priorities,
    load_profile,
    load_project_bank,
    load_settings,
    load_skill_whitelist,
    save_yaml,
)
from src.cv_library import RoleCVLibrary
from src.db import Database
from src.pipeline import get_optional_llm, greenlight_and_prepare_job, run_discovery_scan
from src.role_expander import expand_role_title

ensure_runtime_dirs()

app = FastAPI(title="HireOps - Local-First AI Job Agent", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000", "http://127.0.0.1:8000"],
    allow_origin_regex=r"^chrome-extension://[a-z]{32}$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db() -> Database:
    return Database()


# ---- Request Models ----


class ScanRequest(BaseModel):
    sources: list[str] = Field(default_factory=lambda: ["bdjobs", "linkedin", "companies"])
    use_semantic_llm: bool = True


class IntakeCommitRequest(BaseModel):
    source: str = "manual_text"
    source_url: str = ""
    company: str
    title: str
    location: str = "Dhaka, Bangladesh"
    deadline: str | None = None
    apply_method: str = "portal"
    hr_email: str = ""
    required_subject: str = ""
    google_form_url: str = ""
    apply_url: str = ""
    description: str = ""
    key_requirements: list[str] = Field(default_factory=list)
    matched_tier: str = "high"
    matched_role_slug: str = ""
    matched_seed_title: str = ""
    match_score: float = 85.0
    match_reason: str = "Manually added circular"
    deal_breaker_flags: list[str] = Field(default_factory=list)
    greenlight_now: bool = False


class RegenerateRequest(BaseModel):
    user_hint: str = ""
    save_as_role_default: bool = False


class ApplicationStatusRequest(BaseModel):
    status: str
    notes: str = ""


class GmailDraftRequest(BaseModel):
    to_email: str | None = None
    subject: str | None = None
    body_text: str | None = None


class GoogleFormLaunchRequest(BaseModel):
    form_url: str | None = None


class CompanyCreateRequest(BaseModel):
    name: str
    careers_url: str
    fetch_strategy: str = "auto"


class CompanyUpdateRequest(BaseModel):
    name: str | None = None
    careers_url: str | None = None
    active: bool | None = None
    fetch_strategy: str | None = None


class CompanyTestRequest(BaseModel):
    name: str
    careers_url: str


class ExpandRoleRequest(BaseModel):
    seed_title: str


class LinkedInCapturedJob(BaseModel):
    title: str
    company: str = "LinkedIn Employer"
    location: str = "Bangladesh"
    source_url: str = ""
    description: str = ""


class LinkedInCaptureRequest(BaseModel):
    jobs: list[LinkedInCapturedJob] = Field(default_factory=list)


# ---- Health & Overview ----


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    db = get_db()
    settings = load_settings()
    pdflatex = settings.resolve_pdflatex()
    llm_ready = get_optional_llm(db=db) is not None
    lib = RoleCVLibrary()
    gmail_status = get_gmail_connection_status()
    return {
        "status": "ok",
        "llm_provider": settings.llm_provider,
        "llm_ready": llm_ready,
        "fast_model": settings.gemini_fast_model if settings.llm_provider == "gemini" else settings.openai_fast_model,
        "flagship_model": settings.gemini_flagship_model
        if settings.llm_provider == "gemini"
        else settings.openai_flagship_model,
        "pdflatex_ready": pdflatex is not None,
        "pdflatex_path": str(pdflatex) if pdflatex else "",
        "gmail_connected": bool(gmail_status["connected"]),
        "gmail_account": gmail_status["account_email"],
        "usage": {
            "fast_used": db.get_daily_usage("fast"),
            "fast_cap": settings.max_fast_calls_per_day,
            "flagship_used": db.get_daily_usage("flagship"),
            "flagship_cap": settings.max_flagship_calls_per_day,
        },
        "counts": db.get_dashboard_counts(),
        "cached_roles_count": len(lib.list_roles()),
    }


# ---- Jobs & Scanning ----


@app.get("/api/jobs")
def api_list_jobs(
    tier: str | None = None,
    status: str | None = "NEW",
    q: str = "",
) -> dict[str, Any]:
    db = get_db()
    tier_filter = None if (not tier or tier == "all") else tier
    status_filter = None if (not status or status == "all") else status
    jobs = db.list_jobs(tier=tier_filter, status=status_filter, limit=250)
    if q.strip():
        needle = q.strip().lower()
        jobs = [
            j
            for j in jobs
            if needle in j["title"].lower()
            or needle in j["company"].lower()
            or needle in (j.get("description") or "").lower()
        ]
    return {"jobs": jobs, "counts": db.get_dashboard_counts()}


@app.post("/api/scan")
def api_run_scan(req: ScanRequest) -> dict[str, Any]:
    db = get_db()
    result = run_discovery_scan(db=db, sources=req.sources, use_semantic_llm=req.use_semantic_llm)
    result["counts"] = db.get_dashboard_counts()
    return result


@app.post("/api/jobs/{job_id}/skip")
def api_skip_job(job_id: int) -> dict[str, Any]:
    db = get_db()
    if not db.get_job(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    db.update_job_status(job_id, "SKIPPED")
    return {"ok": True, "counts": db.get_dashboard_counts()}


@app.post("/api/jobs/{job_id}/restore")
def api_restore_job(job_id: int) -> dict[str, Any]:
    db = get_db()
    if not db.get_job(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    db.update_job_status(job_id, "NEW")
    return {"ok": True, "counts": db.get_dashboard_counts()}


@app.post("/api/jobs/{job_id}/greenlight")
def api_greenlight_job(job_id: int) -> dict[str, Any]:
    db = get_db()
    try:
        res = greenlight_and_prepare_job(db=db, job_id=job_id)
        res["counts"] = db.get_dashboard_counts()
        return res
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---- Manual Circular Intake (Image / URL / PDF / Text) ----


@app.post("/api/intake/parse")
async def api_intake_parse(
    text: str = Form(default=""),
    url: str = Form(default=""),
    file: UploadFile | None = File(default=None),
) -> dict[str, Any]:
    db = get_db()
    llm = get_optional_llm(db=db)
    file_bytes: bytes | None = None
    file_mime = ""
    if file is not None:
        file_bytes = await file.read()
        file_mime = file.content_type or ""
    try:
        parsed = parse_manual_circular(
            text=text,
            url=url,
            file_bytes=file_bytes,
            file_mime=file_mime,
            llm=llm,
        )
        return {"parsed": parsed}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/intake/commit")
def api_intake_commit(req: IntakeCommitRequest) -> dict[str, Any]:
    db = get_db()
    data = req.model_dump(exclude={"greenlight_now"})
    job_id, created = db.upsert_job(data)
    if not created:
        db.update_job_fields(job_id, data)

    prepared = None
    if req.greenlight_now:
        try:
            prepared = greenlight_and_prepare_job(db=db, job_id=job_id)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Saved job #{job_id}, but CV prep failed: {exc}") from exc

    return {
        "job_id": job_id,
        "created": created,
        "job": db.get_job(job_id),
        "prepared": prepared,
        "counts": db.get_dashboard_counts(),
    }


@app.post("/api/intake/linkedin-capture")
def api_linkedin_extension_capture(req: LinkedInCaptureRequest) -> dict[str, Any]:
    """Receive 1-click captured jobs from the personal Chrome Extension (zero bot risk, CSP-free)."""
    db = get_db()
    priorities = load_priorities()
    inserted_new = 0
    enriched_existing = 0
    skipped_duplicates = 0
    captured_ids: list[int] = []

    for item in req.jobs:
        title = item.title.strip()
        if not title:
            continue
        company = item.company.strip() or "LinkedIn Employer"
        canonical_url, _ = canonicalize_linkedin_url(item.source_url)
        desc = (item.description or "").strip()[:7000]
        apply_info = detect_application_details(desc, fallback_url=canonical_url)

        rank = rank_job(
            company=company,
            title=title,
            description=desc,
            location=item.location or "Bangladesh",
            priorities=priorities,
            use_semantic_llm=False,
        )
        # Keep user-captured LinkedIn jobs visible even if heuristic classified as filtered -> place in low
        matched_tier = rank.matched_tier if rank.matched_tier != "filtered" else "low"
        payload = {
            "source": "linkedin_extension",
            "source_url": canonical_url,
            "company": company,
            "title": title,
            "location": item.location or "Bangladesh",
            "description": desc,
            "apply_method": apply_info["apply_method"],
            "hr_email": apply_info["hr_email"],
            "required_subject": apply_info["required_subject"],
            "google_form_url": apply_info["google_form_url"],
            "apply_url": apply_info["apply_url"] or canonical_url,
            "matched_tier": matched_tier,
            "matched_role_slug": rank.matched_role_slug or "sqa_engineer",
            "matched_seed_title": rank.matched_seed_title,
            "match_score": rank.match_score,
            "match_reason": rank.match_reason or "Captured via LinkedIn Chrome Extension",
            "deal_breaker_flags": rank.deal_breaker_flags,
            "key_requirements": rank.key_requirements,
        }
        job_id, created = db.upsert_job(payload)
        captured_ids.append(job_id)
        if created:
            inserted_new += 1
        else:
            existing = db.get_job(job_id)
            if existing and len(desc) > len(existing.get("description") or "") + 40:
                db.update_job_fields(
                    job_id,
                    {
                        "description": desc,
                        "apply_method": apply_info["apply_method"],
                        "hr_email": apply_info["hr_email"] or existing.get("hr_email", ""),
                        "required_subject": apply_info["required_subject"] or existing.get("required_subject", ""),
                        "google_form_url": apply_info["google_form_url"] or existing.get("google_form_url", ""),
                        "key_requirements": rank.key_requirements or existing.get("key_requirements", []),
                        "match_score": max(float(existing.get("match_score") or 0.0), rank.match_score),
                    },
                )
                enriched_existing += 1
            else:
                skipped_duplicates += 1

    db.log_event(
        "linkedin_extension_capture",
        details={
            "received": len(req.jobs),
            "inserted_new": inserted_new,
            "enriched_existing": enriched_existing,
            "skipped_duplicates": skipped_duplicates,
        },
    )
    return {
        "received": len(req.jobs),
        "inserted_new": inserted_new,
        "enriched_existing": enriched_existing,
        "skipped_duplicates": skipped_duplicates,
        "job_ids": captured_ids,
        "counts": db.get_dashboard_counts(),
    }


# ---- Stage 2 Review Studio & Applications ----


@app.get("/api/applications")
def api_list_applications(status: str | None = None) -> dict[str, Any]:
    db = get_db()
    st = None if (not status or status == "all") else status
    return {"applications": db.list_applications(status=st)}


@app.get("/api/applications/{app_id}/pdf")
def api_application_pdf(app_id: int) -> FileResponse:
    db = get_db()
    item = db.get_application(app_id)
    if not item:
        raise HTTPException(status_code=404, detail="Application not found")
    pdf_path = Path(item["cv_pdf_path"])
    if not pdf_path.is_file():
        raise HTTPException(status_code=404, detail="Compiled PDF file missing on disk")
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{pdf_path.name}"'},
    )


@app.get("/api/applications/{app_id}/tex")
def api_application_tex(app_id: int) -> dict[str, Any]:
    db = get_db()
    item = db.get_application(app_id)
    if not item:
        raise HTTPException(status_code=404, detail="Application not found")
    tex_path = Path(item["cv_tex_path"])
    tex_content = tex_path.read_text(encoding="utf-8") if tex_path.is_file() else ""
    return {"tex_content": tex_content, "tex_path": str(tex_path)}


@app.post("/api/applications/{app_id}/regenerate")
def api_regenerate_application_cv(app_id: int, req: RegenerateRequest) -> dict[str, Any]:
    db = get_db()
    item = db.get_application(app_id)
    if not item:
        raise HTTPException(status_code=404, detail="Application not found")
    try:
        res = greenlight_and_prepare_job(
            db=db,
            job_id=int(item["job_id"]),
            force_regenerate=True,
            user_hint=req.user_hint,
            save_as_role_default=req.save_as_role_default,
        )
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/applications/{app_id}/status")
def api_update_application_status(app_id: int, req: ApplicationStatusRequest) -> dict[str, Any]:
    db = get_db()
    item = db.get_application(app_id)
    if not item:
        raise HTTPException(status_code=404, detail="Application not found")
    updated = db.update_application(app_id, {"status": req.status, "notes": req.notes})
    if req.status.upper() in ("APPLIED", "INTERVIEW", "OFFER", "REJECTED"):
        db.update_job_status(int(item["job_id"]), req.status.upper())
    elif req.status.upper() == "PREPARED":
        db.update_job_status(int(item["job_id"]), "PREPARED")
    return {"application": updated, "counts": db.get_dashboard_counts()}


@app.get("/api/analytics")
def api_analytics() -> dict[str, Any]:
    db = get_db()
    return db.get_analytics()


@app.post("/api/system/shutdown")
def api_system_shutdown() -> dict[str, Any]:
    """Cleanly stop the local desktop-app background server on user click."""
    def _exit_soon() -> None:
        time.sleep(0.35)
        os._exit(0)

    threading.Thread(target=_exit_soon, daemon=True).start()
    return {"ok": True, "message": "Shutting down local HireOps server."}


# ---- Phase 3: Gmail API Drafts, Visible Google Form Pre-Filler & Ready Packs ----


@app.get("/api/gmail/status")
def api_gmail_status() -> dict[str, Any]:
    return get_gmail_connection_status()


@app.post("/api/gmail/connect")
def api_gmail_connect() -> dict[str, Any]:
    try:
        return authorize_gmail_interactive()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/applications/{app_id}/gmail-draft")
def api_create_gmail_draft(app_id: int, req: GmailDraftRequest | None = None) -> dict[str, Any]:
    db = get_db()
    item = db.get_application(app_id)
    if not item:
        raise HTTPException(status_code=404, detail="Application not found")

    to_email = (req.to_email if req and req.to_email is not None else item.get("hr_email") or "").strip()
    subject = (req.subject if req and req.subject is not None else item.get("email_subject") or "").strip()
    body_text = req.body_text if req and req.body_text is not None else (item.get("cover_letter") or "")

    try:
        draft_res = create_or_update_gmail_draft(
            to_email=to_email,
            subject=subject,
            body_text=body_text,
            pdf_path=Path(item["cv_pdf_path"]),
            existing_draft_id=item.get("gmail_draft_id") or "",
        )
        updated = db.update_application(
            app_id,
            {
                "gmail_draft_id": draft_res.draft_id,
                "email_subject": draft_res.subject,
                "cover_letter": body_text,
            },
        )
        db.log_event(
            "gmail_draft_prepared",
            entity_id=str(app_id),
            details={"draft_id": draft_res.draft_id, "to": draft_res.to_email, "updated": draft_res.updated_existing},
        )
        return {
            "application": updated,
            "draft": {
                "draft_id": draft_res.draft_id,
                "to_email": draft_res.to_email,
                "subject": draft_res.subject,
                "pdf_filename": draft_res.pdf_filename,
                "draft_url": draft_res.draft_url,
                "updated_existing": draft_res.updated_existing,
            },
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/applications/{app_id}/google-form")
def api_launch_google_form(app_id: int, req: GoogleFormLaunchRequest | None = None) -> dict[str, Any]:
    db = get_db()
    item = db.get_application(app_id)
    if not item:
        raise HTTPException(status_code=404, detail="Application not found")

    form_url = (
        req.form_url if req and req.form_url is not None else (item.get("google_form_url") or item.get("apply_url") or "")
    ).strip()
    try:
        report = launch_google_form_prefill(
            form_url=form_url,
            pdf_path=Path(item["cv_pdf_path"]),
        )
        db.log_event(
            "google_form_prefilled",
            entity_id=str(app_id),
            details={
                "form_url": form_url,
                "filled_count": len(report.filled_fields),
                "flagged_count": len(report.flagged_unknown_fields),
            },
        )
        return {"report": report.to_dict()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/applications/{app_id}/ready-pack.zip")
def api_download_ready_pack(app_id: int) -> FileResponse:
    db = get_db()
    item = db.get_application(app_id)
    if not item:
        raise HTTPException(status_code=404, detail="Application not found")
    try:
        pack = generate_ready_pack(item)
        return FileResponse(
            path=str(pack.zip_path),
            media_type="application/zip",
            filename=f"{item['company']}_{item['role_slug']}_ready_pack.zip".replace(" ", "_"),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/applications/{app_id}/open-folder")
def api_open_archive_folder(app_id: int) -> dict[str, Any]:
    db = get_db()
    item = db.get_application(app_id)
    if not item:
        raise HTTPException(status_code=404, detail="Application not found")
    pack = generate_ready_pack(item)
    if hasattr(os, "startfile"):
        os.startfile(str(pack.pack_dir))  # type: ignore[attr-defined]
    return {"ok": True, "path": str(pack.pack_dir)}


# ---- Role CV Library ----


@app.get("/api/cv-library")
def api_list_cv_library() -> dict[str, Any]:
    lib = RoleCVLibrary()
    entries = []
    for item in lib.list_roles():
        entries.append(
            {
                "role_slug": item.role_slug,
                "is_fresh": item.is_fresh,
                "page_count": item.metadata.get("page_count", 2),
                "source_job_title": item.metadata.get("source_job_title", ""),
                "source_company": item.metadata.get("source_company", ""),
                "updated_at": item.metadata.get("updated_at", ""),
                "payload": item.metadata.get("payload", {}),
            }
        )
    return {"roles": entries}


@app.get("/api/cv-library/{role_slug}/pdf")
def api_cv_library_pdf(role_slug: str) -> FileResponse:
    lib = RoleCVLibrary()
    entry = lib.get_cached(role_slug)
    if not entry or not entry.pdf_path.is_file():
        raise HTTPException(status_code=404, detail="Cached role CV not found")
    return FileResponse(
        path=str(entry.pdf_path),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{role_slug}_CV.pdf"'},
    )


# ---- Unlimited Company Watchlist ----


@app.get("/api/companies")
def api_list_companies() -> dict[str, Any]:
    db = get_db()
    return {"companies": db.list_companies()}


@app.post("/api/companies")
def api_add_company(req: CompanyCreateRequest) -> dict[str, Any]:
    db = get_db()
    comp = db.add_company(req.name, req.careers_url, req.fetch_strategy)
    return {"company": comp, "counts": db.get_dashboard_counts()}


@app.post("/api/companies/test")
def api_test_company(req: CompanyTestRequest) -> dict[str, Any]:
    db = get_db()
    llm = get_optional_llm(db=db)
    res = test_company_url(req.name, req.careers_url, llm=llm)
    return {
        "ok": res.ok,
        "detected_strategy": res.detected_strategy,
        "job_count": res.job_count,
        "sample_jobs": res.sample_jobs,
        "message": res.message,
    }


@app.patch("/api/companies/{company_id}")
def api_update_company(company_id: int, req: CompanyUpdateRequest) -> dict[str, Any]:
    db = get_db()
    fields: dict[str, Any] = {}
    if req.name is not None:
        fields["name"] = req.name
    if req.careers_url is not None:
        fields["careers_url"] = req.careers_url
    if req.active is not None:
        fields["active"] = 1 if req.active else 0
    if req.fetch_strategy is not None:
        fields["fetch_strategy"] = req.fetch_strategy
    updated = db.update_company(company_id, fields)
    if not updated:
        raise HTTPException(status_code=404, detail="Company not found")
    return {"company": updated, "counts": db.get_dashboard_counts()}


@app.delete("/api/companies/{company_id}")
def api_delete_company(company_id: int) -> dict[str, Any]:
    db = get_db()
    db.delete_company(company_id)
    return {"ok": True, "counts": db.get_dashboard_counts()}


# ---- Configs: 3-Tier Priorities + Role Auto-Expansion, Skills, Projects, Profile ----


@app.get("/api/config/priorities")
def api_get_priorities() -> dict[str, Any]:
    return load_priorities().model_dump()


@app.put("/api/config/priorities")
def api_save_priorities(payload: dict[str, Any]) -> dict[str, Any]:
    from src.config import PrioritiesConfig

    validated = PrioritiesConfig.model_validate(payload)
    save_yaml(PRIORITIES_PATH, validated.model_dump())
    return validated.model_dump()


@app.post("/api/config/priorities/expand-role")
def api_expand_role(req: ExpandRoleRequest) -> dict[str, Any]:
    db = get_db()
    llm = get_optional_llm(db=db)
    expanded = expand_role_title(req.seed_title, llm=llm)
    return expanded.model_dump()


@app.get("/api/config/skills")
def api_get_skills() -> dict[str, Any]:
    return load_skill_whitelist().model_dump()


@app.put("/api/config/skills")
def api_save_skills(payload: dict[str, Any]) -> dict[str, Any]:
    from src.config import SkillWhitelistConfig

    validated = SkillWhitelistConfig.model_validate(payload)
    save_yaml(SKILL_WHITELIST_PATH, validated.model_dump())
    return validated.model_dump()


@app.get("/api/config/projects")
def api_get_projects() -> dict[str, Any]:
    return {"projects": [p.model_dump() for p in load_project_bank()]}


@app.get("/api/config/profile")
def api_get_profile() -> dict[str, Any]:
    return load_profile()


@app.put("/api/config/profile")
def api_save_profile(payload: dict[str, Any]) -> dict[str, Any]:
    save_yaml(PROFILE_PATH, payload)
    return payload


# ---- Serve Compiled Minimalist Frontend SPA ----

FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found")
        target = FRONTEND_DIST / full_path
        if full_path and target.is_file():
            return FileResponse(str(target))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
