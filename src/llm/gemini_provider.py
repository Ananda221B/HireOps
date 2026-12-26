"""Google Gemini API provider (primary — supports structured JSON and native multimodal vision)."""

from __future__ import annotations

from pydantic import BaseModel

from src.db import Database
from src.llm.base import BaseLLMProvider


class GeminiProvider(BaseLLMProvider):
    provider_name = "gemini"

    def __init__(
        self,
        api_key: str,
        fast_model: str = "gemini-2.5-flash",
        flagship_model: str = "gemini-2.5-pro",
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
            raise ValueError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini.")
        from google import genai

        self._client = genai.Client(api_key=api_key)

    def _call_text_json(
        self,
        prompt: str,
        schema: type[BaseModel],
        model: str,
        system_instruction: str,
        temperature: float,
    ) -> str:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system_instruction or None,
            temperature=temperature,
            response_mime_type="application/json",
            response_schema=schema,
        )
        resp = self._client.models.generate_content(
            model=model,
            contents=prompt,
            config=config,
        )
        return resp.text or "{}"

    def _call_image_json(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        schema: type[BaseModel],
        model: str,
        system_instruction: str,
    ) -> str:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system_instruction or None,
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=schema,
        )
        image_part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
        resp = self._client.models.generate_content(
            model=model,
            contents=[prompt, image_part],
            config=config,
        )
        return resp.text or "{}"
