"""Ready Pack generator for BDJobs Apply, LinkedIn Easy Apply, custom ATS portals, and local audit archives."""

from __future__ import annotations

import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.config import load_profile


@dataclass
class ReadyPackResult:
    pack_dir: Path
    zip_path: Path
    pdf_path: Path
    files_created: list[str]


def generate_ready_pack(
    application: dict[str, Any],
    profile: dict[str, Any] | None = None,
) -> ReadyPackResult:
    """
    Build a neat copy-paste Ready Pack folder + ZIP archive containing:
    - Verified ATS PDF CV
    - cover_letter.txt (with exact email subject)
    - quick_copy_profile.txt (canonical answers for portal forms: phone, LinkedIn, GitHub, CGPA, salary, notice)
    - open_apply_link.url (Windows shortcut straight to the job / portal / form)
    """
    prof = profile or load_profile()
    archive_dir = Path(application["archive_dir"])
    pack_dir = archive_dir / "ready_pack"
    pack_dir.mkdir(parents=True, exist_ok=True)

    src_pdf = Path(application["cv_pdf_path"])
    if not src_pdf.is_file():
        raise FileNotFoundError(f"Compiled PDF missing: {src_pdf}")

    dest_pdf = pack_dir / src_pdf.name
    shutil.copy2(src_pdf, dest_pdf)

    created_files: list[str] = [dest_pdf.name]

    # Cover letter & subject
    cover_path = pack_dir / "cover_letter.txt"
    cover_lines = []
    if application.get("hr_email"):
        cover_lines.append(f"To: {application['hr_email']}")
    cover_lines.append(f"Subject: {application.get('email_subject', '')}")
    cover_lines.append("")
    cover_lines.append(application.get("cover_letter", ""))
    cover_path.write_text("\n".join(cover_lines).strip() + "\n", encoding="utf-8")
    created_files.append(cover_path.name)

    # Quick-copy canonical answers for BDJobs / LinkedIn / Greenhouse / Lever / custom ATS
    ident = prof.get("identity", {})
    links = prof.get("links", {})
    edu = prof.get("education", {})
    cur = prof.get("current_status", {})
    qa_text = "\n".join(
        [
            f"=== QUICK-COPY PORTAL ANSWERS ({application.get('company', '')} — {application.get('title', '')}) ===",
            f"Full Name:           {ident.get('full_name', '')}",
            f"Email:               {ident.get('email', '')}",
            f"Phone:               {ident.get('phone', '')}",
            f"Location:            {ident.get('location', '')}",
            f"Address:             {ident.get('address', '')}",
            f"LinkedIn:            {links.get('linkedin', '')}",
            f"GitHub:              {links.get('github', '')}",
            f"Behance:             {links.get('behance', '')}",
            f"Portfolio:           {links.get('portfolio', '')}",
            f"University:          {edu.get('university', '')}",
            f"Degree:              {edu.get('degree', '')}",
            f"Graduation Year:     {edu.get('graduation_year', '')}",
            f"CGPA:                {edu.get('cgpa', '')}",
            f"Current Company:     {cur.get('current_company', '')}",
            f"Current Title:       {cur.get('current_title', '')}",
            f"Experience (Years):  {cur.get('years_of_experience', '')}",
            f"Notice Period:       {cur.get('notice_period', '') or '(Not set yet in profile.yaml)'}",
            f"Expected Salary BDT: {cur.get('expected_salary_bdt', '') or '(Not set yet in profile.yaml)'}",
            f"Current Salary BDT:  {cur.get('current_salary_bdt', '') or '(Not set yet in profile.yaml)'}",
            f"Work Mode:           {cur.get('preferred_work_mode', '')}",
            "",
            f"Apply URL:           {application.get('google_form_url') or application.get('apply_url') or application.get('source_url') or ''}",
            f"CV Source:           {application.get('cv_source', '')} ({application.get('role_slug', '')})",
        ]
    )
    qa_path = pack_dir / "quick_copy_profile.txt"
    qa_path.write_text(qa_text + "\n", encoding="utf-8")
    created_files.append(qa_path.name)

    # Windows clickable shortcut (.url)
    apply_url = (
        application.get("google_form_url")
        or application.get("apply_url")
        or application.get("source_url")
        or ""
    ).strip()
    if apply_url.startswith(("http://", "https://")):
        shortcut_path = pack_dir / "open_apply_link.url"
        shortcut_path.write_text(f"[InternetShortcut]\nURL={apply_url}\n", encoding="utf-8")
        created_files.append(shortcut_path.name)

    # Bundle into a single downloadable ZIP as well
    zip_path = archive_dir / "ready_pack.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in created_files:
            zf.write(pack_dir / fname, arcname=fname)

    return ReadyPackResult(
        pack_dir=pack_dir,
        zip_path=zip_path,
        pdf_path=dest_pdf,
        files_created=created_files,
    )
