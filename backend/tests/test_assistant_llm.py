"""AI platform layer: provider factory and structured-output gateway (no network)."""
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel, SecretStr

from app.ai.config import AISettings, LLMRole, ModelTarget
from app.ai.errors import LLMInvocationError, LLMNotConfiguredError
from app.ai.llm.factory import ChatModelFactory
from app.ai.llm.gateway import LangChainStructuredLLM


def _settings(**overrides) -> AISettings:
    base = dict(
        _env_file=None,
        AI_LLM_PROVIDER="google_genai",
        AI_LLM_MODEL="gemini-2.5-flash-lite",
        GOOGLE_API_KEY=None,
        ANTHROPIC_API_KEY=None,
        OPENAI_API_KEY=None,
    )
    base.update(overrides)
    return AISettings(**base)


def test_missing_key_is_not_configured():
    factory = ChatModelFactory(_settings())
    with pytest.raises(LLMNotConfiguredError, match="GOOGLE_API_KEY"):
        factory.primary(LLMRole.ANSWER)
    assert LangChainStructuredLLM(factory).is_available(LLMRole.ANSWER) is False


def test_unknown_provider_and_disabled_ai():
    with pytest.raises(LLMNotConfiguredError, match="Unknown LLM provider"):
        ChatModelFactory(_settings(AI_LLM_PROVIDER="nope")).primary(LLMRole.ANSWER)
    with pytest.raises(LLMNotConfiguredError, match="disabled"):
        ChatModelFactory(_settings(AI_ENABLED=False)).primary(LLMRole.ANSWER)


@pytest.mark.parametrize(
    ("provider", "model", "key_field", "cls_name"),
    [
        ("google_genai", "gemini-2.5-flash-lite", "GOOGLE_API_KEY", "ChatGoogleGenerativeAI"),
        ("anthropic", "claude-haiku-4-5", "ANTHROPIC_API_KEY", "ChatAnthropic"),
        ("openai", "gpt-5-mini", "OPENAI_API_KEY", "ChatOpenAI"),
        ("openrouter", "openai/gpt-4o-mini", "OPENROUTER_API_KEY", "ChatOpenAI"),
    ],
)
def test_builds_each_provider_with_uniform_knobs(provider, model, key_field, cls_name):
    settings = _settings(AI_LLM_PROVIDER=provider, AI_LLM_MODEL=model, **{key_field: SecretStr("k")})
    factory = ChatModelFactory(settings)
    chat = factory.primary(LLMRole.ANSWER)
    assert type(chat).__name__ == cls_name
    assert factory.primary(LLMRole.ANSWER) is chat


def test_openrouter_uses_its_endpoint_by_default():
    settings = _settings(
        AI_LLM_PROVIDER="openrouter",
        AI_LLM_MODEL="openai/gpt-4o-mini",
        OPENROUTER_API_KEY=SecretStr("k"),
    )
    chat = ChatModelFactory(settings).primary(LLMRole.ANSWER)
    assert str(chat.openai_api_base) == "https://openrouter.ai/api/v1"


def test_router_role_can_use_a_cheaper_model():
    settings = _settings(
        AI_LLM_PROVIDER="anthropic",
        AI_LLM_MODEL="claude-haiku-4-5",
        AI_ROUTER_LLM_PROVIDER="google_genai",
        AI_ROUTER_LLM_MODEL="gemini-2.5-flash-lite",
    )
    assert settings.target(LLMRole.ROUTER) == ModelTarget(provider="google_genai", model="gemini-2.5-flash-lite")
    assert settings.target(LLMRole.ANSWER).provider == "anthropic"


def test_misconfigured_fallback_is_ignored():
    factory = ChatModelFactory(
        _settings(AI_FALLBACK_LLM_PROVIDER="anthropic", AI_FALLBACK_LLM_MODEL="claude-haiku-4-5")
    )
    assert factory.fallback() is None


class Echo(BaseModel):
    text: str


class _StubChat:
    def __init__(self, result=None, error: Exception | None = None):
        self._result = result
        self._error = error
        self.structured_calls: list[dict] = []

    def with_structured_output(self, schema, include_raw=False, **kwargs):
        self.structured_calls.append({"include_raw": include_raw, **kwargs})

        async def run(_messages):
            if self._error:
                raise self._error
            return self._result

        return RunnableLambda(lambda m: None, afunc=run)


class _StubFactory:
    def __init__(self, chat, fallback=None, *, method=None):
        self._chat = chat
        self._fallback = fallback
        self._method = method
        # What the gateway reads to name the fallback's provider; only set when a fallback is configured.
        self.settings = SimpleNamespace(
            fallback_target=lambda: ModelTarget(provider="stub-fallback", model="stub-fallback-model") if fallback is not None else None
        )

    def structured_method(self, target):
        return self._method[target.provider] if isinstance(self._method, dict) else self._method

    def primary(self, role):
        return self._chat

    def fallback(self):
        return self._fallback

    def target(self, role):
        return ModelTarget(provider="stub", model="stub-model")


async def test_gateway_parses_output_and_captures_usage():
    raw = AIMessage(
        content="",
        response_metadata={"model_name": "stub-model-001"},
        usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
    )
    llm = LangChainStructuredLLM(
        _StubFactory(_StubChat({"raw": raw, "parsed": {"text": "hi"}, "parsing_error": None}))
    )
    result = await llm.ainvoke(LLMRole.ANSWER, Echo, [HumanMessage("q")])
    assert result.output == Echo(text="hi")
    assert result.model == "stub-model-001"
    assert result.usage.total_tokens == 15


async def test_gateway_wraps_provider_and_parsing_errors():
    failing = LangChainStructuredLLM(_StubFactory(_StubChat(error=TimeoutError("slow"))))
    with pytest.raises(LLMInvocationError, match="TimeoutError"):
        await failing.ainvoke(LLMRole.ANSWER, Echo, [HumanMessage("q")])

    unparseable = LangChainStructuredLLM(
        _StubFactory(_StubChat({"raw": AIMessage(""), "parsed": None, "parsing_error": ValueError()}))
    )
    with pytest.raises(LLMInvocationError, match="unparseable"):
        await unparseable.ainvoke(LLMRole.ANSWER, Echo, [HumanMessage("q")])


async def test_gateway_uses_fallback_model_on_primary_error():
    ok = {"raw": AIMessage(""), "parsed": {"text": "from fallback"}, "parsing_error": None}
    llm = LangChainStructuredLLM(
        _StubFactory(_StubChat(error=RuntimeError("down")), fallback=_StubChat(ok))
    )
    result = await llm.ainvoke(LLMRole.ANSWER, Echo, [HumanMessage("q")])
    assert result.output.text == "from fallback"


# --- the structured-output method is pinned, never inherited from the installed package ----------------------------------


async def test_the_gateway_passes_the_pinned_method_to_the_primary_and_the_fallback():
    ok = {"raw": AIMessage(""), "parsed": {"text": "x"}, "parsing_error": None}
    primary, fallback = _StubChat(error=RuntimeError("down")), _StubChat(ok)
    # Different providers pin different methods: each model must get the method of ITS provider, not the primary's.
    llm = LangChainStructuredLLM(_StubFactory(primary, fallback=fallback, method={"stub": "json_schema", "stub-fallback": "function_calling"}))

    await llm.ainvoke(LLMRole.ANSWER, Echo, [HumanMessage("q")])

    assert primary.structured_calls == [{"include_raw": True, "method": "json_schema"}]
    assert fallback.structured_calls == [{"include_raw": True, "method": "function_calling"}]


async def test_a_provider_without_a_pinned_method_gets_the_library_default():
    chat = _StubChat({"raw": AIMessage(""), "parsed": {"text": "x"}, "parsing_error": None})
    await LangChainStructuredLLM(_StubFactory(chat, method=None)).ainvoke(LLMRole.ANSWER, Echo, [HumanMessage("q")])
    assert chat.structured_calls == [{"include_raw": True}], "no method= at all: not a guessed one"


@pytest.mark.parametrize(
    ("provider", "expected"),
    [("google_genai", "json_schema"), ("openai", "json_schema"), ("openrouter", "json_schema"), ("anthropic", "function_calling"), ("groq", None), ("ollama", None)],
)
def test_every_provider_has_a_deliberate_structured_output_method(provider, expected):
    factory = ChatModelFactory(_settings())
    assert factory.structured_method(ModelTarget(provider=provider, model="m")) == expected


def test_the_override_wins_for_every_provider_that_accepts_it():
    factory = ChatModelFactory(_settings(AI_LLM_STRUCTURED_OUTPUT_METHOD="function_calling"))
    for provider in ("google_genai", "openai", "openrouter", "anthropic"):
        assert factory.structured_method(ModelTarget(provider=provider, model="m")) == "function_calling"


def test_an_override_the_provider_does_not_accept_is_a_clear_configuration_error():
    factory = ChatModelFactory(_settings(AI_LLM_STRUCTURED_OUTPUT_METHOD="json_mode"))
    with pytest.raises(LLMNotConfiguredError, match="json_mode.*anthropic"):
        factory.structured_method(ModelTarget(provider="anthropic", model="m"))


def test_a_typo_in_the_override_stops_startup():
    with pytest.raises(ValueError):
        _settings(AI_LLM_STRUCTURED_OUTPUT_METHOD="json-schema")


def test_the_real_chat_models_accept_the_pinned_method():
    """The method names are not just strings: the installed adapters must take them (a package upgrade that drops one fails here)."""
    import inspect

    from langchain_anthropic import ChatAnthropic
    from langchain_google_genai import ChatGoogleGenerativeAI
    from langchain_openai import ChatOpenAI

    from app.ai.llm.providers import PROVIDERS

    adapters = {"anthropic": ChatAnthropic, "openai": ChatOpenAI, "openrouter": ChatOpenAI, "google_genai": ChatGoogleGenerativeAI}
    for provider, adapter in adapters.items():
        accepted = inspect.signature(adapter.with_structured_output).parameters["method"].annotation
        for method in PROVIDERS[provider].structured_output_methods:
            assert f"'{method}'" in accepted, f"{provider}: the adapter no longer lists {method}"
        assert f"'{PROVIDERS[provider].structured_output}'" in accepted


async def test_the_real_gateway_builds_its_chain_with_the_pinned_method(monkeypatch):
    """End to end through the real factory and a real chat model object: nothing is sent, but the method is what LangChain sees."""
    seen: list[dict] = []
    settings = _settings(AI_LLM_PROVIDER="openrouter", AI_LLM_MODEL="openai/gpt-4o-mini", OPENROUTER_API_KEY=SecretStr("k"))
    factory = ChatModelFactory(settings)
    chat = factory.primary(LLMRole.ANSWER)
    original = type(chat).with_structured_output

    def spy(self, schema, **kwargs):
        seen.append(kwargs)
        return original(self, schema, **kwargs)

    monkeypatch.setattr(type(chat), "with_structured_output", spy)
    LangChainStructuredLLM(factory)._chain(LLMRole.ANSWER, Echo)
    assert seen == [{"include_raw": True, "method": "json_schema"}]
