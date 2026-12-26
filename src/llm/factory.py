"""Optional swappable OpenAI and Anthropic adapters + provider factory."""

from __future__ import annotations

import base64
import json

from pydantic import BaseModel

from src.config import AppSettings
from src.db import Database
from src.llm.base import BaseLLMProvider
from src.llm.gemini_provider import GeminiProvider


class OpenAIProvider(BaseLLMProvider):
    provider_name = "openai"

    def __init__(
        self,
        api_key: str,
        fast_model: str = "gpt-4o-mini",
        flagship_model: str = "gpt-4o",
        db: Database | None = None,
        max_fast_calls: int = 250,
        max_flagship_calls: int = 30,
    ) -> None:
        super().__init__(
            fast_model=fast_model,
            flagship_model=flagship_model,
            db=db,
            max_fast_calls=max_fast_calls,
            max_flagship_calls=max_flagship_calls,
        )
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai.")
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key)

    def _call_text_json(
        self,
        prompt: str,
        schema: type[BaseModel],
        model: str,
        system_instruction: str,
        temperature: float,
    ) -> str:
        schema_json = json.dumps(schema.model_json_schema())
        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append(
            {
                "role": "user",
                "content": f"{prompt}\n\nRespond ONLY with valid JSON matching this schema:\n{schema_json}",
            }
        )
        resp = self._client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            response_format={"type": "json_object"},
        )
        return resp.choices[0].message.content or "{}"

    def _call_image_json(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        schema: type[BaseModel],
        model: str,
        system_instruction: str,
    ) -> str:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        schema_json = json.dumps(schema.model_json_schema())
        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": f"{prompt}\n\nRespond ONLY with valid JSON matching this schema:\n{schema_json}",
                    },
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                ],
            }
        )
        resp = self._client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.1,
            response_format={"type": "json_object"},
        )
        return resp.choices[0].message.content or "{}"


class AnthropicProvider(BaseLLMProvider):
    provider_name = "anthropic"

    def __init__(
        self,
        api_key: str,
        fast_model: str = "claude-3-5-haiku-latest",
        flagship_model: str = "claude-3-7-sonnet-latest",
        db: Database | None = None,
        max_fast_calls: int = 250,
        max_flagship_calls: int = 30,
    ) -> None:
        super().__init__(
            fast_model=fast_model,
            flagship_model=flagship_model,
            db=db,
            max_fast_calls=max_fast_calls,
            max_flagship_calls=max_flagship_calls,
        )
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic.")
        from anthropic import Anthropic

        self._client = Anthropic(api_key=api_key)

    def _call_text_json(
        self,
        prompt: str,
        schema: type[BaseModel],
        model: str,
        system_instruction: str,
        temperature: float,
    ) -> str:
        schema_json = json.dumps(schema.model_json_schema())
        resp = self._client.messages.create(
            model=model,
            max_tokens=4096,
            temperature=temperature,
            system=system_instruction or "Respond with valid JSON only.",
            messages=[
                {
                    "role": "user",
                    "content": f"{prompt}\n\nRespond ONLY with valid JSON matching this schema:\n{schema_json}",
                }
            ],
        )
        return resp.content[0].text

    def _call_image_json(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        schema: type[BaseModel],
        model: str,
        system_instruction: str,
    ) -> str:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        schema_json = json.dumps(schema.model_json_schema())
        resp = self._client.messages.create(
            model=model,
            max_tokens=4096,
            temperature=0.1,
            system=system_instruction or "Respond with valid JSON only.",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": mime_type, "data": b64},
                        },
                        {
                            "type": "text",
                            "text": f"{prompt}\n\nRespond ONLY with valid JSON matching this schema:\n{schema_json}",
                        },
                    ],
                }
            ],
        )
        return resp.content[0].text


def create_llm_provider(settings: AppSettings, db: Database | None = None) -> BaseLLMProvider:
    provider = settings.llm_provider.strip().lower()
    if provider == "gemini":
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            fast_model=settings.gemini_fast_model,
            flagship_model=settings.gemini_flagship_model,
            db=db,
            max_fast_calls=settings.max_fast_calls_per_day,
            max_flagship_calls=settings.max_flagship_calls_per_day,
        )
    if provider == "openai":
        return OpenAIProvider(
            api_key=settings.openai_api_key,
            fast_model=settings.openai_fast_model,
            flagship_model=settings.openai_flagship_model,
            db=db,
            max_fast_calls=settings.max_fast_calls_per_day,
            max_flagship_calls=settings.max_flagship_calls_per_day,
        )
    if provider == "anthropic":
        return AnthropicProvider(
            api_key=settings.anthropic_api_key,
            fast_model=settings.anthropic_fast_model,
            flagship_model=settings.anthropic_flagship_model,
            db=db,
            max_fast_calls=settings.max_fast_calls_per_day,
            max_flagship_calls=settings.max_flagship_calls_per_day,
        )
    raise ValueError(f"Unsupported LLM_PROVIDER: {settings.llm_provider!r}. Choose gemini, openai, or anthropic.")
