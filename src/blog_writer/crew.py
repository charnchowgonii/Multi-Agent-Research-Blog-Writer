"""Build the three-agent crew from the YAML configs."""

from __future__ import annotations

import os
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from crewai import LLM, Agent, Crew, Process, Task

from .models import FactCheckReport, ResearchBrief
from .quality import make_article_guardrail
from .settings import Settings
from .tools import FetchPageTool, SourceRegistry, WebSearchTool

CONFIG_DIR = Path(__file__).parent / "config"


@cache
def load_config(name: str) -> dict[str, dict[str, Any]]:
    with open(CONFIG_DIR / f"{name}.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_llm(settings: Settings) -> LLM:
    return LLM(
        model=settings.model,
        base_url=settings.base_url,
        api_key=settings.openrouter_api_key,
        custom_openai=True,
        temperature=settings.temperature,
    )


def build_crew(
    settings: Settings,
    registry: SourceRegistry,
    *,
    min_words: int = 600,
    llm: Any = None,
    step_callback: Callable[[Any], None] | None = None,
    task_callback: Callable[[Any], None] | None = None,
) -> Crew:
    agents_cfg, tasks_cfg = load_config("agents"), load_config("tasks")
    llm = llm or build_llm(settings)

    search = WebSearchTool(api_key=settings.serper_api_key, registry=registry)
    fetch = FetchPageTool(registry=registry)

    researcher = Agent(
        **agents_cfg["researcher"],
        tools=[search, fetch],
        llm=llm,
        max_iter=15,
        allow_delegation=False,
        verbose=False,
    )
    fact_checker = Agent(
        **agents_cfg["fact_checker"],
        tools=[fetch],
        llm=llm,
        max_iter=20,
        allow_delegation=False,
        verbose=False,
    )
    writer = Agent(
        **agents_cfg["writer"],
        tools=[],
        llm=llm,
        max_iter=5,
        allow_delegation=False,
        verbose=False,
    )

    research_task = Task(
        **tasks_cfg["research_task"],
        agent=researcher,
        output_pydantic=ResearchBrief,
    )
    fact_check_task = Task(
        **tasks_cfg["fact_check_task"],
        agent=fact_checker,
        context=[research_task],
        output_pydantic=FactCheckReport,
    )
    write_task = Task(
        **tasks_cfg["write_task"],
        agent=writer,
        context=[research_task, fact_check_task],
        guardrail=make_article_guardrail(registry, min_words=min_words),
        guardrail_max_retries=2,
    )

    return Crew(
        agents=[researcher, fact_checker, writer],
        tasks=[research_task, fact_check_task, write_task],
        process=Process.sequential,
        step_callback=step_callback,
        task_callback=task_callback,
        verbose=False,
        # Off unless CREWAI_TRACING_ENABLED=true: otherwise CrewAI asks "View trace?"
        # on the console after each run, which blocks the web app for 20 seconds.
        tracing=_tracing_requested(),
    )


def _tracing_requested() -> bool | None:
    """None lets CrewAI follow CREWAI_TRACING_ENABLED when it is set to true."""
    return None if os.getenv("CREWAI_TRACING_ENABLED", "").lower() in ("true", "1") else False
