"""Visible Playwright Google Form pre-filler — persistent signed-in profile, NEVER auto-submits."""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.config import DATA_DIR, load_profile, load_settings

CHROME_PROFILE_DIR = DATA_DIR / "chrome_profile"

# HARD GUARDRAIL: Any button label matching these patterns is strictly forbidden from being clicked.
FORBIDDEN_SUBMIT_PATTERNS = (
    r"\bsubmit\b",
    r"\bsend\b",
    r"\bapply\s*now\b",
    r"\bcomplete\s*application\b",
    r"\bfinish\b",
    r"\bconfirm\s*(?:and\s*)?submit\b",
)


class AutoSubmitBlockedError(RuntimeError):
    """Raised if any code ever attempts to click a form Submit/Send button."""


def assert_not_submit_button(label: str) -> None:
    """Deterministic guardrail ensuring the agent can NEVER click Submit on a form."""
    norm = re.sub(r"\s+", " ", (label or "").strip()).lower()
    for pat in FORBIDDEN_SUBMIT_PATTERNS:
        if re.search(pat, norm):
            raise AutoSubmitBlockedError(
                f"Blocked forbidden auto-submit action on button '{label}'. Human must click Submit."
            )


@dataclass
class FormPrefillReport:
    form_url: str
    pdf_path: str
    filled_fields: list[dict[str, str]] = field(default_factory=list)
    flagged_unknown_fields: list[str] = field(default_factory=list)
    manual_action_required: list[str] = field(default_factory=list)
    login_required: bool = False
    browser_left_open: bool = False
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "form_url": self.form_url,
            "pdf_path": self.pdf_path,
            "filled_fields": self.filled_fields,
            "flagged_unknown_fields": self.flagged_unknown_fields,
            "manual_action_required": self.manual_action_required,
            "login_required": self.login_required,
            "browser_left_open": self.browser_left_open,
            "message": self.message,
        }


def build_profile_field_rules(profile: dict[str, Any]) -> list[tuple[re.Pattern[str], str, str]]:
    """
    Build ordered (label_regex, canonical_key, value) mapping rules from profile.yaml.
    Blank values are intentionally omitted so the agent pauses and flags them rather than guessing.
    """
    ident = profile.get("identity", {})
    links = profile.get("links", {})
    edu = profile.get("education", {})
    cur = profile.get("current_status", {})

    raw_rules: list[tuple[str, str, str]] = [
        (r"full\s*name|your\s*name|^name\b|candidate\s*name|applicant\s*name", "full_name", str(ident.get("full_name", ""))),
        (r"e-?mail|gmail", "email", str(ident.get("email", ""))),
        (r"phone|mobile|contact\s*number|whatsapp|cell", "phone", str(ident.get("phone", ""))),
        (r"linkedin", "linkedin", str(links.get("linkedin", ""))),
        (r"github|git\s*profile|code\s*repo", "github", str(links.get("github", ""))),
        (r"behance", "behance", str(links.get("behance", ""))),
        (r"portfolio|personal\s*website", "portfolio", str(links.get("portfolio", ""))),
        (r"cgpa|gpa", "cgpa", str(edu.get("cgpa", ""))),
        (r"university|institution|college|alma\s*mater", "university", str(edu.get("university", ""))),
        (r"degree|major|education|qualification", "degree", str(edu.get("degree", ""))),
        (r"graduation\s*year|passing\s*year|year\s*of\s*graduation", "graduation_year", str(edu.get("graduation_year", ""))),
        (r"current\s*(?:company|employer|organization)", "current_company", str(cur.get("current_company", ""))),
        (r"current\s*(?:role|title|designation|position)", "current_title", str(cur.get("current_title", ""))),
        (r"years?\s*of\s*experience|total\s*experience|work\s*experience", "years_of_experience", str(cur.get("years_of_experience", ""))),
        (r"notice\s*period|joining\s*time|how\s*soon|availability", "notice_period", str(cur.get("notice_period", ""))),
        (r"expected\s*salary|salary\s*expectation|expected\s*ctc", "expected_salary_bdt", str(cur.get("expected_salary_bdt", ""))),
        (r"current\s*salary|present\s*salary|current\s*ctc", "current_salary_bdt", str(cur.get("current_salary_bdt", ""))),
        (r"current\s*address|present\s*address|street\s*address", "address", str(ident.get("address", ""))),
        (r"city|location|where\s*are\s*you\s*based|residing", "location", str(ident.get("location", ""))),
        (r"work\s*mode|remote|hybrid|on-?site", "preferred_work_mode", str(cur.get("preferred_work_mode", ""))),
    ]
    return [(re.compile(pat, flags=re.IGNORECASE), key, val.strip()) for pat, key, val in raw_rules]


def match_question_to_profile(
    question_label: str,
    rules: list[tuple[re.Pattern[str], str, str]],
) -> tuple[str, str] | None:
    """
    Match a Google Form question label against canonical profile rules.
    Returns (field_key, value) — if value is empty, returns (field_key, "") so caller flags it as missing.
    Returns None if the question is completely unknown/custom.
    """
    cleaned = re.sub(r"\s+", " ", (question_label or "").strip())
    if not cleaned:
        return None
    for pat, key, val in rules:
        if pat.search(cleaned):
            return key, val
    return None


def _keep_browser_alive_until_closed(playwright_ctx: Any, browser_context: Any) -> None:
    """Keep the visible Chromium window open until the user closes it manually after reviewing & submitting."""
    try:
        while len(browser_context.pages) > 0:
            browser_context.pages[0].wait_for_timeout(1000)
    except Exception:
        pass
    finally:
        try:
            browser_context.close()
        except Exception:
            pass
        try:
            playwright_ctx.stop()
        except Exception:
            pass


def launch_google_form_prefill(
    form_url: str,
    pdf_path: Path,
    profile: dict[str, Any] | None = None,
    browsers_path: str | None = None,
) -> FormPrefillReport:
    """
    Open a visible Chromium window (persistent profile in data/chrome_profile/),
    pre-fill matched fields from profile.yaml, detect file-upload & unknown questions,
    and leave the browser open right before Submit for human review & final click.
    """
    url = (form_url or "").strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("A valid Google Form URL (https://...) is required.")
    if not pdf_path.is_file():
        raise FileNotFoundError(f"Verified PDF CV not found: {pdf_path}")

    settings = load_settings()
    pw_dir = browsers_path or settings.playwright_browsers_path
    if pw_dir:
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = pw_dir

    prof = profile or load_profile()
    rules = build_profile_field_rules(prof)
    CHROME_PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    report = FormPrefillReport(form_url=url, pdf_path=str(pdf_path))
    ready_event = threading.Event()
    error_holder: list[Exception] = []

    def worker() -> None:
        pw = None
        ctx = None
        try:
            from playwright.sync_api import sync_playwright

            pw = sync_playwright().start()
            ctx = pw.chromium.launch_persistent_context(
                user_data_dir=str(CHROME_PROFILE_DIR),
                headless=False,
                viewport={"width": 1280, "height": 880},
                args=["--disable-blink-features=AutomationControlled"],
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1800)

            current_url = page.url.lower()
            if "accounts.google.com" in current_url or "servicelogin" in current_url:
                report.login_required = True
                report.manual_action_required.append(
                    "Google sign-in required for this form (usually because it includes CV file upload). "
                    "Sign in once in the opened browser window — your session will be remembered next time."
                )
                report.browser_left_open = True
                report.message = "Opened visible browser — Google sign-in required before pre-filling."
                ready_event.set()
                _keep_browser_alive_until_closed(pw, ctx)
                return

            # Inspect each Google Form question card (div[role="listitem"])
            items = page.locator('div[role="listitem"]')
            count = items.count()
            for i in range(count):
                card = items.nth(i)
                heading_el = card.locator('[role="heading"]').first
                label = heading_el.inner_text().strip() if heading_el.count() > 0 else ""
                clean_label = re.sub(r"\s*\*\s*$", "", label).strip()
                if not clean_label:
                    continue

                # Check for file upload widget (Google Forms uses "Add file" Drive picker or input[type=file])
                file_input = card.locator('input[type="file"]').first
                add_file_btn = card.locator('text=/add file/i').first
                if file_input.count() > 0:
                    try:
                        file_input.set_input_files(str(pdf_path))
                        report.filled_fields.append({"question": clean_label, "value": pdf_path.name})
                    except Exception:
                        report.manual_action_required.append(
                            f"Attach CV manually for '{clean_label}': {pdf_path}"
                        )
                    continue
                if add_file_btn.count() > 0 or re.search(r"resume|cv|attach|upload", clean_label, re.I):
                    report.manual_action_required.append(
                        f"Click 'Add file' for '{clean_label}' and upload: {pdf_path}"
                    )
                    continue

                # Text / Email / URL / Paragraph inputs
                text_input = card.locator(
                    'input[type="text"], input[type="email"], input[type="tel"], input[type="url"], textarea'
                ).first
                if text_input.count() > 0:
                    matched = match_question_to_profile(clean_label, rules)
                    if matched is None:
                        report.flagged_unknown_fields.append(clean_label)
                    else:
                        key, val = matched
                        if not val:
                            report.flagged_unknown_fields.append(
                                f"{clean_label} (set '{key}' in config/profile.yaml to auto-fill next time)"
                            )
                        else:
                            text_input.fill(val)
                            report.filled_fields.append({"question": clean_label, "value": val})
                    continue

                # Radio button choices — only select if exact safe match found
                radios = card.locator('div[role="radio"]')
                if radios.count() > 0:
                    matched = match_question_to_profile(clean_label, rules)
                    selected_radio = False
                    if matched and matched[1]:
                        target_val = matched[1].lower()
                        for r_idx in range(radios.count()):
                            r_el = radios.nth(r_idx)
                            opt_label = (r_el.get_attribute("data-value") or r_el.inner_text() or "").strip()
                            assert_not_submit_button(opt_label)
                            if opt_label and opt_label.lower() in target_val:
                                r_el.click()
                                report.filled_fields.append({"question": clean_label, "value": opt_label})
                                selected_radio = True
                                break
                    if not selected_radio:
                        report.flagged_unknown_fields.append(clean_label)

            # Scroll back to top so user can inspect every field cleanly before clicking Submit
            page.evaluate("window.scrollTo(0, 0)")
            report.browser_left_open = True
            report.message = (
                f"Pre-filled {len(report.filled_fields)} field(s); "
                f"{len(report.flagged_unknown_fields)} question(s) flagged for your review. "
                "Browser left open — review and click Submit yourself."
            )
            ready_event.set()
            _keep_browser_alive_until_closed(pw, ctx)
        except Exception as exc:
            error_holder.append(exc)
            ready_event.set()
            if ctx is not None:
                try:
                    ctx.close()
                except Exception:
                    pass
            if pw is not None:
                try:
                    pw.stop()
                except Exception:
                    pass

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    ready_event.wait(timeout=45.0)
    if error_holder:
        raise error_holder[0]
    return report
