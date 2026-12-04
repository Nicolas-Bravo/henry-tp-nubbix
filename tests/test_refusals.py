"""Rechazos del proveedor: se descartan, no se reintentan y no se esquivan."""

from types import SimpleNamespace

import pytest

from src import metrics
from src.config import Params
from src.llm_client import LLMClient
from src.prompts import load_prompt
from src.providers import AnthropicProvider, MockProvider, ToolSpec
from src.schema import ConfigError, ModelRefusalError, ProviderError, tool_schema
from src.triage import triage

TOOL = ToolSpec("registrar_triage", "Registra el triage.", tool_schema())


def test_a_refusal_is_not_retried(tmp_path):
    provider = MockProvider(["refusal", "ok"])
    client = LLMClient("mock", providers={"mock": provider})
    with pytest.raises(ModelRefusalError):
        triage("hola, tengo una consulta", client=client, prompt=load_prompt("v1"), metrics_path=tmp_path / "m.jsonl")
    assert len(provider.calls) == 1
    assert metrics.read(tmp_path / "m.jsonl")[0]["outcome"] == "model_refusal"


def test_partial_arguments_of_a_refusal_are_discarded():
    block = SimpleNamespace(type="tool_use", input={"category": "billing"})
    response = SimpleNamespace(
        content=[block], stop_reason="refusal", stop_details=SimpleNamespace(category="reasoning_extraction"),
        usage=SimpleNamespace(input_tokens=10, output_tokens=5),
    )
    fake = SimpleNamespace(messages=SimpleNamespace(create=lambda **_: response))
    result = AnthropicProvider(Params(), model="claude-haiku-5-5", client=fake).call("r", "u", TOOL)
    assert result.refused and result.args is None and "reasoning_extraction" in result.raw


def test_incompatible_provider_is_a_configuration_error(tmp_path):
    client = LLMClient("anthropic", providers={"anthropic": MockProvider()})
    with pytest.raises(ConfigError):
        triage("hola, tengo una consulta", client=client, prompt=load_prompt("v3"), metrics_path=tmp_path / "m.jsonl")


def test_fallback_skips_providers_the_prompt_does_not_allow():
    primary, secondary = MockProvider(["server_error"]), MockProvider()
    client = LLMClient("gemini", providers={"gemini": primary, "anthropic": secondary}, sleep=lambda _: None)
    with pytest.raises(ProviderError):
        client.ask("r", "hola", TOOL, allowed=("gemini",))
    assert secondary.calls == []
