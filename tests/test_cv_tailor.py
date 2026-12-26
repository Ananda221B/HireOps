"""CV tailoring guardrail tests: LaTeX escaping, skill whitelist, locked sections, compilation, ATS & CV caching."""

from __future__ import annotations

from pathlib import Path
from typing import TypeVar

import pytest
from pydantic import BaseModel

from src.config import (
    PROJECT_BANK_EXAMPLE_PATH,
    SKILL_WHITELIST_EXAMPLE_PATH,
    get_master_template_path,
    load_project_bank,
    load_settings,
    load_skill_whitelist,
)
from src.cv_library import RoleCVLibrary, compute_keyword_gap
from src.cv_tailor import (
    GuardrailViolationError,
    TailoredCVPayload,
    build_demo_baseline_payload,
    compile_payload_with_guardrails,
    escape_latex,
    format_inline_latex,
    render_locked_template,
    validate_payload_against_truth,
    verify_locked_sections_unchanged,
)
from src.db import Database
from src.llm.base import BaseLLMProvider, DailyCapExceededError, LLMTier

T = TypeVar("T", bound=BaseModel)


class StubLLMProvider(BaseLLMProvider):
    """Deterministic fake LLM for testing without spending API tokens."""

    def __init__(self, responses: list[str], db: Database | None = None, max_flagship: int = 10) -> None:
        super().__init__(
            fast_model="stub-fast",
            flagship_model="stub-flagship",
            db=db,
            max_fast_calls=10,
            max_flagship_calls=max_flagship,
        )
        self._responses = list(responses)
        self.calls = 0

    def _call_text_json(self, prompt, schema, model, system_instruction, temperature) -> str:
        self.calls += 1
        return self._responses.pop(0)

    def _call_image_json(self, image_bytes, mime_type, prompt, schema, model, system_instruction) -> str:
        self.calls += 1
        return self._responses.pop(0)


def test_escape_latex_handles_special_tech_characters() -> None:
    raw = "C# & R&D with 100% Node_js coverage (~5 yrs, $50k, ^2, {a})"
    escaped = escape_latex(raw)
    assert r"C\#" in escaped
    assert r"R\&D" in escaped
    assert r"100\%" in escaped
    assert r"Node\_js" in escaped
    assert r"\$50k" in escaped
    assert r"\textasciitilde{}5" in escaped
    assert r"\textasciicircum{}2" in escaped


def test_format_inline_latex_converts_bold_and_escapes() -> None:
    rendered = format_inline_latex("Proficient in **C# & API Testing** with 100% accuracy.")
    assert rendered == r"Proficient in \textbf{C\# \& API Testing} with 100\% accuracy."


def test_skill_whitelist_rejects_invented_skills() -> None:
    whitelist = load_skill_whitelist()
    bank = load_project_bank()
    bad_payload = build_demo_baseline_payload()
    bad_payload.skill_groups[0].skills.append("Kubernetes")  # not on whitelist

    with pytest.raises(GuardrailViolationError, match="Kubernetes"):
        validate_payload_against_truth(bad_payload, whitelist, bank)


def test_skill_whitelist_normalizes_aliases() -> None:
    whitelist = load_skill_whitelist()
    bank = load_project_bank()
    payload = build_demo_baseline_payload()
    payload.skill_groups[0].skills = ["Python", "js", "ts", "nodejs"]

    validated = validate_payload_against_truth(payload, whitelist, bank)
    assert validated.skill_groups[0].skills == ["Python", "JavaScript", "TypeScript", "Node.js"]


def test_project_bank_rejects_unknown_project_id() -> None:
    whitelist = load_skill_whitelist()
    bank = load_project_bank()
    payload = build_demo_baseline_payload()
    payload.selected_project_ids = ["distributed_task_queue", "fake_blockchain_project"]

    with pytest.raises(GuardrailViolationError, match="fake_blockchain_project"):
        validate_payload_against_truth(payload, whitelist, bank)


def test_locked_template_preserves_experience_and_header_verbatim() -> None:
    template_text = get_master_template_path().read_text(encoding="utf-8")
    bank = load_project_bank()
    payload = build_demo_baseline_payload()

    rendered = render_locked_template(template_text, payload, bank)
    verify_locked_sections_unchanged(template_text, rendered)
    assert "ACME CLOUD SYSTEMS" in rendered
    assert "NOVA LABS" in rendered
    assert "Example University" in rendered


def test_daily_llm_cap_guardrail(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    sample_json = build_demo_baseline_payload().model_dump_json()
    llm = StubLLMProvider([sample_json, sample_json], db=db, max_flagship=1)

    llm.generate_structured("prompt 1", TailoredCVPayload, tier=LLMTier.FLAGSHIP)
    with pytest.raises(DailyCapExceededError):
        llm.generate_structured("prompt 2", TailoredCVPayload, tier=LLMTier.FLAGSHIP)


def test_keyword_gap_check_is_case_insensitive_and_accurate() -> None:
    cv_text = "Skills: Python, SQL, Playwright, Postman, API Testing, Git."
    gap = compute_keyword_gap(cv_text, ["Playwright", "Postman", "Cypress", "SQL"])
    assert gap.matched_keywords == ["Playwright", "Postman", "SQL"]
    assert gap.missing_keywords == ["Cypress"]
    assert gap.coverage_ratio == pytest.approx(0.75)
    assert "missing: Cypress" in gap.summary_badge


def test_compile_baseline_and_role_cache_reuse_and_invalidation(tmp_path: Path) -> None:
    settings = load_settings()
    if settings.resolve_pdflatex() is None:
        pytest.skip("pdflatex not installed on this environment")

    # 1. Compile baseline demo CV and verify ATS + 1-2 page limit
    out_dir = tmp_path / "baseline"
    compiled = compile_payload_with_guardrails(
        payload=build_demo_baseline_payload(),
        output_dir=out_dir,
        settings=settings,
    )
    assert compiled.pdf_path.is_file()
    assert 1 <= compiled.ats_check.page_count <= 2
    assert compiled.ats_check.passed

    # 2. Save to Role CV Library and verify cache hit costs 0 LLM calls
    template_copy = tmp_path / "master_template.tex"
    template_copy.write_text(get_master_template_path().read_text(encoding="utf-8"), encoding="utf-8")

    lib = RoleCVLibrary(
        library_dir=tmp_path / "cv_library",
        template_path=template_copy,
        whitelist_path=SKILL_WHITELIST_EXAMPLE_PATH,
        project_bank_path=PROJECT_BANK_EXAMPLE_PATH,
    )
    lib.save_role_cv(
        "backend_engineer",
        compiled,
        source_job_title="Backend Software Engineer",
        source_company="Demo Baseline",
    )

    stub_llm = StubLLMProvider([build_demo_baseline_payload().model_dump_json()])
    res_hit = lib.resolve_for_job(
        role_slug="backend_engineer",
        job_title="Backend Software Engineer",
        company="DemoTech BD",
        job_description="Looking for Python, FastAPI, PostgreSQL, and GraphQL.",
        key_requirements=["Python", "FastAPI", "PostgreSQL", "GraphQL"],
        archive_dir=tmp_path / "app_1",
        llm=stub_llm,
        settings=settings,
    )
    assert res_hit.cv_source == "cached_role"
    assert res_hit.llm_cost_saved is True
    assert stub_llm.calls == 0
    assert "GraphQL" in res_hit.keyword_gap.missing_keywords

    # 3. Force Stage 2 Regenerate triggers 1 LLM call
    res_regen = lib.resolve_for_job(
        role_slug="backend_engineer",
        job_title="Backend Software Engineer",
        company="DemoTech BD",
        job_description="Looking for Python, FastAPI, PostgreSQL.",
        key_requirements=["Python", "FastAPI", "PostgreSQL"],
        archive_dir=tmp_path / "app_2",
        llm=stub_llm,
        force_regenerate=True,
        user_hint="Emphasize API Testing",
        settings=settings,
    )
    assert res_regen.cv_source == "regenerated_job_specific"
    assert res_regen.llm_cost_saved is False
    assert stub_llm.calls == 1

    # 4. Modifying master template invalidates cached CV via SHA-256 hash
    template_copy.write_text(template_copy.read_text(encoding="utf-8") + "\n% updated\n", encoding="utf-8")
    stale_check = lib.get_cached("backend_engineer")
    assert stale_check is not None
    assert stale_check.is_fresh is False
