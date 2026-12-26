"""Polite public logged-out LinkedIn Bangladesh job search collector (zero account risk, last 7 days)."""

from __future__ import annotations

import re
import time
from typing import Any

import httpx
from bs4 import BeautifulSoup

from src.collectors.common import RawJob, detect_application_details
from src.config import PrioritiesConfig, load_priorities

LINKEDIN_GUEST_SEARCH_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
LINKEDIN_GUEST_DETAIL_URL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"
LINKEDIN_JOB_ID_RE = re.compile(r"/jobs/view/(?:[^/?#]*-)?(\d+)", flags=re.IGNORECASE)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def canonicalize_linkedin_url(url: str) -> tuple[str, str]:
    """Return (canonical_url, job_id) for any LinkedIn job URL so SQLite deduplicates across all sources."""
    raw = (url or "").strip()
    m = LINKEDIN_JOB_ID_RE.search(raw)
    if not m:
        # Fallback: check currentJobId=<digits> query param (common on LinkedIn /jobs/collections/ & /jobs/search/)
        qm = re.search(r"currentJobId=(\d+)", raw, flags=re.IGNORECASE)
        if not qm:
            return raw, ""
        job_id = qm.group(1)
    else:
        job_id = m.group(1)
    return f"https://www.linkedin.com/jobs/view/{job_id}/", job_id


def parse_linkedin_guest_cards(html: str) -> list[RawJob]:
    """Parse LinkedIn public guest search HTML response into normalized RawJob items."""
    soup = BeautifulSoup(html or "", "html.parser")
    jobs: list[RawJob] = []
    seen_ids: set[str] = set()

    cards = soup.select("li, div.base-card, div.job-search-card")
    for card in cards:
        link = card.select_one("a.base-card__full-link, a[href*='/jobs/view/']")
        if not link or not link.get("href"):
            continue
        canonical_url, job_id = canonicalize_linkedin_url(str(link["href"]))
        if not job_id or job_id in seen_ids:
            continue

        title_el = card.select_one("h3.base-search-card__title, h3, .sr-only")
        comp_el = card.select_one("h4.base-search-card__subtitle, a.hidden-nested-link, h4")
        loc_el = card.select_one("span.job-search-card__location")

        title = re.sub(r"\s+", " ", (title_el.get_text(" ", strip=True) if title_el else link.get_text(" ", strip=True))).strip()
        company = re.sub(r"\s+", " ", comp_el.get_text(" ", strip=True)).strip() if comp_el else "LinkedIn Employer"
        location = re.sub(r"\s+", " ", loc_el.get_text(" ", strip=True)).strip() if loc_el else "Bangladesh"
        if not title:
            continue

        seen_ids.add(job_id)
        jobs.append(
            RawJob(
                source="linkedin_public",
                source_url=canonical_url,
                company=company[:120],
                title=title[:150],
                location=location[:100],
                description="",
                apply_method="portal",
                apply_url=canonical_url,
                extra={"linkedin_job_id": job_id},
            )
        )
    return jobs


def parse_linkedin_guest_detail(html: str) -> str:
    """Extract clean job description text from LinkedIn public guest jobPosting HTML."""
    soup = BeautifulSoup(html or "", "html.parser")
    desc_el = soup.select_one("div.show-more-less-html__markup, div.description__text, section.description")
    if desc_el is not None:
        return re.sub(r"\s+", " ", desc_el.get_text("\n", strip=True)).strip()[:6000]
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()[:4500]


def _build_seed_queries(priorities: PrioritiesConfig, max_queries: int = 8) -> list[str]:
    queries: list[str] = []
    seen: set[str] = set()
    for tier_name in ("high", "mid", "low"):
        tcfg = priorities.tiers.get(tier_name)
        if not tcfg:
            continue
        for role in tcfg.roles:
            seed = role.seed_title.strip()
            if seed and seed.lower() not in seen:
                seen.add(seed.lower())
                queries.append(seed)
            if len(queries) >= max_queries:
                return queries
    return queries


def _is_obvious_non_tech(title: str, priorities: PrioritiesConfig) -> bool:
    low = (title or "").lower()
    for tier in priorities.tiers.values():
        for role in tier.roles:
            for ex in role.exclude_keywords:
                if ex.strip() and ex.strip().lower() in low:
                    return True
    return False


def collect_linkedin_public(
    priorities: PrioritiesConfig | None = None,
    location: str = "Bangladesh",
    time_range_param: str = "r604800",  # Last 7 days
    max_queries: int = 8,
    max_details: int = 12,
    delay_seconds: float = 3.0,
    client: httpx.Client | None = None,
) -> tuple[list[RawJob], list[str]]:
    """
    Politely search LinkedIn's public logged-out guest job endpoints for Bangladesh roles (last 7 days).
    Zero cookies, zero login, zero risk to personal LinkedIn account.
    Stops immediately & cleanly if HTTP 429 or auth-wall is returned.
    """
    cfg = priorities or load_priorities()
    queries = _build_seed_queries(cfg, max_queries=max_queries)
    if not queries:
        return [], []

    collected: list[RawJob] = []
    seen_urls: set[str] = set()
    warnings: list[str] = []
    rate_limited = False

    owns_client = client is None
    http = client or httpx.Client(headers=_HEADERS, follow_redirects=False, timeout=20.0)
    try:
        for idx, kw in enumerate(queries):
            if rate_limited:
                break
            try:
                resp = http.get(
                    LINKEDIN_GUEST_SEARCH_URL,
                    params={
                        "keywords": kw,
                        "location": location,
                        "f_TPR": time_range_param,
                        "start": "0",
                    },
                )
                if resp.status_code in (429, 999) or resp.status_code in (301, 302, 303):
                    warnings.append(
                        f"LinkedIn public search paused politely after query '{kw}' (HTTP {resp.status_code} rate-limit/auth notice)."
                    )
                    rate_limited = True
                    break
                if resp.status_code != 200:
                    warnings.append(f"LinkedIn public query '{kw}' returned HTTP {resp.status_code}.")
                    continue

                for job in parse_linkedin_guest_cards(resp.text):
                    if job.source_url not in seen_urls:
                        seen_urls.add(job.source_url)
                        collected.append(job)
            except Exception as exc:
                warnings.append(f"LinkedIn public search error for '{kw}': {exc}")

            if idx + 1 < len(queries) and not rate_limited and delay_seconds > 0:
                time.sleep(delay_seconds)

        # Politely fetch full descriptions for up to max_details relevant Bangladesh roles to discover HR emails / Forms
        details_fetched = 0
        for job in collected:
            if rate_limited or details_fetched >= max_details:
                break
            if _is_obvious_non_tech(job.title, cfg):
                continue
            job_id = str(job.extra.get("linkedin_job_id") or "")
            if not job_id:
                continue
            if delay_seconds > 0:
                time.sleep(delay_seconds)
            try:
                dresp = http.get(LINKEDIN_GUEST_DETAIL_URL.format(job_id=job_id))
                if dresp.status_code in (429, 999) or dresp.status_code in (301, 302, 303):
                    warnings.append(
                        f"LinkedIn public detail fetch paused politely (HTTP {dresp.status_code}); kept {len(collected)} jobs."
                    )
                    rate_limited = True
                    break
                if dresp.status_code == 200:
                    desc = parse_linkedin_guest_detail(dresp.text)
                    if desc:
                        job.description = desc
                        apply_info = detect_application_details(desc, fallback_url=job.source_url)
                        job.apply_method = apply_info["apply_method"]
                        job.hr_email = apply_info["hr_email"]
                        job.required_subject = apply_info["required_subject"]
                        job.google_form_url = apply_info["google_form_url"]
                        job.apply_url = apply_info["apply_url"]
                        details_fetched += 1
            except Exception:
                continue
    finally:
        if owns_client:
            http.close()

    return collected, warnings
