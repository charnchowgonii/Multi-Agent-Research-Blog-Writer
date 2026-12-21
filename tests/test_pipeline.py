import json
import re
from types import SimpleNamespace

import pytest

from blog_writer.crew import build_crew, load_config
from blog_writer.models import CheckedClaim, Claim, FactCheckReport, ResearchBrief, Verdict
from blog_writer.pipeline import run_pipeline, save_result, slugify
from blog_writer.settings import MissingKeyError, Settings

SETTINGS = Settings(
    openrouter_api_key="test", serper_api_key="test", price_input_per_m=1.0, price_output_per_m=2.0
)
PIPELINE_INPUTS = {"topic", "word_count", "tone", "audience", "max_claims", "current_date"}


class FakeCrew:
    """Stands in for a CrewAI crew: calls the callbacks and returns canned output."""

    def __init__(self, article, registry, step_callback, task_callback):
        self.article, self.registry = article, registry
        self.step_callback, self.task_callback = step_callback, task_callback
        self.inputs = None

    def kickoff(self, inputs):
        self.inputs = inputs
        claim = Claim(
            statement="Scribes save time.", source_url="https://example.org/scribes-study"
        )
        self.registry.add("https://example.org/scribes-study")
        self.registry.add("https://regulator.example.gov/ai-guidance")
        self.registry.add("https://news.example.com/monitoring")
        self.registry.count_search()
        self.step_callback(SimpleNamespace(tool="web_search", tool_input='{"query": "ai scribes"}'))
        self.step_callback(SimpleNamespace(text="thinking"))  # not a tool call: ignored
        research = ResearchBrief(topic=inputs["topic"], summary="s", claims=[claim])
        check = FactCheckReport(
            checked_claims=[
                CheckedClaim(
                    statement=claim.statement,
                    source_url=claim.source_url,
                    verdict=Verdict.SUPPORTED,
                ),
                CheckedClaim(
                    statement="Llama-Health exists.",
                    source_url="https://x.org",
                    verdict=Verdict.UNSUPPORTED,
                ),
            ]
        )
        outputs = [
            SimpleNamespace(pydantic=research),
            SimpleNamespace(pydantic=check),
            SimpleNamespace(pydantic=None),
        ]
        for out in outputs:
            self.task_callback(out)
        return SimpleNamespace(
            raw=f"```markdown\n{self.article}\n```",
            tasks_output=outputs,
            token_usage=SimpleNamespace(
                prompt_tokens=1_000_000,
                completion_tokens=500_000,
                total_tokens=1_500_000,
                successful_requests=9,
            ),
        )


@pytest.fixture
def run(good_article):
    crews = []

    def factory(settings, registry, *, min_words, step_callback, task_callback):
        crews.append(FakeCrew(good_article, registry, step_callback, task_callback))
        return crews[-1]

    events = []
    result = run_pipeline(
        "  AI in healthcare ",
        settings=SETTINGS,
        word_count=500,
        on_event=events.append,
        crew_factory=factory,
    )
    return result, events, crews[0]


def test_pipeline_collects_everything(run):
    result, _, crew = run
    assert result.topic == "AI in healthcare"
    assert set(crew.inputs) == PIPELINE_INPUTS
    assert result.article_markdown.startswith("# AI Scribes")  # fence removed
    assert result.quality.passed
    assert len(result.fact_check.supported) == 1 and len(result.fact_check.rejected) == 1
    assert result.usage.total_tokens == 1_500_000 and result.usage.llm_requests == 9
    assert result.usage.search_calls == 1
    assert result.usage.estimated_cost_usd == 2.0


def test_pipeline_emits_progress_in_order(run):
    _, events, _ = run
    assert [(e.kind, e.message) for e in events if e.kind != "tool"] == [
        ("stage_started", "Research"),
        ("stage_done", "Research"),
        ("stage_started", "Fact-check"),
        ("stage_done", "Fact-check"),
        ("stage_started", "Write"),
        ("stage_done", "Write"),
        ("finished", "Done"),
    ]
    tools = [e.message for e in events if e.kind == "tool"]
    assert tools == ['web_search: {"query": "ai scribes"}']


def test_pipeline_requires_keys_and_topic():
    with pytest.raises(MissingKeyError):
        run_pipeline("topic", settings=Settings())
    with pytest.raises(ValueError):
        run_pipeline("   ", settings=SETTINGS)


def test_save_result(run, tmp_path):
    folder = save_result(run[0], tmp_path)
    assert folder.name.endswith("ai-in-healthcare")
    assert (folder / "article.md").read_text(encoding="utf-8").startswith("# AI Scribes")
    assert (
        json.loads((folder / "report.json").read_text(encoding="utf-8"))["quality"]["source_count"]
        == 3
    )


def test_slugify():
    assert slugify("AI in Healthcare: 2027?") == "ai-in-healthcare-2027"
    assert slugify("!!!") == "article"


def test_real_crew_builds_and_yaml_placeholders_are_all_supplied():
    from blog_writer.tools import SourceRegistry

    crew = build_crew(SETTINGS, SourceRegistry())
    assert [a.role for a in crew.agents] == [
        "Senior Research Analyst",
        "Fact-Checker",
        "Technology Writer",
    ]
    assert crew.tasks[0].output_pydantic is ResearchBrief
    assert crew.tasks[1].output_pydantic is FactCheckReport
    assert crew.tasks[2].guardrail is not None
    assert crew.agents[2].tools == []  # the writer cannot search: it may only use verified claims

    text = json.dumps([load_config("agents"), load_config("tasks")])
    placeholders = set(re.findall(r"\{(\w+)\}", text))
    assert placeholders <= PIPELINE_INPUTS


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("OPENROUTER_MODEL", "some/model")
    monkeypatch.setenv("PRICE_INPUT_PER_M", "0.5")
    s = Settings.from_env(model="override/model")
    assert s.model == "override/model" and s.price_input_per_m == 0.5


def test_tracing_off_unless_requested(monkeypatch):
    from blog_writer.tools import SourceRegistry

    monkeypatch.delenv("CREWAI_TRACING_ENABLED", raising=False)
    assert build_crew(SETTINGS, SourceRegistry()).tracing is False
    monkeypatch.setenv("CREWAI_TRACING_ENABLED", "true")
    assert build_crew(SETTINGS, SourceRegistry()).tracing is None
