"""Run the duplicate-detection eval against a labeled dataset.

Embeds every incident in the dataset with the configured embedding model,
scores each labeled pair, and prints precision/recall, a confusion matrix, a
threshold sweep, recall@k and the worst mistakes. With --check it also runs
the app's full pipeline: candidates above the threshold go to the model
duplicate check, which decides duplicate / related / unrelated.

    cd backend
    python scripts/run_duplicate_eval.py              # real embeddings (needs OPENAI_API_KEY)
    python scripts/run_duplicate_eval.py --check      # + model duplicate check
    python scripts/run_duplicate_eval.py --offline    # word-overlap baseline, no API calls
    python scripts/run_duplicate_eval.py --check --json evals/results/latest.json

Embeddings and model checks are cached in evals/.cache/, so re-runs only pay
for new or edited incidents or prompts. No database is needed. Not used by the
app or by tests.
"""

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
# Make the `app` package importable when run as `python scripts/...`.
sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings  # noqa: E402
from app.evals.duplicate_eval import (  # noqa: E402
    EvalIncident,
    HashingEmbedder,
    JsonCache,
    check_report_to_dict,
    embed_dataset,
    evaluate,
    evaluate_check,
    format_check_report,
    format_report,
    load_dataset,
    report_to_dict,
    run_duplicate_check,
)
from app.services.ai_service import AIService  # noqa: E402
from app.services.similarity_service import POSSIBLY_RELATED_THRESHOLD  # noqa: E402

DEFAULT_DATASET = BACKEND_DIR / "evals" / "duplicate_pairs.json"
CACHE_DIR = BACKEND_DIR / "evals" / ".cache"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use a word-overlap embedder instead of the real API.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Also run the model duplicate check on candidates (real API).",
    )
    parser.add_argument(
        "--candidate-threshold",
        type=float,
        default=POSSIBLY_RELATED_THRESHOLD,
        help="Score at or above which a pair is sent to the model check.",
    )
    parser.add_argument("--k", type=int, default=5, help="k for recall@k.")
    parser.add_argument(
        "--no-cache", action="store_true", help="Ignore cached API results."
    )
    parser.add_argument(
        "--json", type=Path, help="Also write the results as JSON to this path."
    )
    return parser.parse_args()


def _cache(args: argparse.Namespace, name: str) -> JsonCache | None:
    return None if args.no_cache else JsonCache(CACHE_DIR / f"{name}.json")


def _cached_check(service: AIService, cache: JsonCache | None):
    """Wrap AIService.check_duplicate with a cache keyed by model + prompt."""
    model = service.duplicate_check_model

    def check(a: EvalIncident, b: EvalIncident) -> dict:
        prompt = json.dumps(AIService.build_duplicate_check_messages(a, b))
        if cache and (hit := cache.get(model, prompt)) is not None:
            return hit
        result = service.check_duplicate(a, b)
        if cache:
            cache.put(model, prompt, value=result)
        return result

    return check


def main() -> int:
    args = parse_args()
    if args.offline and args.check:
        print("--check needs the real API; drop --offline.", file=sys.stderr)
        return 1
    dataset = load_dataset(args.dataset)

    service = None
    if args.offline:
        embedder = HashingEmbedder()
        embed, model_name, cache = embedder, embedder.model_name, None
    else:
        # Read .env from the repo root (where docker compose reads it) and from
        # backend/, so the script works from either place.
        settings = Settings(_env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"))
        if not settings.openai_api_key and not os.environ.get("OPENAI_API_KEY"):
            print(
                "OPENAI_API_KEY is not set. Add it to .env, or use --offline.",
                file=sys.stderr,
            )
            return 1
        service = AIService(settings=settings)
        embed, model_name = service.generate_embedding, service.embedding_model
        cache = _cache(args, model_name)

    vectors = embed_dataset(dataset, embed, model_name, cache)
    report = evaluate(dataset, vectors, model_name, k=args.k)
    print(format_report(report))
    results = report_to_dict(report)

    if args.check and service is not None:
        check_cache = _cache(args, f"check-{service.duplicate_check_model}")
        try:
            checked = run_duplicate_check(
                dataset,
                vectors,
                _cached_check(service, check_cache),
                args.candidate_threshold,
            )
        finally:
            if check_cache:
                check_cache.save()
        check_report = evaluate_check(
            checked, service.duplicate_check_model, args.candidate_threshold
        )
        print("\n" + "=" * 78 + "\n")
        print(format_check_report(check_report))
        results["duplicate_check"] = check_report_to_dict(check_report)

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"\nWrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
