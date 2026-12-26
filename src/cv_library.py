"""Role-Based CV Cache (cv_library/) with SHA-256 staleness guard, free keyword-gap check, and Stage 2 regenerate."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from src.config import (
    CV_LIBRARY_DIR,
    PROJECT_BANK_EXAMPLE_PATH,
    PROJECT_BANK_PATH,
    SKILL_WHITELIST_EXAMPLE_PATH,
    SKILL_WHITELIST_PATH,
    AppSettings,
    ProjectEntry,
    SkillWhitelistConfig,
    get_master_template_path,
    load_profile,
    load_project_bank,
    load_settings,
    load_skill_whitelist,
    make_cv_base_name,
    resolve_config_path,
    sha256_file,
)
from src.cv_tailor import CompiledCVResult, TailoredCVPayload, tailor_cv_for_job
from src.llm.base import BaseLLMProvider


def compute_base_cv_fingerprint(
    template_path: Path | None = None,
    whitelist_path: Path | None = None,
    project_bank_path: Path | None = None,
) -> str:
    """Combined SHA-256 fingerprint of master CV template + truth banks for automatic cache invalidation."""
    tpl = template_path or get_master_template_path()
    wl = whitelist_path or resolve_config_path(SKILL_WHITELIST_PATH, SKILL_WHITELIST_EXAMPLE_PATH)
    pb = project_bank_path or resolve_config_path(PROJECT_BANK_PATH, PROJECT_BANK_EXAMPLE_PATH)
    h = hashlib.sha256()
    for p in (tpl, wl, pb):
        if p.is_file():
            h.update(sha256_file(p).encode("ascii"))
    return h.hexdigest()


@dataclass
class CachedRoleCV:
    role_slug: str
    tex_path: Path
    pdf_path: Path
    metadata: dict[str, Any]
    is_fresh: bool


@dataclass
class KeywordGapReport:
    matched_keywords: list[str]
    missing_keywords: list[str]
    coverage_ratio: float
    summary_badge: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "matched_keywords": self.matched_keywords,
            "missing_keywords": self.missing_keywords,
            "coverage_ratio": round(self.coverage_ratio, 3),
            "summary_badge": self.summary_badge,
        }


@dataclass
class JobCVResolution:
    role_slug: str
    cv_source: str  # "cached_role" | "fresh_role_cache" | "regenerated_job_specific"
    tex_path: Path
    pdf_path: Path
    payload: dict[str, Any]
    keyword_gap: KeywordGapReport
    llm_cost_saved: bool


def compute_keyword_gap(cv_text_or_pdf: str | Path, key_requirements: list[str]) -> KeywordGapReport:
    """Zero-cost pure-Python ATS keyword coverage check comparing job requirements against a CV PDF."""
    if isinstance(cv_text_or_pdf, Path):
        reader = PdfReader(str(cv_text_or_pdf))
        cv_text = "\n".join((p.extract_text() or "") for p in reader.pages)
    else:
        cv_text = cv_text_or_pdf

    norm_cv = re.sub(r"\s+", " ", cv_text).lower()
    cleaned_reqs: list[str] = []
    seen: set[str] = set()
    for req in key_requirements:
        r = (req or "").strip()
        if r and r.lower() not in seen:
            seen.add(r.lower())
            cleaned_reqs.append(r)

    if not cleaned_reqs:
        return KeywordGapReport(
            matched_keywords=[],
            missing_keywords=[],
            coverage_ratio=1.0,
            summary_badge="No specific keywords extracted",
        )

    matched: list[str] = []
    missing: list[str] = []
    for req in cleaned_reqs:
        pattern = re.escape(req.lower())
        if re.search(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", norm_cv):
            matched.append(req)
        else:
            missing.append(req)

    ratio = len(matched) / len(cleaned_reqs)
    if missing:
        miss_preview = ", ".join(missing[:4])
        badge = f"Covers {len(matched)}/{len(cleaned_reqs)} key skills — missing: {miss_preview}"
    else:
        badge = f"Covers all {len(cleaned_reqs)}/{len(cleaned_reqs)} key skills"

    return KeywordGapReport(
        matched_keywords=matched,
        missing_keywords=missing,
        coverage_ratio=ratio,
        summary_badge=badge,
    )


class RoleCVLibrary:
    """Manages reusable role-based CVs under cv_library/<role_slug>/."""

    def __init__(
        self,
        library_dir: Path = CV_LIBRARY_DIR,
        template_path: Path | None = None,
        whitelist_path: Path | None = None,
        project_bank_path: Path | None = None,
    ) -> None:
        self.library_dir = Path(library_dir)
        self.library_dir.mkdir(parents=True, exist_ok=True)
        self.template_path = Path(template_path) if template_path else get_master_template_path()
        self.whitelist_path = (
            Path(whitelist_path)
            if whitelist_path
            else resolve_config_path(SKILL_WHITELIST_PATH, SKILL_WHITELIST_EXAMPLE_PATH)
        )
        self.project_bank_path = (
            Path(project_bank_path)
            if project_bank_path
            else resolve_config_path(PROJECT_BANK_PATH, PROJECT_BANK_EXAMPLE_PATH)
        )

    def current_fingerprint(self) -> str:
        return compute_base_cv_fingerprint(
            template_path=self.template_path,
            whitelist_path=self.whitelist_path,
            project_bank_path=self.project_bank_path,
        )

    def _role_dir(self, role_slug: str) -> Path:
        safe_slug = re.sub(r"[^a-z0-9_-]+", "_", role_slug.strip().lower()).strip("_") or "general"
        return self.library_dir / safe_slug

    def get_cached(self, role_slug: str) -> CachedRoleCV | None:
        rdir = self._role_dir(role_slug)
        tex_path = rdir / "cv.tex"
        pdf_path = rdir / "cv.pdf"
        meta_path = rdir / "metadata.json"
        if not (tex_path.is_file() and pdf_path.is_file() and meta_path.is_file()):
            return None
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        is_fresh = metadata.get("base_fingerprint") == self.current_fingerprint()
        return CachedRoleCV(
            role_slug=role_slug,
            tex_path=tex_path,
            pdf_path=pdf_path,
            metadata=metadata,
            is_fresh=is_fresh,
        )

    def list_roles(self) -> list[CachedRoleCV]:
        items: list[CachedRoleCV] = []
        for subdir in sorted(self.library_dir.iterdir()):
            if subdir.is_dir():
                entry = self.get_cached(subdir.name)
                if entry:
                    items.append(entry)
        return items

    def save_role_cv(
        self,
        role_slug: str,
        compiled: CompiledCVResult,
        source_job_title: str = "",
        source_company: str = "",
    ) -> CachedRoleCV:
        rdir = self._role_dir(role_slug)
        rdir.mkdir(parents=True, exist_ok=True)
        tex_dest = rdir / "cv.tex"
        pdf_dest = rdir / "cv.pdf"
        meta_dest = rdir / "metadata.json"

        shutil.copy2(compiled.tex_path, tex_dest)
        shutil.copy2(compiled.pdf_path, pdf_dest)
        metadata = {
            "role_slug": role_slug,
            "base_fingerprint": self.current_fingerprint(),
            "page_count": compiled.ats_check.page_count,
            "source_job_title": source_job_title,
            "source_company": source_company,
            "payload": compiled.payload.model_dump(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        meta_dest.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        return CachedRoleCV(
            role_slug=role_slug,
            tex_path=tex_dest,
            pdf_path=pdf_dest,
            metadata=metadata,
            is_fresh=True,
        )

    def resolve_for_job(
        self,
        role_slug: str,
        job_title: str,
        company: str,
        job_description: str,
        key_requirements: list[str],
        archive_dir: Path,
        llm: BaseLLMProvider | None = None,
        force_regenerate: bool = False,
        user_hint: str = "",
        save_as_role_default: bool = False,
        settings: AppSettings | None = None,
        whitelist: SkillWhitelistConfig | None = None,
        project_bank: list[ProjectEntry] | None = None,
        profile: dict[str, Any] | None = None,
    ) -> JobCVResolution:
        """
        Cache-first CV resolution:
        1. If not force_regenerate and a fresh cached CV exists for role_slug -> reuse at $0 cost.
        2. Otherwise -> run Gemini Pro tailoring + guardrails, copy to archive_dir, and optionally save to library.
        """
        archive_dir.mkdir(parents=True, exist_ok=True)
        cached = self.get_cached(role_slug)

        if not force_regenerate and cached is not None and cached.is_fresh:
            base_name = make_cv_base_name(profile)
            arch_tex = archive_dir / f"{base_name}.tex"
            arch_pdf = archive_dir / f"{base_name}.pdf"
            shutil.copy2(cached.tex_path, arch_tex)
            shutil.copy2(cached.pdf_path, arch_pdf)
            gap = compute_keyword_gap(arch_pdf, key_requirements)
            return JobCVResolution(
                role_slug=role_slug,
                cv_source="cached_role",
                tex_path=arch_tex,
                pdf_path=arch_pdf,
                payload=cached.metadata.get("payload", {}),
                keyword_gap=gap,
                llm_cost_saved=True,
            )

        if llm is None:
            raise ValueError(
                f"No fresh cached CV found for role '{role_slug}' and no LLM provider was supplied."
            )

        compiled = tailor_cv_for_job(
            llm=llm,
            job_title=job_title,
            company=company,
            job_description=job_description,
            output_dir=archive_dir,
            user_hint=user_hint,
            template_path=self.template_path,
            whitelist=whitelist or load_skill_whitelist(self.whitelist_path),
            project_bank=project_bank or load_project_bank(self.project_bank_path),
            settings=settings or load_settings(),
            profile=profile or load_profile(),
        )

        # Save to library automatically on first cache miss / stale cache, or when user checks "save as role default"
        should_update_cache = (cached is None) or (not cached.is_fresh) or save_as_role_default
        if should_update_cache:
            self.save_role_cv(
                role_slug=role_slug,
                compiled=compiled,
                source_job_title=job_title,
                source_company=company,
            )

        gap = compute_keyword_gap(compiled.pdf_path, key_requirements)
        cv_source = "regenerated_job_specific" if force_regenerate else "fresh_role_cache"
        return JobCVResolution(
            role_slug=role_slug,
            cv_source=cv_source,
            tex_path=compiled.tex_path,
            pdf_path=compiled.pdf_path,
            payload=compiled.payload.model_dump(),
            keyword_gap=gap,
            llm_cost_saved=False,
        )
