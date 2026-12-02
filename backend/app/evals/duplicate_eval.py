"""Evaluation of embedding-based duplicate detection.

Scores a hand-labeled set of incident pairs with the same pipeline the app
uses (build_combined_text -> embedding -> cosine similarity -> threshold
classification) and reports how well the thresholds separate the labels.

Everything here is pure Python and has no database dependency: cosine
similarity is computed in-process, which gives the same number pgvector does
(similarity = 1 - cosine distance). Embeddings come from an injected callable,
so tests and offline runs never touch the real AI API.
"""

import hashlib
import json
import math
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.models.incident import (
    EMBEDDING_DIMENSION,
    Incident,
    IncidentEnvironment,
    IncidentSeverity,
)
from app.services.incident_service import build_combined_text
from app.services.similarity_service import (
    LIKELY_DUPLICATE_THRESHOLD,
    POSSIBLY_RELATED_THRESHOLD,
)

# Human labels, ordered from strongest to weakest relationship. Each maps onto
# one of the app's classifications (see similarity_service.classify_similarity).
LABELS: tuple[str, ...] = ("duplicate", "related", "unrelated")
CLASSIFICATION_FOR_LABEL: dict[str, str] = {
    "duplicate": "likely_duplicate",
    "related": "possibly_related",
    "unrelated": "weak_match",
}

EmbedFn = Callable[[str], list[float]]


# --------------------------------------------------------------------------
# Dataset
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class EvalIncident:
    """An incident in the eval set, identified by a stable string key."""

    key: str
    title: str
    service_name: str
    environment: str
    severity: str = "medium"
    description: str | None = None
    logs: str | None = None
    stack_trace: str | None = None

    def combined_text(self) -> str:
        """Build the exact text the app would embed for this incident."""
        incident = Incident(
            title=self.title,
            service_name=self.service_name,
            environment=IncidentEnvironment(self.environment),
            severity=IncidentSeverity(self.severity),
            description=self.description,
            logs=self.logs,
            stack_trace=self.stack_trace,
        )
        return build_combined_text(incident)


@dataclass(frozen=True)
class LabeledPair:
    """Two incidents plus the human judgement of how they relate."""

    a: str
    b: str
    label: str
    note: str = ""


@dataclass(frozen=True)
class Dataset:
    incidents: dict[str, EvalIncident]
    pairs: list[LabeledPair]


def load_dataset(path: str | Path) -> Dataset:
    """Load and validate a dataset JSON file.

    Raises ValueError on unknown incident keys, invalid labels, self-pairs,
    or the same pair labeled twice.
    """
    raw = json.loads(Path(path).read_text(encoding="utf-8"))

    incidents: dict[str, EvalIncident] = {}
    for item in raw["incidents"]:
        incident = EvalIncident(**item)
        if incident.key in incidents:
            raise ValueError(f"Duplicate incident key: {incident.key!r}.")
        incidents[incident.key] = incident

    pairs: list[LabeledPair] = []
    seen: set[frozenset[str]] = set()
    for item in raw["pairs"]:
        pair = LabeledPair(**item)
        for key in (pair.a, pair.b):
            if key not in incidents:
                raise ValueError(f"Pair references unknown incident {key!r}.")
        if pair.a == pair.b:
            raise ValueError(f"Pair compares {pair.a!r} with itself.")
        if pair.label not in LABELS:
            raise ValueError(f"Invalid label {pair.label!r}; expected {LABELS}.")
        unordered = frozenset((pair.a, pair.b))
        if unordered in seen:
            raise ValueError(f"Pair {pair.a!r}/{pair.b!r} is labeled twice.")
        seen.add(unordered)
        pairs.append(pair)

    return Dataset(incidents=incidents, pairs=pairs)


# --------------------------------------------------------------------------
# Embeddings
# --------------------------------------------------------------------------


class JsonCache:
    """Small on-disk JSON cache keyed by a hash of its key parts.

    Used for embeddings (model, text) and model duplicate checks (model,
    prompt). Re-running the eval after changing thresholds or metrics costs
    nothing; only new or edited inputs are sent to the API.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._data: dict[str, Any] = {}
        if self.path.exists():
            self._data = json.loads(self.path.read_text(encoding="utf-8"))

    @staticmethod
    def _key(parts: tuple[str, ...]) -> str:
        return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()

    def get(self, *parts: str) -> Any | None:
        return self._data.get(self._key(parts))

    def put(self, *parts: str, value: Any) -> None:
        self._data[self._key(parts)] = value

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._data), encoding="utf-8")


def embed_dataset(
    dataset: Dataset,
    embed: EmbedFn,
    model_name: str,
    cache: JsonCache | None = None,
) -> dict[str, list[float]]:
    """Embed every incident's combined_text, using the cache when given."""
    vectors: dict[str, list[float]] = {}
    for key, incident in dataset.incidents.items():
        text = incident.combined_text()
        vector = cache.get(model_name, text) if cache else None
        if vector is None:
            vector = embed(text)
            if cache:
                cache.put(model_name, text, value=vector)
        vectors[key] = vector
    if cache:
        cache.save()
    return vectors


class HashingEmbedder:
    """Deterministic bag-of-words embedder for offline runs.

    Hashes lowercase word tokens into a fixed-size vector, so similarity
    reflects plain word overlap. It is NOT a stand-in for a real model's
    quality; it lets the eval pipeline run without an API key and gives a
    lexical baseline to compare real embedding models against.
    """

    model_name = "offline-hashing"

    def __init__(self, dimension: int = EMBEDDING_DIMENSION) -> None:
        self.dimension = dimension

    def __call__(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            digest = hashlib.md5(token.encode("utf-8")).digest()
            vector[int.from_bytes(digest[:4], "big") % self.dimension] += 1.0
        return vector


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------


def cosine_similarity(u: list[float], v: list[float]) -> float:
    """Cosine similarity (1.0 = same direction). Zero vectors score 0.0."""
    dot = sum(x * y for x, y in zip(u, v, strict=True))
    norm = math.sqrt(sum(x * x for x in u)) * math.sqrt(sum(y * y for y in v))
    return dot / norm if norm else 0.0


def predict_label(
    score: float,
    duplicate_threshold: float = LIKELY_DUPLICATE_THRESHOLD,
    related_threshold: float = POSSIBLY_RELATED_THRESHOLD,
) -> str:
    """Map a similarity score to a human label using the given thresholds.

    With the default thresholds this agrees with
    similarity_service.classify_similarity.
    """
    if score >= duplicate_threshold:
        return "duplicate"
    if score >= related_threshold:
        return "related"
    return "unrelated"


@dataclass(frozen=True)
class ScoredPair:
    pair: LabeledPair
    score: float


def score_pairs(
    dataset: Dataset, vectors: dict[str, list[float]]
) -> list[ScoredPair]:
    """Compute the cosine similarity for every labeled pair."""
    return [
        ScoredPair(p, cosine_similarity(vectors[p.a], vectors[p.b]))
        for p in dataset.pairs
    ]


@dataclass(frozen=True)
class BinaryMetrics:
    """Counts and rates for a yes/no decision (e.g. "is this a duplicate?")."""

    threshold: float
    tp: int
    fp: int
    fn: int
    tn: int

    @property
    def precision(self) -> float:
        """Share of flagged pairs that were correct (0.0 if nothing flagged)."""
        flagged = self.tp + self.fp
        return self.tp / flagged if flagged else 0.0

    @property
    def recall(self) -> float:
        """Share of true positives that were flagged (0.0 if none exist)."""
        actual = self.tp + self.fn
        return self.tp / actual if actual else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


def binary_metrics(
    scored: Iterable[ScoredPair], threshold: float, positive_labels: set[str]
) -> BinaryMetrics:
    """Treat ``score >= threshold`` as a positive prediction."""
    tp = fp = fn = tn = 0
    for item in scored:
        predicted = item.score >= threshold
        actual = item.pair.label in positive_labels
        if predicted and actual:
            tp += 1
        elif predicted:
            fp += 1
        elif actual:
            fn += 1
        else:
            tn += 1
    return BinaryMetrics(threshold, tp, fp, fn, tn)


def sweep_thresholds(
    scored: list[ScoredPair],
    positive_labels: set[str],
    thresholds: Iterable[float],
) -> list[BinaryMetrics]:
    return [binary_metrics(scored, t, positive_labels) for t in thresholds]


def best_by_f1(results: list[BinaryMetrics]) -> BinaryMetrics:
    """Highest F1; ties go to the higher threshold (fewer false suggestions)."""
    return max(results, key=lambda m: (m.f1, m.threshold))


def confusion_matrix(
    scored: Iterable[ScoredPair],
    duplicate_threshold: float = LIKELY_DUPLICATE_THRESHOLD,
    related_threshold: float = POSSIBLY_RELATED_THRESHOLD,
) -> dict[str, dict[str, int]]:
    """Rows are the human label, columns the predicted label."""
    matrix = {actual: {pred: 0 for pred in LABELS} for actual in LABELS}
    for item in scored:
        predicted = predict_label(item.score, duplicate_threshold, related_threshold)
        matrix[item.pair.label][predicted] += 1
    return matrix


@dataclass(frozen=True)
class ScoreStats:
    count: int
    minimum: float
    mean: float
    maximum: float


def score_stats_by_label(scored: Iterable[ScoredPair]) -> dict[str, ScoreStats]:
    """Score distribution per human label; overlap means thresholds can't win."""
    by_label: dict[str, list[float]] = {label: [] for label in LABELS}
    for item in scored:
        by_label[item.pair.label].append(item.score)
    return {
        label: ScoreStats(len(s), min(s), sum(s) / len(s), max(s))
        for label, s in by_label.items()
        if s
    }


def duplicate_recall_at_k(
    dataset: Dataset, vectors: dict[str, list[float]], k: int
) -> float:
    """How often a labeled duplicate shows up in the top-k nearest incidents.

    Mirrors what a user sees in the app's "similar incidents" list. Each
    duplicate pair is checked in both directions against every other incident
    in the dataset.
    """
    hits = total = 0
    for pair in dataset.pairs:
        if pair.label != "duplicate":
            continue
        for source, target in ((pair.a, pair.b), (pair.b, pair.a)):
            ranked = sorted(
                (key for key in vectors if key != source),
                key=lambda key: cosine_similarity(vectors[source], vectors[key]),
                reverse=True,
            )
            hits += target in ranked[:k]
            total += 1
    return hits / total if total else 0.0


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------

# Candidate thresholds for the sweep: 0.10, 0.11, ... 0.99. Kept wide because
# different embedding models put near-duplicates at very different scores.
DEFAULT_SWEEP = [round(0.10 + i / 100, 2) for i in range(90)]


@dataclass
class EvalReport:
    model_name: str
    pair_count: int
    incident_count: int
    duplicate_threshold: float
    related_threshold: float
    confusion: dict[str, dict[str, int]]
    duplicate_metrics: BinaryMetrics
    flagged_metrics: BinaryMetrics
    best_duplicate: BinaryMetrics
    best_flagged: BinaryMetrics
    stats: dict[str, ScoreStats]
    recall_at_k: float
    k: int
    mistakes: list[tuple[ScoredPair, str]] = field(default_factory=list)


def evaluate(
    dataset: Dataset,
    vectors: dict[str, list[float]],
    model_name: str,
    k: int = 5,
    duplicate_threshold: float = LIKELY_DUPLICATE_THRESHOLD,
    related_threshold: float = POSSIBLY_RELATED_THRESHOLD,
    sweep: list[float] | None = None,
) -> EvalReport:
    """Run every metric for one set of embeddings."""
    sweep = sweep or DEFAULT_SWEEP
    scored = score_pairs(dataset, vectors)
    duplicate = {"duplicate"}
    flagged = {"duplicate", "related"}

    # Score band each label should land in under the current thresholds.
    bands = {
        "duplicate": (duplicate_threshold, math.inf),
        "related": (related_threshold, duplicate_threshold),
        "unrelated": (-math.inf, related_threshold),
    }

    def miss_distance(item: ScoredPair) -> float:
        low, high = bands[item.pair.label]
        return max(low - item.score, item.score - high, 0.0)

    mistakes = []
    for item in scored:
        predicted = predict_label(item.score, duplicate_threshold, related_threshold)
        if predicted != item.pair.label:
            mistakes.append((item, predicted))
    # Worst mistakes first: furthest from the band their label belongs in.
    mistakes.sort(key=lambda m: miss_distance(m[0]), reverse=True)

    return EvalReport(
        model_name=model_name,
        pair_count=len(scored),
        incident_count=len(dataset.incidents),
        duplicate_threshold=duplicate_threshold,
        related_threshold=related_threshold,
        confusion=confusion_matrix(scored, duplicate_threshold, related_threshold),
        duplicate_metrics=binary_metrics(scored, duplicate_threshold, duplicate),
        flagged_metrics=binary_metrics(scored, related_threshold, flagged),
        best_duplicate=best_by_f1(sweep_thresholds(scored, duplicate, sweep)),
        best_flagged=best_by_f1(sweep_thresholds(scored, flagged, sweep)),
        stats=score_stats_by_label(scored),
        recall_at_k=duplicate_recall_at_k(dataset, vectors, k),
        k=k,
        mistakes=mistakes,
    )


def _metrics_line(name: str, m: BinaryMetrics) -> str:
    return (
        f"  {name:<34} threshold {m.threshold:.2f}  "
        f"precision {m.precision:.2f}  recall {m.recall:.2f}  F1 {m.f1:.2f}  "
        f"(tp {m.tp}, fp {m.fp}, fn {m.fn})"
    )


def format_report(report: EvalReport, max_mistakes: int = 10) -> str:
    """Render the report as plain text for the terminal."""
    lines = [
        f"Duplicate detection eval  model={report.model_name}  "
        f"incidents={report.incident_count}  pairs={report.pair_count}",
        "",
        "Score distribution by human label (cosine similarity):",
    ]
    for label, s in report.stats.items():
        lines.append(
            f"  {label:<10} n={s.count:<3} min {s.minimum:.3f}  "
            f"mean {s.mean:.3f}  max {s.maximum:.3f}"
        )

    lines += [
        "",
        f"Confusion matrix at current thresholds "
        f"(duplicate >= {report.duplicate_threshold:.2f}, "
        f"related >= {report.related_threshold:.2f}):",
        "  actual \\ predicted  " + "".join(f"{p:>11}" for p in LABELS),
    ]
    for actual in LABELS:
        row = report.confusion[actual]
        lines.append(f"  {actual:<19}" + "".join(f"{row[p]:>11}" for p in LABELS))

    lines += [
        "",
        "Current thresholds:",
        _metrics_line("duplicate vs rest", report.duplicate_metrics),
        _metrics_line("flagged (dup+related) vs unrelated", report.flagged_metrics),
        "",
        "Best thresholds on this dataset (by F1):",
        _metrics_line("duplicate vs rest", report.best_duplicate),
        _metrics_line("flagged (dup+related) vs unrelated", report.best_flagged),
        "",
        f"Duplicate recall@{report.k} (duplicate appears in top {report.k} "
        f"similar list): {report.recall_at_k:.2f}",
    ]

    if report.mistakes:
        lines += ["", f"Misclassified pairs ({len(report.mistakes)} total, "
                      f"furthest from their label's score band first):"]
        for item, predicted in report.mistakes[:max_mistakes]:
            p = item.pair
            lines.append(
                f"  {item.score:.3f}  {p.a} / {p.b}\n"
                f"         labeled {p.label}, predicted {predicted}. {p.note}"
            )
    return "\n".join(lines)


def report_to_dict(report: EvalReport) -> dict:
    """JSON-friendly summary for saving and comparing runs."""

    def metrics(m: BinaryMetrics) -> dict:
        return {
            "threshold": m.threshold,
            "precision": m.precision,
            "recall": m.recall,
            "f1": m.f1,
            "tp": m.tp,
            "fp": m.fp,
            "fn": m.fn,
            "tn": m.tn,
        }

    return {
        "model": report.model_name,
        "incidents": report.incident_count,
        "pairs": report.pair_count,
        "thresholds": {
            "duplicate": report.duplicate_threshold,
            "related": report.related_threshold,
        },
        "confusion": report.confusion,
        "duplicate": metrics(report.duplicate_metrics),
        "flagged": metrics(report.flagged_metrics),
        "best_duplicate": metrics(report.best_duplicate),
        "best_flagged": metrics(report.best_flagged),
        "score_stats": {k: vars(v) for k, v in report.stats.items()},
        f"duplicate_recall_at_{report.k}": report.recall_at_k,
        "mistakes": [
            {
                "a": item.pair.a,
                "b": item.pair.b,
                "label": item.pair.label,
                "predicted": predicted,
                "score": item.score,
            }
            for item, predicted in report.mistakes
        ],
    }


# --------------------------------------------------------------------------
# Full pipeline: vector-search candidates + model duplicate check
# --------------------------------------------------------------------------

# Returns {"verdict": "duplicate" | "related" | "unrelated", "reason": str},
# the same contract as AIService.check_duplicate.
CheckFn = Callable[[EvalIncident, EvalIncident], dict]


@dataclass(frozen=True)
class CheckedPair:
    scored: ScoredPair
    predicted: str
    # None when the pair scored below the candidate threshold and was never
    # sent to the model (it is predicted unrelated, as in the app).
    reason: str | None


def run_duplicate_check(
    dataset: Dataset,
    vectors: dict[str, list[float]],
    check: CheckFn,
    candidate_threshold: float = POSSIBLY_RELATED_THRESHOLD,
) -> list[CheckedPair]:
    """Apply the app's pipeline to every labeled pair.

    Pairs below the candidate threshold are predicted unrelated without a
    model call; the rest get the model's verdict.
    """
    checked = []
    for item in score_pairs(dataset, vectors):
        if item.score < candidate_threshold:
            checked.append(CheckedPair(item, "unrelated", None))
            continue
        result = check(dataset.incidents[item.pair.a], dataset.incidents[item.pair.b])
        checked.append(CheckedPair(item, result["verdict"], result["reason"]))
    return checked


def _metrics_from_labels(
    checked: list[CheckedPair], positive_labels: set[str], threshold: float
) -> BinaryMetrics:
    tp = fp = fn = tn = 0
    for c in checked:
        predicted = c.predicted in positive_labels
        actual = c.scored.pair.label in positive_labels
        tp += predicted and actual
        fp += predicted and not actual
        fn += actual and not predicted
        tn += not predicted and not actual
    return BinaryMetrics(threshold, tp, fp, fn, tn)


@dataclass
class CheckReport:
    model_name: str
    candidate_threshold: float
    pair_count: int
    checked_count: int
    confusion: dict[str, dict[str, int]]
    duplicate_metrics: BinaryMetrics
    flagged_metrics: BinaryMetrics
    mistakes: list[CheckedPair]


def evaluate_check(
    checked: list[CheckedPair], model_name: str, candidate_threshold: float
) -> CheckReport:
    confusion = {actual: {pred: 0 for pred in LABELS} for actual in LABELS}
    for c in checked:
        confusion[c.scored.pair.label][c.predicted] += 1
    mistakes = [c for c in checked if c.predicted != c.scored.pair.label]
    mistakes.sort(key=lambda c: LABELS.index(c.scored.pair.label))
    return CheckReport(
        model_name=model_name,
        candidate_threshold=candidate_threshold,
        pair_count=len(checked),
        checked_count=sum(c.reason is not None for c in checked),
        confusion=confusion,
        duplicate_metrics=_metrics_from_labels(
            checked, {"duplicate"}, candidate_threshold
        ),
        flagged_metrics=_metrics_from_labels(
            checked, {"duplicate", "related"}, candidate_threshold
        ),
        mistakes=mistakes,
    )


def format_check_report(report: CheckReport, max_mistakes: int = 10) -> str:
    lines = [
        f"Vector search + model duplicate check  model={report.model_name}  "
        f"candidates >= {report.candidate_threshold:.2f}  "
        f"({report.checked_count} of {report.pair_count} pairs sent to the model)",
        "",
        "Confusion matrix:",
        "  actual \\ predicted  " + "".join(f"{p:>11}" for p in LABELS),
    ]
    for actual in LABELS:
        row = report.confusion[actual]
        lines.append(f"  {actual:<19}" + "".join(f"{row[p]:>11}" for p in LABELS))

    def line(name: str, m: BinaryMetrics) -> str:
        return (
            f"  {name:<34} precision {m.precision:.2f}  recall {m.recall:.2f}  "
            f"F1 {m.f1:.2f}  (tp {m.tp}, fp {m.fp}, fn {m.fn})"
        )

    lines += [
        "",
        line("duplicate vs rest", report.duplicate_metrics),
        line("flagged (dup+related) vs unrelated", report.flagged_metrics),
    ]
    if report.mistakes:
        lines += ["", f"Misclassified pairs ({len(report.mistakes)} total):"]
        for c in report.mistakes[:max_mistakes]:
            p = c.scored.pair
            why = c.reason or "below candidate threshold, not sent to the model"
            lines.append(
                f"  {c.scored.score:.3f}  {p.a} / {p.b}\n"
                f"         labeled {p.label}, predicted {c.predicted}. Label note: {p.note}\n"
                f"         Model: {why}"
            )
    return "\n".join(lines)


def check_report_to_dict(report: CheckReport) -> dict:
    def metrics(m: BinaryMetrics) -> dict:
        return {"precision": m.precision, "recall": m.recall, "f1": m.f1,
                "tp": m.tp, "fp": m.fp, "fn": m.fn, "tn": m.tn}

    return {
        "model": report.model_name,
        "candidate_threshold": report.candidate_threshold,
        "pairs": report.pair_count,
        "checked": report.checked_count,
        "confusion": report.confusion,
        "duplicate": metrics(report.duplicate_metrics),
        "flagged": metrics(report.flagged_metrics),
        "mistakes": [
            {
                "a": c.scored.pair.a,
                "b": c.scored.pair.b,
                "label": c.scored.pair.label,
                "predicted": c.predicted,
                "score": c.scored.score,
                "reason": c.reason,
            }
            for c in report.mistakes
        ],
    }
