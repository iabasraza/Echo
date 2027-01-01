"""Runtime settings for the AI model and Echo's conversation context."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.database import AppSetting, Database
from app.llm import LLMSettings, OpenAIProvider


router = APIRouter(tags=["Settings"])
SETTINGS_KEY = "runtime"


class ContextSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    memory_passages: int = Field(default=6, ge=1, le=12)
    example_count: int = Field(default=15, ge=3, le=25)
    echo_memory: bool = True
    recent_turns: int = Field(default=16, ge=2, le=40)
    proactive_messages: bool = True


class SettingsOutput(BaseModel):
    provider: Literal["openai", "openai_compatible"]
    base_url: str
    model: str
    api_key_set: bool
    model_configured: bool
    temperature: float
    max_output_tokens: int
    timeout_seconds: float
    memory_passages: int
    example_count: int
    echo_memory: bool
    recent_turns: int
    proactive_messages: bool


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider: Literal["openai", "openai_compatible"] = "openai"
    base_url: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=500)
    # None preserves the existing key; an empty string clears it; a value replaces it.
    api_key: str | None = Field(default=None, max_length=500)
    temperature: float = Field(default=0.8, ge=0.0, le=1.5)
    max_output_tokens: int = Field(default=1600, ge=256, le=4096)
    timeout_seconds: float = Field(default=60, ge=5, le=180)
    memory_passages: int = Field(default=6, ge=1, le=12)
    example_count: int = Field(default=15, ge=3, le=25)
    echo_memory: bool = True
    recent_turns: int = Field(default=16, ge=2, le=40)
    proactive_messages: bool = True


def load_runtime_settings(database: Database, base_llm: LLMSettings) -> tuple[LLMSettings, ContextSettings]:
    with database.sessions() as session:
        record = session.get(AppSetting, SETTINGS_KEY)
        saved = dict(record.value) if record and isinstance(record.value, dict) else {}
    llm_data = saved.get("llm") if isinstance(saved.get("llm"), dict) else {}
    ctx_data = saved.get("context") if isinstance(saved.get("context"), dict) else {}
    merged_llm = LLMSettings(
        provider=llm_data.get("provider", base_llm.provider),
        base_url=llm_data.get("base_url", base_llm.base_url),
        model=llm_data.get("model", base_llm.model),
        api_key=base_llm.api_key,
        temperature=llm_data.get("temperature", base_llm.temperature),
        max_output_tokens=llm_data.get("max_output_tokens", base_llm.max_output_tokens),
        timeout_seconds=llm_data.get("timeout_seconds", base_llm.timeout_seconds),
    )
    context = ContextSettings(**{k: v for k, v in ctx_data.items() if k in ContextSettings.model_fields})
    return merged_llm, context


def current_output(request: Request) -> SettingsOutput:
    chat = request.app.state.chat
    provider = chat.provider
    context: ContextSettings = chat.context
    if isinstance(provider, OpenAIProvider):
        llm = provider.settings
        key_set = bool(llm.api_key.get_secret_value().strip())
        configured = provider.is_configured()
    else:
        llm = LLMSettings(model=getattr(provider, "model", ""))
        key_set = False
        configured = bool(llm.model)
    return SettingsOutput(
        provider=llm.provider,
        base_url=llm.base_url,
        model=llm.model,
        api_key_set=key_set,
        model_configured=configured,
        temperature=llm.temperature,
        max_output_tokens=llm.max_output_tokens,
        timeout_seconds=llm.timeout_seconds,
        memory_passages=context.memory_passages,
        example_count=context.example_count,
        echo_memory=context.echo_memory,
        recent_turns=context.recent_turns,
        proactive_messages=context.proactive_messages,
    )


@router.get("/settings", response_model=SettingsOutput)
def get_settings(request: Request) -> SettingsOutput:
    return current_output(request)


@router.put("/settings", response_model=SettingsOutput)
def update_settings(body: SettingsUpdate, request: Request) -> SettingsOutput:
    chat = request.app.state.chat
    provider = chat.provider
    context = ContextSettings(
        memory_passages=body.memory_passages,
        example_count=body.example_count,
        echo_memory=body.echo_memory,
        recent_turns=body.recent_turns,
        proactive_messages=body.proactive_messages,
    )
    chat.context = context

    if isinstance(provider, OpenAIProvider):
        existing_key = provider.settings.api_key
        next_key = existing_key if body.api_key is None else SecretStr(body.api_key)
        next_llm = LLMSettings(
            provider=body.provider,
            base_url=body.base_url,
            model=body.model,
            api_key=next_key,
            temperature=body.temperature,
            max_output_tokens=body.max_output_tokens,
            timeout_seconds=body.timeout_seconds,
        )
        provider.update(next_llm)
    else:
        provider.model = body.model

    # Persist non-secret tweaks locally in SQLite; API keys stay out of the database.
    payload = {
        "llm": {
            "provider": body.provider,
            "base_url": body.base_url,
            "model": body.model,
            "temperature": body.temperature,
            "max_output_tokens": body.max_output_tokens,
            "timeout_seconds": body.timeout_seconds,
        },
        "context": context.model_dump(),
    }
    with request.app.state.database.sessions.begin() as session:
        session.merge(AppSetting(key=SETTINGS_KEY, value=payload))
    return current_output(request)
