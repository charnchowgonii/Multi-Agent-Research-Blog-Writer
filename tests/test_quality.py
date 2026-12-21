from types import SimpleNamespace

from blog_writer.quality import (
    check_article,
    cited_numbers,
    clean_markdown,
    make_article_guardrail,
    parse_sources,
    split_article,
)


def test_good_article_passes(good_article, registry):
    report = check_article(good_article, registry)
    assert report.passed
    assert report.paragraph_count == 3
    assert report.cited_paragraph_ratio == 1.0
    assert report.citation_count == 4
    assert report.source_count == 3
    assert report.fabricated_urls == []


def test_detects_fabricated_url(good_article, registry):
    article = good_article.replace(
        "https://news.example.com/monitoring", "https://made-up.example.net/llama-health"
    )
    report = check_article(article, registry)
    assert not report.passed
    assert report.fabricated_urls == ["https://made-up.example.net/llama-health"]


def test_detects_citation_without_source(good_article, registry):
    article = good_article.replace("[2, 3]", "[2, 7]")
    report = check_article(article, registry)
    assert report.unknown_citation_numbers == [7]
    assert not report.passed


def test_uncited_paragraphs_lower_ratio(good_article, registry):
    article = good_article.replace(" [1].", ".", 1)
    assert check_article(article, registry).cited_paragraph_ratio == round(2 / 3, 3)


def test_markdown_links_are_not_citations():
    assert cited_numbers("See [1](https://x.org) and [2].") == [2]


def test_parse_sources_formats():
    section = """
1. [Title](https://a.org/x)
[2] Plain title - https://b.org/y.
- 3) https://c.org/z
not a source line
"""
    assert parse_sources(section) == {
        1: "https://a.org/x",
        2: "https://b.org/y",
        3: "https://c.org/z",
    }


def test_split_without_sources_heading():
    body, sources = split_article("# Title\n\nText [1].")
    assert sources == "" and "Text" in body


def test_clean_markdown_removes_fence():
    assert clean_markdown("```markdown\n# Hi\n\nText\n```") == "# Hi\n\nText"
    assert clean_markdown("# Plain") == "# Plain"


def test_guardrail_accepts_good_article(good_article, registry):
    ok, value = make_article_guardrail(registry, min_words=80)(SimpleNamespace(raw=good_article))
    assert ok and value.startswith("# AI Scribes")


def test_guardrail_rejects_with_reasons(registry):
    ok, message = make_article_guardrail(registry, min_words=600)(
        SimpleNamespace(raw="# Title\n\n" + "Words without any citation at all. " * 5)
    )
    assert not ok
    assert "Sources" in message and "too short" in message and "citation" in message
