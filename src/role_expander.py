"""Automatic semantic role/title expansion with Bangladesh non-tech exclusion guardrails."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from src.config import RoleConfig
from src.llm.base import BaseLLMProvider, LLMTier


class RoleExpansionOutput(BaseModel):
    expanded_aliases: list[str] = Field(
        ...,
        min_length=3,
        max_length=15,
        description="Related tech job titles, abbreviations, and junior/associate variants.",
    )
    exclude_keywords: list[str] = Field(
        default_factory=list,
        max_length=12,
        description="Non-tech false-positive terms common in Bangladesh (e.g., Garments, Textile, Pharma for QA).",
    )


# Offline deterministic fallback expansions so role creation works even without an API key
_BUILTIN_EXPANSIONS: dict[str, tuple[list[str], list[str]]] = {
    "sqa": (
        [
            "SQA",
            "SQA Engineer",
            "Junior SQA",
            "QA Engineer",
            "QA Automation Engineer",
            "Test Automation Engineer",
            "SDET",
            "Software Tester",
            "Quality Assurance Engineer",
            "Associate QA Engineer",
        ],
        ["Garments", "Textile", "Apparel", "RMG", "Pharma", "Pharmaceutical", "Food", "Factory", "Production QA"],
    ),
    "data": (
        [
            "Data Analyst",
            "Junior Data Analyst",
            "Data Engineer",
            "Junior Data Engineer",
            "BI Analyst",
            "Business Intelligence Analyst",
            "Data Validation Analyst",
            "Analytics Engineer",
        ],
        ["Data Entry Operator", "Typist"],
    ),
    "product": (
        [
            "Associate Product Manager",
            "APM",
            "Junior Product Manager",
            "Product Analyst",
            "Product QA",
            "Product Specialist",
            "Technical Business Analyst",
            "Business Analyst",
        ],
        ["FMCG", "Brand Manager", "Territory Sales", "Medical Promotion"],
    ),
    "software": (
        [
            "Junior Software Engineer",
            "Associate Software Engineer",
            "Trainee Software Engineer",
            "Software Developer",
            "Backend Developer",
            "Full Stack Developer",
            "Python Developer",
            "Node.js Developer",
            "Automation Engineer",
        ],
        ["Principal", "Staff", "Architect"],
    ),
    "support": (
        [
            "IT Support Engineer",
            "IT Officer",
            "Technical Support Engineer",
            "Application Support Engineer",
            "System Support Engineer",
            "Helpdesk Engineer",
        ],
        ["Call Center", "Customer Care", "Telemarketing"],
    ),
    "ml": (
        [
            "Junior ML Engineer",
            "Machine Learning Engineer",
            "AI Engineer",
            "Junior AI Engineer",
            "LLM Engineer",
            "AI Data Analyst",
            "NLP Engineer",
        ],
        [],
    ),
}


def make_role_slug(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (title or "").lower()).strip("_")
    return slug[:40] or "general_role"


def _heuristic_expand(seed_title: str) -> RoleExpansionOutput:
    low = seed_title.lower()
    for key, (aliases, excludes) in _BUILTIN_EXPANSIONS.items():
        if key in low or (key == "sqa" and ("quality assurance" in low or "qa" in low or "test" in low)):
            merged = list(dict.fromkeys([seed_title, *aliases]))
            return RoleExpansionOutput(expanded_aliases=merged[:12], exclude_keywords=excludes)
    # Generic title variations
    base = re.sub(r"^(junior|associate|trainee|entry[- ]level)\s+", "", seed_title, flags=re.I).strip()
    variants = list(dict.fromkeys([seed_title, base, f"Junior {base}", f"Associate {base}", f"Trainee {base}"]))
    return RoleExpansionOutput(expanded_aliases=[v for v in variants if v], exclude_keywords=[])


def expand_role_title(seed_title: str, llm: BaseLLMProvider | None = None) -> RoleConfig:
    """Expand a user's seed job title into related tech aliases + Bangladesh non-tech exclusions."""
    slug = make_role_slug(seed_title)
    if llm is not None:
        try:
            prompt = (
                f"Seed tech job title: {seed_title}\n\n"
                "Generate 6-12 closely related, synonymous, or junior/associate job titles commonly used "
                "on Bangladesh job boards (BDJobs, LinkedIn Bangladesh, local tech firms) so searches capture "
                "all relevant variants of this role.\n"
                "Also provide non-tech false-positive exclusion keywords common in Bangladesh if applicable "
                "(for example, Garments/Textile/Pharma/Food for Quality Assurance, or Call Center for Support)."
            )
            out = llm.generate_structured(
                prompt=prompt,
                schema=RoleExpansionOutput,
                tier=LLMTier.FAST,
                system_instruction="You are a Bangladesh tech recruiting taxonomy expert. Return clean JSON.",
                temperature=0.2,
            )
            aliases = list(dict.fromkeys([a.strip() for a in out.expanded_aliases if a.strip()]))
            excludes = list(dict.fromkeys([e.strip() for e in out.exclude_keywords if e.strip()]))
            return RoleConfig(
                slug=slug,
                seed_title=seed_title.strip(),
                expanded_aliases=aliases,
                exclude_keywords=excludes,
            )
        except Exception:
            pass

    fallback = _heuristic_expand(seed_title)
    return RoleConfig(
        slug=slug,
        seed_title=seed_title.strip(),
        expanded_aliases=fallback.expanded_aliases,
        exclude_keywords=fallback.exclude_keywords,
    )
