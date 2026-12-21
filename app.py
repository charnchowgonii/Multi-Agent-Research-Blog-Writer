"""Streamlit web app: streamlit run app.py"""

from __future__ import annotations

import queue
import sys
import threading
from pathlib import Path

import streamlit as st

try:
    import blog_writer  # noqa: F401
except ImportError:  # running from a checkout without `pip install -e .`
    sys.path.insert(0, str(Path(__file__).parent / "src"))

from blog_writer import pipeline
from blog_writer.models import RunResult
from blog_writer.pipeline import ProgressEvent, slugify
from blog_writer.settings import MissingKeyError, Settings

TONES = ["informative and engaging", "formal and analytical", "conversational", "persuasive"]
VERDICT_ICONS = {
    "supported": ":green[:material/check_circle:] Supported",
    "unsupported": ":red[:material/cancel:] Unsupported",
    "unverifiable": ":orange[:material/help:] Unverifiable",
}

st.set_page_config(page_title="Fact-checked blog writer", page_icon=":material/edit_note:")

if "result" not in st.session_state:
    st.session_state.result = None

# --------------------------------------------------------------------------- sidebar

with st.sidebar:
    st.header("Settings")
    env = Settings.from_env()
    model = st.text_input("OpenRouter model", value=env.model)
    word_count = st.slider("Article length (words)", 300, 1500, 600, step=100)
    tone = st.selectbox("Tone", TONES)
    audience = st.text_input("Audience", value="a general tech-savvy audience")
    max_claims = st.slider("Claims to research", 4, 15, 8)

    with st.expander("API keys", icon=":material/key:", expanded=not env.openrouter_api_key):
        st.caption(
            "Used only for this session and never stored. Leave blank to use the server's keys."
        )
        openrouter_key = st.text_input("OpenRouter API key", type="password")
        serper_key = st.text_input("Serper API key", type="password")

settings = Settings.from_env(
    model=model, openrouter_api_key=openrouter_key, serper_api_key=serper_key
)

# --------------------------------------------------------------------------- header

st.title(":material/edit_note: Fact-checked blog writer")
st.caption(
    "Three AI agents research a topic on the web, check every claim against its source, "
    "then write an article that cites only what was verified."
)

with (
    st.form("topic_form", border=False),
    st.container(horizontal=True, vertical_alignment="bottom"),
):
    topic = st.text_input(
        "Topic", placeholder="e.g. AI in healthcare", max_chars=120, width="stretch"
    )
    submitted = st.form_submit_button("Write article", type="primary", icon=":material/bolt:")

# --------------------------------------------------------------------------- run


def run_in_background(events: queue.Queue, outcome: dict) -> None:
    try:
        outcome["result"] = pipeline.run_pipeline(
            topic,
            settings=settings,
            word_count=word_count,
            tone=tone,
            audience=audience,
            max_claims=max_claims,
            on_event=events.put,
        )
    except Exception as exc:  # shown to the user below
        outcome["error"] = exc
    finally:
        events.put(None)


STAGE_LABELS = {
    "Research": "Researcher is searching the web",
    "Fact-check": "Fact-checker is verifying each claim",
    "Write": "Writer is drafting the cited article",
}


def show_progress(events: queue.Queue) -> None:
    """Draw a step timeline from the events until the run ends."""
    current = None
    while (event := events.get()) is not None:
        event: ProgressEvent
        if event.kind == "stage_started":
            current = st.status(STAGE_LABELS[event.message], type="step", state="running")
        elif event.kind == "tool" and current is not None:
            current.write(f":material/build: `{event.message}`")
        elif event.kind == "stage_done" and current is not None:
            current.update(label=f"{event.message} done", state="complete")
            current = None
    if current is not None:
        current.update(state="error")


if submitted:
    if not topic.strip():
        st.warning("Enter a topic first.", icon=":material/warning:")
    else:
        try:
            settings.require_keys()
        except MissingKeyError as exc:
            st.error(str(exc), icon=":material/key_off:")
        else:
            events: queue.Queue = queue.Queue()
            outcome: dict = {}
            worker = threading.Thread(target=run_in_background, args=(events, outcome), daemon=True)
            worker.start()
            show_progress(events)
            worker.join()
            if "error" in outcome:
                st.error(f"The run failed: {outcome['error']}", icon=":material/error:")
            else:
                st.session_state.result = outcome["result"]

# --------------------------------------------------------------------------- results

result: RunResult | None = st.session_state.result
if result is not None:
    q, u = result.quality, result.usage
    checked = result.fact_check.checked_claims if result.fact_check else []
    supported = sum(1 for c in checked if c.verdict == "supported")

    if not q.passed:
        st.warning(
            "Some citations could not be matched to retrieved sources. Review before publishing.",
            icon=":material/warning:",
        )

    with st.container(horizontal=True):
        st.metric("Claims verified", f"{supported}/{len(checked)}", border=True)
        st.metric("Paragraphs cited", f"{q.cited_paragraph_ratio:.0%}", border=True)
        st.metric("Sources", q.source_count, border=True)
        st.metric("Fabricated URLs", len(q.fabricated_urls), border=True)

    article_tab, check_tab, research_tab, usage_tab = st.tabs(
        ["Article", "Fact-check", "Research", "Run stats"]
    )

    with article_tab:
        with st.container(horizontal=True):
            st.download_button(
                "Download Markdown",
                result.article_markdown,
                file_name=f"{slugify(result.topic)}.md",
                mime="text/markdown",
                icon=":material/download:",
            )
            st.download_button(
                "Download full report (JSON)",
                result.model_dump_json(indent=2),
                file_name=f"{slugify(result.topic)}-report.json",
                mime="application/json",
                icon=":material/data_object:",
            )
        with st.container(border=True):
            st.markdown(result.article_markdown)

    with check_tab:
        if checked:
            st.caption("Only supported claims were given to the writer.")
            st.dataframe(
                [
                    {
                        "Verdict": c.verdict.value,
                        "Claim": c.statement,
                        "Reason": c.reason,
                        "Source": c.source_url,
                    }
                    for c in checked
                ],
                column_config={"Source": st.column_config.LinkColumn("Source")},
                hide_index=True,
                alt="Every researched claim with the fact-checker's verdict",
            )
            for c in result.fact_check.rejected:
                st.markdown(f"{VERDICT_ICONS[c.verdict.value]}: {c.statement}  \n*{c.reason}*")
        else:
            st.info("The fact-check step returned no structured report.")

    with research_tab:
        if result.research:
            st.markdown(result.research.summary)
            for claim in result.research.claims:
                with st.expander(claim.statement):
                    st.markdown(f"> {claim.evidence or 'No quote recorded.'}")
                    st.markdown(f"[{claim.source_title or claim.source_url}]({claim.source_url})")
        else:
            st.info("The research step returned no structured brief.")

    with usage_tab:
        with st.container(horizontal=True):
            st.metric("Time", f"{u.seconds:.0f} s", border=True)
            st.metric("Tokens", f"{u.total_tokens:,}", border=True)
            st.metric("LLM calls", u.llm_requests, border=True)
            st.metric("Searches", u.search_calls, border=True)
            st.metric("Pages read", u.pages_fetched, border=True)
            st.metric("Est. cost", f"${u.estimated_cost_usd:.4f}", border=True)
        st.caption(f"Model: `{result.model}`")
