import pytest
import requests

from blog_writer import tools
from blog_writer.tools import (
    FetchPageTool,
    SourceRegistry,
    WebSearchTool,
    html_to_text,
    is_public_http_url,
    normalize_url,
)


class FakeResponse:
    def __init__(self, status=200, json_data=None, text="", headers=None):
        self.status_code = status
        self._json = json_data or {}
        self.text = text
        self.headers = headers or {"content-type": "text/html"}

    @property
    def is_redirect(self):
        return self.status_code in (301, 302, 303, 307, 308)

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")


@pytest.mark.parametrize(
    "a,b",
    [
        ("https://www.Example.org/page/", "https://example.org/page"),
        ("https://example.org/page#section", "https://example.org/page"),
        ("HTTPS://example.org/a?b=1", "https://example.org/a?b=1"),
    ],
)
def test_normalize_url_equivalents(a, b):
    assert normalize_url(a) == normalize_url(b)


def test_registry_counts_and_lookup():
    reg = SourceRegistry()
    reg.add("https://www.example.org/x/", "X")
    assert reg.contains("https://example.org/x")
    assert not reg.contains("https://example.org/y")
    assert len(reg) == 1


def test_search_records_urls(monkeypatch):
    sent = {}

    def fake_post(url, json, headers, timeout):
        sent.update(json=json, headers=headers)
        return FakeResponse(
            json_data={
                "organic": [
                    {
                        "title": "Study",
                        "link": "https://a.org/study",
                        "snippet": "Found X.",
                        "date": "2026",
                    },
                    {"title": "No link"},
                ]
            }
        )

    monkeypatch.setattr(tools.requests, "post", fake_post)
    reg = SourceRegistry()
    out = WebSearchTool(api_key="k", registry=reg)._run("ai scribes")
    assert "https://a.org/study" in out and "Found X." in out
    assert reg.contains("https://a.org/study") and reg.search_calls == 1
    assert sent["json"]["tbs"] == "qdr:y" and sent["headers"]["X-API-KEY"] == "k"


def test_search_error_is_returned_as_text(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(tools.requests, "post", boom)
    reg = SourceRegistry()
    assert "Search failed" in WebSearchTool(api_key="k", registry=reg)._run("q")
    assert reg.search_calls == 0


def test_html_to_text_strips_noise():
    html = (
        "<html><head><title>T</title><script>x()</script></head>"
        "<body><nav>menu</nav><p>Hello   world</p></body></html>"
    )
    assert html_to_text(html, 100) == ("T", "Hello world")


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/admin",
        "http://127.0.0.1:8501",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/",
        "file:///etc/passwd",
        "ftp://example.org/file",
    ],
)
def test_private_and_non_http_urls_are_refused(url):
    assert not is_public_http_url(url)


def test_fetch_refuses_private_url():
    reg = SourceRegistry()
    out = FetchPageTool(registry=reg)._run("http://169.254.169.254/latest/meta-data/")
    assert out.startswith("Refused") and reg.pages_fetched == 0


def test_fetch_reads_page_and_follows_safe_redirect(monkeypatch):
    monkeypatch.setattr(tools, "is_public_http_url", lambda url: True)
    responses = {
        "https://a.org/old": FakeResponse(301, headers={"location": "/new"}),
        "https://a.org/new": FakeResponse(text="<title>New</title><p>Real content</p>"),
    }
    monkeypatch.setattr(tools.requests, "get", lambda url, **kw: responses[url])
    reg = SourceRegistry()
    out = FetchPageTool(registry=reg)._run("https://a.org/old")
    assert "Real content" in out and "URL: https://a.org/new" in out
    assert reg.contains("https://a.org/old") and reg.contains("https://a.org/new")


def test_fetch_blocks_redirect_to_private_address(monkeypatch):
    monkeypatch.setattr(tools, "is_public_http_url", lambda url: "a.org" in url)
    monkeypatch.setattr(
        tools.requests,
        "get",
        lambda url, **kw: FakeResponse(302, headers={"location": "http://127.0.0.1/"}),
    )
    assert FetchPageTool(registry=SourceRegistry())._run("https://a.org/x").startswith("Refused")


def test_fetch_rejects_binary(monkeypatch):
    monkeypatch.setattr(tools, "is_public_http_url", lambda url: True)
    monkeypatch.setattr(
        tools.requests,
        "get",
        lambda url, **kw: FakeResponse(headers={"content-type": "application/pdf"}),
    )
    assert "not a text page" in FetchPageTool(registry=SourceRegistry())._run("https://a.org/f.pdf")
