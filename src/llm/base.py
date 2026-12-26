"""Abstract LLM provider interface with daily cost-cap guardrails."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from enum import Enum
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from src.db import Database

T = TypeVar("T", bound=BaseModel)


class LLMTier(str, Enum):
    FAST = "fast"
    FLAGSHIP = "flagship"


class DailyCapExceededError(RuntimeError):
    """Raised when the configured daily LLM call cap is reached."""


class BaseLLMProvider(ABC):
    provider_name: str = "base"

    def __init__(
        self,
        fast_model: str,
        flagship_model: str,
        db: Database | None = None,
        max_fast_calls: int = 250,
        max_flagship_calls: int = 30,
    ) -> None:
        self.fast_model = fast_model
        self.flagship_model = flagship_model
        self.db = db
        self.max_fast_calls = max_fast_calls
        self.max_flagship_calls = max_flagship_calls

    def model_for(self, tier: LLMTier) -> str:
        return self.fast_model if tier == LLMTier.FAST else self.flagship_model

    def _enforce_and_record_cap(self, tier: LLMTier) -> None:
        if self.db is None:
            return
        limit = self.max_fast_calls if tier == LLMTier.FAST else self.max_flagship_calls
        used = self.db.get_daily_usage(tier.value)
        if used >= limit:
            raise DailyCapExceededError(
                f"Daily {tier.value} LLM call cap reached ({used}/{limit}). "
                "Raise the limit in .env or wait until tomorrow."
            )
        self.db.increment_daily_usage(tier.value)

    @staticmethod
    def _extract_json_block(text: str) -> str:
        stripped = text.strip()
        fenced = re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", stripped, flags=re.DOTALL)
        if fenced:
            return fenced.group(1)
        return stripped

    def generate_structured(
        self,
        prompt: str,
        schema: type[T],
        tier: LLMTier = LLMTier.FAST,
        system_instruction: str = "",
        temperature: float = 0.2,
    ) -> T:
        self._enforce_and_record_cap(tier)
        raw = self._call_text_json(
            prompt=prompt,
            schema=schema,
            model=self.model_for(tier),
            system_instruction=system_instruction,
            temperature=temperature,
        )
        return schema.model_validate(json.loads(self._extract_json_block(raw)))

    def parse_image_structured(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        schema: type[T],
        tier: LLMTier = LLMTier.FLAGSHIP,
        system_instruction: str = "",
    ) -> T:
        self._enforce_and_record_cap(tier)
        raw = self._call_image_json(
            image_bytes=image_bytes,
            mime_type=mime_type,
            prompt=prompt,
            schema=schema,
            model=self.model_for(tier),
            system_instruction=system_instruction,
        )
        return schema.model_validate(json.loads(self._extract_json_block(raw)))

    @abstractmethod
    def _call_text_json(
        self,
        prompt: str,
        schema: type[BaseModel],
        model: str,
        system_instruction: str,
        temperature: float,
    ) -> str:
        ...

    @abstractmethod
    def _call_image_json(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        schema: type[BaseModel],
        model: str,
        system_instruction: str,
    ) -> str:
        ...
