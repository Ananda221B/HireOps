"""ATS-friendly, locked-zone LaTeX CV tailor with programmatic escaping, skill whitelist, and PDF verification."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pypdf import PdfReader

from src.config import (
    CV_REFERENCE_DIR,
    AppSettings,
    ProjectEntry,
    SkillWhitelistConfig,
    get_master_template_path,
    load_profile,
    load_project_bank,
    load_settings,
    load_skill_whitelist,
    make_cv_base_name,
)
from src.llm.base import BaseLLMProvider, LLMTier

SLOT_PROFILE = "%%SLOT:PROFILE%%"
SLOT_SKILLS = "%%SLOT:SKILLS%%"
SLOT_PROJECTS = "%%SLOT:PROJECTS%%"
SLOT_INTERESTS = "%%SLOT:INTERESTS%%"
REQUIRED_SLOTS = (SLOT_PROFILE, SLOT_SKILLS, SLOT_PROJECTS, SLOT_INTERESTS)

# Characters that break LaTeX if injected unescaped
_LATEX_SPECIAL_MAP = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_LATEX_SPECIAL_RE = re.compile(r"([\\&%$#_{}~^])")
_BOLD_SPAN_RE = re.compile(r"\*\*([^*]+)\*\*")


class SkillGroup(BaseModel):
    category: str = Field(..., min_length=2, max_length=60)
    skills: list[str] = Field(..., min_length=1, max_length=12)


class TailoredCVPayload(BaseModel):
    """Structured JSON returned by the LLM — never raw LaTeX."""

    profile_statement: str = Field(
        ...,
        min_length=80,
        max_length=700,
        description="3-4 concise sentences for PROFILE STATEMENT. Use **bold** sparingly for key ATS terms.",
    )
    skill_groups: list[SkillGroup] = Field(
        ...,
        min_length=3,
        max_length=6,
        description="4-5 skill categories populated STRICTLY from the approved skill whitelist.",
    )
    selected_project_ids: list[str] = Field(
        ...,
        min_length=2,
        max_length=2,
        description="Exactly 2 project IDs selected from the approved project bank.",
    )
    interests: list[str] = Field(
        ...,
        min_length=3,
        max_length=5,
        description="3-5 concise role-aligned interest bullets. Use **bold** sparingly.",
    )
    rationale: str = Field(
        default="",
        description="Short 1-2 sentence explanation of why these tweaks fit the job.",
    )


class GuardrailViolationError(ValueError):
    """Raised when a tailored payload violates truth, ATS, compile, or layout guardrails."""


@dataclass
class ATSVerificationResult:
    page_count: int
    extracted_text: str
    passed: bool
    issues: list[str] = field(default_factory=list)


@dataclass
class CompiledCVResult:
    payload: TailoredCVPayload
    tex_content: str
    tex_path: Path
    pdf_path: Path
    ats_check: ATSVerificationResult
    attempts: int = 1


def _escape_latex_fragment(text: str) -> str:
    """Escape LaTeX special characters without stripping leading/trailing spaces."""
    collapsed = re.sub(r"\s+", " ", text or "")
    return _LATEX_SPECIAL_RE.sub(lambda m: _LATEX_SPECIAL_MAP[m.group(1)], collapsed)


def escape_latex(text: str) -> str:
    """Safely escape plain text for LaTeX so C#, R&D, 100%, Node_js never crash pdflatex."""
    return _escape_latex_fragment(text).strip()


def format_inline_latex(text: str) -> str:
    """Escape text for LaTeX while converting simple **bold** markers into \\textbf{...}."""
    parts: list[str] = []
    last_idx = 0
    for match in _BOLD_SPAN_RE.finditer(text or ""):
        if match.start() > last_idx:
            parts.append(_escape_latex_fragment(text[last_idx : match.start()]))
        inner = escape_latex(match.group(1))
        if inner:
            parts.append(rf"\textbf{{{inner}}}")
        last_idx = match.end()
    if last_idx < len(text or ""):
        parts.append(_escape_latex_fragment((text or "")[last_idx:]))
    return "".join(parts).strip()


def validate_payload_against_truth(
    payload: TailoredCVPayload,
    whitelist: SkillWhitelistConfig,
    project_bank: list[ProjectEntry],
) -> TailoredCVPayload:
    """Enforce skill whitelist and project-bank membership deterministically in code."""
    invalid_skills: list[str] = []
    normalized_groups: list[SkillGroup] = []

    for group in payload.skill_groups:
        seen_in_group: set[str] = set()
        clean_skills: list[str] = []
        for raw_skill in group.skills:
            canonical = whitelist.normalize(raw_skill)
            if canonical is None:
                invalid_skills.append(raw_skill)
                continue
            if canonical.lower() not in seen_in_group:
                seen_in_group.add(canonical.lower())
                clean_skills.append(canonical)
        if clean_skills:
            normalized_groups.append(SkillGroup(category=group.category.strip(), skills=clean_skills))

    if invalid_skills:
        raise GuardrailViolationError(
            "Rejected unapproved/hallucinated skills not in skill_whitelist.yaml: "
            + ", ".join(sorted(set(invalid_skills)))
        )
    if len(normalized_groups) < 3:
        raise GuardrailViolationError("At least 3 valid skill groups are required.")

    bank_ids = {p.id for p in project_bank}
    unknown_projects = [pid for pid in payload.selected_project_ids if pid not in bank_ids]
    if unknown_projects:
        raise GuardrailViolationError(
            "Selected unknown project IDs not in project_bank.yaml: " + ", ".join(unknown_projects)
        )
    if len(set(payload.selected_project_ids)) != 2:
        raise GuardrailViolationError("Exactly 2 distinct project IDs must be selected.")

    return TailoredCVPayload(
        profile_statement=payload.profile_statement.strip(),
        skill_groups=normalized_groups,
        selected_project_ids=payload.selected_project_ids,
        interests=[b.strip() for b in payload.interests if b.strip()],
        rationale=payload.rationale.strip(),
    )


def render_locked_template(
    template_text: str,
    payload: TailoredCVPayload,
    project_bank: list[ProjectEntry],
) -> str:
    """Inject escaped tailorable slots into master_template.tex while keeping locked sections intact."""
    for slot in REQUIRED_SLOTS:
        if slot not in template_text:
            raise GuardrailViolationError(f"Master template is missing required slot marker: {slot}")

    profile_tex = f"    {format_inline_latex(payload.profile_statement)}"

    skill_lines: list[str] = []
    for group in payload.skill_groups:
        cat = escape_latex(group.category.rstrip(":"))
        skills_joined = ", ".join(escape_latex(s) for s in group.skills)
        skill_lines.append(rf"    \item \textbf{{{cat}:}} {skills_joined}")
    skills_tex = "\n".join(skill_lines)

    bank_map = {p.id: p for p in project_bank}
    projects_tex = "\n\n".join(bank_map[pid].latex_block.strip() for pid in payload.selected_project_ids)

    interest_lines = [rf"    \item {format_inline_latex(item)}" for item in payload.interests]
    interests_tex = "\n".join(interest_lines)

    rendered = (
        template_text.replace(SLOT_PROFILE, profile_tex, 1)
        .replace(SLOT_SKILLS, skills_tex, 1)
        .replace(SLOT_PROJECTS, projects_tex, 1)
        .replace(SLOT_INTERESTS, interests_tex, 1)
    )

    # Guardrail: verify no leftover slot markers
    for slot in REQUIRED_SLOTS:
        if slot in rendered:
            raise GuardrailViolationError(f"Template rendering left unreplaced slot marker: {slot}")
    return rendered


def verify_locked_sections_unchanged(template_text: str, rendered_text: str) -> None:
    """Confirm every locked segment between slot markers is byte-for-byte unchanged."""
    pattern = "|".join(re.escape(slot) for slot in REQUIRED_SLOTS)
    locked_chunks = re.split(pattern, template_text)
    cursor = 0
    for idx, chunk in enumerate(locked_chunks):
        pos = rendered_text.find(chunk, cursor)
        if pos == -1:
            raise GuardrailViolationError(f"Locked template integrity check failed at segment {idx}.")
        cursor = pos + len(chunk)


def compile_latex_to_pdf(
    tex_content: str,
    output_dir: Path,
    base_name: str = "Candidate_CV",
    pdflatex_path: Path | None = None,
    timeout_seconds: int = 120,
) -> tuple[Path, Path]:
    """Compile LaTeX cleanly in an isolated temp folder and copy final .tex + .pdf to output_dir."""
    compiler = pdflatex_path or load_settings().resolve_pdflatex()
    if compiler is None or not compiler.is_file():
        raise FileNotFoundError(
            "pdflatex.exe not found. Please install MiKTeX or set PDFLATEX_PATH in .env."
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cv_compile_") as tmp:
        tmp_dir = Path(tmp)
        tmp_tex = tmp_dir / f"{base_name}.tex"
        tmp_tex.write_text(tex_content, encoding="utf-8")

        cmd = [
            str(compiler),
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-output-directory",
            str(tmp_dir),
            str(tmp_tex),
        ]
        # Run twice so hyperref/layout references stabilize cleanly
        last_proc: subprocess.CompletedProcess[str] | None = None
        for _ in range(2):
            last_proc = subprocess.run(
                cmd,
                cwd=str(tmp_dir),
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
            if last_proc.returncode != 0:
                log_tail = "\n".join((last_proc.stdout + "\n" + last_proc.stderr).splitlines()[-25:])
                raise GuardrailViolationError(f"pdflatex compilation failed (exit {last_proc.returncode}):\n{log_tail}")

        tmp_pdf = tmp_dir / f"{base_name}.pdf"
        if not tmp_pdf.is_file():
            raise GuardrailViolationError("pdflatex finished without producing a PDF file.")

        final_tex = output_dir / f"{base_name}.tex"
        final_pdf = output_dir / f"{base_name}.pdf"
        final_tex.write_text(tex_content, encoding="utf-8")
        shutil.copy2(tmp_pdf, final_pdf)
        return final_tex, final_pdf


def verify_ats_pdf(
    pdf_path: Path,
    expected_name: str = "",
    expected_email: str = "",
    min_pages: int = 1,
    max_pages: int = 2,
) -> ATSVerificationResult:
    """Verify compiled PDF meets page-count cap (1-2 pages) and extracts clean machine-readable ATS text."""
    reader = PdfReader(str(pdf_path))
    page_count = len(reader.pages)
    extracted_parts = [(page.extract_text() or "") for page in reader.pages]
    extracted_text = "\n".join(extracted_parts)
    norm_text = re.sub(r"\s+", " ", extracted_text).lower()

    issues: list[str] = []
    if page_count < min_pages or page_count > max_pages:
        issues.append(f"Page count {page_count} outside allowed range [{min_pages}, {max_pages}].")
    if expected_name and expected_name.lower() not in norm_text:
        issues.append(f"ATS text extraction did not find candidate name '{expected_name}'.")
    if expected_email and expected_email.lower() not in norm_text:
        issues.append(f"ATS text extraction did not find email '{expected_email}'.")
    for required_section in ("experience", "technical skills", "education", "projects"):
        if required_section not in norm_text:
            issues.append(f"ATS text extraction missed section header '{required_section}'.")
    if len(norm_text) < 500:
        issues.append("Extracted ATS text is unexpectedly short; PDF text layer may be corrupted.")

    return ATSVerificationResult(
        page_count=page_count,
        extracted_text=extracted_text,
        passed=len(issues) == 0,
        issues=issues,
    )


def build_demo_baseline_payload() -> TailoredCVPayload:
    """Return a valid baseline payload matching the sample demo configs (for offline testing and seeding)."""
    return TailoredCVPayload(
        profile_statement=(
            "Computer Science graduate and **Backend Software Engineer** focused on building reliable "
            "**Python and FastAPI** services, automated API checks, and structured **LLM workflows**. "
            "Experienced with **PostgreSQL**, Docker, and Playwright end-to-end testing in CI pipelines. "
            "Interested in practical backend systems and applied AI tools."
        ),
        skill_groups=[
            SkillGroup(category="Languages", skills=["Python", "SQL", "TypeScript", "JavaScript"]),
            SkillGroup(category="Backend & Data", skills=["FastAPI", "PostgreSQL", "SQLite", "REST APIs", "Pydantic"]),
            SkillGroup(category="Testing & Automation", skills=["Pytest", "Playwright", "Postman", "API Testing"]),
            SkillGroup(category="AI & Tooling", skills=["LLM Integration", "Prompt Evaluation", "Docker", "Git", "GitHub Actions"]),
        ],
        selected_project_ids=["distributed_task_queue", "rag_eval_harness"],
        interests=[
            "Building reliable **AI agent workflows** with deterministic checks and clear human review steps.",
            "Designing clean **backend APIs** and database schemas in Python and PostgreSQL.",
            "Improving test speed and coverage with **Pytest and Playwright** in CI.",
        ],
        rationale="Sample baseline payload aligned with config/*.example.yaml.",
    )


def _load_reference_style_snippets(reference_dir: Path = CV_REFERENCE_DIR) -> str:
    """Extract optional short style hints if the user placed older role .tex files under templates/cv_reference/."""
    if not reference_dir.is_dir():
        return ""
    snippets: list[str] = []
    for tex_file in sorted(reference_dir.glob("*.tex")):
        raw = tex_file.read_text(encoding="utf-8", errors="ignore")
        prof_m = re.search(r"\\section\{PROFILE STATEMENT\}(.*?)(?=\\section\{)", raw, flags=re.DOTALL)
        if prof_m:
            clean_prof = re.sub(r"\\textbf\{([^}]*)\}", r"\1", prof_m.group(1))
            clean_prof = re.sub(r"\\[a-zA-Z]+\{[^}]*\}", "", clean_prof)
            clean_prof = re.sub(r"\s+", " ", clean_prof).strip()[:320]
            if clean_prof:
                snippets.append(f"- {tex_file.stem}: {clean_prof}")
    return "\n".join(snippets)


def compile_payload_with_guardrails(
    payload: TailoredCVPayload,
    output_dir: Path,
    base_name: str | None = None,
    template_path: Path | None = None,
    whitelist: SkillWhitelistConfig | None = None,
    project_bank: list[ProjectEntry] | None = None,
    settings: AppSettings | None = None,
    profile: dict[str, Any] | None = None,
) -> CompiledCVResult:
    """Validate a TailoredCVPayload, inject into locked template, compile PDF, and verify ATS + 1-2 page limit."""
    wl = whitelist or load_skill_whitelist()
    bank = project_bank or load_project_bank()
    cfg = settings or load_settings()
    prof = profile or load_profile()
    tpl_path = template_path or get_master_template_path()
    resolved_base_name = base_name or make_cv_base_name(prof)

    clean_payload = validate_payload_against_truth(payload, wl, bank)
    template_text = tpl_path.read_text(encoding="utf-8")
    rendered_tex = render_locked_template(template_text, clean_payload, bank)
    verify_locked_sections_unchanged(template_text, rendered_tex)

    tex_path, pdf_path = compile_latex_to_pdf(
        tex_content=rendered_tex,
        output_dir=output_dir,
        base_name=resolved_base_name,
        pdflatex_path=cfg.resolve_pdflatex(),
    )
    identity = prof.get("identity", {})
    ats_result = verify_ats_pdf(
        pdf_path=pdf_path,
        expected_name=str(identity.get("full_name", "")),
        expected_email=str(identity.get("email", "")),
        min_pages=1,
        max_pages=2,
    )
    if not ats_result.passed:
        raise GuardrailViolationError("ATS/Layout check failed: " + " | ".join(ats_result.issues))

    return CompiledCVResult(
        payload=clean_payload,
        tex_content=rendered_tex,
        tex_path=tex_path,
        pdf_path=pdf_path,
        ats_check=ats_result,
        attempts=1,
    )


def tailor_cv_for_job(
    llm: BaseLLMProvider,
    job_title: str,
    company: str,
    job_description: str,
    output_dir: Path,
    user_hint: str = "",
    max_retries: int = 2,
    template_path: Path | None = None,
    whitelist: SkillWhitelistConfig | None = None,
    project_bank: list[ProjectEntry] | None = None,
    settings: AppSettings | None = None,
    profile: dict[str, Any] | None = None,
) -> CompiledCVResult:
    """Generate a strictly grounded, ATS-friendly tailored CV with automatic guardrail retry."""
    wl = whitelist or load_skill_whitelist()
    bank = project_bank or load_project_bank()
    prof = profile or load_profile()
    cfg = settings or load_settings()

    facts_block = "\n".join(f"- {f}" for f in prof.get("verified_background_facts", []))
    skills_list = ", ".join(wl.approved_skills)
    projects_desc = "\n".join(
        f"- id={p.id} | title={p.title} | stack={', '.join(p.tech_stack)} | summary={p.summary}"
        for p in bank
    )
    ref_styles = _load_reference_style_snippets()

    system_instruction = (
        "You are an ATS resume specialist tailoring a LaTeX CV strictly from verified facts. "
        "NEVER invent skills, tools, job titles, companies, degrees, or metrics not provided. "
        "Every single skill in skill_groups MUST appear verbatim in the Approved Skill Whitelist. "
        "Select exactly 2 project IDs from the Approved Project Bank. "
        "Output plain text (optional **bold** for ATS terms) — NEVER output raw LaTeX commands. "
        "Keep text concise so the compiled CV stays cleanly within 2 pages."
    )

    feedback = ""
    last_error: Exception | None = None
    for attempt in range(1, max_retries + 2):
        prompt = (
            f"Target Role: {job_title}\n"
            f"Company: {company}\n\n"
            f"Job Description:\n{job_description[:6000]}\n\n"
            f"Candidate Verified Background Facts:\n{facts_block}\n\n"
            f"Approved Skill Whitelist (USE ONLY THESE):\n{skills_list}\n\n"
            f"Approved Project Bank (PICK EXACTLY 2 IDs):\n{projects_desc}\n\n"
            f"Optional Style Ideas from Candidate's Older Role CVs (inspiration only; keep facts up to date):\n"
            f"{ref_styles}\n"
        )
        if user_hint.strip():
            prompt += f"\nCandidate Specific Regeneration Hint:\n{user_hint.strip()}\n"
        if feedback:
            prompt += f"\nPREVIOUS ATTEMPT FAILED GUARDRAIL — FIX THIS:\n{feedback}\n"

        try:
            payload = llm.generate_structured(
                prompt=prompt,
                schema=TailoredCVPayload,
                tier=LLMTier.FLAGSHIP,
                system_instruction=system_instruction,
                temperature=0.2,
            )
            result = compile_payload_with_guardrails(
                payload=payload,
                output_dir=output_dir,
                template_path=template_path,
                whitelist=wl,
                project_bank=bank,
                settings=cfg,
                profile=prof,
            )
            result.attempts = attempt
            return result
        except GuardrailViolationError as exc:
            last_error = exc
            feedback = str(exc)
            if "outside allowed range" in feedback:
                feedback += " Shorten profile_statement by 20% and reduce interests to 3 concise bullets."

    raise GuardrailViolationError(f"CV tailoring failed after {max_retries + 1} attempts: {last_error}")
