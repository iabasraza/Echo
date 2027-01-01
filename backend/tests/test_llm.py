import json

import httpx
import pytest

from app.llm import LLMError, LLMSettings, OpenAIProvider


MESSAGES = [{"role": "user", "content": "hey"}]


def response_payload(text="arre kya haal hai"):
    return {"status": "completed", "output": [
        {"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": text}]}]}


def provider(handler):
    return OpenAIProvider(LLMSettings(api_key="fictional-key", model="test-model"),
                          transport=httpx.MockTransport(handler), sleep=lambda _: None)


@pytest.mark.parametrize("failure, expected", [
    ("timeout", 504), ("connect", 503), (500, 503), (401, 503), (403, 503), (404, 503), (400, 502), (429, 429),
])
def test_failures_have_bounded_retries_and_sanitized_errors(failure, expected):
    calls = []

    def handler(request):
        calls.append(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("secret-upstream-text", request=request)
        if failure == "connect":
            raise httpx.ConnectError("secret-upstream-text", request=request)
        return httpx.Response(failure, text="secret-upstream-text")

    with pytest.raises(LLMError) as raised:
        provider(handler).reply("instructions", MESSAGES)
    assert raised.value.status_code == expected
    assert "secret-upstream-text" not in str(raised.value)
    assert len(calls) == (2 if failure in ("timeout", "connect", 500) else 1)


def test_retry_can_recover():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503) if len(calls) == 1 else httpx.Response(200, json=response_payload())

    assert provider(handler).reply("instructions", MESSAGES) == "arre kya haal hai"
    assert len(calls) == 2


@pytest.mark.parametrize("payload", [
    {"status": "incomplete", "output": []}, {"status": "completed", "output": []},
    response_payload(" "), {"unexpected": True},
])
def test_invalid_and_incomplete_model_output_is_rejected(payload):
    with pytest.raises(LLMError) as raised:
        provider(lambda _: httpx.Response(200, json=payload)).reply("instructions", MESSAGES)
    assert raised.value.status_code == 502


def test_dotenv_loading_uses_process_precedence_without_mutating_environment(tmp_path, monkeypatch):
    for name in ["OPENAI_API_KEY", "LLM_MODEL", "LLM_PROVIDER", "LLM_BASE_URL", "LLM_TIMEOUT_SECONDS", "LLM_MAX_OUTPUT_TOKENS"]:
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / ".env"
    path.write_text(
        'OPENAI_API_KEY="fictional-local-key"\n'
        "LLM_PROVIDER=openai_compatible\n"
        "LLM_BASE_URL=http://127.0.0.1:8080/v1\n"
        "LLM_MODEL=local-model\n"
        "LLM_TIMEOUT_SECONDS=12\n"
    )
    monkeypatch.setenv("LLM_MODEL", "process-model")
    settings = LLMSettings.load(path)
    assert settings.provider == "openai_compatible"
    assert settings.base_url == "http://127.0.0.1:8080/v1"
    assert settings.model == "process-model"
    assert settings.timeout_seconds == 12
    assert settings.api_key.get_secret_value() == "fictional-local-key"
    assert "fictional-local-key" not in repr(settings)
    import os
    assert "OPENAI_API_KEY" not in os.environ


def test_openai_compatible_provider_posts_chat_completions_without_key():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "choices": [{"message": {"role": "assistant", "content": " haan bolo\n"}, "finish_reason": "stop"}],
        })

    settings = LLMSettings(provider="openai_compatible", base_url="http://127.0.0.1:8080/v1/", model="local-model")
    client = OpenAIProvider(settings, transport=httpx.MockTransport(handler), sleep=lambda _: None)
    assert client.is_configured()
    result = client.reply("instructions", MESSAGES)
    assert result == "haan bolo"
    assert seen["url"] == "http://127.0.0.1:8080/v1/chat/completions"
    assert seen["auth"] is None
    assert seen["body"]["model"] == "local-model"
    assert seen["body"]["messages"] == [{"role": "system", "content": "instructions"}, *MESSAGES]


def test_openai_compatible_provider_requires_base_url_and_model():
    client = OpenAIProvider(LLMSettings(provider="openai_compatible", model="local-model"))
    assert not client.is_configured()
    with pytest.raises(LLMError) as raised:
        client.reply("instructions", MESSAGES)
    assert raised.value.status_code == 503


def test_openai_key_alone_uses_default_model_and_is_ready(tmp_path, monkeypatch):
    for name in ["OPENAI_API_KEY", "LLM_MODEL", "LLM_PROVIDER", "LLM_BASE_URL"]:
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / ".env"
    path.write_text("OPENAI_API_KEY=sk-test-only\n")
    settings = LLMSettings.load(path)
    assert settings.provider == "openai"
    assert settings.model == "gpt-4.1-mini"
    assert OpenAIProvider(settings).is_configured()
