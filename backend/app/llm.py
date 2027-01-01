"""Provider boundary for chat replies; no credentials or transcripts in logs."""

import time
from pathlib import Path
from typing import Literal, Protocol

import httpx
from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr

from app.observability import work


class LLMProvider(Protocol):
    model: str

    def reply(self, instructions: str, messages: list[dict]) -> str: ...


class LLMError(RuntimeError):
    def __init__(self, status_code: int, message: str, retry_after: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


DEFAULT_OPENAI_MODEL = "gpt-4.1-mini"


class LLMSettings(BaseModel):
    provider: Literal["openai", "openai_compatible"] = "openai"
    api_key: SecretStr = SecretStr("")
    base_url: str = ""
    model: str = ""
    timeout_seconds: float = Field(default=60, ge=1, le=180)
    max_output_tokens: int = Field(default=1600, ge=256, le=4096)
    temperature: float = Field(default=0.8, ge=0.0, le=1.5)

    @classmethod
    def load(cls, path: Path):
        import os

        local = dotenv_values(path) if path.exists() else {}

        def value(name, default):
            return os.environ.get(name) or local.get(name) or default

        provider = value("LLM_PROVIDER", "openai")
        default_model = DEFAULT_OPENAI_MODEL if provider == "openai" else ""
        return cls(
            provider=provider, api_key=value("OPENAI_API_KEY", ""),
            base_url=value("LLM_BASE_URL", ""), model=value("LLM_MODEL", default_model),
            timeout_seconds=value("LLM_TIMEOUT_SECONDS", 60),
            max_output_tokens=value("LLM_MAX_OUTPUT_TOKENS", 1600),
            temperature=value("LLM_TEMPERATURE", 0.8),
        )


class OpenAIProvider:
    def __init__(self, settings: LLMSettings, *, transport=None, sleep=time.sleep):
        self.settings = settings
        self.model = settings.model
        self.transport = transport
        self.sleep = sleep

    def update(self, settings: LLMSettings) -> None:
        self.settings = settings
        self.model = settings.model

    def is_configured(self) -> bool:
        if not self.model.strip():
            return False
        if self.settings.provider == "openai_compatible":
            return bool(self.settings.base_url.strip())
        return bool(self.settings.api_key.get_secret_value().strip())

    def reply(self, instructions: str, messages: list[dict], *,
              max_tokens: int | None = None, temperature: float | None = None) -> str:
        """Continue a chat. Messages alternate between the user and the assistant."""
        local = self.settings.provider == "openai_compatible"
        if not self.is_configured():
            name = "LLM_BASE_URL" if local else "OPENAI_API_KEY"
            raise LLMError(503, f"Configure {name} and LLM_MODEL in backend/.env, then restart the server.")
        tokens = max_tokens or self.settings.max_output_tokens
        temp = self.settings.temperature if temperature is None else temperature
        try:
            text = (self._chat_completions(instructions, messages, tokens, temp) if local
                    else self._responses(instructions, messages, tokens, temp))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            raise LLMError(502, "The model returned an incomplete or invalid reply.") from error
        if not text.strip():
            raise LLMError(502, "The model returned an empty reply. Send your message again.")
        return text.strip()

    def _headers(self) -> dict:
        key = self.settings.api_key.get_secret_value().strip()
        return {"Authorization": "Bearer " + key} if key else {}

    def _responses(self, instructions, messages, tokens: int, temperature: float) -> str:
        body = {
            "model": self.model, "instructions": instructions, "input": messages, "store": False,
            "max_output_tokens": tokens,
        }
        if temperature != 0.8:
            body["temperature"] = temperature
        payload = self._post("https://api.openai.com/v1/responses", body, self._headers())
        if payload.get("status") != "completed":
            raise ValueError("Incomplete model response")
        # A refusal is still the model's reply, so show it.
        return "".join(content.get("text") or content.get("refusal") or ""
                       for item in payload["output"] if item.get("type") == "message"
                       for content in item["content"])

    def _chat_completions(self, instructions, messages, tokens: int, temperature: float) -> str:
        payload = self._post(self.settings.base_url.strip().rstrip("/") + "/chat/completions", {
            "model": self.model, "messages": [{"role": "system", "content": instructions}, *messages],
            "temperature": temperature, "max_tokens": tokens,
        }, self._headers())
        return payload["choices"][0]["message"]["content"]

    def _post(self, url, body, headers):
        with httpx.Client(timeout=self.settings.timeout_seconds, transport=self.transport, trust_env=False) as client:
            for attempt in range(2):
                if attempt and (stats := work.get()):
                    stats.provider_retries += 1
                try:
                    response = client.post(url, json=body, headers=headers)
                except httpx.TimeoutException as error:
                    if attempt == 0:
                        self.sleep(0.25)
                        continue
                    raise LLMError(504, "The model provider timed out. Try again later.") from error
                except httpx.RequestError as error:
                    if attempt == 0:
                        self.sleep(0.25)
                        continue
                    raise LLMError(503, "Cannot connect to the model provider. Try again later.") from error
                if response.status_code == 429:
                    retry = response.headers.get("Retry-After", "30")
                    retry = str(max(1, min(3600, int(retry)))) if retry.isdigit() else "30"
                    raise LLMError(429, "The model provider is rate limited. Try again later.", retry)
                if response.status_code >= 500:
                    if attempt == 0:
                        self.sleep(0.25)
                        continue
                    raise LLMError(503, "The model provider is temporarily unavailable.")
                if response.status_code in (401, 403, 404):
                    raise LLMError(503, "The model provider rejected the credentials or configured model. Check backend/.env.")
                if not response.is_success:
                    raise LLMError(502, "The model provider rejected the request. Check model compatibility and server configuration.")
                break
        try:
            return response.json()
        except ValueError as error:
            raise LLMError(502, "The model returned an incomplete or invalid reply.") from error
