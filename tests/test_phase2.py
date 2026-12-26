"""Tests for role expansion, 3-tier ranker, non-tech exclusions, ATS detection, LinkedIn alerts, and FastAPI routes."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from src.api.main import app
from src.collectors.common import detect_application_details
from src.collectors.company_pages import detect_ats_api
from src.collectors.linkedin_alerts import parse_linkedin_alert_html
from src.config import PRIORITIES_EXAMPLE_PATH, load_priorities
from src.cv_library import RoleCVLibrary, compute_base_cv_fingerprint
from src.ranker import rank_job
from src.role_expander import expand_role_title


def _write_minimal_pdf(path: Path) -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    with path.open("wb") as fh:
        writer.write(fh)


def test_role_expander_broadens_sqa_and_excludes_bd_nontech() -> None:
    role = expand_role_title("Software Quality Assurance Engineer", llm=None)
    low_aliases = [a.lower() for a in role.expanded_aliases]
    assert "sqa" in low_aliases
    assert "junior sqa" in low_aliases
    assert "qa engineer" in low_aliases
    assert any("garments" in ex.lower() for ex in role.exclude_keywords)


def test_ranker_matches_related_alias_and_filters_garments_qa() -> None:
    priorities = load_priorities(PRIORITIES_EXAMPLE_PATH)

    # Tier 1 match
    r_be = rank_job(
        company="DemoCloud BD",
        title="Junior Backend Engineer (Python)",
        description="Looking for Python, FastAPI, PostgreSQL, REST APIs, 1-2 years experience in Dhaka.",
        location="Dhaka",
        priorities=priorities,
        use_semantic_llm=False,
    )
    assert r_be.matched_tier == "high"
    assert r_be.matched_role_slug == "backend_engineer"
    assert r_be.match_score >= 80.0

    # Tier 2 alias match
    r_qa = rank_job(
        company="Brain Station 23",
        title="Junior SQA Engineer (Automation)",
        description="Looking for Playwright, Postman, API Testing, JIRA, 1-2 years experience in Dhaka.",
        location="Dhaka",
        priorities=priorities,
        use_semantic_llm=False,
    )
    assert r_qa.matched_tier == "mid"
    assert r_qa.matched_role_slug == "qa_automation_engineer"
    assert "Playwright" in r_qa.key_requirements
    assert r_qa.deal_breaker_flags == []

    # Classic Bangladesh BDJobs non-tech false positive -> filtered out
    r_rmg = rank_job(
        company="Apex Garments Ltd.",
        title="Garments Quality Assurance Officer",
        description="Inspect apparel sewing line quality in Gazipur factory.",
        location="Gazipur",
        priorities=priorities,
        use_semantic_llm=False,
    )
    assert r_rmg.matched_tier == "filtered"


def test_ranker_flags_deal_breakers() -> None:
    priorities = load_priorities(PRIORITIES_EXAMPLE_PATH)
    r = rank_job(
        company="BigCorp BD",
        title="Senior QA Engineer",
        description="Minimum 6 years of experience required. Unpaid trial period.",
        deadline="2024-01-01",
        priorities=priorities,
        use_semantic_llm=False,
    )
    flags_joined = " | ".join(r.deal_breaker_flags).lower()
    assert "expired" in flags_joined
    assert "unpaid" in flags_joined
    assert "6+" in flags_joined


def test_detect_application_details_obfuscated_email_subject_and_gform() -> None:
    prose = (
        "Interested candidates send CV to careers [at] enosisbd [dot] com "
        'with Subject: "Application for Junior Backend Engineer - [Your Name]".'
    )
    info = detect_application_details(prose)
    assert info["apply_method"] == "email"
    assert info["hr_email"] == "careers@enosisbd.com"
    assert "Application for Junior Backend Engineer" in info["required_subject"]

    form_prose = "Apply here: https://docs.google.com/forms/d/e/1FAIpQLScExample/viewform before 30 Dec."
    form_info = detect_application_details(form_prose)
    assert form_info["apply_method"] == "google_form"
    assert "docs.google.com/forms" in form_info["google_form_url"]


def test_ats_api_auto_detection() -> None:
    assert detect_ats_api("https://boards.greenhouse.io/pathao")[0] == "ats_greenhouse"
    assert detect_ats_api("https://jobs.lever.co/cefalo")[0] == "ats_lever"
    assert detect_ats_api("https://apply.workable.com/selise/")[0] == "ats_workable"
    assert detect_ats_api("https://jobs.ashbyhq.com/demo")[0] == "ats_ashby"
    assert detect_ats_api("https://example.com/careers") is None


def test_linkedin_alert_html_parser() -> None:
    html = """
    <table>
      <tr>
        <td>
          <a href="https://www.linkedin.com/comm/jobs/view/4123456789/?trackingId=abc">Junior Backend Engineer</a>
          <div>Cefalo Bangladesh · Dhaka, Bangladesh (Hybrid)</div>
        </td>
      </tr>
    </table>
    """
    jobs = parse_linkedin_alert_html(html)
    assert len(jobs) == 1
    assert jobs[0].title == "Junior Backend Engineer"
    assert jobs[0].company == "Cefalo Bangladesh"
    assert jobs[0].source_url == "https://www.linkedin.com/jobs/view/4123456789/"


def test_fastapi_endpoints_health_expand_intake_and_cached_pdf(tmp_path: Path, monkeypatch) -> None:
    import src.api.main as api_main
    import src.pipeline as pipeline_mod
    from src.db import Database

    test_db = Database(tmp_path / "api_test.db")
    tmp_lib_dir = tmp_path / "cv_library"
    role_dir = tmp_lib_dir / "backend_engineer"
    role_dir.mkdir(parents=True)
    (role_dir / "cv.tex").write_text("% demo tex", encoding="utf-8")
    _write_minimal_pdf(role_dir / "cv.pdf")
    (role_dir / "metadata.json").write_text(
        json.dumps(
            {
                "role_slug": "backend_engineer",
                "base_fingerprint": compute_base_cv_fingerprint(),
                "page_count": 1,
                "payload": {},
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(api_main, "get_db", lambda: test_db)
    monkeypatch.setattr(pipeline_mod, "APPLICATIONS_DIR", tmp_path / "applications")
    monkeypatch.setattr(pipeline_mod, "RoleCVLibrary", lambda: RoleCVLibrary(library_dir=tmp_lib_dir))

    client = TestClient(app)

    # 1. Health check
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    # 2. Role expansion endpoint
    exp = client.post("/api/config/priorities/expand-role", json={"seed_title": "QA Engineer"})
    assert exp.status_code == 200
    assert len(exp.json()["expanded_aliases"]) >= 3

    # 3. Company watchlist CRUD
    c_add = client.post("/api/companies", json={"name": "Cefalo", "careers_url": "https://cefalo.com/careers"})
    assert c_add.status_code == 200
    comp_id = c_add.json()["company"]["id"]
    assert len(client.get("/api/companies").json()["companies"]) == 1
    assert client.delete(f"/api/companies/{comp_id}").status_code == 200

    # 4. Manual circular parse + commit with greenlight_now=True (reuses cached PDF at $0 LLM cost)
    raw_circular = (
        "Position: Junior Backend Engineer\n"
        "Company: DemoTech Dhaka\n"
        "Skills: Python, FastAPI, PostgreSQL, REST APIs.\n"
        "Send CV to hr@demotech.bd with Subject: Application for Junior Backend Engineer"
    )
    parsed_resp = client.post("/api/intake/parse", data={"text": raw_circular})
    assert parsed_resp.status_code == 200
    parsed = parsed_resp.json()["parsed"]
    assert parsed["hr_email"] == "hr@demotech.bd"
    assert parsed["apply_method"] == "email"

    commit_resp = client.post("/api/intake/commit", json={**parsed, "greenlight_now": True})
    assert commit_resp.status_code == 200
    body = commit_resp.json()
    assert body["prepared"]["llm_cost_saved"] is True
    app_id = body["prepared"]["application"]["id"]

    # 5. Inline PDF stream works for Review Studio
    pdf_resp = client.get(f"/api/applications/{app_id}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"].startswith("application/pdf")
    assert pdf_resp.content.startswith(b"%PDF")
