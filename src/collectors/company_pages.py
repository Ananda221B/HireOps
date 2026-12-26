"""Unlimited Company Watchlist collector with 3-tier adaptive strategy (ATS JSON API -> HTML -> Playwright/LLM)."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from src.collectors.common import RawJob, detect_application_details
from src.llm.base import BaseLLMProvider, LLMTier

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_JOB_LINK_HINT_RE = re.compile(
    r"(?:job|career|position|opening|vacancy|apply|role|intern|engineer|analyst|developer|qa|sqa|manager|designer)",
    flags=re.IGNORECASE,
)


class ExtractedPageJob(BaseModel):
    title: str
    location: str = "Dhaka, Bangladesh"
    url: str = ""
    description: str = ""
    deadline: str | None = None


class ExtractedCompanyJobs(BaseModel):
    jobs: list[ExtractedPageJob] = Field(default_factory=list, max_length=40)


@dataclass
class CompanyTestResult:
    ok: bool
    detected_strategy: str
    job_count: int
    sample_jobs: list[dict[str, Any]]
    message: str


def detect_ats_api(careers_url: str) -> tuple[str, str] | None:
    """Detect well-known ATS career URLs and return (strategy_name, api_url)."""
    parsed = urlparse(careers_url.strip())
    host = parsed.netloc.lower()
    parts = [p for p in parsed.path.split("/") if p]

    # Greenhouse: boards.greenhouse.io/<slug> or job-boards.greenhouse.io/<slug>
    if "greenhouse.io" in host and parts:
        slug = parts[0]
        return "ats_greenhouse", f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"

    # Lever: jobs.lever.co/<slug>
    if "lever.co" in host and parts:
        slug = parts[0]
        return "ats_lever", f"https://api.lever.co/v0/postings/{slug}?mode=json"

    # Workable: apply.workable.com/<slug>
    if "workable.com" in host and parts:
        slug = parts[0]
        return "ats_workable", f"https://apply.workable.com/api/v3/accounts/{slug}/jobs"

    # Ashby: jobs.ashbyhq.com/<slug>
    if "ashbyhq.com" in host and parts:
        slug = parts[0]
        return "ats_ashby", f"https://api.ashbyhq.com/posting-api/job-board/{slug}"

    # SmartRecruiters: careers.smartrecruiters.com/<slug>
    if "smartrecruiters.com" in host and parts:
        slug = parts[0]
        return "ats_smartrecruiters", f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"

    return None


def _fetch_ats_jobs(
    client: httpx.Client,
    company_name: str,
    strategy: str,
    api_url: str,
    fallback_url: str,
) -> list[RawJob]:
    jobs: list[RawJob] = []
    if strategy == "ats_workable":
        resp = client.post(api_url, json={"query": "", "location": [], "department": [], "worktype": []}, timeout=20.0)
        resp.raise_for_status()
        items = resp.json().get("results") or []
        slug = urlparse(fallback_url).path.strip("/").split("/")[0]
        for item in items:
            title = (item.get("title") or "").strip()
            shortcode = item.get("shortcode") or ""
            url = f"https://apply.workable.com/{slug}/j/{shortcode}/" if shortcode else fallback_url
            loc_obj = item.get("location") or {}
            loc = ", ".join(filter(None, [loc_obj.get("city"), loc_obj.get("country")])) or "Remote / BD"
            if title:
                jobs.append(RawJob(source="company_page", source_url=url, company=company_name, title=title, location=loc, apply_url=url))
        return jobs

    resp = client.get(api_url, timeout=20.0)
    resp.raise_for_status()
    data = resp.json()

    if strategy == "ats_greenhouse":
        for item in data.get("jobs") or []:
            title = (item.get("title") or "").strip()
            url = item.get("absolute_url") or fallback_url
            loc = (item.get("location") or {}).get("name") or ""
            desc_html = item.get("content") or ""
            desc = BeautifulSoup(desc_html, "html.parser").get_text(" ", strip=True)[:3500]
            info = detect_application_details(desc, fallback_url=url)
            if title:
                jobs.append(
                    RawJob(
                        source="company_page",
                        source_url=url,
                        company=company_name,
                        title=title,
                        location=loc,
                        description=desc,
                        apply_method=info["apply_method"],
                        hr_email=info["hr_email"],
                        required_subject=info["required_subject"],
                        google_form_url=info["google_form_url"],
                        apply_url=info["apply_url"],
                    )
                )
    elif strategy == "ats_lever":
        for item in data if isinstance(data, list) else []:
            title = (item.get("text") or "").strip()
            url = item.get("hostedUrl") or fallback_url
            loc = (item.get("categories") or {}).get("location") or ""
            desc = (item.get("descriptionPlain") or "")[:3500]
            info = detect_application_details(desc, fallback_url=url)
            if title:
                jobs.append(
                    RawJob(
                        source="company_page",
                        source_url=url,
                        company=company_name,
                        title=title,
                        location=loc,
                        description=desc,
                        apply_method=info["apply_method"],
                        hr_email=info["hr_email"],
                        required_subject=info["required_subject"],
                        google_form_url=info["google_form_url"],
                        apply_url=info["apply_url"],
                    )
                )
    elif strategy == "ats_ashby":
        for item in data.get("jobs") or []:
            title = (item.get("title") or "").strip()
            url = item.get("jobUrl") or fallback_url
            loc = item.get("location") or ""
            desc = (item.get("descriptionPlain") or "")[:3500]
            if title:
                jobs.append(RawJob(source="company_page", source_url=url, company=company_name, title=title, location=loc, description=desc, apply_url=url))
    elif strategy == "ats_smartrecruiters":
        for item in data.get("content") or []:
            title = (item.get("name") or "").strip()
            ref_id = item.get("id") or ""
            loc_obj = item.get("location") or {}
            loc = ", ".join(filter(None, [loc_obj.get("city"), loc_obj.get("country")]))
            url = f"{fallback_url.rstrip('/')}/{ref_id}" if ref_id else fallback_url
            if title:
                jobs.append(RawJob(source="company_page", source_url=url, company=company_name, title=title, location=loc, apply_url=url))
    return jobs


def _extract_jobs_from_html_heuristic(html: str, company_name: str, base_url: str) -> list[RawJob]:
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header"]):
        tag.decompose()

    jobs: list[RawJob] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=True):
        text = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        href = str(a["href"]).strip()
        if not text or len(text) < 4 or len(text) > 110:
            continue
        if href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        full_url = urljoin(base_url, href)
        combined = f"{text} {href}"
        if not _JOB_LINK_HINT_RE.search(combined):
            continue
        if text.lower() in ("careers", "jobs", "apply now", "view jobs", "open positions", "learn more", "see all"):
            continue
        key = f"{text.lower()}::{full_url}"
        if key in seen:
            continue
        seen.add(key)

        parent = a.find_parent(["li", "tr", "article", "div"]) or a
        snippet = re.sub(r"\s+", " ", parent.get_text(" ", strip=True))[:600]
        info = detect_application_details(snippet, fallback_url=full_url)
        jobs.append(
            RawJob(
                source="company_page",
                source_url=full_url,
                company=company_name,
                title=text,
                location="Bangladesh",
                description=snippet,
                apply_method=info["apply_method"],
                hr_email=info["hr_email"],
                required_subject=info["required_subject"],
                google_form_url=info["google_form_url"],
                apply_url=info["apply_url"],
            )
        )
    return jobs[:40]


def _extract_jobs_with_llm(page_text: str, company_name: str, base_url: str, llm: BaseLLMProvider) -> list[RawJob]:
    prompt = (
        f"Company: {company_name}\nCareers Page URL: {base_url}\n\n"
        f"Page Text:\n{page_text[:8000]}\n\n"
        "Extract all active job openings listed on this careers page. "
        "Ignore navigation links, marketing copy, and generic CTAs."
    )
    extracted = llm.generate_structured(
        prompt=prompt,
        schema=ExtractedCompanyJobs,
        tier=LLMTier.FAST,
        system_instruction="Extract structured job openings from a company career page.",
        temperature=0.1,
    )
    results: list[RawJob] = []
    for item in extracted.jobs:
        url = urljoin(base_url, item.url) if item.url else base_url
        info = detect_application_details(item.description, fallback_url=url)
        results.append(
            RawJob(
                source="company_page",
                source_url=url,
                company=company_name,
                title=item.title.strip(),
                location=item.location or "Bangladesh",
                deadline=item.deadline,
                description=item.description,
                apply_method=info["apply_method"],
                hr_email=info["hr_email"],
                required_subject=info["required_subject"],
                google_form_url=info["google_form_url"],
                apply_url=info["apply_url"],
            )
        )
    return results


def fetch_company_jobs(
    company_name: str,
    careers_url: str,
    strategy: str = "auto",
    llm: BaseLLMProvider | None = None,
) -> tuple[list[RawJob], str, str | None]:
    """
    Fetch jobs for a single watched company using 3-tier adaptive detection.
    Returns (jobs, detected_strategy, error_message_or_none).
    """
    url = careers_url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    with httpx.Client(headers=_HEADERS, follow_redirects=True, timeout=20.0) as client:
        # Tier A: ATS JSON API
        ats = detect_ats_api(url)
        if ats is not None:
            ats_strategy, api_url = ats
            try:
                jobs = _fetch_ats_jobs(client, company_name, ats_strategy, api_url, url)
                return jobs, ats_strategy, None
            except Exception as exc:
                # Fall through to HTML if ATS slug check failed
                ats_err = str(exc)
        else:
            ats_err = None

        # Tier B: Static HTML fetch
        try:
            resp = client.get(url, timeout=20.0)
            resp.raise_for_status()
            html = resp.text
            jobs = _extract_jobs_from_html_heuristic(html, company_name, url)
            if jobs:
                return jobs, "html_heuristic", None

            # Optional LLM HTML text extraction if heuristic found 0 links
            if llm is not None:
                soup = BeautifulSoup(html, "html.parser")
                for t in soup(["script", "style", "noscript"]):
                    t.decompose()
                clean_text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
                if len(clean_text) > 150:
                    llm_jobs = _extract_jobs_with_llm(clean_text, company_name, url, llm)
                    if llm_jobs:
                        return llm_jobs, "html_llm", None
            return [], "html_heuristic", ats_err
        except Exception as exc:
            return [], strategy or "auto", f"Fetch error: {exc}"


def test_company_url(
    company_name: str,
    careers_url: str,
    llm: BaseLLMProvider | None = None,
) -> CompanyTestResult:
    """Live preview tester for the UI 'Add Company -> Test URL' button."""
    jobs, detected, err = fetch_company_jobs(company_name, careers_url, strategy="auto", llm=llm)
    if err and not jobs:
        return CompanyTestResult(
            ok=False,
            detected_strategy=detected,
            job_count=0,
            sample_jobs=[],
            message=err,
        )
    samples = [
        {"title": j.title, "location": j.location, "apply_method": j.apply_method, "url": j.source_url}
        for j in jobs[:8]
    ]
    msg = (
        f"Detected {detected} — found {len(jobs)} job listing(s)."
        if jobs
        else f"Connected via {detected}, but found 0 open listings right now (page may be JS-rendered or currently empty)."
    )
    return CompanyTestResult(
        ok=True,
        detected_strategy=detected,
        job_count=len(jobs),
        sample_jobs=samples,
        message=msg,
    )


def collect_watched_companies(
    companies: list[dict[str, Any]],
    llm: BaseLLMProvider | None = None,
    delay_seconds: float = 1.5,
) -> tuple[list[RawJob], dict[int, dict[str, Any]], list[str]]:
    """Scan all active watched companies politely."""
    all_jobs: list[RawJob] = []
    company_updates: dict[int, dict[str, Any]] = {}
    warnings: list[str] = []

    for idx, comp in enumerate(companies):
        if not comp.get("active", 1):
            continue
        jobs, detected, err = fetch_company_jobs(
            company_name=comp["name"],
            careers_url=comp["careers_url"],
            strategy=comp.get("fetch_strategy", "auto"),
            llm=llm,
        )
        company_updates[int(comp["id"])] = {
            "fetch_strategy": detected,
            "last_job_count": len(jobs),
            "last_error": err or "",
        }
        if err:
            warnings.append(f"{comp['name']}: {err}")
        all_jobs.extend(jobs)
        if idx + 1 < len(companies):
            time.sleep(delay_seconds)

    return all_jobs, company_updates, warnings
