from eval.run_eval import read_topics, summarize, to_markdown


def test_read_topics_skips_comments(tmp_path):
    path = tmp_path / "t.txt"
    path.write_text("# comment\nA\n\n  B  \n", encoding="utf-8")
    assert read_topics(path) == ["A", "B"]


def test_summary_and_markdown():
    row = dict(
        topic="A",
        claims_checked=10,
        claims_supported=7,
        claims_rejected=3,
        cited_paragraph_ratio=1.0,
        sources=5,
        fabricated_urls=0,
        unknown_citations=0,
        words=600,
        tokens=20000,
        seconds=90.0,
        cost_usd=0.0,
        passed=True,
    )
    summary = summarize(
        [row, {**row, "topic": "B", "claims_rejected": 1, "claims_supported": 9}],
        [{"topic": "C", "error": "Timeout"}],
    )
    assert summary["claims_checked"] == 20 and summary["claims_rejected_by_fact_checker"] == 4
    assert summary["rejection_rate"] == 0.2 and summary["failed"] == 1
    md = to_markdown(summary, [row], [{"topic": "C", "error": "Timeout"}], "m")
    assert "4 (20%)" in md and "| C | failed: Timeout" in md
