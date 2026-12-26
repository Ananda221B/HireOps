"""3-Tier semantic job ranker with auto-expanded aliases, BD non-tech exclusions, and deal-breaker guards."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from src.config import PrioritiesConfig, RoleConfig, load_priorities
from src.llm.base import BaseLLMProvider, LLMTier

TIER_ORDER = ("high", "mid", "low")

# Common Bangladesh tech keywords extracted deterministically for free Keyword-Gap Badges
COMMON_TECH_KEYWORDS = [
    "Python",
    "SQL",
    "MySQL",
    "PostgreSQL",
    "JavaScript",
    "TypeScript",
    "Node.js",
    "React",
    "Playwright",
    "Selenium",
    "Cypress",
    "JMeter",
    "k6",
    "Postman",
    "REST API",
    "API Testing",
    "Manual Testing",
    "Automation Testing",
    "Regression Testing",
    "JIRA",
    "Git",
    "GitHub",
    "CI/CD",
    "Docker",
    "Pandas",
    "NumPy",
    "ETL",
    "TensorFlow",
    "Scikit-Learn",
    "Machine Learning",
    "LLM",
    "Agile",
    "Scrum",
    "PRD",
    "Linux",
    "AWS",
    "Power BI",
    "Excel",
    "Appium",
]


class SemanticRankOutput(BaseModel):
    matched_tier: str = Field(..., description="One of: high, mid, low, filtered")
    matched_role_slug: str = Field(default="")
    matched_seed_title: str = Field(default="")
    match_score: float = Field(..., ge=0, le=100)
    match_reason: str = Field(default="")
    key_requirements: list[str] = Field(default_factory=list, max_length=15)


@dataclass
class RankingResult:
    matched_tier: str
    matched_role_slug: str
    matched_seed_title: str
    match_score: float
    match_reason: str
    deal_breaker_flags: list[str] = field(default_factory=list)
    key_requirements: list[str] = field(default_factory=list)


def extract_keywords_deterministic(text: str) -> list[str]:
    norm = (text or "").lower()
    found: list[str] = []
    for kw in COMMON_TECH_KEYWORDS:
        pat = re.escape(kw.lower())
        if re.search(rf"(?<![a-z0-9]){pat}(?![a-z0-9])", norm):
            found.append(kw)
    return found[:12]


def parse_experience_years(text: str) -> int | None:
    """Extract minimum required years of experience if explicitly stated (e.g., '3-5 years', 'at least 2 years')."""
    patterns = [
        r"(?:at least|minimum|min\.?)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)",
        r"(\d{1,2})\s*(?:to|-|–)\s*\d{1,2}\s*(?:years?|yrs?)",
        r"(\d{1,2})\+\s*(?:years?|yrs?)",
    ]
    low = (text or "").lower()
    mins: list[int] = []
    for pat in patterns:
        for m in re.finditer(pat, low):
            val = int(m.group(1))
            if 0 <= val <= 15:
                mins.append(val)
    return min(mins) if mins else None


def is_deadline_expired(deadline: str | None) -> bool:
    if not deadline:
        return False
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%d/%m/%Y"):
        try:
            dt = datetime.strptime(deadline.strip(), fmt).date()
            return dt < date.today()
        except ValueError:
            continue
    return False


def evaluate_deal_breakers(
    company: str,
    title: str,
    location: str,
    description: str,
    deadline: str | None,
    priorities: PrioritiesConfig,
) -> list[str]:
    flags: list[str] = []
    db = priorities.deal_breakers
    full_text = f"{title} {description}".lower()

    if is_deadline_expired(deadline):
        flags.append("Deadline expired")

    if db.exclude_unpaid and re.search(r"\bunpaid\b", full_text):
        flags.append("Unpaid position")

    min_exp = parse_experience_years(f"{title}\n{description}")
    if min_exp is not None and min_exp > db.max_experience_years:
        flags.append(f"Requires {min_exp}+ yrs (cap: {db.max_experience_years})")

    norm_company = company.strip().lower()
    for blocked in db.company_blocklist:
        if blocked.strip() and blocked.strip().lower() in norm_company:
            flags.append(f"Blocklisted company ({blocked})")
            break

    return flags


def _matches_phrase(haystack: str, phrase: str) -> bool:
    cleaned = phrase.strip().lower()
    if not cleaned:
        return False
    return re.search(rf"(?<![a-z0-9]){re.escape(cleaned)}(?![a-z0-9])", haystack) is not None


def _heuristic_match_role(
    title: str,
    description: str,
    priorities: PrioritiesConfig,
) -> tuple[str, RoleConfig | None, float, str]:
    """
    Match job against 3 tiers in strict highest-tier-wins order (high > mid > low),
    honoring expanded aliases and Bangladesh non-tech exclude_keywords.
    """
    norm_title = (title or "").lower()
    norm_full = f"{title}\n{description}".lower()

    # Check tiers in priority order — highest tier ALWAYS wins ties
    for tier_name in TIER_ORDER:
        tier_cfg = priorities.tiers.get(tier_name)
        if not tier_cfg:
            continue

        best_role: RoleConfig | None = None
        best_score = 0.0
        best_reason = ""

        for role in tier_cfg.roles:
            # Reject if non-tech exclusion hits the title or prominently in description
            excluded_hit = next((ex for ex in role.exclude_keywords if _matches_phrase(norm_title, ex)), None)
            if not excluded_hit:
                # Also check description for strong non-tech industry markers (e.g., garments/pharma QA)
                desc_hits = [ex for ex in role.exclude_keywords if _matches_phrase(norm_full, ex)]
                if len(desc_hits) >= 2:
                    excluded_hit = desc_hits[0]
            if excluded_hit:
                continue

            terms = [role.seed_title, *role.expanded_aliases]
            title_hits = [t for t in terms if _matches_phrase(norm_title, t)]
            desc_hits = [t for t in terms if _matches_phrase(norm_full, t)]

            if title_hits:
                score = 86.0 if _matches_phrase(norm_title, role.seed_title) else 80.0
                score += min(12.0, len(desc_hits) * 2.5)
                reason = f"Title matched '{title_hits[0]}' via {role.seed_title}"
            elif len(desc_hits) >= 2:
                score = 62.0 + min(15.0, len(desc_hits) * 3.0)
                reason = f"Description matched related terms ({', '.join(desc_hits[:3])}) via {role.seed_title}"
            else:
                continue

            if score > best_score:
                best_score = min(99.0, score)
                best_role = role
                best_reason = reason

        if best_role is not None:
            return tier_name, best_role, round(best_score, 1), best_reason

    return "filtered", None, 15.0, "Did not match any priority tier role"


def rank_job(
    company: str,
    title: str,
    description: str,
    location: str = "",
    deadline: str | None = None,
    priorities: PrioritiesConfig | None = None,
    llm: BaseLLMProvider | None = None,
    use_semantic_llm: bool = True,
) -> RankingResult:
    """Classify a job into Tier 1 (high), Tier 2 (mid), Tier 3 (low), or filtered."""
    cfg = priorities or load_priorities()
    deal_breakers = evaluate_deal_breakers(company, title, location, description, deadline, cfg)
    extracted_kws = extract_keywords_deterministic(f"{title}\n{description}")

    tier, role, score, reason = _heuristic_match_role(title, description, cfg)

    # If heuristic didn't find a strong title match, optionally ask fast LLM for semantic classification
    if use_semantic_llm and llm is not None and (tier == "filtered" or score < 75.0):
        try:
            tiers_summary = []
            for tname in TIER_ORDER:
                tcfg = cfg.tiers.get(tname)
                if not tcfg:
                    continue
                roles_txt = "; ".join(
                    f"{r.slug} ({r.seed_title}; aliases: {', '.join(r.expanded_aliases[:6])}; exclude: {', '.join(r.exclude_keywords[:5])})"
                    for r in tcfg.roles
                )
                tiers_summary.append(f"- {tname}: {roles_txt}")

            prompt = (
                f"Company: {company}\nTitle: {title}\nLocation: {location}\n"
                f"Description:\n{description[:2500]}\n\n"
                f"Candidate 3-Tier Roles:\n" + "\n".join(tiers_summary) + "\n\n"
                "Classify semantically into high, mid, low, or filtered (if non-tech / unrelated / excluded). "
                "Highest matching priority tier wins ties (high > mid > low). "
                "Extract up to 10 concrete technical skill keywords required by the job."
            )
            sem = llm.generate_structured(
                prompt=prompt,
                schema=SemanticRankOutput,
                tier=LLMTier.FAST,
                system_instruction="You classify Bangladesh tech job postings into the candidate's 3 priority tiers.",
                temperature=0.1,
            )
            if sem.matched_tier in ("high", "mid", "low", "filtered"):
                # Verify highest-tier-wins if heuristic already matched a higher tier
                rank_idx = {"high": 0, "mid": 1, "low": 2, "filtered": 3}
                if rank_idx[sem.matched_tier] <= rank_idx[tier]:
                    tier = sem.matched_tier
                    score = float(sem.match_score)
                    reason = sem.match_reason or reason
                    matched_slug = sem.matched_role_slug
                    matched_seed = sem.matched_seed_title
                    merged_kws = list(dict.fromkeys([*sem.key_requirements, *extracted_kws]))[:12]
                    if any("Blocklisted" in f or "Deadline expired" in f for f in deal_breakers):
                        score = max(0.0, score - 25.0)
                    return RankingResult(
                        matched_tier=tier,
                        matched_role_slug=matched_slug,
                        matched_seed_title=matched_seed,
                        match_score=round(score, 1),
                        match_reason=reason,
                        deal_breaker_flags=deal_breakers,
                        key_requirements=merged_kws,
                    )
        except Exception:
            pass

    # Penalize score slightly if deal-breakers triggered (still visible with badge)
    if deal_breakers:
        score = max(0.0, round(score - 15.0 * len(deal_breakers), 1))

    return RankingResult(
        matched_tier=tier,
        matched_role_slug=role.slug if role else "",
        matched_seed_title=role.seed_title if role else "",
        match_score=score,
        match_reason=reason,
        deal_breaker_flags=deal_breakers,
        key_requirements=extracted_kws,
    )
