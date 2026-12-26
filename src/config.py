"""Central configuration loader for paths, YAML settings, and environment variables."""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT_DIR / "config"
TEMPLATES_DIR = ROOT_DIR / "templates"
CV_BASE_DIR = TEMPLATES_DIR / "cv_base"
CV_REFERENCE_DIR = TEMPLATES_DIR / "cv_reference"
DATA_DIR = ROOT_DIR / "data"
CV_LIBRARY_DIR = ROOT_DIR / "cv_library"
APPLICATIONS_DIR = ROOT_DIR / "applications"

MASTER_TEMPLATE_PATH = CV_BASE_DIR / "master_template.tex"
MASTER_TEMPLATE_EXAMPLE_PATH = CV_BASE_DIR / "master_template.example.tex"
PROFILE_PATH = CONFIG_DIR / "profile.yaml"
PROFILE_EXAMPLE_PATH = CONFIG_DIR / "profile.example.yaml"
SKILL_WHITELIST_PATH = CONFIG_DIR / "skill_whitelist.yaml"
SKILL_WHITELIST_EXAMPLE_PATH = CONFIG_DIR / "skill_whitelist.example.yaml"
PROJECT_BANK_PATH = CONFIG_DIR / "project_bank.yaml"
PROJECT_BANK_EXAMPLE_PATH = CONFIG_DIR / "project_bank.example.yaml"
PRIORITIES_PATH = CONFIG_DIR / "priorities.yaml"
PRIORITIES_EXAMPLE_PATH = CONFIG_DIR / "priorities.example.yaml"
DB_PATH = DATA_DIR / "jobs.db"


def resolve_config_path(primary: Path, example: Path) -> Path:
    """Return the user's local file if present, otherwise fall back to the tracked example file."""
    return primary if primary.is_file() else example


def get_master_template_path() -> Path:
    return resolve_config_path(MASTER_TEMPLATE_PATH, MASTER_TEMPLATE_EXAMPLE_PATH)


def make_cv_base_name(profile: dict[str, Any] | None = None) -> str:
    """Build a safe filename stem like 'Alex_Rahman_CV' from profile.yaml."""
    prof = profile if profile is not None else load_profile()
    raw_name = str(prof.get("identity", {}).get("full_name", "") or "").strip()
    cleaned = "".join(ch if ch.isalnum() else "_" for ch in raw_name)
    parts = [p for p in cleaned.split("_") if p]
    stem = "_".join(parts) if parts else "Candidate"
    return f"{stem}_CV"


def get_default_role_slug(priorities: "PrioritiesConfig | None" = None) -> str:
    """Return the first configured role slug from priorities (preferring Tier 1), or 'general'."""
    cfg = priorities or load_priorities()
    for tier_key in ("high", "mid", "low"):
        tier = cfg.tiers.get(tier_key)
        if tier and tier.roles:
            return tier.roles[0].slug
    return "general"


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: str = "gemini"

    gemini_api_key: str = ""
    gemini_fast_model: str = "gemini-2.5-flash"
    gemini_flagship_model: str = "gemini-2.5-pro"

    openai_api_key: str = ""
    openai_fast_model: str = "gpt-4o-mini"
    openai_flagship_model: str = "gpt-4o"

    anthropic_api_key: str = ""
    anthropic_fast_model: str = "claude-3-5-haiku-latest"
    anthropic_flagship_model: str = "claude-3-7-sonnet-latest"

    max_fast_calls_per_day: int = 250
    max_flagship_calls_per_day: int = 30

    pdflatex_path: str = ""
    playwright_browsers_path: str = ""

    def resolve_pdflatex(self) -> Path | None:
        """Locate a usable pdflatex executable from config, standard install paths, or PATH."""
        candidates = [
            Path(self.pdflatex_path) if self.pdflatex_path else None,
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "MiKTeX" / "miktex" / "bin" / "x64" / "pdflatex.exe",
            Path(r"C:\Program Files\MiKTeX\miktex\bin\x64\pdflatex.exe"),
        ]
        for candidate in candidates:
            if candidate and candidate.is_file():
                return candidate
        which_path = shutil.which("pdflatex")
        return Path(which_path) if which_path else None


class ProjectEntry(BaseModel):
    id: str
    title: str
    tech_stack: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    url: str = ""
    summary: str = ""
    latex_block: str


class SkillWhitelistConfig(BaseModel):
    approved_skills: list[str] = Field(default_factory=list)
    aliases: dict[str, str] = Field(default_factory=dict)

    def normalize(self, raw_skill: str) -> str | None:
        """Return the canonical approved skill name if whitelisted, else None."""
        cleaned = raw_skill.strip()
        if not cleaned:
            return None
        lower_map = {s.lower(): s for s in self.approved_skills}
        key = cleaned.lower()
        if key in lower_map:
            return lower_map[key]
        alias_target = self.aliases.get(key)
        if alias_target and alias_target.lower() in lower_map:
            return lower_map[alias_target.lower()]
        return None


class RoleConfig(BaseModel):
    slug: str
    seed_title: str
    expanded_aliases: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)


class TierConfig(BaseModel):
    label: str
    roles: list[RoleConfig] = Field(default_factory=list)


class DealBreakersConfig(BaseModel):
    max_experience_years: int = 3
    preferred_locations: list[str] = Field(default_factory=list)
    exclude_unpaid: bool = True
    company_blocklist: list[str] = Field(default_factory=list)


class PrioritiesConfig(BaseModel):
    tiers: dict[str, TierConfig]
    deal_breakers: DealBreakersConfig = Field(default_factory=DealBreakersConfig)


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def save_yaml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(data, fh, sort_keys=False, allow_unicode=True)


def load_settings() -> AppSettings:
    return AppSettings()


def load_profile(path: Path | None = None) -> dict[str, Any]:
    resolved = path if path is not None else resolve_config_path(PROFILE_PATH, PROFILE_EXAMPLE_PATH)
    return load_yaml(resolved)


def load_skill_whitelist(path: Path | None = None) -> SkillWhitelistConfig:
    resolved = path if path is not None else resolve_config_path(SKILL_WHITELIST_PATH, SKILL_WHITELIST_EXAMPLE_PATH)
    return SkillWhitelistConfig.model_validate(load_yaml(resolved))


def load_project_bank(path: Path | None = None) -> list[ProjectEntry]:
    resolved = path if path is not None else resolve_config_path(PROJECT_BANK_PATH, PROJECT_BANK_EXAMPLE_PATH)
    raw = load_yaml(resolved)
    return [ProjectEntry.model_validate(item) for item in raw.get("projects", [])]


def load_priorities(path: Path | None = None) -> PrioritiesConfig:
    resolved = path if path is not None else resolve_config_path(PRIORITIES_PATH, PRIORITIES_EXAMPLE_PATH)
    return PrioritiesConfig.model_validate(load_yaml(resolved))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def ensure_runtime_dirs() -> None:
    for directory in (DATA_DIR, CV_LIBRARY_DIR, APPLICATIONS_DIR):
        directory.mkdir(parents=True, exist_ok=True)
