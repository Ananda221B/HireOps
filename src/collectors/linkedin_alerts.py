"""Ban-safe LinkedIn Job Alert collector via official Gmail API (read-only; zero LinkedIn scraping)."""

from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from src.collectors.common import RawJob, detect_application_details
from src.config import ROOT_DIR

LINKEDIN_JOB_URL_RE = re.compile(r"https?://(?:www\.)?linkedin\.com/(?:comm/)?jobs/view/(\d+)", flags=re.I)


def _decode_part_data(data: str) -> str:
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="ignore")


def _extract_email_html_and_text(payload: dict[str, Any]) -> tuple[str, str]:
    html_parts: list[str] = []
    text_parts: list[str] = []

    def walk(part: dict[str, Any]) -> None:
        mime = (part.get("mimeType") or "").lower()
        body_data = (part.get("body") or {}).get("data")
        if body_data:
            decoded = _decode_part_data(body_data)
            if "html" in mime:
                html_parts.append(decoded)
            elif "plain" in mime:
                text_parts.append(decoded)
        for sub in part.get("parts") or []:
            walk(sub)

    walk(payload)
    return "\n".join(html_parts), "\n".join(text_parts)


def parse_linkedin_alert_html(html: str) -> list[RawJob]:
    """Parse job cards from a LinkedIn Job Alert email HTML body cleanly."""
    soup = BeautifulSoup(html or "", "html.parser")
    jobs: list[RawJob] = []
    seen_ids: set[str] = set()

    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"])
        m = LINKEDIN_JOB_URL_RE.search(href)
        if not m:
            continue
        job_id = m.group(1)
        if job_id in seen_ids:
            continue
        title = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))
        if len(title) < 3 or title.lower() in ("view job", "apply", "see all jobs", "view all jobs"):
            continue
        seen_ids.add(job_id)

        # Look at nearby container text for company and location
        container = anchor.find_parent(["td", "tr", "div", "li"]) or anchor
        lines = [ln.strip() for ln in container.get_text("\n", strip=True).splitlines() if ln.strip()]
        company = "LinkedIn Employer"
        location = "Bangladesh / Remote"
        for idx, line in enumerate(lines):
            if title.lower() in line.lower():
                if idx + 1 < len(lines):
                    next_line = lines[idx + 1]
                    if "·" in next_line:
                        parts = [p.strip() for p in next_line.split("·", 1)]
                        company = parts[0] or company
                        location = parts[1] or location
                    else:
                        company = next_line
                        if idx + 2 < len(lines):
                            location = lines[idx + 2]
                break

        canonical_url = f"https://www.linkedin.com/jobs/view/{job_id}/"
        snippet = " | ".join(lines[:6])
        apply_info = detect_application_details(snippet, fallback_url=canonical_url)
        jobs.append(
            RawJob(
                source="linkedin_alert",
                source_url=canonical_url,
                company=company[:120],
                title=title[:150],
                location=location[:100],
                description=snippet,
                apply_method=apply_info["apply_method"],
                hr_email=apply_info["hr_email"],
                required_subject=apply_info["required_subject"],
                google_form_url=apply_info["google_form_url"],
                apply_url=canonical_url,
            )
        )
    return jobs


def collect_linkedin_alerts(
    days_back: int = 7,
    max_emails: int = 15,
    token_path: Path | None = None,
) -> tuple[list[RawJob], list[str]]:
    """
    Read recent LinkedIn Job Alert emails via Gmail API (read-only).
    Gracefully returns a setup note if Gmail OAuth token.json is not yet configured (Phase 3).
    """
    tpath = token_path or (ROOT_DIR / "token.json")
    if not tpath.is_file():
        # Optional channel — silently skip when Gmail OAuth isn't connected so scans stay quiet.
        return [], []

    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials.from_authorized_user_file(str(tpath))
        service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        query = f"(from:jobalerts-noreply@linkedin.com OR from:jobs-listings@linkedin.com) newer_than:{days_back}d"
        listed = service.users().messages().list(userId="me", q=query, maxResults=max_emails).execute()
        messages = listed.get("messages") or []

        all_jobs: list[RawJob] = []
        seen_urls: set[str] = set()
        for msg_ref in messages:
            msg = service.users().messages().get(userId="me", id=msg_ref["id"], format="full").execute()
            html, _ = _extract_email_html_and_text(msg.get("payload") or {})
            for job in parse_linkedin_alert_html(html):
                if job.source_url not in seen_urls:
                    seen_urls.add(job.source_url)
                    all_jobs.append(job)
        return all_jobs, []
    except Exception as exc:
        return [], [f"LinkedIn Gmail Alert read error: {exc}"]
