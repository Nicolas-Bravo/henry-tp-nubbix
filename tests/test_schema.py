"""Pruebas del contrato. No llaman a ninguna API."""

import pytest
from pydantic import ValidationError

from src.schema import (
    ACTIONS,
    CATEGORIES,
    MAX_QUERY_CHARS,
    InvalidQueryError,
    TriageResponse,
    describe_errors,
    tool_schema,
    validate_query,
)

VALID = {
    "answer": "Vamos a revisar el cargo duplicado.",
    "confidence": 0.9,
    "category": "billing",
    "actions": ["review_charge"],
}


def test_valid_response_passes():
    assert TriageResponse.model_validate(VALID).category == "billing"


@pytest.mark.parametrize(
    "change",
    [
        {"category": "factura"},
        {"confidence": 1.4},
        {"confidence": -0.1},
        {"answer": ""},
        {"actions": []},
        {"actions": ["refund_now"]},
        {"internal_note": "campo extra"},
    ],
)
def test_contract_rejects_invalid_values(change):
    with pytest.raises(ValidationError):
        TriageResponse.model_validate({**VALID, **change})


@pytest.mark.parametrize("field", ["answer", "confidence", "category", "actions"])
def test_contract_requires_every_field(field):
    data = {key: value for key, value in VALID.items() if key != field}
    with pytest.raises(ValidationError):
        TriageResponse.model_validate(data)


def test_tool_schema_exposes_closed_domains():
    properties = tool_schema()["properties"]
    assert properties["category"]["enum"] == list(CATEGORIES)
    assert properties["actions"]["items"]["enum"] == list(ACTIONS)
    assert properties["confidence"]["maximum"] == 1.0


def test_describe_errors_names_the_field():
    with pytest.raises(ValidationError) as info:
        TriageResponse.model_validate({**VALID, "confidence": 1.4})
    assert "confidence" in describe_errors(info.value)


@pytest.mark.parametrize("text", ["", "   ", "ok", "x" * (MAX_QUERY_CHARS + 1)])
def test_invalid_query_is_rejected_before_calling(text):
    with pytest.raises(InvalidQueryError):
        validate_query(text)


def test_query_is_stripped():
    assert validate_query("  no puedo entrar  ") == "no puedo entrar"
