"""Safety guardrail tests: Gmail compose-only drafts, Google Form no-auto-submit, Ready Pack ZIP."""

from __future__ import annotations

import base64
import email
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.appliers.gmail_draft import (
    GMAIL_SCOPES,
    assert_safe_gmail_scopes,
    build_mime_draft_message,
    create_or_update_gmail_draft,
)
from src.appliers.google_form import (
    AutoSubmitBlockedError,
    assert_not_submit_button,
    build_profile_field_rules,
    match_question_to_profile,
)
from src.appliers.ready_pack import generate_ready_pack
from src.config import PROFILE_EXAMPLE_PATH, load_profile


def test_gmail_scopes_strictly_exclude_send_permission() -> None:
    assert_safe_gmail_scopes(GMAIL_SCOPES)
    assert all("gmail.send" not in s for s in GMAIL_SCOPES)

    with pytest.raises(ValueError, match="Forbidden Gmail OAuth scope"):
        assert_safe_gmail_scopes(["https://www.googleapis.com/auth/gmail.send"])

    with pytest.raises(ValueError, match="Forbidden Gmail OAuth scope"):
        assert_safe_gmail_scopes(["https://mail.google.com/"])


def test_gmail_draft_creates_mime_with_pdf_and_never_calls_messages_send(tmp_path: Path) -> None:
    fake_pdf = tmp_path / "Alex_Rahman_CV.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n%fake-test-pdf\n")

    mime = build_mime_draft_message(
        to_email="hr@example-company.com",
        subject="Application for Backend Engineer - Alex Rahman",
        body_text="Hello Hiring Team,\nPlease find attached my CV.",
        pdf_path=fake_pdf,
    )
    decoded = base64.urlsafe_b64decode(mime["raw"])
    parsed = email.message_from_bytes(decoded)
    assert parsed["To"] == "hr@example-company.com"
    assert parsed["Subject"] == "Application for Backend Engineer - Alex Rahman"
    attachments = [p.get_filename() for p in parsed.walk() if p.get_filename()]
    assert "Alex_Rahman_CV.pdf" in attachments

    mock_service = MagicMock()
    mock_service.users().drafts().create().execute.return_value = {"id": "draft_123", "message": {"id": "msg_456"}}

    res = create_or_update_gmail_draft(
        to_email="hr@example-company.com",
        subject="Application for Backend Engineer - Alex Rahman",
        body_text="Hello Hiring Team",
        pdf_path=fake_pdf,
        service=mock_service,
    )
    assert res.draft_id == "draft_123"
    assert res.updated_existing is False
    # Guardrail: messages().send() must never be called
    assert mock_service.users().messages().send.called is False


def test_google_form_submit_button_guardrail_blocks_submission() -> None:
    for forbidden in ("Submit", "Send", "Apply Now", "Complete Application", "Finish", "Confirm and Submit"):
        with pytest.raises(AutoSubmitBlockedError):
            assert_not_submit_button(forbidden)

    # Safe option labels pass cleanly
    assert_not_submit_button("Hybrid")
    assert_not_submit_button("Dhaka")
    assert_not_submit_button("Yes")


def test_google_form_profile_matching_fills_known_and_flags_blank_or_unknown() -> None:
    profile = load_profile(PROFILE_EXAMPLE_PATH)
    rules = build_profile_field_rules(profile)

    assert match_question_to_profile("Full Name *", rules) == ("full_name", "Alex Rahman")
    assert match_question_to_profile("Email Address", rules) == ("email", "alex.rahman@example.com")
    assert match_question_to_profile("Mobile / WhatsApp Number", rules) == ("phone", "+880-1700-000000")
    assert match_question_to_profile("GitHub Profile URL", rules)[1].startswith("https://github.com/")
    assert match_question_to_profile("University Name", rules) == (
        "university",
        "Example University of Science & Technology",
    )
    assert match_question_to_profile("Undergraduate CGPA", rules) == ("cgpa", "3.45")

    # Blank expected_salary_bdt returns empty value so pre-filler flags instead of guessing
    sal_match = match_question_to_profile("What is your expected salary in BDT?", rules)
    assert sal_match is not None and sal_match[0] == "expected_salary_bdt"

    # Custom essay question returns None so pre-filler flags it for human input
    assert match_question_to_profile("Describe the toughest production bug you ever debugged.", rules) is None


def test_ready_pack_generates_folder_and_zip(tmp_path: Path) -> None:
    arch = tmp_path / "app_1"
    arch.mkdir()
    pdf = arch / "Alex_Rahman_CV.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%test\n")

    app_record = {
        "company": "Example Tech Ltd.",
        "title": "Backend Software Engineer",
        "role_slug": "backend_engineer",
        "cv_source": "cached_role",
        "cv_pdf_path": str(pdf),
        "archive_dir": str(arch),
        "hr_email": "jobs@example-tech.com",
        "email_subject": "Application for Backend Software Engineer - Alex Rahman",
        "cover_letter": "Dear Hiring Team...",
        "apply_url": "https://example-tech.com/careers/backend",
    }
    pack = generate_ready_pack(app_record, profile=load_profile(PROFILE_EXAMPLE_PATH))
    assert pack.zip_path.is_file()
    with zipfile.ZipFile(pack.zip_path, "r") as zf:
        names = set(zf.namelist())
    assert "Alex_Rahman_CV.pdf" in names
    assert "cover_letter.txt" in names
    assert "quick_copy_profile.txt" in names
    assert "open_apply_link.url" in names
