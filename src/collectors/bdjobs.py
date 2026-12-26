"""Polite BDJobs IT & Telecommunication job collector (rate-limited, deadline-aware)."""

from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from src.collectors.common import RawJob, detect_application_details

BDJOBS_IT_API = "https://gateway.bdjobs.com/Activelist/api/JobSearch/GetJobSearch"
BDJOBS_IT_SEARCH_URL = "https://jobs.bdjobs.com/jobsearch.asp?fcatId=8"
BDJOBS_DETAIL_BASE = "https://jobs.bdjobs.com/"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def _normalize_deadline(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = re.sub(r"(?i)deadline\s*:?\s*", "", raw).strip()
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return cleaned[:30] or None


def _fetch_bdjobs_detail(client: httpx.Client, url: str) -> tuple[str, dict[str, str]]:
    try:
        resp = client.get(url, timeout=15.0)
        if resp.status_code != 200:
            return "", {}
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
        details = detect_application_details(text, fallback_url=url)
        return text[:4500], details
    except Exception:
        return "", {}


def collect_bdjobs(
    max_pages: int = 2,
    fetch_details: bool = True,
    delay_seconds: float = 1.5,
) -> tuple[list[RawJob], list[str]]:
    """
    Fetch IT & Telecommunication tech listings from BDJobs politely.
    Returns (jobs, warnings).
    """
    jobs: list[RawJob] = []
    warnings: list[str] = []
    seen_urls: set[str] = set()

    with httpx.Client(headers=_HEADERS, follow_redirects=True, timeout=20.0) as client:
        # Strategy 1: Public BDJobs search API (IT & Telecom category fcat=8)
        api_ok = False
        for page in range(1, max_pages + 1):
            try:
                resp = client.get(
                    BDJOBS_IT_API,
                    params={"fcat": "8", "pg": str(page), "rpp": "25"},
                    timeout=15.0,
                )
                if resp.status_code == 200 and resp.headers.get("content-type", "").startswith("application/json"):
                    data = resp.json()
                    items = data.get("data") or data.get("Data") or []
                    if isinstance(items, list) and items:
                        api_ok = True
                        for item in items:
                            jid = str(item.get("Jobid") or item.get("jobId") or item.get("id") or "").strip()
                            title = str(item.get("jobTitle") or item.get("JobTitle") or "").strip()
                            company = str(item.get("companyName") or item.get("CompanyName") or "").strip()
                            if not title or not company:
                                continue
                            detail_url = (
                                f"https://jobs.bdjobs.com/jobdetails.asp?id={jid}&fcatId=8"
                                if jid
                                else BDJOBS_IT_SEARCH_URL
                            )
                            if detail_url in seen_urls:
                                continue
                            seen_urls.add(detail_url)
                            location = str(item.get("location") or item.get("Location") or "Bangladesh").strip()
                            deadline = _normalize_deadline(str(item.get("deadline") or item.get("Deadline") or ""))
                            edu = str(item.get("eduRec") or item.get("experience") or "")
                            desc = f"Experience/Requirements: {edu}".strip()
                            apply_info = detect_application_details(desc, fallback_url=detail_url)
                            if fetch_details and jid and len(jobs) < 25:
                                time.sleep(delay_seconds)
                                full_desc, det = _fetch_bdjobs_detail(client, detail_url)
                                if full_desc:
                                    desc = full_desc
                                if det:
                                    apply_info = det
                            jobs.append(
                                RawJob(
                                    source="bdjobs",
                                    source_url=detail_url,
                                    company=company,
                                    title=title,
                                    location=location,
                                    deadline=deadline,
                                    description=desc,
                                    apply_method=apply_info.get("apply_method", "portal"),
                                    hr_email=apply_info.get("hr_email", ""),
                                    required_subject=apply_info.get("required_subject", ""),
                                    google_form_url=apply_info.get("google_form_url", ""),
                                    apply_url=apply_info.get("apply_url", detail_url),
                                )
                            )
                if page < max_pages:
                    time.sleep(delay_seconds)
            except Exception as exc:
                warnings.append(f"BDJobs API page {page} fallback triggered: {exc}")
                break

        # Strategy 2: HTML search page fallback if API structure changed
        if not api_ok:
            try:
                resp = client.get(BDJOBS_IT_SEARCH_URL, timeout=20.0)
                if resp.status_code == 200:
                    soup = BeautifulSoup(resp.text, "html.parser")
                    for card in soup.select(".norm-jobs-wrapper, .sout-jobs-wrapper, .job-card"):
                        title_el = card.select_one(".job-title-text a, h2 a, a[href*='jobdetails']")
                        comp_el = card.select_one(".comp-name-text, .company-name")
                        if not title_el:
                            continue
                        title = title_el.get_text(" ", strip=True)
                        company = comp_el.get_text(" ", strip=True) if comp_el else "BDJobs Employer"
                        href = title_el.get("href") or ""
                        url = urljoin(BDJOBS_DETAIL_BASE, href)
                        if not title or url in seen_urls:
                            continue
                        seen_urls.add(url)
                        loc_el = card.select_one(".locon-text-d, .location")
                        dl_el = card.select_one(".dead-text-d, .deadline")
                        card_text = card.get_text(" ", strip=True)
                        apply_info = detect_application_details(card_text, fallback_url=url)
                        jobs.append(
                            RawJob(
                                source="bdjobs",
                                source_url=url,
                                company=company,
                                title=title,
                                location=loc_el.get_text(" ", strip=True) if loc_el else "Bangladesh",
                                deadline=_normalize_deadline(dl_el.get_text(" ", strip=True) if dl_el else None),
                                description=card_text[:2000],
                                apply_method=apply_info["apply_method"],
                                hr_email=apply_info["hr_email"],
                                required_subject=apply_info["required_subject"],
                                google_form_url=apply_info["google_form_url"],
                                apply_url=apply_info["apply_url"],
                            )
                        )
                else:
                    warnings.append(f"BDJobs HTML returned HTTP {resp.status_code}")
            except Exception as exc:
                warnings.append(f"BDJobs HTML fetch error: {exc}")

    return jobs, warnings
