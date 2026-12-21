"""Typed data passed between agents and returned to callers."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Claim(BaseModel):
    """One factual statement found by the researcher, tied to the page it came from."""

    statement: str = Field(description="A single, specific factual claim.")
    source_url: str = Field(description="URL of the page that states this claim.")
    source_title: str = Field(default="", description="Title of that page.")
    evidence: str = Field(
        default="",
        description="Short quote or snippet from the source that supports the claim.",
    )


class ResearchBrief(BaseModel):
    """Output of the research task."""

    topic: str
    summary: str = Field(description="Two or three sentences on the main trend.")
    claims: list[Claim] = Field(default_factory=list)


class Verdict(str, Enum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNVERIFIABLE = "unverifiable"


class CheckedClaim(BaseModel):
    statement: str
    source_url: str
    source_title: str = ""
    verdict: Verdict
    reason: str = Field(default="", description="Why the verdict was given, in one sentence.")


class FactCheckReport(BaseModel):
    """Output of the fact-checking task."""

    checked_claims: list[CheckedClaim] = Field(default_factory=list)

    @property
    def supported(self) -> list[CheckedClaim]:
        return [c for c in self.checked_claims if c.verdict == Verdict.SUPPORTED]

    @property
    def rejected(self) -> list[CheckedClaim]:
        return [c for c in self.checked_claims if c.verdict != Verdict.SUPPORTED]


class QualityReport(BaseModel):
    """Deterministic checks on the final article (computed in Python, not by an LLM)."""

    word_count: int
    paragraph_count: int
    cited_paragraph_ratio: float = Field(description="Share of body paragraphs with a citation.")
    citation_count: int
    source_count: int
    unknown_citation_numbers: list[int] = Field(
        default_factory=list, description="[n] markers with no matching source entry."
    )
    fabricated_urls: list[str] = Field(
        default_factory=list, description="Cited URLs that no search or page fetch returned."
    )

    @property
    def passed(self) -> bool:
        return not self.unknown_citation_numbers and not self.fabricated_urls


class RunUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    llm_requests: int = 0
    search_calls: int = 0
    pages_fetched: int = 0
    seconds: float = 0.0
    estimated_cost_usd: float = 0.0


class RunResult(BaseModel):
    """Everything one pipeline run produced."""

    topic: str
    model: str
    article_markdown: str
    research: ResearchBrief | None = None
    fact_check: FactCheckReport | None = None
    quality: QualityReport
    usage: RunUsage
