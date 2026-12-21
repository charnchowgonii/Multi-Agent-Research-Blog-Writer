"""Web tools for the agents.

Every URL a tool returns is recorded in a ``SourceRegistry``. After the run we
check each URL the article cites against that registry, which catches sources
the model made up, without needing another LLM call.
"""

from __future__ import annotations

import ipaddress
import socket
import threading
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup
from crewai.tools import BaseTool
from pydantic import BaseModel, Field

SERPER_URL = "https://google.serper.dev/search"
USER_AGENT = "Mozilla/5.0 (compatible; ResearchBlogWriter/2.0)"
MAX_REDIRECTS = 3


def normalize_url(url: str) -> str:
    """Canonical form used to compare URLs: lower-case host, no www., fragment or trailing slash."""
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), host, path, parts.query, ""))


class SourceRegistry:
    """Thread-safe record of every URL the tools have returned during one run."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sources: dict[str, str] = {}
        self.search_calls = 0
        self.pages_fetched = 0

    def add(self, url: str, title: str = "") -> None:
        with self._lock:
            key = normalize_url(url)
            if title or key not in self._sources:
                self._sources[key] = title

    def contains(self, url: str) -> bool:
        with self._lock:
            return normalize_url(url) in self._sources

    def __len__(self) -> int:
        with self._lock:
            return len(self._sources)

    def count_search(self) -> None:
        with self._lock:
            self.search_calls += 1

    def count_fetch(self) -> None:
        with self._lock:
            self.pages_fetched += 1


# --------------------------------------------------------------------------- search


class SearchInput(BaseModel):
    query: str = Field(description="What to search the web for.")
    recent_only: bool = Field(default=True, description="Only return pages from the past year.")


class WebSearchTool(BaseTool):
    name: str = "web_search"
    description: str = (
        "Search the web with Google (via Serper). Returns titles, URLs, snippets and dates. "
        "Use the exact URLs it returns when you cite a source."
    )
    args_schema: type[BaseModel] = SearchInput
    api_key: str = Field(exclude=True)
    registry: Any = Field(exclude=True)
    num_results: int = 8
    timeout: float = 20.0

    def _run(self, query: str, recent_only: bool = True) -> str:
        payload: dict[str, Any] = {"q": query, "num": self.num_results}
        if recent_only:
            payload["tbs"] = "qdr:y"
        try:
            response = requests.post(
                SERPER_URL,
                json=payload,
                headers={"X-API-KEY": self.api_key, "Content-Type": "application/json"},
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            return f"Search failed: {exc}. Try a different query."

        self.registry.count_search()
        results = response.json().get("organic", [])
        if not results:
            return f"No results for '{query}'."

        lines = []
        for i, item in enumerate(results, start=1):
            url, title = item.get("link", ""), item.get("title", "")
            if not url:
                continue
            self.registry.add(url, title)
            date = f" ({item['date']})" if item.get("date") else ""
            lines.append(f"[{i}] {title}{date}\nURL: {url}\n{item.get('snippet', '')}")
        return "\n\n".join(lines)


# --------------------------------------------------------------------------- fetch


def is_public_http_url(url: str) -> bool:
    """Allow only http(s) URLs whose host resolves to public IP addresses.

    The web app lets anyone type a topic, and the model decides which URLs to
    open, so this blocks requests to localhost, private networks and cloud
    metadata endpoints (SSRF).
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or None)
    except (socket.gaierror, UnicodeError):
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            return False
    return True


def html_to_text(html: str, max_chars: int) -> tuple[str, str]:
    """Return (title, readable text) from an HTML page."""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    noise = [
        "head",
        "title",
        "script",
        "style",
        "noscript",
        "nav",
        "footer",
        "header",
        "aside",
        "form",
    ]
    for tag in soup(noise):
        tag.decompose()
    text = " ".join(soup.get_text(separator=" ").split())
    return title, text[:max_chars]


class FetchInput(BaseModel):
    url: str = Field(description="Full URL of the page to read.")


class FetchPageTool(BaseTool):
    name: str = "fetch_page"
    description: str = (
        "Download a web page and return its readable text, so you can check what it "
        "really says. Use it on a claim's source URL before judging the claim."
    )
    args_schema: type[BaseModel] = FetchInput
    registry: Any = Field(exclude=True)
    max_chars: int = 6000
    timeout: float = 15.0

    def _run(self, url: str) -> str:
        current = url
        try:
            for _ in range(MAX_REDIRECTS + 1):
                if not is_public_http_url(current):
                    return f"Refused to fetch {current}: only public http(s) pages are allowed."
                response = requests.get(
                    current,
                    headers={"User-Agent": USER_AGENT},
                    timeout=self.timeout,
                    allow_redirects=False,
                )
                if response.is_redirect and "location" in response.headers:
                    current = urljoin(current, response.headers["location"])
                    continue
                break
            else:
                return f"Too many redirects for {url}."
            response.raise_for_status()
        except requests.RequestException as exc:
            return f"Could not fetch {url}: {exc}"

        content_type = response.headers.get("content-type", "")
        if "html" not in content_type and "text" not in content_type:
            return f"{url} is not a text page ({content_type or 'unknown type'})."

        title, text = html_to_text(response.text, self.max_chars)
        self.registry.count_fetch()
        self.registry.add(url, title)
        if current != url:
            self.registry.add(current, title)
        if not text:
            return f"{url} returned no readable text."
        return f"Title: {title}\nURL: {current}\n\n{text}"
