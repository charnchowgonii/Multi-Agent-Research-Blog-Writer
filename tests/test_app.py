"""Headless UI tests for app.py with Streamlit's AppTest (no browser, no API calls)."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from blog_writer import pipeline
from blog_writer.models import (
    CheckedClaim,
    FactCheckReport,
    QualityReport,
    ResearchBrief,
    RunResult,
    RunUsage,
    Verdict,
)

APP = str(Path(__file__).parent.parent / "app.py")


@pytest.fixture(autouse=True)
def no_env_keys(monkeypatch):
    monkeypatch.setattr("blog_writer.settings.load_dotenv", lambda *a, **k: None)
    for name in ("OPENROUTER_API_KEY", "SERPER_API_KEY", "OPENROUTER_MODEL"):
        monkeypatch.delenv(name, raising=False)


def fake_result(topic):
    return RunResult(
        topic=topic,
        model="test/model",
        article_markdown="# Title\n\nBody [1].\n\n## Sources\n\n1. [S](https://s.org)",
        research=ResearchBrief(topic=topic, summary="Summary.", claims=[]),
        fact_check=FactCheckReport(
            checked_claims=[
                CheckedClaim(
                    statement="True claim", source_url="https://s.org", verdict=Verdict.SUPPORTED
                ),
                CheckedClaim(
                    statement="Made-up claim",
                    source_url="https://x.org",
                    verdict=Verdict.UNSUPPORTED,
                    reason="Page does not say this.",
                ),
            ]
        ),
        quality=QualityReport(
            word_count=300,
            paragraph_count=1,
            cited_paragraph_ratio=1.0,
            citation_count=1,
            source_count=1,
        ),
        usage=RunUsage(total_tokens=1234, seconds=42),
    )


def test_app_loads_without_keys():
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert at.title[0].value.endswith("Fact-checked blog writer")


def test_submit_without_keys_shows_error():
    at = AppTest.from_file(APP, default_timeout=30).run()
    next(t for t in at.text_input if t.label == "Topic").set_value("AI in healthcare")
    at.button[0].click().run()
    assert not at.exception
    assert "OPENROUTER_API_KEY" in at.error[0].value


def test_full_run_with_fake_pipeline(monkeypatch):
    calls = {}

    def fake_run(topic, *, settings, on_event, **kwargs):
        calls.update(topic=topic, settings=settings, **kwargs)
        for stage in pipeline.STAGES:
            on_event(pipeline.ProgressEvent("stage_started", stage))
            on_event(pipeline.ProgressEvent("tool", "web_search: query"))
            on_event(pipeline.ProgressEvent("stage_done", stage))
        return fake_result(topic)

    monkeypatch.setattr(pipeline, "run_pipeline", fake_run)
    at = AppTest.from_file(APP, default_timeout=30).run()
    by_label = {t.label: t for t in at.text_input}
    by_label["OpenRouter API key"].set_value("k1")
    by_label["Serper API key"].set_value("k2")
    by_label["Topic"].set_value("AI in healthcare")
    at.button[0].click().run()

    assert not at.exception
    assert calls["topic"] == "AI in healthcare"
    assert calls["settings"].openrouter_api_key == "k1"
    assert calls["word_count"] == 600
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Claims verified"] == "1/2"
    assert metrics["Fabricated URLs"] == "0"
    assert len(at.tabs) == 4
