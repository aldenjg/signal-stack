"""AI provider boundary.

All direct AI provider (OpenAI) access lives here so the rest of the app stays
decoupled from any single vendor. The OpenAI client is constructed lazily, so
importing this module never requires a key — tests inject a mock client.
"""

import json
from typing import Any

from app.config import Settings, get_settings
from app.models.incident import EMBEDDING_DIMENSION, IncidentSeverity

# Allowed values the triage model must choose from.
ALLOWED_SEVERITIES = {s.value for s in IncidentSeverity}  # low/medium/high/critical
ALLOWED_OWNERS = {"frontend", "backend", "database", "infrastructure", "unknown"}

# Fields the triage JSON must contain.
_REQUIRED_TRIAGE_FIELDS = (
    "summary",
    "likely_root_cause",
    "suggested_severity",
    "suggested_owner",
    "debugging_checklist",
)

TRIAGE_SYSTEM_PROMPT = (
    "You are an engineering incident triage assistant. "
    "Do not invent facts. If the root cause is uncertain, say so. "
    "Return valid JSON only.\n\n"
    "Return a JSON object with exactly these keys:\n"
    '  "summary": a 1-3 sentence summary,\n'
    '  "likely_root_cause": best hypothesis, stating uncertainty if unsure,\n'
    '  "suggested_severity": one of "low", "medium", "high", "critical",\n'
    '  "suggested_owner": one of "frontend", "backend", "database", '
    '"infrastructure", "unknown",\n'
    '  "debugging_checklist": an array of short step strings.'
)


# --- Duplicate check ---------------------------------------------------------
# Vector search finds candidates; this model check decides duplicate vs related
# vs unrelated for each one. Embedding scores alone cannot separate duplicates
# from related incidents (see backend/evals and README "Evaluating Duplicate
# Detection").

ALLOWED_VERDICTS = ("duplicate", "related", "unrelated")

DUPLICATE_CHECK_SYSTEM_PROMPT = (
    "You compare two engineering incident reports and decide how they relate.\n\n"
    "- duplicate: both reports describe the same underlying problem with the "
    "same root cause, even if they are worded differently, reported from "
    "different services, or describe different symptoms of it. They should "
    "be merged.\n"
    "- related: different problems that share a dependency, subsystem or "
    "failure pattern, so one would help investigate the other.\n"
    "- unrelated: no useful connection. Sharing a service name, an error "
    "class, or generic words like 'timeout' is not enough on its own.\n\n"
    "Judge root cause, not wording. Do not invent facts. In 'reason', give one "
    "or two sentences naming the evidence, then choose the verdict."
)

# Strict JSON schema: the API guarantees the shape. "reason" comes first so the
# model states its evidence before committing to a verdict.
_DUPLICATE_CHECK_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "duplicate_check",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "reason": {"type": "string"},
                "verdict": {"type": "string", "enum": list(ALLOWED_VERDICTS)},
            },
            "required": ["reason", "verdict"],
            "additionalProperties": False,
        },
    },
}

# Long logs/stack traces are cut so a single noisy incident can't blow up the
# prompt; the first lines carry most of the signal.
_MAX_FIELD_CHARS = 2000


class AIService:
    """Wraps the embedding, duplicate-check and triage AI calls."""

    def __init__(
        self,
        client: Any | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._client = client
        self.embedding_model = self._settings.embedding_model
        self.embedding_dimension = EMBEDDING_DIMENSION
        self.triage_model = self._settings.triage_model
        self.duplicate_check_model = self._settings.duplicate_check_model

    @property
    def client(self) -> Any:
        """Lazily build the OpenAI client (only when actually making a call)."""
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI(api_key=self._settings.openai_api_key)
        return self._client

    def generate_embedding(self, text: str) -> list[float]:
        """Return the embedding vector for ``text``.

        Raises ValueError if the text is blank or if the returned vector does
        not match the expected embedding dimension.
        """
        if not text or not text.strip():
            raise ValueError("Cannot generate an embedding for empty text.")

        response = self.client.embeddings.create(
            model=self.embedding_model,
            input=text,
        )
        vector = list(response.data[0].embedding)

        if len(vector) != self.embedding_dimension:
            raise ValueError(
                f"Embedding dimension mismatch: expected "
                f"{self.embedding_dimension}, got {len(vector)}."
            )
        return vector

    def check_duplicate(self, incident: Any, candidate: Any) -> dict:
        """Decide whether ``candidate`` duplicates or relates to ``incident``.

        Returns {"verdict": "duplicate" | "related" | "unrelated",
        "reason": str}. Raises ValueError if the response fails validation.
        """
        response = self.client.chat.completions.create(
            model=self.duplicate_check_model,
            response_format=_DUPLICATE_CHECK_FORMAT,
            messages=self.build_duplicate_check_messages(incident, candidate),
        )
        content = response.choices[0].message.content
        return self._parse_duplicate_check(content)

    @staticmethod
    def build_duplicate_check_messages(incident: Any, candidate: Any) -> list[dict]:
        """Chat messages for a duplicate check (also used as an eval cache key)."""
        user_prompt = (
            AIService._format_incident("Incident A (new report)", incident)
            + "\n\n"
            + AIService._format_incident("Incident B (existing report)", candidate)
        )
        return [
            {"role": "system", "content": DUPLICATE_CHECK_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

    @staticmethod
    def _format_incident(heading: str, incident: Any) -> str:
        def field(value: Any) -> str:
            text = getattr(value, "value", value)  # enums -> their string value
            if text is None or not str(text).strip():
                return "N/A"
            text = str(text).strip()
            if len(text) > _MAX_FIELD_CHARS:
                text = text[:_MAX_FIELD_CHARS] + " …[truncated]"
            return text

        return (
            f"## {heading}\n"
            f"Title: {field(incident.title)}\n"
            f"Service: {field(incident.service_name)}\n"
            f"Environment: {field(incident.environment)}\n"
            f"Description: {field(incident.description)}\n"
            f"Logs: {field(incident.logs)}\n"
            f"Stack Trace: {field(incident.stack_trace)}"
        )

    @staticmethod
    def _parse_duplicate_check(content: Any) -> dict:
        # The API enforces the schema, but validate anyway: mocks, refusals and
        # other providers can still return something else.
        try:
            data = json.loads(content)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Duplicate check did not return valid JSON.") from exc
        if not isinstance(data, dict):
            raise ValueError("Duplicate check JSON must be an object.")
        if data.get("verdict") not in ALLOWED_VERDICTS:
            raise ValueError(f"Invalid duplicate verdict: {data.get('verdict')!r}.")
        reason = data.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Duplicate check reason must be a non-empty string.")
        return {"verdict": data["verdict"], "reason": reason.strip()}

    def generate_triage_summary(
        self, incident: Any, similar_incidents: Any | None = None
    ) -> dict:
        """Generate a structured triage result for an incident.

        Returns a validated dict with the keys summary, likely_root_cause,
        suggested_severity, suggested_owner, debugging_checklist. Raises
        ValueError if the model returns invalid JSON or fails validation.
        """
        user_prompt = self._build_triage_prompt(incident, similar_incidents)
        response = self.client.chat.completions.create(
            model=self.triage_model,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": TRIAGE_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        )
        content = response.choices[0].message.content
        return self._parse_and_validate_triage(content)

    @staticmethod
    def _build_triage_prompt(incident: Any, similar_incidents: Any | None) -> str:
        environment = getattr(incident.environment, "value", incident.environment)
        similar_text = "None"
        if similar_incidents:
            similar_text = "\n".join(
                f"- #{s.id} {s.title} (similarity {s.similarity_score:.2f}, "
                f"{s.classification})"
                for s in similar_incidents
            )
        return (
            "Analyze the incident report below.\n\n"
            f"Title: {incident.title}\n"
            f"Service: {incident.service_name}\n"
            f"Environment: {environment}\n"
            f"Description: {incident.description or 'N/A'}\n"
            f"Logs: {incident.logs or 'N/A'}\n"
            f"Stack Trace: {incident.stack_trace or 'N/A'}\n\n"
            f"Similar Incidents:\n{similar_text}\n"
        )

    @staticmethod
    def _parse_and_validate_triage(content: Any) -> dict:
        try:
            data = json.loads(content)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Triage model did not return valid JSON.") from exc

        if not isinstance(data, dict):
            raise ValueError("Triage JSON must be an object.")

        missing = [f for f in _REQUIRED_TRIAGE_FIELDS if f not in data]
        if missing:
            raise ValueError(f"Triage JSON missing required fields: {missing}.")

        if data["suggested_severity"] not in ALLOWED_SEVERITIES:
            raise ValueError(
                f"Invalid suggested_severity: {data['suggested_severity']!r}."
            )
        if data["suggested_owner"] not in ALLOWED_OWNERS:
            raise ValueError(
                f"Invalid suggested_owner: {data['suggested_owner']!r}."
            )

        checklist = data["debugging_checklist"]
        if not isinstance(checklist, list) or not all(
            isinstance(item, str) for item in checklist
        ):
            raise ValueError("debugging_checklist must be a list of strings.")

        return {
            "summary": str(data["summary"]),
            "likely_root_cause": str(data["likely_root_cause"]),
            "suggested_severity": data["suggested_severity"],
            "suggested_owner": data["suggested_owner"],
            "debugging_checklist": checklist,
        }


def get_ai_service() -> AIService:
    """FastAPI dependency yielding an AIService. Overridable in tests."""
    return AIService()
