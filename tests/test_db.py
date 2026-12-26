"""Unit tests for SQLite persistence, deduplication, and 90-day duplicate application warnings."""

from __future__ import annotations

from pathlib import Path

from src.db import Database


def test_job_deduplication_by_fingerprint_and_url(tmp_path: Path) -> None:
    db = Database(tmp_path / "jobs.db")
    job_id_1, created_1 = db.upsert_job(
        {
            "source": "bdjobs",
            "source_url": "https://jobs.bdjobs.com/jobdetails.asp?id=12345",
            "company": "Enosis Solutions",
            "title": "Software Quality Assurance Engineer",
            "matched_tier": "high",
            "match_score": 91.5,
        }
    )
    assert created_1 is True

    # Same company + title (different capitalization/punctuation) -> deduplicated
    job_id_2, created_2 = db.upsert_job(
        {
            "source": "linkedin_alert",
            "source_url": "https://www.linkedin.com/jobs/view/99999",
            "company": "enosis solutions!",
            "title": "Software Quality Assurance Engineer",
            "matched_tier": "high",
            "match_score": 88.0,
        }
    )
    assert created_2 is False
    assert job_id_2 == job_id_1

    # Different title but exact same source_url -> deduplicated
    job_id_3, created_3 = db.upsert_job(
        {
            "source": "bdjobs",
            "source_url": "https://jobs.bdjobs.com/jobdetails.asp?id=12345",
            "company": "Enosis",
            "title": "SQA Engineer (Updated)",
            "matched_tier": "high",
            "match_score": 90.0,
        }
    )
    assert created_3 is False
    assert job_id_3 == job_id_1


def test_recent_company_application_warning(tmp_path: Path) -> None:
    db = Database(tmp_path / "jobs.db")
    job_id, _ = db.upsert_job(
        {
            "source": "manual",
            "company": "Pathao Limited",
            "title": "Junior SQA Engineer",
            "hr_email": "careers@pathao.com",
            "matched_tier": "high",
        }
    )
    assert db.check_recent_company_application("Pathao Limited") == []

    db.record_application(
        {
            "job_id": job_id,
            "role_slug": "sqa_engineer",
            "cv_source": "cached_role",
            "cv_tex_path": tmp_path / "cv.tex",
            "cv_pdf_path": tmp_path / "cv.pdf",
            "archive_dir": tmp_path / "arch",
            "status": "PREPARED",
        }
    )
    warnings_by_company = db.check_recent_company_application("pathao limited")
    assert len(warnings_by_company) == 1
    warnings_by_email = db.check_recent_company_application("Other Name", hr_email="CAREERS@pathao.com")
    assert len(warnings_by_email) == 1
