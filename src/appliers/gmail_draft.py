"""Official Gmail API Draft creator — strictly gmail.compose + gmail.readonly (NEVER gmail.send)."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any

from src.config import ROOT_DIR

# HARD GUARDRAIL: gmail.send is intentionally excluded so accidental auto-sending is impossible.
GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.readonly",
]

CREDENTIALS_PATH = ROOT_DIR / "credentials.json"
TOKEN_PATH = ROOT_DIR / "token.json"


@dataclass
class GmailDraftResult:
    draft_id: str
    message_id: str
    to_email: str
    subject: str
    pdf_filename: str
    draft_url: str
    updated_existing: bool


def assert_safe_gmail_scopes(scopes: list[str] | tuple[str, ...]) -> None:
    """Guardrail assertion verifying gmail.send or full-mail scope is never requested."""
    forbidden = (
        "https://www.googleapis.com/auth/gmail.send",
        "https://mail.google.com/",
    )
    for scope in scopes:
        if scope.strip().lower() in forbidden:
            raise ValueError(f"Forbidden Gmail OAuth scope detected: {scope}. Only draft creation is permitted.")


def get_gmail_connection_status(
    credentials_path: Path = CREDENTIALS_PATH,
    token_path: Path = TOKEN_PATH,
) -> dict[str, Any]:
    """Return non-sensitive Gmail OAuth setup status for the dashboard."""
    has_creds = credentials_path.is_file()
    has_token = token_path.is_file()
    connected = False
    account_email = ""
    error = ""

    if has_token:
        try:
            from google.oauth2.credentials import Credentials

            creds = Credentials.from_authorized_user_file(str(token_path), GMAIL_SCOPES)
            connected = bool(creds and (creds.valid or creds.refresh_token))
            if connected:
                from google.auth.transport.requests import Request
                from googleapiclient.discovery import build

                if creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                    token_path.write_text(creds.to_json(), encoding="utf-8")
                service = build("gmail", "v1", credentials=creds, cache_discovery=False)
                prof = service.users().getProfile(userId="me").execute()
                account_email = prof.get("emailAddress", "")
        except Exception as exc:
            error = str(exc)

    return {
        "credentials_file_present": has_creds,
        "credentials_path": str(credentials_path),
        "token_present": has_token,
        "connected": connected,
        "account_email": account_email,
        "scopes": list(GMAIL_SCOPES),
        "error": error,
    }


def authorize_gmail_interactive(
    credentials_path: Path = CREDENTIALS_PATH,
    token_path: Path = TOKEN_PATH,
) -> dict[str, Any]:
    """Run Google's official local OAuth desktop consent flow and persist token.json."""
    assert_safe_gmail_scopes(GMAIL_SCOPES)
    if not credentials_path.is_file():
        raise FileNotFoundError(
            f"Missing Google OAuth desktop client file at {credentials_path}. "
            "Download OAuth 2.0 Desktop App credentials.json from Google Cloud Console (Gmail API enabled) "
            "and place it in your project root."
        )

    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), GMAIL_SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")
    token_path.write_text(creds.to_json(), encoding="utf-8")
    return get_gmail_connection_status(credentials_path=credentials_path, token_path=token_path)


def _load_gmail_service(
    credentials_path: Path = CREDENTIALS_PATH,
    token_path: Path = TOKEN_PATH,
):
    assert_safe_gmail_scopes(GMAIL_SCOPES)
    if not token_path.is_file():
        raise RuntimeError(
            "Gmail is not connected yet. Click 'Connect Gmail' in Settings after placing credentials.json in the project root."
        )

    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = Credentials.from_authorized_user_file(str(token_path), GMAIL_SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
    if not creds.valid:
        raise RuntimeError("Gmail token expired or invalid. Please reconnect Gmail in Settings.")
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def build_mime_draft_message(
    to_email: str,
    subject: str,
    body_text: str,
    pdf_path: Path,
    attachment_filename: str | None = None,
) -> dict[str, str]:
    """Build an RFC-2822 MIME message with the verified PDF attached, base64url encoded for Gmail drafts."""
    if not to_email.strip():
        raise ValueError("Recipient HR email address is required to create a Gmail Draft.")
    if not pdf_path.is_file():
        raise FileNotFoundError(f"Tailored CV PDF not found at: {pdf_path}")

    msg = MIMEMultipart()
    msg["To"] = to_email.strip()
    msg["Subject"] = subject.strip() or "Job Application"
    msg.attach(MIMEText(body_text or "", "plain", "utf-8"))

    filename = attachment_filename or pdf_path.name
    pdf_part = MIMEApplication(pdf_path.read_bytes(), _subtype="pdf")
    pdf_part.add_header("Content-Disposition", "attachment", filename=filename)
    msg.attach(pdf_part)

    raw_bytes = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    return {"raw": raw_bytes}


def create_or_update_gmail_draft(
    to_email: str,
    subject: str,
    body_text: str,
    pdf_path: Path,
    existing_draft_id: str = "",
    service: Any | None = None,
) -> GmailDraftResult:
    """
    Create a real Gmail Draft (or update an existing draft after Stage 2 CV Regeneration).
    NEVER calls messages().send() — human clicks Send inside Gmail after final review.
    """
    assert_safe_gmail_scopes(GMAIL_SCOPES)
    gmail = service or _load_gmail_service()
    message_payload = build_mime_draft_message(
        to_email=to_email,
        subject=subject,
        body_text=body_text,
        pdf_path=pdf_path,
    )
    draft_body = {"message": message_payload}

    updated_existing = False
    if existing_draft_id.strip():
        try:
            resp = (
                gmail.users()
                .drafts()
                .update(userId="me", id=existing_draft_id.strip(), body=draft_body)
                .execute()
            )
            updated_existing = True
        except Exception:
            resp = gmail.users().drafts().create(userId="me", body=draft_body).execute()
    else:
        resp = gmail.users().drafts().create(userId="me", body=draft_body).execute()

    draft_id = str(resp.get("id", ""))
    msg_id = str((resp.get("message") or {}).get("id", ""))
    return GmailDraftResult(
        draft_id=draft_id,
        message_id=msg_id,
        to_email=to_email.strip(),
        subject=subject.strip(),
        pdf_filename=pdf_path.name,
        draft_url="https://mail.google.com/mail/u/0/#drafts",
        updated_existing=updated_existing,
    )
