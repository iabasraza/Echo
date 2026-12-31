"""Provider boundary for structured replies; no credentials or transcripts in logs."""

import json
import re
import time
from pathlib import Path
from typing import Literal, Protocol

import httpx
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.observability import work


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message_id: str = Field(min_length=1)
    quote: str = Field(min_length=1, max_length=500)


class TurnPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    language: Literal["english", "urdu", "roman_urdu"]
    kind: Literal["conversation", "present", "recall", "mixed"]
    intent: Literal["chat", "continue", "switch", "listen", "close", "quiet", "banter", "celebrate", "check_in"]
    recall_query: str | None


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    answer: str = Field(min_length=1, max_length=8000)
    insufficient_evidence: bool
    citations: list[Citation] = Field(max_length=10)
    live_citations: list["LiveCitation"] = Field(max_length=10)
    follow_up_question: str | None = Field(max_length=220)


class LiveCitation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    memory_id: str = Field(min_length=1)
    quote: str = Field(min_length=1, max_length=220)


ModelAnswer.model_rebuild()


class SupportVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: Literal["supported", "unsupported", "uncertain"]


class LLMProvider(Protocol):
    model: str

    def plan(self, instructions: str, context: str) -> TurnPlan: ...

    def generate(self, instructions: str, context: str) -> ModelAnswer: ...

    def verify(self, instructions: str, context: str) -> SupportVerdict: ...


class LLMError(RuntimeError):
    def __init__(self, status_code: int, message: str, retry_after: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class InvalidDraft(LLMError):
    """The draft did not match the required response schema."""


class ModelRefused(RuntimeError):
    pass


class LLMSettings(BaseModel):
    provider: Literal["openai", "openai_compatible"] = "openai"
    api_key: SecretStr = SecretStr("")
    base_url: str = ""
    model: str = ""
    timeout_seconds: float = Field(default=20, ge=1, le=180)
    max_output_tokens: int = Field(default=1600, ge=256, le=4096)

    @classmethod
    def load(cls, path: Path):
        import os

        local = dotenv_values(path) if path.exists() else {}

        def value(name, default):
            return os.environ.get(name, local.get(name) or default)

        return cls(
            provider=value("LLM_PROVIDER", "openai"), api_key=value("OPENAI_API_KEY", ""),
            base_url=value("LLM_BASE_URL", ""), model=value("LLM_MODEL", ""),
            timeout_seconds=value("LLM_TIMEOUT_SECONDS", 20),
            max_output_tokens=value("LLM_MAX_OUTPUT_TOKENS", 1600),
        )


class OpenAIProvider:
    def __init__(self, settings: LLMSettings, *, transport=None, sleep=time.sleep):
        self.settings = settings
        self.model = settings.model
        self.transport = transport
        self.sleep = sleep

    def is_configured(self) -> bool:
        if not self.model.strip():
            return False
        if self.settings.provider == "openai_compatible":
            return bool(self.settings.base_url.strip())
        return bool(self.settings.api_key.get_secret_value().strip())

    def plan(self, instructions: str, context: str) -> TurnPlan:
        return self._request(instructions, context, TurnPlan, "echo_turn_plan")

    def generate(self, instructions: str, context: str) -> ModelAnswer:
        return self._request(instructions, context, ModelAnswer, "echo_grounded_reply")

    def verify(self, instructions: str, context: str) -> SupportVerdict:
        return self._request(instructions, context, SupportVerdict, "echo_support_verdict")

    def _request(self, instructions, context, response_type, schema_name):
        if self.settings.provider == "openai_compatible":
            return self._request_chat_completions(instructions, context, response_type)
        if not self.is_configured():
            raise LLMError(503, "Configure OPENAI_API_KEY and LLM_MODEL in backend/.env, then restart the server.")
        body = {
            "model": self.model, "instructions": instructions,
            "input": [{"role": "user", "content": context}], "store": False,
            "max_output_tokens": self.settings.max_output_tokens,
            "text": {"format": {
                "type": "json_schema", "name": schema_name, "strict": True,
                "schema": response_type.model_json_schema(),
            }},
        }
        headers = {"Authorization": "Bearer " + self.settings.api_key.get_secret_value()}
        payload = self._post("https://api.openai.com/v1/responses", body, headers)
        try:
            if payload.get("status") != "completed":
                raise ValueError("Incomplete model response")
            texts = []
            for item in payload.get("output", []):
                if item.get("type") != "message":
                    continue
                for content in item.get("content", []):
                    if content.get("type") == "refusal":
                        raise ModelRefused()
                    if content.get("type") == "output_text":
                        texts.append(content["text"])
            return response_type.model_validate_json("".join(texts))
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            exception = InvalidDraft if response_type is ModelAnswer else LLMError
            raise exception(502, "The model returned an incomplete or invalid structured reply.") from error

    def _request_chat_completions(self, instructions, context, response_type):
        if not self.is_configured():
            raise LLMError(503, "Configure LLM_BASE_URL and LLM_MODEL in backend/.env, then restart the server.")
        schema = json.dumps(response_type.model_json_schema())
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": f"{instructions}\nReturn only valid JSON matching {schema}"},
                {"role": "user", "content": context},
            ],
            "temperature": 0,
            "max_tokens": self.settings.max_output_tokens,
        }
        headers = {}
        if key := self.settings.api_key.get_secret_value().strip():
            headers["Authorization"] = "Bearer " + key
        url = self.settings.base_url.strip().rstrip("/") + "/chat/completions"
        payload = self._post(url, body, headers)
        try:
            choice = payload["choices"][0]
            if choice.get("finish_reason") == "content_filter":
                raise ModelRefused()
            content = choice["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Empty model response")
            content = re.sub(r"^\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$", "", content.strip())
            return response_type.model_validate_json(content)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            exception = InvalidDraft if response_type is ModelAnswer else LLMError
            raise exception(502, "The model returned an incomplete or invalid structured reply.") from error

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
            raise LLMError(502, "The model returned an incomplete or invalid structured reply.") from error
