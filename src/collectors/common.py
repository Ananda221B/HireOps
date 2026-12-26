"""Shared types and Bangladesh job-circular extraction helpers (emails, subject rules, Google Forms)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_OBFUSCATED_EMAIL_RE = re.compile(
    r"\b([A-Za-z0-9._%+-]+)\s*(?:\[at\]|\(at\)|\sat\s)\s*([A-Za-z0-9.-]+)\s*(?:\[dot\]|\(dot\)|\sdot\s)\s*([A-Za-z]{2,})\b",
    flags=re.IGNORECASE,
)
_GFORM_RE = re.compile(r"(https?://(?:docs\.google\.com/forms/[^\s\"'<>]+|forms\.gle/[^\s\"'<>]+))", flags=re.I)
_SUBJECT_RE = re.compile(
    r"(?:subject\s*(?:line)?|mention(?:\s+the)?\s+subject)\s*(?:as|:|should\s+be|must\s+be)?\s*[\"'\u201c\u201d]?([^\n\"'\u201d]{4,90})[\"'\u201d]?",
    flags=re.IGNORECASE,
)

_IGNORED_EMAIL_DOMAINS = {"example.com", "sentry.io", "bdjobs.com", "w3.org", "schema.org"}


@dataclass
class RawJob:
    source: str
    company: str
    title: str
    source_url: str = ""
    location: str = ""
    deadline: str | None = None
    description: str = ""
    apply_method: str = "portal"
    hr_email: str = ""
    required_subject: str = ""
    google_form_url: str = ""
    apply_url: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_db_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "source_url": self.source_url,
            "company": self.company,
            "title": self.title,
            "location": self.location,
            "deadline": self.deadline,
            "description": self.description,
            "apply_method": self.apply_method,
            "hr_email": self.hr_email,
            "required_subject": self.required_subject,
            "google_form_url": self.google_form_url,
            "apply_url": self.apply_url or self.source_url,
        }


def detect_application_details(text: str, fallback_url: str = "") -> dict[str, str]:
    """Extract Google Form URL, HR email (including obfuscated BD formats), and subject-line rules from prose."""
    raw = text or ""

    gform_url = ""
    gm = _GFORM_RE.search(raw)
    if gm:
        gform_url = gm.group(1).rstrip(").,;]")
    elif fallback_url and _GFORM_RE.search(fallback_url):
        gform_url = fallback_url

    hr_email = ""
    for m in _EMAIL_RE.finditer(raw):
        candidate = m.group(1).strip()
        domain = candidate.split("@")[-1].lower()
        if domain not in _IGNORED_EMAIL_DOMAINS:
            hr_email = candidate
            break
    if not hr_email:
        ob = _OBFUSCATED_EMAIL_RE.search(raw)
        if ob:
            hr_email = f"{ob.group(1)}@{ob.group(2)}.{ob.group(3)}".lower()

    required_subject = ""
    sm = _SUBJECT_RE.search(raw)
    if sm:
        required_subject = re.sub(r"\s+", " ", sm.group(1)).strip(" .:;-")

    if gform_url:
        apply_method = "google_form"
    elif hr_email:
        apply_method = "email"
    else:
        apply_method = "portal"

    return {
        "apply_method": apply_method,
        "hr_email": hr_email,
        "required_subject": required_subject,
        "google_form_url": gform_url,
        "apply_url": gform_url or fallback_url,
    }
