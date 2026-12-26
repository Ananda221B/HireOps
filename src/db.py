"""SQLite persistence layer: job queue, deduplication, companies, applications, and daily LLM usage."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from src.config import DB_PATH


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def make_job_fingerprint(company: str, title: str) -> str:
    normalized = f"{normalize_text(company)}::{normalize_text(title)}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    careers_url TEXT NOT NULL UNIQUE,
    fetch_strategy TEXT NOT NULL DEFAULT 'auto',
    active INTEGER NOT NULL DEFAULT 1,
    last_checked_at TEXT,
    last_job_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL,
    source_url TEXT,
    company TEXT NOT NULL,
    title TEXT NOT NULL,
    location TEXT DEFAULT '',
    deadline TEXT,
    description TEXT NOT NULL DEFAULT '',
    apply_method TEXT NOT NULL DEFAULT 'portal',
    hr_email TEXT DEFAULT '',
    required_subject TEXT DEFAULT '',
    google_form_url TEXT DEFAULT '',
    apply_url TEXT DEFAULT '',
    matched_tier TEXT NOT NULL DEFAULT 'unclassified',
    matched_role_slug TEXT DEFAULT '',
    matched_seed_title TEXT DEFAULT '',
    match_score REAL NOT NULL DEFAULT 0.0,
    match_reason TEXT DEFAULT '',
    deal_breaker_flags TEXT NOT NULL DEFAULT '[]',
    key_requirements TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'NEW',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_status_tier ON jobs(status, matched_tier);
CREATE INDEX IF NOT EXISTS idx_jobs_source_url ON jobs(source_url);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    role_slug TEXT NOT NULL,
    cv_source TEXT NOT NULL,
    cv_tex_path TEXT NOT NULL,
    cv_pdf_path TEXT NOT NULL,
    archive_dir TEXT NOT NULL,
    keyword_coverage_json TEXT NOT NULL DEFAULT '{}',
    cover_letter TEXT DEFAULT '',
    email_subject TEXT DEFAULT '',
    gmail_draft_id TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'PREPARED',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_applications_job_id ON applications(job_id);

CREATE TABLE IF NOT EXISTS daily_usage (
    usage_date TEXT NOT NULL,
    tier TEXT NOT NULL,
    call_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (usage_date, tier)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    entity_id TEXT DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
"""


class Database:
    """Thread-safe lightweight SQLite wrapper for the personal job-hunting agent."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    # ---- Daily LLM Cost Guardrail ----

    def get_daily_usage(self, tier: str, usage_date: str | None = None) -> int:
        day = usage_date or date.today().isoformat()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT call_count FROM daily_usage WHERE usage_date = ? AND tier = ?",
                (day, tier),
            ).fetchone()
            return int(row["call_count"]) if row else 0

    def increment_daily_usage(self, tier: str, usage_date: str | None = None) -> int:
        day = usage_date or date.today().isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO daily_usage (usage_date, tier, call_count)
                VALUES (?, ?, 1)
                ON CONFLICT(usage_date, tier) DO UPDATE SET call_count = call_count + 1
                """,
                (day, tier),
            )
            row = conn.execute(
                "SELECT call_count FROM daily_usage WHERE usage_date = ? AND tier = ?",
                (day, tier),
            ).fetchone()
            return int(row["call_count"])

    # ---- Jobs & Deduplication ----

    def upsert_job(self, job: dict[str, Any]) -> tuple[int, bool]:
        """Insert a job if unseen (by fingerprint or URL). Returns (job_id, created)."""
        fp = job.get("fingerprint") or make_job_fingerprint(job["company"], job["title"])
        source_url = (job.get("source_url") or "").strip()
        now = _utc_now()

        with self.connect() as conn:
            existing = conn.execute(
                "SELECT id FROM jobs WHERE fingerprint = ? OR (source_url != '' AND source_url = ?)",
                (fp, source_url),
            ).fetchone()
            if existing:
                return int(existing["id"]), False

            cur = conn.execute(
                """
                INSERT INTO jobs (
                    fingerprint, source, source_url, company, title, location, deadline,
                    description, apply_method, hr_email, required_subject, google_form_url,
                    apply_url, matched_tier, matched_role_slug, matched_seed_title,
                    match_score, match_reason, deal_breaker_flags, key_requirements,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fp,
                    job.get("source", "manual"),
                    source_url,
                    job["company"].strip(),
                    job["title"].strip(),
                    job.get("location", ""),
                    job.get("deadline"),
                    job.get("description", ""),
                    job.get("apply_method", "portal"),
                    job.get("hr_email", ""),
                    job.get("required_subject", ""),
                    job.get("google_form_url", ""),
                    job.get("apply_url", ""),
                    job.get("matched_tier", "unclassified"),
                    job.get("matched_role_slug", ""),
                    job.get("matched_seed_title", ""),
                    float(job.get("match_score", 0.0)),
                    job.get("match_reason", ""),
                    json.dumps(job.get("deal_breaker_flags", [])),
                    json.dumps(job.get("key_requirements", [])),
                    job.get("status", "NEW"),
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid), True

    def get_job(self, job_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return self._deserialize_job(row) if row else None

    def list_jobs(
        self,
        tier: str | None = None,
        status: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if tier:
            clauses.append("matched_tier = ?")
            params.append(tier)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT * FROM jobs
            {where}
            ORDER BY match_score DESC, COALESCE(deadline, '9999-12-31') ASC, id DESC
            LIMIT ?
        """
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._deserialize_job(r) for r in rows]

    def update_job_status(self, job_id: int, status: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?",
                (status, _utc_now(), job_id),
            )

    def update_job_fields(self, job_id: int, fields: dict[str, Any]) -> None:
        if not fields:
            return
        allowed = {
            "company",
            "title",
            "location",
            "deadline",
            "description",
            "apply_method",
            "hr_email",
            "required_subject",
            "google_form_url",
            "apply_url",
            "matched_tier",
            "matched_role_slug",
            "matched_seed_title",
            "match_score",
            "match_reason",
            "deal_breaker_flags",
            "key_requirements",
            "status",
        }
        updates: list[str] = []
        params: list[Any] = []
        for k, v in fields.items():
            if k not in allowed:
                continue
            if k in ("deal_breaker_flags", "key_requirements") and not isinstance(v, str):
                v = json.dumps(v)
            updates.append(f"{k} = ?")
            params.append(v)
        if not updates:
            return
        updates.append("updated_at = ?")
        params.append(_utc_now())
        params.append(job_id)
        with self.connect() as conn:
            conn.execute(f"UPDATE jobs SET {', '.join(updates)} WHERE id = ?", params)

    def get_dashboard_counts(self) -> dict[str, int]:
        with self.connect() as conn:
            tier_rows = conn.execute(
                "SELECT matched_tier, COUNT(*) AS cnt FROM jobs WHERE status = 'NEW' GROUP BY matched_tier"
            ).fetchall()
            status_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM jobs GROUP BY status"
            ).fetchall()
            comp_row = conn.execute("SELECT COUNT(*) AS cnt FROM companies WHERE active = 1").fetchone()
            app_row = conn.execute("SELECT COUNT(*) AS cnt FROM applications WHERE status = 'PREPARED'").fetchone()

        counts: dict[str, int] = {
            "high": 0,
            "mid": 0,
            "low": 0,
            "filtered": 0,
            "unclassified": 0,
            "prepared_review": int(app_row["cnt"]) if app_row else 0,
            "applied": 0,
            "skipped": 0,
            "active_companies": int(comp_row["cnt"]) if comp_row else 0,
        }
        for r in tier_rows:
            t = r["matched_tier"]
            if t in counts:
                counts[t] = int(r["cnt"])
        for r in status_rows:
            st = (r["status"] or "").lower()
            if st == "applied":
                counts["applied"] = int(r["cnt"])
            elif st == "skipped":
                counts["skipped"] = int(r["cnt"])
        return counts

    # ---- Unlimited Company Watchlist ----

    def list_companies(self, active_only: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM companies"
        if active_only:
            sql += " WHERE active = 1"
        sql += " ORDER BY active DESC, name ASC"
        with self.connect() as conn:
            return [dict(r) for r in conn.execute(sql).fetchall()]

    def add_company(self, name: str, careers_url: str, fetch_strategy: str = "auto") -> dict[str, Any]:
        now = _utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO companies (name, careers_url, fetch_strategy, active, created_at)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(careers_url) DO UPDATE SET
                    name = excluded.name,
                    fetch_strategy = excluded.fetch_strategy,
                    active = 1
                """,
                (name.strip(), careers_url.strip(), fetch_strategy, now),
            )
            row = conn.execute("SELECT * FROM companies WHERE careers_url = ?", (careers_url.strip(),)).fetchone()
            return dict(row)

    def update_company(self, company_id: int, fields: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {"name", "careers_url", "fetch_strategy", "active", "last_checked_at", "last_job_count", "last_error"}
        updates: list[str] = []
        params: list[Any] = []
        for k, v in fields.items():
            if k in allowed:
                updates.append(f"{k} = ?")
                params.append(v)
        if not updates:
            return self.get_company(company_id)
        params.append(company_id)
        with self.connect() as conn:
            conn.execute(f"UPDATE companies SET {', '.join(updates)} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone()
            return dict(row) if row else None

    def get_company(self, company_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone()
            return dict(row) if row else None

    def delete_company(self, company_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM companies WHERE id = ?", (company_id,))

    def check_recent_company_application(
        self,
        company: str,
        hr_email: str = "",
        days: int = 90,
    ) -> list[dict[str, Any]]:
        """Warn if user already prepared or applied to the same company/email recently."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        norm_company = normalize_text(company)
        norm_email = (hr_email or "").strip().lower()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT j.id, j.company, j.title, j.hr_email, a.status, a.created_at
                FROM applications a
                JOIN jobs j ON j.id = a.job_id
                WHERE a.created_at >= ?
                """,
                (cutoff,),
            ).fetchall()
        matches: list[dict[str, Any]] = []
        for row in rows:
            same_company = normalize_text(row["company"]) == norm_company and norm_company != ""
            same_email = norm_email != "" and (row["hr_email"] or "").strip().lower() == norm_email
            if same_company or same_email:
                matches.append(dict(row))
        return matches

    # ---- Applications & Audit ----

    def record_application(self, app_data: dict[str, Any]) -> int:
        now = _utc_now()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO applications (
                    job_id, role_slug, cv_source, cv_tex_path, cv_pdf_path, archive_dir,
                    keyword_coverage_json, cover_letter, email_subject, gmail_draft_id,
                    status, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    app_data["job_id"],
                    app_data["role_slug"],
                    app_data["cv_source"],
                    str(app_data["cv_tex_path"]),
                    str(app_data["cv_pdf_path"]),
                    str(app_data["archive_dir"]),
                    json.dumps(app_data.get("keyword_coverage", {})),
                    app_data.get("cover_letter", ""),
                    app_data.get("email_subject", ""),
                    app_data.get("gmail_draft_id", ""),
                    app_data.get("status", "PREPARED"),
                    app_data.get("notes", ""),
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def list_applications(self, status: str | None = None) -> list[dict[str, Any]]:
        where = "WHERE a.status = ?" if status else ""
        params = [status] if status else []
        sql = f"""
            SELECT a.*, j.company, j.title, j.location, j.deadline, j.apply_method,
                   j.hr_email, j.required_subject, j.google_form_url, j.apply_url,
                   j.source, j.source_url, j.matched_tier, j.matched_seed_title,
                   j.key_requirements, j.description
            FROM applications a
            JOIN jobs j ON j.id = a.job_id
            {where}
            ORDER BY a.updated_at DESC, a.id DESC
        """
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["keyword_coverage"] = json.loads(item.get("keyword_coverage_json") or "{}")
            item["key_requirements"] = json.loads(item.get("key_requirements") or "[]")
            results.append(item)
        return results

    def get_application(self, app_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT a.*, j.company, j.title, j.location, j.deadline, j.apply_method,
                       j.hr_email, j.required_subject, j.google_form_url, j.apply_url,
                       j.source, j.source_url, j.matched_tier, j.matched_seed_title,
                       j.key_requirements, j.description
                FROM applications a
                JOIN jobs j ON j.id = a.job_id
                WHERE a.id = ?
                """,
                (app_id,),
            ).fetchone()
        if not row:
            return None
        item = dict(row)
        item["keyword_coverage"] = json.loads(item.get("keyword_coverage_json") or "{}")
        item["key_requirements"] = json.loads(item.get("key_requirements") or "[]")
        return item

    def get_application_by_job(self, job_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT id FROM applications WHERE job_id = ? ORDER BY id DESC LIMIT 1",
                (job_id,),
            ).fetchone()
        return self.get_application(int(row["id"])) if row else None

    def update_application(self, app_id: int, fields: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {
            "role_slug",
            "cv_source",
            "cv_tex_path",
            "cv_pdf_path",
            "archive_dir",
            "keyword_coverage_json",
            "cover_letter",
            "email_subject",
            "gmail_draft_id",
            "status",
            "notes",
        }
        updates: list[str] = []
        params: list[Any] = []
        for k, v in fields.items():
            if k == "keyword_coverage":
                updates.append("keyword_coverage_json = ?")
                params.append(json.dumps(v))
            elif k in allowed:
                updates.append(f"{k} = ?")
                params.append(str(v) if isinstance(v, Path) else v)
        if not updates:
            return self.get_application(app_id)
        updates.append("updated_at = ?")
        params.append(_utc_now())
        params.append(app_id)
        with self.connect() as conn:
            conn.execute(f"UPDATE applications SET {', '.join(updates)} WHERE id = ?", params)
        return self.get_application(app_id)

    def log_event(self, event_type: str, entity_id: str = "", details: dict[str, Any] | None = None) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO audit_log (event_type, entity_id, details_json, created_at) VALUES (?, ?, ?, ?)",
                (event_type, str(entity_id), json.dumps(details or {}), _utc_now()),
            )

    def get_analytics(self) -> dict[str, Any]:
        """Return personal application funnel counts, 26-week daily heatmap, streaks, ATS readiness, and cache savings."""
        with self.connect() as conn:
            app_rows = conn.execute(
                "SELECT status, cv_source, keyword_coverage_json, created_at, updated_at FROM applications"
            ).fetchall()
            source_rows = conn.execute(
                "SELECT source, COUNT(*) AS cnt FROM jobs GROUP BY source ORDER BY cnt DESC"
            ).fetchall()
            tier_rows = conn.execute(
                """
                SELECT matched_tier, COUNT(*) AS cnt, AVG(match_score) AS avg_score
                FROM jobs WHERE status = 'NEW' GROUP BY matched_tier
                """
            ).fetchall()
            scan_rows = conn.execute(
                """
                SELECT details_json, created_at FROM audit_log
                WHERE event_type = 'scan_completed'
                ORDER BY id DESC LIMIT 10
                """
            ).fetchall()

        funnel = {"PREPARED": 0, "APPLIED": 0, "INTERVIEW": 0, "OFFER": 0, "REJECTED": 0}
        cache_hits = 0
        fresh_tailors = 0
        total_apps = 0
        coverage_scores: list[float] = []
        applied_by_day: dict[str, int] = {}
        prepared_by_day: dict[str, int] = {}

        for r in app_rows:
            st = (r["status"] or "PREPARED").upper()
            total_apps += 1
            if st in funnel:
                funnel[st] += 1
            if r["cv_source"] == "cached_role":
                cache_hits += 1
            else:
                fresh_tailors += 1

            try:
                cov = json.loads(r["keyword_coverage_json"] or "{}")
                ratio = cov.get("coverage_ratio")
                if isinstance(ratio, (int, float)):
                    coverage_scores.append(float(ratio) * 100.0)
            except Exception:
                pass

            prep_day = str(r["created_at"] or "")[:10]
            if len(prep_day) == 10:
                prepared_by_day[prep_day] = prepared_by_day.get(prep_day, 0) + 1

            if st in ("APPLIED", "INTERVIEW", "OFFER", "REJECTED"):
                app_day = str(r["updated_at"] or r["created_at"] or "")[:10]
                if len(app_day) == 10:
                    applied_by_day[app_day] = applied_by_day.get(app_day, 0) + 1

        # Build exact 26-week (182-day) daily activity heatmap ending today
        today = date.today()
        daily_activity: list[dict[str, Any]] = []
        for offset in range(181, -1, -1):
            d_str = (today - timedelta(days=offset)).isoformat()
            daily_activity.append(
                {
                    "date": d_str,
                    "applied": applied_by_day.get(d_str, 0),
                    "prepared": prepared_by_day.get(d_str, 0),
                }
            )

        # Compute streaks & best day
        applied_today = applied_by_day.get(today.isoformat(), 0)
        best_day_count = max(applied_by_day.values()) if applied_by_day else 0

        current_streak = 0
        cursor_day = today if applied_today > 0 else (today - timedelta(days=1))
        while applied_by_day.get(cursor_day.isoformat(), 0) > 0:
            current_streak += 1
            cursor_day -= timedelta(days=1)

        longest_streak = 0
        run = 0
        for item in daily_activity:
            if item["applied"] > 0:
                run += 1
                longest_streak = max(longest_streak, run)
            else:
                run = 0

        tier_distribution = {"high": 0, "mid": 0, "low": 0}
        weighted_sum = 0.0
        weighted_cnt = 0
        for tr in tier_rows:
            tname = tr["matched_tier"]
            cnt = int(tr["cnt"])
            if tname in tier_distribution:
                tier_distribution[tname] = cnt
                weighted_sum += float(tr["avg_score"] or 0.0) * cnt
                weighted_cnt += cnt

        avg_queue_match = round(weighted_sum / weighted_cnt, 1) if weighted_cnt > 0 else 0.0
        avg_ats_coverage = round(sum(coverage_scores) / len(coverage_scores), 1) if coverage_scores else 0.0

        recent_scans = []
        for sr in scan_rows:
            try:
                details = json.loads(sr["details_json"] or "{}")
            except Exception:
                details = {}
            recent_scans.append(
                {
                    "created_at": sr["created_at"],
                    "fetched_total": details.get("fetched_total", 0),
                    "inserted_new": details.get("inserted_new", 0),
                    "skipped_duplicates": details.get("skipped_duplicates", 0),
                }
            )

        return {
            "funnel": funnel,
            "total_applications": total_apps,
            "total_applied": funnel["APPLIED"] + funnel["INTERVIEW"] + funnel["OFFER"] + funnel["REJECTED"],
            "applied_today": applied_today,
            "current_streak": current_streak,
            "longest_streak": longest_streak,
            "best_day_count": best_day_count,
            "cache_hits": cache_hits,
            "fresh_tailors": fresh_tailors,
            "avg_ats_coverage": avg_ats_coverage,
            "avg_queue_match_score": avg_queue_match,
            "tier_distribution": tier_distribution,
            "daily_activity": daily_activity,
            "by_source": {r["source"]: int(r["cnt"]) for r in source_rows},
            "recent_scans": recent_scans,
        }

    @staticmethod
    def _deserialize_job(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["deal_breaker_flags"] = json.loads(item.get("deal_breaker_flags") or "[]")
        item["key_requirements"] = json.loads(item.get("key_requirements") or "[]")
        return item
