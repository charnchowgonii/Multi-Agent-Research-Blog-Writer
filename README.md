# Fact-Checked Research & Blog Writer

[![CI](https://github.com/charnchowgonii/Multi-Agent-Research-Blog-Writer/actions/workflows/ci.yml/badge.svg)](https://github.com/charnchowgonii/Multi-Agent-Research-Blog-Writer/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%E2%80%933.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

A multi-agent system built with [CrewAI](https://www.crewai.com/) that researches a topic on the web, **checks every claim against the page it came from**, and writes an article that cites only verified facts.

LLM writing tools make things up. Version 1 of this project was a two-agent researcher → writer pipeline. Its sample article ([docs/v1-example-output.md](docs/v1-example-output.md)) describes a "Meta Llama‑Health" model and a "45% CAGR" market forecast without giving any source for either, and nothing in the pipeline checked them. Version 2 adds a fact-checker agent, structured hand-offs between agents and checks in plain code (no LLM) on every citation, so unsupported claims are filtered out and made-up sources are caught.

## How it works

```mermaid
flowchart LR
    T([Topic]) --> R
    subgraph Crew [CrewAI sequential crew]
        R["Researcher<br/>web_search + fetch_page"] -- "ResearchBrief<br/>(claims + source URL + quote)" --> F
        F["Fact-checker<br/>fetch_page"] -- "FactCheckReport<br/>(supported / unsupported / unverifiable)" --> W
        W["Writer<br/>no tools"] -- draft --> G{"Citation<br/>guardrail"}
        G -- "fails: retry with reasons" --> W
    end
    G -- passes --> A([Article + Sources])
    R -. every URL returned .-> S[(Source registry)]
    F -. every page read .-> S
    S -. "is each cited URL real?" .-> G
```

1. **Researcher** runs several web searches (Serper / Google), reads the best pages and records up to *N* claims. Each claim carries the exact source URL and a supporting quote. The output is checked against a Pydantic schema (`ResearchBrief`).
2. **Fact-checker** opens each source page and compares it with the claim. Each claim is marked *supported*, *unsupported* (wrong number, wrong name, not on the page) or *unverifiable*, with a one-sentence reason (`FactCheckReport`).
3. **Writer** receives only the verified claims and has **no tools**, so it cannot pull in new, unchecked material. Every paragraph must cite `[n]`, and the article ends with a `## Sources` list.
4. **Citation guardrail** (plain Python): every URL the tools return is recorded in a source registry. Before the article is accepted, the guardrail checks that each `[n]` has a source entry, each cited URL was actually retrieved during the run, and most paragraphs carry a citation. If any check fails, the writer gets the list of problems and tries again (up to 2 retries).

## Features

- **Three agents with typed hand-offs.** Pydantic models between steps instead of free text.
- **Catches made-up sources.** Every cited URL is matched against the URLs the tools actually retrieved.
- **SSRF protection.** The page fetcher only opens public `http(s)` addresses, checking every redirect. Since the model chooses which URLs to open, this stops it reaching `localhost`, private networks or cloud metadata endpoints.
- **Streamlit web app.** Shows a live timeline of each agent's tool calls, then verdicts per claim, sources, token use and downloads (Markdown + JSON report).
- **CLI.** `blog-writer "topic" --words 800 --tone formal`, with the exit code set by the quality checks.
- **Evaluation harness.** Runs a set of topics and reports rejection rate, citation coverage, fabricated URLs, tokens, time and cost.
- **Agent prompts in YAML** (`config/agents.yaml`, `config/tasks.yaml`), so prompts can change without touching code.
- **Offline test suite** (no API keys or network), ruff linting, GitHub Actions CI on Python 3.10 and 3.12, and a Docker image.

## Evaluation

`python eval/run_eval.py` runs the pipeline on the topics in [eval/topics.txt](eval/topics.txt) and writes `summary.md` with these metrics:

| Metric | What it measures |
|---|---|
| Claims rejected by fact-checker | Researcher claims a source did not support. Without the fact-checker, these would have reached the article. |
| Fabricated source URLs | Cited URLs that no search or page fetch returned during the run (should be 0) |
| Paragraphs with a citation | Share of body paragraphs that cite a verified source |
| Tokens / time / cost per article | Usage reported by CrewAI, with cost based on `PRICE_*_PER_M` |

<!-- Paste the table from eval/results/<run>/summary.md here after running the evaluation. -->

## Quick start

Requires Python 3.10–3.12, an [OpenRouter](https://openrouter.ai/) key (free models work) and a [Serper](https://serper.dev/) key (free tier).

```bash
git clone https://github.com/charnchowgonii/Multi-Agent-Research-Blog-Writer.git
cd Multi-Agent-Research-Blog-Writer
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[app,dev]"
cp .env.example .env                                 # then add your two keys
```

**Web app**

```bash
streamlit run app.py
```

**Command line**

```bash
blog-writer "AI in healthcare" --words 800 --audience "hospital managers"
```

The article and a full JSON report (claims, verdicts, quality checks, usage) are saved under `outputs/`.

**Docker**

```bash
docker build -t blog-writer .
docker run -p 8501:8501 --env-file .env blog-writer
```

## Project structure

```
src/blog_writer/
  config/agents.yaml   # roles, goals, backstories
  config/tasks.yaml    # task instructions
  crew.py              # builds agents, tasks and the crew from YAML
  tools.py             # web search, page fetch (SSRF-safe), source registry
  quality.py           # citation parsing, checks, writer guardrail
  models.py            # Pydantic models passed between agents
  pipeline.py          # runs the crew, collects results, emits progress events
  settings.py          # configuration from environment variables
  cli.py               # command-line entry point
app.py                 # Streamlit UI
eval/run_eval.py       # evaluation over many topics
tests/                 # pytest suite, runs offline
```

## Testing

```bash
pytest -q          # all tests, no API keys or network needed
ruff check . && ruff format --check .
```

The tests cover citation parsing and the guardrail, URL normalisation, the SSRF filter (including redirects to private addresses), the search and fetch tools with mocked HTTP, the whole pipeline with a fake crew, the CLI, the evaluation summary and the Streamlit UI (headless, with `streamlit.testing`).

## Design decisions

- **Checks in code where possible.** An LLM judging its own citations can be fooled by the same error. Comparing cited URLs with what the tools actually returned is cheap, exact and cannot hallucinate.
- **The writer has no tools.** It can only use what the fact-checker passed, so new facts cannot slip in at the last step.
- **Sequential, no delegation.** Version 1 allowed delegation, which can make agents hand work back and forth and makes cost unpredictable. A fixed pipeline is easier to test, debug and price.
- **Background thread + event queue in the UI.** CrewAI may call callbacks from worker threads, which cannot draw on a Streamlit page. Events go through a queue and the page renders them.

## Limitations

- The fact-checker is itself an LLM. It can misread a page, so a "supported" verdict lowers the risk of errors but doesn't remove it.
- Pages behind paywalls or rendered by JavaScript can't be read and are marked *unverifiable*.
- Free OpenRouter models vary in how reliably they produce structured output. A stronger model gives better results.

## License

MIT
