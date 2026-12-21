"""Command-line interface: blog-writer "AI in healthcare" --words 800"""

from __future__ import annotations

import argparse
import sys

from .pipeline import ProgressEvent, run_pipeline, save_result
from .settings import MissingKeyError, Settings


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="blog-writer",
        description=(
            "Research a topic on the web, fact-check the findings and write a cited article."
        ),
    )
    parser.add_argument("topic", help='Topic to write about, e.g. "AI in healthcare".')
    parser.add_argument("--words", type=int, default=600, help="Target length (default 600).")
    parser.add_argument("--tone", default="informative and engaging", help="Writing tone.")
    parser.add_argument(
        "--audience", default="a general tech-savvy audience", help="Who the article is for."
    )
    parser.add_argument(
        "--max-claims", type=int, default=10, help="Claims to research (default 10)."
    )
    parser.add_argument("--model", help="OpenRouter model id (overrides OPENROUTER_MODEL).")
    parser.add_argument("--out", default="outputs", help="Folder for results (default outputs/).")
    parser.add_argument("--quiet", action="store_true", help="Do not print progress.")
    args = parser.parse_args(argv)
    if args.words < 150 or args.words > 3000:
        parser.error("--words must be between 150 and 3000")
    if args.max_claims < 3 or args.max_claims > 25:
        parser.error("--max-claims must be between 3 and 25")
    return args


def print_event(event: ProgressEvent) -> None:
    prefix = {"stage_started": ">>", "stage_done": "OK", "tool": "  -", "finished": "=="}
    print(f"{prefix.get(event.kind, '-')} {event.message}", file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    settings = Settings.from_env(model=args.model)
    try:
        result = run_pipeline(
            args.topic,
            settings=settings,
            word_count=args.words,
            tone=args.tone,
            audience=args.audience,
            max_claims=args.max_claims,
            on_event=None if args.quiet else print_event,
        )
    except MissingKeyError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    folder = save_result(result, args.out)
    q, u = result.quality, result.usage
    checked = result.fact_check.checked_claims if result.fact_check else []
    supported = sum(1 for c in checked if c.verdict == "supported")

    print(result.article_markdown)
    print(
        f"\nSaved to {folder}\n"
        f"Claims supported: {supported}/{len(checked)} | "
        f"cited paragraphs: {q.cited_paragraph_ratio:.0%} | sources: {q.source_count} | "
        f"fabricated URLs: {len(q.fabricated_urls)}\n"
        f"Tokens: {u.total_tokens:,} | searches: {u.search_calls} | "
        f"pages read: {u.pages_fetched} | "
        f"time: {u.seconds}s | est. cost: ${u.estimated_cost_usd:.4f}",
        file=sys.stderr,
    )
    return 0 if q.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
