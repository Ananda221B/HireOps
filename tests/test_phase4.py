"""Phase 4 tests: application tracker funnel analytics, notes persistence, /api/analytics, and scan CLI."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.api.main import app
from src.db import Database
from src.scan_cli import build_parser


def test_analytics_funnel_and_cache_savings(tmp_path: Path, monkeypatch) -> None:
    import src.api.main as api_main

    db = Database(tmp_path / "analytics.db")
    monkeypatch.setattr(api_main, "get_db", lambda: db)

    j1, _ = db.upsert_job({"source": "bdjobs", "company": "Enosis", "title": "SQA Engineer"})
    j2, _ = db.upsert_job({"source": "linkedin_alert", "company": "Cefalo", "title": "QA Automation"})
    j3, _ = db.upsert_job({"source": "manual_image", "company": "Pathao", "title": "SDET"})

    a1 = db.record_application(
        {
            "job_id": j1,
            "role_slug": "sqa_engineer",
            "cv_source": "cached_role",
            "cv_tex_path": tmp_path / "1.tex",
            "cv_pdf_path": tmp_path / "1.pdf",
            "archive_dir": tmp_path / "arch1",
            "status": "PREPARED",
        }
    )
    a2 = db.record_application(
        {
            "job_id": j2,
            "role_slug": "sqa_engineer",
            "cv_source": "cached_role",
            "cv_tex_path": tmp_path / "2.tex",
            "cv_pdf_path": tmp_path / "2.pdf",
            "archive_dir": tmp_path / "arch2",
            "status": "APPLIED",
        }
    )
    db.record_application(
        {
            "job_id": j3,
            "role_slug": "sdet",
            "cv_source": "fresh_role_cache",
            "cv_tex_path": tmp_path / "3.tex",
            "cv_pdf_path": tmp_path / "3.pdf",
            "archive_dir": tmp_path / "arch3",
            "status": "INTERVIEW",
        }
    )

    client = TestClient(app)

    # Progress a1 -> OFFER with notes via API
    upd = client.post(
        f"/api/applications/{a1}/status",
        json={"status": "OFFER", "notes": "Final HR call scheduled Thursday"},
    )
    assert upd.status_code == 200
    assert upd.json()["application"]["status"] == "OFFER"
    assert "Thursday" in upd.json()["application"]["notes"]

    # Check funnel analytics endpoint
    resp = client.get("/api/analytics")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_applications"] == 3
    assert data["cache_hits"] == 2
    assert data["fresh_tailors"] == 1
    assert data["funnel"]["APPLIED"] == 1
    assert data["funnel"]["INTERVIEW"] == 1
    assert data["funnel"]["OFFER"] == 1
    assert data["by_source"]["bdjobs"] == 1
    assert data["by_source"]["manual_image"] == 1

    # Also verify a2 status transition to REJECTED
    upd2 = client.post(f"/api/applications/{a2}/status", json={"status": "REJECTED", "notes": "Role closed"})
    assert upd2.status_code == 200
    assert client.get("/api/analytics").json()["funnel"]["REJECTED"] == 1


def test_scan_cli_parser_defaults_and_flags() -> None:
    parser = build_parser()
    args = parser.parse_args(["--sources", "bdjobs,companies", "--no-llm", "--json"])
    assert args.sources == "bdjobs,companies"
    assert args.no_llm is True
    assert args.json is True
