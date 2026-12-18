# Multi-Agent Research & Blog Writer

A multi-agent AI system built with [CrewAI](https://www.crewai.com/). Two AI agents work together to research a topic on the web and write a blog post about it.

## How it works

| Agent | Role |
|-------|------|
| **Senior Researcher** | Searches the internet (via Serper) to find the latest trends, pros and cons, opportunities and risks for a topic. |
| **Writer** | Turns the research into an engaging, easy-to-read 4-paragraph article in Markdown. |

The agents run one after another (sequential process). The finished article is saved to `new-blog-post.md`. See [example-output.md](example-output.md) for a sample run on "AI in healthcare".

## Tech stack

- Python 3.10+
- CrewAI and crewai-tools (SerperDevTool for web search)
- LLM through [OpenRouter](https://openrouter.ai/)

## Project structure

```
agents.py         # Researcher and Writer agents + LLM setup
tasks.py          # Research and writing tasks
tools.py          # Serper web search tool
crew.py           # Builds the crew and runs it
requirements.txt
```

## Setup

1. Clone the repo and install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and add your keys:
   - `OPENROUTER_API_KEY` from https://openrouter.ai/
   - `SERPER_API_KEY` from https://serper.dev/
   - `OPENROUTER_MODEL` (optional) is the model to use
3. Run it:
   ```bash
   python crew.py
   ```

To research a different topic, change the `topic` value in `crew.py`.
