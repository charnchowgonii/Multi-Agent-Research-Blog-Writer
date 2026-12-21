"""Run the whole research -> fact-check -> write pipeline and collect the results."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .crew import build_crew
from .models import FactCheckReport, ResearchBrief, RunResult, RunUsage
from .quality import check_article, clean_markdown
from .settings import Settings
from .tools import SourceRegistry

STAGES = ("Research", "Fact-check", "Write")


@dataclass
class ProgressEvent:
    """Something that happened during a run, for showing progress in a UI."""

    kind: str  # "stage_started" | "stage_done" | "tool" | "finished" | "error"
    message: str
    data: dict[str, Any] = field(default_factory=dict)


EventHandler = Callable[[ProgressEvent], None]


def _describe_step(step: Any) -> str | None:
    tool = getattr(step, "tool", None)
    if not tool:
        return None
    tool_input = str(getattr(step, "tool_input", "")).replace("\n", " ")
    return f"{tool}: {tool_input[:120]}"


def _pydantic(task_output: Any, model: type) -> Any:
    value = getattr(task_output, "pydantic", None)
    return value if isinstance(value, model) else None


def run_pipeline(
    topic: str,
    *,
    settings: Settings | None = None,
    word_count: int = 600,
    tone: str = "informative and engaging",
    audience: str = "a general tech-savvy audience",
    max_claims: int = 10,
    on_event: EventHandler | None = None,
    crew_factory: Callable[..., Any] = build_crew,
) -> RunResult:
    topic = topic.strip()
    if not topic:
        raise ValueError("Topic must not be empty.")
    settings = settings or Settings.from_env()
    settings.require_keys()
    emit = on_event or (lambda event: None)
    registry = SourceRegistry()
    stage = {"index": 0}

    def on_step(step: Any) -> None:
        description = _describe_step(step)
        if description:
            emit(ProgressEvent("tool", description))

    def on_task_done(_output: Any) -> None:
        emit(ProgressEvent("stage_done", STAGES[stage["index"]]))
        stage["index"] += 1
        if stage["index"] < len(STAGES):
            emit(ProgressEvent("stage_started", STAGES[stage["index"]]))

    crew = crew_factory(
        settings,
        registry,
        min_words=word_count,
        step_callback=on_step,
        task_callback=on_task_done,
    )

    emit(ProgressEvent("stage_started", STAGES[0]))
    started = time.perf_counter()
    output = crew.kickoff(
        inputs={
            "topic": topic,
            "word_count": word_count,
            "tone": tone,
            "audience": audience,
            "max_claims": max_claims,
            "current_date": date.today().isoformat(),
        }
    )
    seconds = round(time.perf_counter() - started, 1)

    tasks_output = list(getattr(output, "tasks_output", []) or [])
    research = _pydantic(tasks_output[0], ResearchBrief) if len(tasks_output) > 0 else None
    fact_check = _pydantic(tasks_output[1], FactCheckReport) if len(tasks_output) > 1 else None
    article = clean_markdown(str(output.raw))

    metrics = getattr(output, "token_usage", None)
    prompt_tokens = getattr(metrics, "prompt_tokens", 0) or 0
    completion_tokens = getattr(metrics, "completion_tokens", 0) or 0
    usage = RunUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=getattr(metrics, "total_tokens", 0) or 0,
        llm_requests=getattr(metrics, "successful_requests", 0) or 0,
        search_calls=registry.search_calls,
        pages_fetched=registry.pages_fetched,
        seconds=seconds,
        estimated_cost_usd=settings.estimate_cost(prompt_tokens, completion_tokens),
    )

    result = RunResult(
        topic=topic,
        model=settings.model,
        article_markdown=article,
        research=research,
        fact_check=fact_check,
        quality=check_article(article, registry),
        usage=usage,
    )
    emit(ProgressEvent("finished", "Done", {"seconds": seconds}))
    return result


def slugify(text: str, max_length: int = 50) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:max_length].rstrip("-") or "article"


def save_result(result: RunResult, out_dir: str | Path = "outputs") -> Path:
    """Write article.md and report.json into a new folder; return that folder."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = Path(out_dir) / f"{stamp}-{slugify(result.topic)}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "article.md").write_text(result.article_markdown, encoding="utf-8")
    (folder / "report.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return folder
