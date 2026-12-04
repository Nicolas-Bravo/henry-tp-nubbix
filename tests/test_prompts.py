"""Pruebas de los prompts versionados."""

import pytest
import yaml

from src.llm_client import LLMClient
from src.prompts import PROMPTS_DIR, available_versions, load_prompt
from src.providers import MockProvider
from src.schema import ReasonedTriageResponse, tool_schema
from src.triage import triage


@pytest.mark.parametrize("version", available_versions())
def test_each_version_documents_its_change(version):
    data = yaml.safe_load((PROMPTS_DIR / f"triage_{version}.yaml").read_text(encoding="utf-8"))
    assert {"change", "why", "expected"} <= set(data["changelog"])
    assert version in (PROMPTS_DIR / "CHANGELOG.md").read_text(encoding="utf-8")


def test_few_shot_versions_include_their_examples():
    assert "<ejemplos>" not in load_prompt("v1").system
    assert load_prompt("v2").system.count("<ejemplo>") == 4


def test_reasoning_is_requested_first():
    prompt = load_prompt("v3")
    assert prompt.output_model is ReasonedTriageResponse
    assert next(iter(tool_schema(prompt.output_model)["properties"])) == "reasoning"


def test_reasoning_is_validated_but_not_part_of_the_contract(tmp_path):
    client = LLMClient("mock", providers={"mock": MockProvider()})
    result = triage("me cobraron dos veces", client=client, prompt=load_prompt("v3"), metrics_path=tmp_path / "m.jsonl")
    assert result.reasoning
    assert "reasoning" not in result.response.model_dump()


def test_written_reasoning_is_not_offered_to_claude():
    assert "anthropic" not in load_prompt("v3").providers
    assert "anthropic" in load_prompt("v2").providers
