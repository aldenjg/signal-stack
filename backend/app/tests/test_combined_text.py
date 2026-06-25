"""Unit tests for the weighted combined_text builder.

These exercise build_combined_text directly (no DB / no external calls).
"""

from app.models.incident import (
    Incident,
    IncidentEnvironment,
    IncidentSeverity,
    IncidentStatus,
)
from app.services.incident_service import build_combined_text


def _incident(**overrides) -> Incident:
    """Build an unpersisted Incident; build_combined_text only reads attrs."""
    fields = {
        "title": "Checkout API returning 500 errors",
        "service_name": "payments-api",
        "environment": IncidentEnvironment.production,
        "description": "Users cannot complete checkout.",
        "logs": "TimeoutError: request to Stripe API exceeded 10s",
        "stack_trace": 'File "checkout.py", line 84, in create_payment_intent',
        "status": IncidentStatus.open,
        "severity": IncidentSeverity.high,
        "reporter": "alice",
    }
    fields.update(overrides)
    return Incident(**fields)


def test_title_appears_three_times() -> None:
    text = build_combined_text(_incident())
    assert text.count("Title: Checkout API returning 500 errors") == 3


def test_service_name_appears_twice() -> None:
    text = build_combined_text(_incident())
    assert text.count("Service: payments-api") == 2


def test_logs_appears_three_times() -> None:
    text = build_combined_text(_incident())
    assert text.count("Logs: TimeoutError: request to Stripe API exceeded 10s") == 3


def test_stack_trace_appears_twice() -> None:
    text = build_combined_text(_incident())
    assert text.count("Stack Trace:") == 2


def test_environment_severity_description_appear_once() -> None:
    text = build_combined_text(_incident())
    assert text.count("Environment: production") == 1
    assert text.count("Severity: high") == 1
    assert text.count("Description: Users cannot complete checkout.") == 1


def test_blank_optional_fields_are_omitted() -> None:
    text = build_combined_text(
        _incident(description=None, logs="", stack_trace="   ")
    )
    assert "Description:" not in text
    assert "Logs:" not in text
    assert "Stack Trace:" not in text
    # Required / present fields remain.
    assert text.count("Title:") == 3
    assert text.count("Service:") == 2


def test_is_deterministic() -> None:
    incident = _incident()
    assert build_combined_text(incident) == build_combined_text(incident)


def test_section_order() -> None:
    text = build_combined_text(_incident())
    assert (
        text.index("Title:")
        < text.index("Service:")
        < text.index("Environment:")
        < text.index("Severity:")
        < text.index("Description:")
        < text.index("Logs:")
        < text.index("Stack Trace:")
    )
