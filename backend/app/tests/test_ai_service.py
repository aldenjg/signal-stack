"""AIService tests. Always uses a mock client — never the real OpenAI API."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.models.incident import EMBEDDING_DIMENSION
from app.services.ai_service import AIService


def _mock_client(vector: list[float]) -> MagicMock:
    """A stand-in OpenAI client whose embeddings.create returns ``vector``."""
    client = MagicMock()
    client.embeddings.create.return_value = SimpleNamespace(
        data=[SimpleNamespace(embedding=vector)]
    )
    return client


def test_generate_embedding_returns_vector() -> None:
    vector = [0.1] * EMBEDDING_DIMENSION
    service = AIService(client=_mock_client(vector))

    result = service.generate_embedding("incident combined text")

    assert result == vector
    assert len(result) == EMBEDDING_DIMENSION


def test_generate_embedding_uses_configured_model() -> None:
    client = _mock_client([0.0] * EMBEDDING_DIMENSION)
    service = AIService(client=client)

    service.generate_embedding("hello")

    client.embeddings.create.assert_called_once()
    kwargs = client.embeddings.create.call_args.kwargs
    assert kwargs["input"] == "hello"
    assert kwargs["model"] == "text-embedding-3-small"


def test_blank_text_raises_value_error() -> None:
    client = _mock_client([0.1] * EMBEDDING_DIMENSION)
    service = AIService(client=client)

    with pytest.raises(ValueError):
        service.generate_embedding("   ")

    # Validation happens before any API call.
    client.embeddings.create.assert_not_called()


def test_wrong_dimension_raises_value_error() -> None:
    service = AIService(client=_mock_client([0.1] * 10))

    with pytest.raises(ValueError):
        service.generate_embedding("incident text")


def test_no_api_key_required_for_validation() -> None:
    # AIService built with no client and no key; blank-text validation must
    # raise without ever constructing the real OpenAI client.
    service = AIService()

    with pytest.raises(ValueError):
        service.generate_embedding("")


# --- generate_triage_summary --------------------------------------------

INCIDENT_STUB = SimpleNamespace(
    title="Checkout API returning 500 errors",
    service_name="payments-api",
    environment="production",
    description="Users cannot complete checkout.",
    logs="TimeoutError: Stripe API exceeded 10s",
    stack_trace=None,
)

VALID_TRIAGE = {
    "summary": "Checkout is failing due to payment provider timeouts.",
    "likely_root_cause": "Payment client exceeds its timeout; cause uncertain.",
    "suggested_severity": "high",
    "suggested_owner": "backend",
    "debugging_checklist": ["Check provider status", "Review timeouts"],
}


def _mock_chat_client(content: str) -> MagicMock:
    """A stand-in client whose chat.completions.create returns ``content``."""
    client = MagicMock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )
    return client


def test_generate_triage_summary_parses_valid_json() -> None:
    service = AIService(client=_mock_chat_client(json.dumps(VALID_TRIAGE)))

    result = service.generate_triage_summary(INCIDENT_STUB)

    assert result["summary"] == VALID_TRIAGE["summary"]
    assert result["suggested_severity"] == "high"
    assert result["suggested_owner"] == "backend"
    assert result["debugging_checklist"] == VALID_TRIAGE["debugging_checklist"]


def test_generate_triage_summary_invalid_json_raises() -> None:
    service = AIService(client=_mock_chat_client("this is not json"))
    with pytest.raises(ValueError):
        service.generate_triage_summary(INCIDENT_STUB)


def test_generate_triage_summary_missing_field_raises() -> None:
    payload = {k: v for k, v in VALID_TRIAGE.items() if k != "summary"}
    service = AIService(client=_mock_chat_client(json.dumps(payload)))
    with pytest.raises(ValueError):
        service.generate_triage_summary(INCIDENT_STUB)


def test_generate_triage_summary_invalid_severity_raises() -> None:
    payload = {**VALID_TRIAGE, "suggested_severity": "catastrophic"}
    service = AIService(client=_mock_chat_client(json.dumps(payload)))
    with pytest.raises(ValueError):
        service.generate_triage_summary(INCIDENT_STUB)


def test_generate_triage_summary_invalid_owner_raises() -> None:
    payload = {**VALID_TRIAGE, "suggested_owner": "marketing"}
    service = AIService(client=_mock_chat_client(json.dumps(payload)))
    with pytest.raises(ValueError):
        service.generate_triage_summary(INCIDENT_STUB)


def test_generate_triage_summary_checklist_not_list_raises() -> None:
    payload = {**VALID_TRIAGE, "debugging_checklist": "step 1, step 2"}
    service = AIService(client=_mock_chat_client(json.dumps(payload)))
    with pytest.raises(ValueError):
        service.generate_triage_summary(INCIDENT_STUB)


def test_generate_triage_summary_checklist_non_string_items_raises() -> None:
    payload = {**VALID_TRIAGE, "debugging_checklist": ["ok", 123]}
    service = AIService(client=_mock_chat_client(json.dumps(payload)))
    with pytest.raises(ValueError):
        service.generate_triage_summary(INCIDENT_STUB)


# --- duplicate check -------------------------------------------------------

CANDIDATE = SimpleNamespace(
    title="Users unable to complete payments",
    service_name="payments-api",
    environment="production",
    description=None,
    logs="Payment provider request timed out after retries",
    stack_trace=None,
)


def test_check_duplicate_returns_verdict_and_reason() -> None:
    content = json.dumps({"reason": "Both are Stripe timeouts.", "verdict": "duplicate"})
    service = AIService(client=_mock_chat_client(content))

    result = service.check_duplicate(INCIDENT_STUB, CANDIDATE)

    assert result == {"verdict": "duplicate", "reason": "Both are Stripe timeouts."}


def test_check_duplicate_requests_strict_schema_with_configured_model() -> None:
    content = json.dumps({"reason": "Different causes.", "verdict": "unrelated"})
    client = _mock_chat_client(content)
    service = AIService(client=client)

    service.check_duplicate(INCIDENT_STUB, CANDIDATE)

    kwargs = client.chat.completions.create.call_args.kwargs
    assert kwargs["model"] == service.duplicate_check_model
    fmt = kwargs["response_format"]
    assert fmt["type"] == "json_schema"
    assert fmt["json_schema"]["strict"] is True
    schema = fmt["json_schema"]["schema"]
    assert schema["properties"]["verdict"]["enum"] == ["duplicate", "related", "unrelated"]
    # Reason is generated before the verdict.
    assert list(schema["properties"]) == ["reason", "verdict"]
    user_prompt = kwargs["messages"][1]["content"]
    assert "Checkout API returning 500 errors" in user_prompt
    assert "Users unable to complete payments" in user_prompt


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        json.dumps(["duplicate"]),
        json.dumps({"reason": "x", "verdict": "maybe"}),
        json.dumps({"reason": "  ", "verdict": "related"}),
        json.dumps({"verdict": "related"}),
    ],
)
def test_check_duplicate_rejects_invalid_responses(content: str) -> None:
    service = AIService(client=_mock_chat_client(content))
    with pytest.raises(ValueError):
        service.check_duplicate(INCIDENT_STUB, CANDIDATE)


def test_duplicate_check_prompt_truncates_long_fields_and_handles_enums() -> None:
    from app.models.incident import IncidentEnvironment

    noisy = SimpleNamespace(
        title="Noisy",
        service_name="svc",
        environment=IncidentEnvironment.staging,
        description="",
        logs="x" * 10_000,
        stack_trace=None,
    )
    messages = AIService.build_duplicate_check_messages(noisy, CANDIDATE)
    prompt = messages[1]["content"]

    assert "Environment: staging" in prompt
    assert "Description: N/A" in prompt
    assert "[truncated]" in prompt
    assert len(prompt) < 5_000
