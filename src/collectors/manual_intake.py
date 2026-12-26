"""Multimodal Manual Circular Intake: parses images/screenshots, URLs, PDFs, or pasted text into a Quick-Verify card."""

from __future__ import annotations

import io
import re
from typing import Any

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field
from pypdf import PdfReader

from src.collectors.common import detect_application_details
from src.config import get_default_role_slug
from src.llm.base import BaseLLMProvider, LLMTier
from src.ranker import extract_keywords_deterministic, rank_job


class ExtractedCircular(BaseModel):
    company: str = Field(..., description="Hiring company name (or 'Unknown Company' if not visible).")
    title: str = Field(..., description="Job role/title.")
    location: str = Field(default="Dhaka, Bangladesh")
    deadline: str | None = Field(default=None, description="ISO date YYYY-MM-DD if present, else raw date or null.")
    apply_method: str = Field(default="portal", description="One of: email, google_form, portal")
    hr_email: str = Field(default="")
    required_subject: str = Field(default="", description="Exact required email subject line if specified.")
    google_form_url: str = Field(default="")
    apply_url: str = Field(default="")
    description: str = Field(default="", description="Clean full text summary of responsibilities & requirements.")
    key_requirements: list[str] = Field(default_factory=list, max_length=15)
    confidence_warnings: list[str] = Field(
        default_factory=list,
        description="Highlight any low-confidence OCR fields (e.g., blurry email address or unclear deadline).",
    )


_CIRCULAR_PROMPT = (
    "Extract structured job circular details from this Bangladesh/remote tech job posting. "
    "Pay VERY close attention to:\n"
    "1. Exact HR email address (de-obfuscate 'at'/'dot' if written that way) and flag in confidence_warnings if blurry or uncertain.\n"
    "2. Exact required email subject line format if mentioned (e.g., 'Application for SQA Engineer - [Name]').\n"
    "3. Google Form URL if present.\n"
    "4. Application deadline formatted as YYYY-MM-DD when possible.\n"
    "5. Concrete technical skills/tools required.\n"
    "Respond strictly in valid JSON."
)


def _fetch_url_text(url: str) -> str:
    target = url.strip()
    if not target.startswith(("http://", "https://")):
        target = "https://" + target
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
    }
    with httpx.Client(headers=headers, follow_redirects=True, timeout=20.0) as client:
        resp = client.get(target)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        return re.sub(r"\s+", " ", soup.get_text(" ", strip=True))[:10000]


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n".join((p.extract_text() or "") for p in reader.pages).strip()[:10000]


def _heuristic_parse_text(raw_text: str, source_url: str = "") -> ExtractedCircular:
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]
    title = lines[0][:100] if lines else "Tech Role"
    company = lines[1][:80] if len(lines) > 1 else "Unknown Company"

    # Try smarter company/title hints
    for ln in lines[:12]:
        m_role = re.search(r"(?i)(?:position|role|job title|hiring for)\s*[:\-]\s*(.+)", ln)
        if m_role:
            title = m_role.group(1).strip()[:100]
        m_comp = re.search(r"(?i)(?:company|organization|employer)\s*[:\-]\s*(.+)", ln)
        if m_comp:
            company = m_comp.group(1).strip()[:80]

    dl_m = re.search(r"(?i)(?:deadline|last date|apply before)\s*[:\-]?\s*([A-Za-z0-9,/\- ]{5,25})", raw_text)
    deadline = dl_m.group(1).strip() if dl_m else None

    apply_info = detect_application_details(raw_text, fallback_url=source_url)
    kws = extract_keywords_deterministic(raw_text)
    warnings = ["Parsed without LLM (add GEMINI_API_KEY in .env for high-accuracy extraction) — please quick-verify fields."]

    return ExtractedCircular(
        company=company,
        title=title,
        location="Dhaka, Bangladesh",
        deadline=deadline,
        apply_method=apply_info["apply_method"],
        hr_email=apply_info["hr_email"],
        required_subject=apply_info["required_subject"],
        google_form_url=apply_info["google_form_url"],
        apply_url=apply_info["apply_url"],
        description=raw_text[:4500],
        key_requirements=kws,
        confidence_warnings=warnings,
    )


def parse_manual_circular(
    text: str = "",
    url: str = "",
    file_bytes: bytes | None = None,
    file_mime: str = "",
    llm: BaseLLMProvider | None = None,
) -> dict[str, Any]:
    """
    Parse an uploaded image/PDF, website URL, or raw circular text into a Quick-Verify payload
    pre-enriched with 3-tier ranking and deal-breaker checks.
    """
    extracted: ExtractedCircular | None = None
    source_kind = "manual_text"
    source_url = url.strip()

    if file_bytes and file_mime.lower().startswith("image/"):
        source_kind = "manual_image"
        if llm is None:
            raise ValueError(
                "Parsing job circular images requires an LLM API key (set GEMINI_API_KEY in .env)."
            )
        extracted = llm.parse_image_structured(
            image_bytes=file_bytes,
            mime_type=file_mime,
            prompt=_CIRCULAR_PROMPT,
            schema=ExtractedCircular,
            tier=LLMTier.FLAGSHIP,
            system_instruction="You are an expert OCR & Bangladesh tech job circular extractor.",
        )
    else:
        combined_text = text.strip()
        if file_bytes and "pdf" in file_mime.lower():
            source_kind = "manual_pdf"
            combined_text = (_extract_pdf_text(file_bytes) + "\n" + combined_text).strip()
        elif source_url:
            source_kind = "manual_url"
            fetched = _fetch_url_text(source_url)
            combined_text = (fetched + "\n" + combined_text).strip()

        if not combined_text:
            raise ValueError("Please provide an image, PDF, website URL, or job circular text.")

        if llm is not None:
            try:
                extracted = llm.generate_structured(
                    prompt=f"Source URL: {source_url}\n\nCircular Content:\n{combined_text[:8000]}\n\n{_CIRCULAR_PROMPT}",
                    schema=ExtractedCircular,
                    tier=LLMTier.FLAGSHIP,
                    system_instruction="Extract exact job circular fields into JSON.",
                    temperature=0.1,
                )
            except Exception:
                extracted = _heuristic_parse_text(combined_text, source_url=source_url)
        else:
            extracted = _heuristic_parse_text(combined_text, source_url=source_url)

    # Double-check regex application details in case LLM missed an obfuscated email or form link
    det = detect_application_details(
        f"{extracted.description}\n{extracted.apply_url}\n{source_url}",
        fallback_url=extracted.apply_url or source_url,
    )
    if not extracted.hr_email and det["hr_email"]:
        extracted.hr_email = det["hr_email"]
    if not extracted.google_form_url and det["google_form_url"]:
        extracted.google_form_url = det["google_form_url"]
    if not extracted.required_subject and det["required_subject"]:
        extracted.required_subject = det["required_subject"]
    if extracted.apply_method not in ("email", "google_form", "portal"):
        extracted.apply_method = det["apply_method"]

    ranking = rank_job(
        company=extracted.company,
        title=extracted.title,
        description=extracted.description,
        location=extracted.location,
        deadline=extracted.deadline,
        llm=llm,
        use_semantic_llm=False,  # Fast deterministic tiering on intake; user can override in Quick-Verify
    )
    merged_kws = list(dict.fromkeys([*extracted.key_requirements, *ranking.key_requirements]))[:12]

    return {
        "source": source_kind,
        "source_url": source_url or extracted.apply_url,
        "company": extracted.company,
        "title": extracted.title,
        "location": extracted.location,
        "deadline": extracted.deadline,
        "apply_method": extracted.apply_method,
        "hr_email": extracted.hr_email,
        "required_subject": extracted.required_subject,
        "google_form_url": extracted.google_form_url,
        "apply_url": extracted.apply_url or source_url,
        "description": extracted.description,
        "key_requirements": merged_kws,
        "confidence_warnings": extracted.confidence_warnings,
        "matched_tier": ranking.matched_tier if ranking.matched_tier != "filtered" else "low",
        "matched_role_slug": ranking.matched_role_slug or get_default_role_slug(),
        "matched_seed_title": ranking.matched_seed_title,
        "match_score": ranking.match_score,
        "match_reason": ranking.match_reason,
        "deal_breaker_flags": ranking.deal_breaker_flags,
    }
