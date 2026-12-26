"""Tests for Hybrid LinkedIn Upgrade (public Bangladesh collector + Chrome Extension capture) & 26-week Analytics."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from src.api.main import app
from src.collectors.linkedin_public import (
    canonicalize_linkedin_url,
    collect_linkedin_public,
    parse_linkedin_guest_cards,
)
from src.db import Database


def test_canonicalize_linkedin_url_variants() -> None:
    u1, id1 = canonicalize_linkedin_url("https://www.linkedin.com/jobs/view/junior-sqa-engineer-4123456789/?trackingId=xyz")
    u2, id2 = canonicalize_linkedin_url("https://www.linkedin.com/comm/jobs/view/4123456789/")
    u3, id3 = canonicalize_linkedin_url("https://www.linkedin.com/jobs/collections/recommended/?currentJobId=4123456789")
    assert id1 == id2 == id3 == "4123456789"
    assert u1 == u2 == u3 == "https://www.linkedin.com/jobs/view/4123456789/"


def test_parse_linkedin_guest_cards_and_polite_stop_on_429() -> None:
    sample_html = """
    <li>
      <div class="base-card">
        <a class="base-card__full-link" href="https://bd.linkedin.com/jobs/view/sqa-engineer-at-enosis-4001122334?position=1">
          <span class="sr-only">SQA Engineer</span>
        </a>
        <h3 class="base-search-card__title">SQA Engineer</h3>
        <h4 class="base-search-card__subtitle">Enosis Solutions</h4>
        <span class="job-search-card__location">Dhaka, Bangladesh</span>
      </div>
    </li>
    """
    cards = parse_linkedin_guest_cards(sample_html)
    assert len(cards) == 1
    assert cards[0].title == "SQA Engineer"
    assert cards[0].company == "Enosis Solutions"
    assert cards[0].source_url == "https://www.linkedin.com/jobs/view/4001122334/"

    # Simulate HTTP 429 on 2nd request -> collector stops cleanly without aggressive retries
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(200, text=sample_html)
        return httpx.Response(429, text="Too Many Requests")

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    jobs, warnings = collect_linkedin_public(
        max_queries=4,
        max_details=2,
        delay_seconds=0.0,
        client=mock_client,
    )
    assert len(jobs) == 1
    assert call_count == 2  # Stopped immediately upon first 429
    assert any("429" in w for w in warnings)


def test_linkedin_extension_capture_dedup_enrichment_and_analytics_heatmap(tmp_path: Path, monkeypatch) -> None:
    import src.api.main as api_main

    db = Database(tmp_path / "li_ext.db")
    monkeypatch.setattr(api_main, "get_db", lambda: db)
    client = TestClient(app)

    # 1. Initial list capture (stub without description)
    r1 = client.post(
        "/api/intake/linkedin-capture",
        json={
            "jobs": [
                {
                    "title": "Backend Software Engineer",
                    "company": "Cefalo Bangladesh",
                    "location": "Dhaka, Bangladesh",
                    "source_url": "https://www.linkedin.com/jobs/collections/recommended/?currentJobId=987654321",
                    "description": "",
                }
            ]
        },
    )
    assert r1.status_code == 200
    assert r1.json()["inserted_new"] == 1
    job_id = r1.json()["job_ids"][0]

    # 2. Re-capture same job with full JD containing hidden BD HR email -> enriches instead of duplicating!
    r2 = client.post(
        "/api/intake/linkedin-capture",
        json={
            "jobs": [
                {
                    "title": "Backend Software Engineer",
                    "company": "Cefalo Bangladesh",
                    "location": "Dhaka, Bangladesh",
                    "source_url": "https://www.linkedin.com/jobs/view/987654321/",
                    "description": (
                        "We need Python, FastAPI, PostgreSQL, and API Testing experience. "
                        'Send your CV to jobs@cefalo.com with Subject: "Application for Backend Software Engineer".'
                    ),
                }
            ]
        },
    )
    assert r2.status_code == 200
    assert r2.json()["inserted_new"] == 0
    assert r2.json()["enriched_existing"] == 1

    enriched = db.get_job(job_id)
    assert enriched is not None
    assert enriched["hr_email"] == "jobs@cefalo.com"
    assert enriched["apply_method"] == "email"

    # 3. Record an applied job today & verify 26-week (182-day) heatmap + streak + tier distribution
    app_id = db.record_application(
        {
            "job_id": job_id,
            "role_slug": "backend_engineer",
            "cv_source": "cached_role",
            "cv_tex_path": tmp_path / "cv.tex",
            "cv_pdf_path": tmp_path / "cv.pdf",
            "archive_dir": tmp_path / "arch",
            "keyword_coverage": {"coverage_ratio": 0.85},
            "status": "APPLIED",
        }
    )
    assert app_id > 0

    an = client.get("/api/analytics").json()
    assert len(an["daily_activity"]) == 182
    assert an["daily_activity"][-1]["date"] == date.today().isoformat()
    assert an["daily_activity"][-1]["applied"] == 1
    assert an["applied_today"] == 1
    assert an["current_streak"] == 1
    assert an["avg_ats_coverage"] == 85.0
    assert an["tier_distribution"]["high"] == 1
