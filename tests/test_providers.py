"""Provider chain tests: 9router is primary, fallbacks keep their order."""
from __future__ import annotations

import dataclasses

import pytest

from omniclip import providers
from omniclip.config import settings


def _with_settings(**overrides):
    return dataclasses.replace(settings, **overrides)


def test_ninerouter_is_the_primary_provider(monkeypatch):
    fake = _with_settings(
        ai_primary_provider="ninerouter",
        ninerouter_key="sk-test",
        xxnx_key="",
        openrouter_key="",
        ariaseta_key="",
        gemini_api_key="",
    )
    monkeypatch.setattr(providers, "settings", fake)

    chain = providers.build_chain()

    assert [provider.name for provider in chain] == ["ninerouter"]
    assert chain[0].label == "9router"


def test_fallbacks_follow_the_primary(monkeypatch):
    fake = _with_settings(
        ai_primary_provider="ninerouter",
        ninerouter_key="sk-test",
        xxnx_key="xxnx-test",
        openrouter_key="or-test",
        ariaseta_key="ariaseta-test",
        gemini_api_key="gemini-test",
    )
    monkeypatch.setattr(providers, "settings", fake)

    names = [provider.name for provider in providers.build_chain()]

    assert names == ["ninerouter", "xxnxrouter", "openrouter", "ariaseta", "gemini"]


def test_ninerouter_without_a_key_is_skipped(monkeypatch):
    fake = _with_settings(
        ai_primary_provider="ninerouter",
        ninerouter_key="",
        xxnx_key="xxnx-test",
        openrouter_key="",
        ariaseta_key="",
        gemini_api_key="",
    )
    monkeypatch.setattr(providers, "settings", fake)

    names = [provider.name for provider in providers.build_chain()]

    assert names == ["xxnxrouter"]


def test_ninerouter_call_uses_plain_chat_completions(monkeypatch):
    fake = _with_settings(
        ninerouter_key="sk-test",
        ninerouter_base_url="http://127.0.0.1:20128/v1",
        ninerouter_model="xn-rt/fp/deepseek-v4.1-flash",
    )
    monkeypatch.setattr(providers, "settings", fake)

    captured: dict = {}

    class FakeResponse:
        status_code = 200
        text = '{"choices":[{"message":{"content":"halo"}}]}'

    def fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002 - mirrors httpx
        captured.update(url=url, headers=headers, body=json)
        return FakeResponse()

    monkeypatch.setattr(providers.httpx, "post", fake_post)

    assert providers.call_ninerouter("system", "user") == "halo"
    assert captured["url"] == "http://127.0.0.1:20128/v1/chat/completions"
    assert captured["body"]["model"] == "xn-rt/fp/deepseek-v4.1-flash"
    assert "response_format" not in captured["body"]
    assert captured["body"]["messages"][0] == {"role": "system", "content": "system"}


def test_fallback_moves_to_the_next_provider(monkeypatch):
    def boom(system_prompt, chunk):
        raise providers.ProviderError("down")

    def ok(system_prompt, chunk):
        return '{"clips": []}'

    chain = [
        providers.Provider(name="ninerouter", label="9router", call=boom),
        providers.Provider(name="xxnxrouter", label="XXNX Router (Fallback)", call=ok),
    ]

    text, label, index = providers.call_with_fallback(chain, "system", "user")

    assert label == "XXNX Router (Fallback)"
    assert index == 1
    assert text == '{"clips": []}'


def test_sse_prefixed_body_is_decoded():
    raw = 'data: {"choices":[{"message":{"content":"ok"}}]}\n\n'

    assert providers._extract_content(raw) == "ok"


def test_all_providers_failing_raises(monkeypatch):
    chain = [providers.Provider(name="ninerouter", label="9router",
                                call=lambda s, c: (_ for _ in ()).throw(providers.ProviderError("down")))]

    with pytest.raises(providers.ProviderError):
        providers.call_with_fallback(chain, "system", "user")
