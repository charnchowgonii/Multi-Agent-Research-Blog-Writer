"""Deterministic quality checks on the finished article.

The article must use numbered citations like ``[1]`` or ``[2, 3]`` in the body and
end with a ``## Sources`` section listing each number with its URL.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .models import QualityReport
from .tools import SourceRegistry

SOURCES_HEADING = re.compile(r"^#{1,6}\s*(sources|references)\b", re.IGNORECASE | re.MULTILINE)
CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\](?!\()")
SOURCE_LINE = re.compile(r"^\s*(?:[-*]\s*)?(?:\[(\d+)\]|(\d+)[.)])\s*(.*)$")
URL = re.compile(r"https?://[^\s)\]>\"']+")


def clean_markdown(text: str) -> str:
    """Remove a ```markdown fence that models sometimes wrap around their answer."""
    text = text.strip()
    fenced = re.fullmatch(r"```(?:markdown|md)?\s*\n(.*)\n```", text, re.DOTALL | re.IGNORECASE)
    return fenced.group(1).strip() if fenced else text


def split_article(markdown: str) -> tuple[str, str]:
    """Split the article into (body, sources section)."""
    match = SOURCES_HEADING.search(markdown)
    if not match:
        return markdown, ""
    return markdown[: match.start()], markdown[match.end() :]


def parse_sources(sources_section: str) -> dict[int, str]:
    """Map each source number to its URL."""
    sources: dict[int, str] = {}
    for line in sources_section.splitlines():
        match = SOURCE_LINE.match(line)
        if not match:
            continue
        number = int(match.group(1) or match.group(2))
        url = URL.search(match.group(3))
        if url:
            sources[number] = url.group(0).rstrip(".,;")
    return sources


def body_paragraphs(body: str) -> list[str]:
    """Prose paragraphs, skipping headings, rules and very short lines."""
    paragraphs = []
    for block in re.split(r"\n\s*\n", body):
        block = block.strip()
        if not block or block.startswith("#") or set(block) <= {"-", "*", "_"}:
            continue
        if len(block.split()) < 15:
            continue
        paragraphs.append(block)
    return paragraphs


def cited_numbers(text: str) -> list[int]:
    return [int(n) for group in CITATION.findall(text) for n in group.split(",")]


def check_article(markdown: str, registry: SourceRegistry | None = None) -> QualityReport:
    body, sources_section = split_article(markdown)
    sources = parse_sources(sources_section)
    paragraphs = body_paragraphs(body)
    citations = cited_numbers(body)

    cited_paragraphs = sum(1 for p in paragraphs if CITATION.search(p))
    fabricated = []
    if registry is not None:
        fabricated = sorted({url for url in sources.values() if not registry.contains(url)})

    return QualityReport(
        word_count=len(body.split()),
        paragraph_count=len(paragraphs),
        cited_paragraph_ratio=round(cited_paragraphs / len(paragraphs), 3) if paragraphs else 0.0,
        citation_count=len(citations),
        source_count=len(sources),
        unknown_citation_numbers=sorted({n for n in citations if n not in sources}),
        fabricated_urls=fabricated,
    )


def make_article_guardrail(
    registry: SourceRegistry, min_words: int, min_cited_ratio: float = 0.5
) -> Callable[[Any], tuple[bool, Any]]:
    """Build a CrewAI task guardrail that sends a bad article back to the writer."""

    # No return annotation: CrewAI validates it at runtime and rejects the string
    # form that `from __future__ import annotations` produces.
    def guardrail(output):  # noqa: ANN001, ANN202
        text = clean_markdown(output.raw if hasattr(output, "raw") else str(output))
        report = check_article(text, registry)
        problems = []
        if report.source_count == 0:
            problems.append("Add a '## Sources' section listing each source as '1. [Title](URL)'.")
        if report.unknown_citation_numbers:
            problems.append(
                f"Citations {report.unknown_citation_numbers} have no entry in the Sources list."
            )
        if report.fabricated_urls:
            problems.append(
                "These URLs never appeared in the research or fact-check; cite only "
                f"verified sources: {report.fabricated_urls}"
            )
        if report.cited_paragraph_ratio < min_cited_ratio:
            problems.append("Most paragraphs need at least one [n] citation to a verified claim.")
        if report.word_count < int(min_words * 0.6):
            problems.append(f"The article is too short: aim for about {min_words} words.")
        if problems:
            return False, "Fix the article: " + " ".join(problems)
        return True, text

    return guardrail
