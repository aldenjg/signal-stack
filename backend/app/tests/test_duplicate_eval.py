"""Tests for the duplicate-detection eval (no AI API calls, no database)."""

import json
from pathlib import Path

import pytest

from app.evals.duplicate_eval import (
    Dataset,
    JsonCache,
    EvalIncident,
    HashingEmbedder,
    LabeledPair,
    ScoredPair,
    best_by_f1,
    binary_metrics,
    confusion_matrix,
    cosine_similarity,
    check_report_to_dict,
    duplicate_recall_at_k,
    embed_dataset,
    evaluate,
    evaluate_check,
    format_check_report,
    format_report,
    load_dataset,
    predict_label,
    report_to_dict,
    run_duplicate_check,
    sweep_thresholds,
)
from app.services.similarity_service import classify_similarity

SHIPPED_DATASET = Path(__file__).resolve().parents[2] / "evals" / "duplicate_pairs.json"


def _incident(key: str, title: str = "Something broke") -> dict:
    return {
        "key": key,
        "title": title,
        "service_name": "svc",
        "environment": "production",
    }


def _write(tmp_path: Path, incidents: list[dict], pairs: list[dict]) -> Path:
    path = tmp_path / "data.json"
    path.write_text(json.dumps({"incidents": incidents, "pairs": pairs}))
    return path


def _scored(label: str, score: float) -> ScoredPair:
    return ScoredPair(LabeledPair("x", "y", label), score)


# --- dataset loading -------------------------------------------------------


def test_shipped_dataset_is_valid_and_covers_every_label() -> None:
    dataset = load_dataset(SHIPPED_DATASET)
    labels = {p.label for p in dataset.pairs}
    assert labels == {"duplicate", "related", "unrelated"}
    # Every incident must build the same combined_text the app embeds.
    for incident in dataset.incidents.values():
        assert incident.combined_text().startswith("Title: ")


def test_load_rejects_unknown_incident(tmp_path: Path) -> None:
    path = _write(tmp_path, [_incident("a")], [{"a": "a", "b": "zzz", "label": "duplicate"}])
    with pytest.raises(ValueError, match="unknown incident"):
        load_dataset(path)


def test_load_rejects_invalid_label(tmp_path: Path) -> None:
    path = _write(
        tmp_path, [_incident("a"), _incident("b")], [{"a": "a", "b": "b", "label": "same"}]
    )
    with pytest.raises(ValueError, match="Invalid label"):
        load_dataset(path)


def test_load_rejects_self_pair(tmp_path: Path) -> None:
    path = _write(tmp_path, [_incident("a")], [{"a": "a", "b": "a", "label": "duplicate"}])
    with pytest.raises(ValueError, match="itself"):
        load_dataset(path)


def test_load_rejects_pair_labeled_twice_in_either_order(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [_incident("a"), _incident("b")],
        [
            {"a": "a", "b": "b", "label": "duplicate"},
            {"a": "b", "b": "a", "label": "related"},
        ],
    )
    with pytest.raises(ValueError, match="labeled twice"):
        load_dataset(path)


# --- scoring ---------------------------------------------------------------


def test_cosine_similarity() -> None:
    assert cosine_similarity([1.0, 0.0], [2.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == 0.0


@pytest.mark.parametrize("score", [0.5, 0.79, 0.80, 0.85, 0.89, 0.90, 0.99])
def test_default_thresholds_match_app_classification(score: float) -> None:
    from app.evals.duplicate_eval import CLASSIFICATION_FOR_LABEL

    assert CLASSIFICATION_FOR_LABEL[predict_label(score)] == classify_similarity(score)


def test_binary_metrics_counts_and_rates() -> None:
    scored = [
        _scored("duplicate", 0.95),  # tp
        _scored("duplicate", 0.70),  # fn
        _scored("unrelated", 0.92),  # fp
        _scored("unrelated", 0.30),  # tn
    ]
    m = binary_metrics(scored, 0.90, {"duplicate"})
    assert (m.tp, m.fp, m.fn, m.tn) == (1, 1, 1, 1)
    assert m.precision == 0.5
    assert m.recall == 0.5
    assert m.f1 == 0.5


def test_binary_metrics_with_nothing_flagged_is_zero_not_error() -> None:
    m = binary_metrics([_scored("duplicate", 0.1)], 0.9, {"duplicate"})
    assert (m.precision, m.recall, m.f1) == (0.0, 0.0, 0.0)


def test_sweep_finds_separating_threshold_and_prefers_higher_on_ties() -> None:
    scored = [
        _scored("duplicate", 0.93),
        _scored("duplicate", 0.88),
        _scored("unrelated", 0.75),
    ]
    best = best_by_f1(sweep_thresholds(scored, {"duplicate"}, [0.70, 0.80, 0.85, 0.90]))
    # 0.80 and 0.85 both separate perfectly; the higher one wins.
    assert best.threshold == 0.85
    assert best.f1 == 1.0


def test_confusion_matrix_rows_are_actual_labels() -> None:
    scored = [
        _scored("duplicate", 0.95),
        _scored("duplicate", 0.85),
        _scored("related", 0.50),
        _scored("unrelated", 0.91),
    ]
    matrix = confusion_matrix(scored, 0.90, 0.80)
    assert matrix["duplicate"] == {"duplicate": 1, "related": 1, "unrelated": 0}
    assert matrix["related"]["unrelated"] == 1
    assert matrix["unrelated"]["duplicate"] == 1


def test_duplicate_recall_at_k() -> None:
    incidents = {k: EvalIncident(k, "t", "svc", "production") for k in "abcd"}
    dataset = Dataset(incidents, [LabeledPair("a", "b", "duplicate")])
    vectors = {
        "a": [1.0, 0.0, 0.0],
        "b": [0.0, 1.0, 0.0],  # far from a
        "c": [0.9, 0.1, 0.0],  # nearest to a
        "d": [0.1, 0.9, 0.0],  # nearest to b
    }
    # From a: ranking c, d, b -> b missed at k=1. From b: d, c, a -> a missed.
    assert duplicate_recall_at_k(dataset, vectors, k=1) == 0.0
    assert duplicate_recall_at_k(dataset, vectors, k=3) == 1.0


# --- embedding + cache -----------------------------------------------------


class CountingEmbedder:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, text: str) -> list[float]:
        self.calls += 1
        return [float(len(text)), 1.0]


def test_embed_dataset_uses_cache_on_second_run(tmp_path: Path) -> None:
    dataset = load_dataset(SHIPPED_DATASET)
    cache_path = tmp_path / "cache.json"

    first = CountingEmbedder()
    vectors_1 = embed_dataset(dataset, first, "m", JsonCache(cache_path))
    assert first.calls == len(dataset.incidents)

    second = CountingEmbedder()
    vectors_2 = embed_dataset(dataset, second, "m", JsonCache(cache_path))
    assert second.calls == 0
    assert vectors_1 == vectors_2


def test_cache_is_keyed_by_model(tmp_path: Path) -> None:
    cache = JsonCache(tmp_path / "c.json")
    cache.put("model-a", "text", value=[1.0])
    assert cache.get("model-a", "text") == [1.0]
    assert cache.get("model-b", "text") is None


def test_hashing_embedder_is_deterministic_and_lexical() -> None:
    embed = HashingEmbedder(dimension=256)
    assert embed("redis timeout") == embed("redis timeout")
    same = cosine_similarity(embed("redis timeout error"), embed("redis timeout"))
    different = cosine_similarity(embed("redis timeout error"), embed("blank page"))
    assert same > different


def test_mistakes_are_ordered_by_distance_from_correct_band() -> None:
    incidents = {k: EvalIncident(k, "t", "svc", "production") for k in "abcdef"}
    dataset = Dataset(
        incidents,
        [
            LabeledPair("a", "b", "unrelated"),  # scores 0.82 -> 0.02 past 0.80
            LabeledPair("c", "d", "duplicate"),  # scores 0.00 -> 0.90 short
            LabeledPair("e", "f", "duplicate"),  # scores 1.00 -> correct
        ],
    )
    vectors = {
        "a": [1.0, 0.0],
        "b": [0.82, (1 - 0.82**2) ** 0.5],
        "c": [1.0, 0.0],
        "d": [0.0, 1.0],
        "e": [1.0, 0.0],
        "f": [1.0, 0.0],
    }
    report = evaluate(
        dataset, vectors, "m", k=1, duplicate_threshold=0.90, related_threshold=0.80
    )
    assert [(m[0].pair.a, m[1]) for m in report.mistakes] == [
        ("c", "unrelated"),
        ("a", "related"),
    ]


# --- end to end ------------------------------------------------------------


def test_evaluate_end_to_end_offline() -> None:
    dataset = load_dataset(SHIPPED_DATASET)
    embedder = HashingEmbedder()
    vectors = embed_dataset(dataset, embedder, embedder.model_name)

    report = evaluate(dataset, vectors, embedder.model_name, k=5)

    assert report.pair_count == len(dataset.pairs)
    assert sum(sum(row.values()) for row in report.confusion.values()) == len(dataset.pairs)
    assert 0.0 <= report.recall_at_k <= 1.0
    text = format_report(report)
    assert "Confusion matrix" in text
    assert "recall@5" in text
    # The JSON summary must be serializable for saving runs.
    json.dumps(report_to_dict(report))


# --- model duplicate check pipeline ---------------------------------------


def _two_pair_dataset() -> tuple[Dataset, dict[str, list[float]]]:
    incidents = {k: EvalIncident(k, "t", "svc", "production") for k in "abcd"}
    dataset = Dataset(
        incidents,
        [
            LabeledPair("a", "b", "duplicate"),  # score 1.0 -> sent to model
            LabeledPair("c", "d", "related"),  # score 0.0 -> below threshold
        ],
    )
    vectors = {"a": [1.0, 0.0], "b": [1.0, 0.0], "c": [1.0, 0.0], "d": [0.0, 1.0]}
    return dataset, vectors


def test_run_duplicate_check_only_sends_candidates_to_model() -> None:
    dataset, vectors = _two_pair_dataset()
    calls = []

    def check(a: EvalIncident, b: EvalIncident) -> dict:
        calls.append((a.key, b.key))
        return {"verdict": "duplicate", "reason": "same"}

    checked = run_duplicate_check(dataset, vectors, check, candidate_threshold=0.5)

    assert calls == [("a", "b")]
    assert [(c.predicted, c.reason) for c in checked] == [
        ("duplicate", "same"),
        ("unrelated", None),
    ]


def test_evaluate_check_metrics_and_report() -> None:
    dataset, vectors = _two_pair_dataset()
    checked = run_duplicate_check(
        dataset, vectors, lambda a, b: {"verdict": "duplicate", "reason": "r"}, 0.5
    )

    report = evaluate_check(checked, "m", 0.5)

    assert report.checked_count == 1
    assert report.confusion["duplicate"]["duplicate"] == 1
    assert report.confusion["related"]["unrelated"] == 1
    assert (report.duplicate_metrics.precision, report.duplicate_metrics.recall) == (1.0, 1.0)
    # The related pair was missed by the candidate threshold.
    assert report.flagged_metrics.recall == 0.5
    text = format_check_report(report)
    assert "not sent to the model" in text
    json.dumps(check_report_to_dict(report))
