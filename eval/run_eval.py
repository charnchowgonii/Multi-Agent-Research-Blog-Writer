"""Run the pipeline on several topics and report how well it grounds its claims.

    python eval/run_eval.py                 # topics from eval/topics.txt
    python eval/run_eval.py --limit 2       # quick check on the first two

Writes every article plus summary.md and summary.json to eval/results/<timestamp>/.
Needs OPENROUTER_API_KEY and SERPER_API_KEY.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from blog_writer.models import RunResult  # noqa: E402
from blog_writer.pipeline import run_pipeline, save_result  # noqa: E402
from blog_writer.settings import Settings  # noqa: E402


def read_topics(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def row_for(result: RunResult) -> dict:
    checked = result.fact_check.checked_claims if result.fact_check else []
    supported = sum(1 for c in checked if c.verdict == "supported")
    q, u = result.quality, result.usage
    return {
        "topic": result.topic,
        "claims_checked": len(checked),
        "claims_supported": supported,
        "claims_rejected": len(checked) - supported,
        "cited_paragraph_ratio": q.cited_paragraph_ratio,
        "sources": q.source_count,
        "fabricated_urls": len(q.fabricated_urls),
        "unknown_citations": len(q.unknown_citation_numbers),
        "words": q.word_count,
        "tokens": u.total_tokens,
        "seconds": u.seconds,
        "cost_usd": u.estimated_cost_usd,
        "passed": q.passed,
    }


def summarize(rows: list[dict], failures: list[dict]) -> dict:
    ok = rows
    total_checked = sum(r["claims_checked"] for r in ok)
    total_rejected = sum(r["claims_rejected"] for r in ok)
    mean = lambda key: round(statistics.mean(r[key] for r in ok), 3) if ok else 0.0  # noqa: E731
    return {
        "runs": len(rows) + len(failures),
        "completed": len(ok),
        "failed": len(failures),
        "claims_checked": total_checked,
        "claims_rejected_by_fact_checker": total_rejected,
        "rejection_rate": round(total_rejected / total_checked, 3) if total_checked else 0.0,
        "articles_passing_citation_checks": sum(r["passed"] for r in ok),
        "fabricated_urls_total": sum(r["fabricated_urls"] for r in ok),
        "mean_cited_paragraph_ratio": mean("cited_paragraph_ratio"),
        "mean_sources": mean("sources"),
        "mean_tokens": mean("tokens"),
        "mean_seconds": mean("seconds"),
        "mean_cost_usd": mean("cost_usd"),
    }


def to_markdown(summary: dict, rows: list[dict], failures: list[dict], model: str) -> str:
    lines = [
        f"# Evaluation results ({datetime.now():%Y-%m-%d})",
        "",
        f"Model: `{model}`. Runs: {summary['completed']} completed, {summary['failed']} failed.",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Claims checked | {summary['claims_checked']} |",
        f"| Claims rejected by the fact-checker (kept out of articles) | "
        f"{summary['claims_rejected_by_fact_checker']} ({summary['rejection_rate']:.0%}) |",
        f"| Articles passing all citation checks | "
        f"{summary['articles_passing_citation_checks']}/{summary['completed']} |",
        f"| Fabricated source URLs in final articles | {summary['fabricated_urls_total']} |",
        f"| Mean share of paragraphs with a citation | "
        f"{summary['mean_cited_paragraph_ratio']:.0%} |",
        f"| Mean sources per article | {summary['mean_sources']} |",
        f"| Mean tokens / time / cost per article | {summary['mean_tokens']:,.0f} / "
        f"{summary['mean_seconds']:.0f} s / ${summary['mean_cost_usd']:.4f} |",
        "",
        "| Topic | Supported / checked | Cited paragraphs | Sources | Fabricated URLs | Tokens | "
        "Time |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['topic']} | {r['claims_supported']}/{r['claims_checked']} | "
            f"{r['cited_paragraph_ratio']:.0%} | {r['sources']} | {r['fabricated_urls']} | "
            f"{r['tokens']:,} | {r['seconds']:.0f} s |"
        )
    for f in failures:
        lines.append(f"| {f['topic']} | failed: {f['error'][:80]} | | | | | |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--topics", type=Path, default=ROOT / "eval" / "topics.txt")
    parser.add_argument("--limit", type=int, help="Only run the first N topics.")
    parser.add_argument("--words", type=int, default=600)
    parser.add_argument("--model", help="OpenRouter model id.")
    args = parser.parse_args()

    settings = Settings.from_env(model=args.model)
    settings.require_keys()
    topics = read_topics(args.topics)[: args.limit]
    out_dir = ROOT / "eval" / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")

    rows, failures = [], []
    for i, topic in enumerate(topics, start=1):
        print(f"[{i}/{len(topics)}] {topic}", file=sys.stderr, flush=True)
        try:
            result = run_pipeline(topic, settings=settings, word_count=args.words)
        except Exception as exc:  # keep going: one bad run should not stop the evaluation
            traceback.print_exc()
            failures.append({"topic": topic, "error": f"{type(exc).__name__}: {exc}"})
            continue
        save_result(result, out_dir / "articles")
        rows.append(row_for(result))
        print(f"    {rows[-1]}", file=sys.stderr, flush=True)

    summary = summarize(rows, failures)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(
        json.dumps(
            {"model": settings.model, "summary": summary, "runs": rows, "failures": failures},
            indent=2,
        ),
        encoding="utf-8",
    )
    report = to_markdown(summary, rows, failures, settings.model)
    (out_dir / "summary.md").write_text(report, encoding="utf-8")
    print(report)
    print(f"Saved to {out_dir}", file=sys.stderr)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
