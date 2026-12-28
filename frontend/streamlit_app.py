import os
import time

import streamlit as st
from api import Api, ApiError
from evaluation import evaluation_page
from formatting import (
    VERDICTS,
    brief_markdown,
    citation_label,
    citation_url,
    commit_url,
    event_line,
    event_status,
    format_args,
    format_latency,
    language,
    link_citations,
    numbered,
    repo_name,
    section_text,
)

STATUS_TEXT = {"queued": "Waiting to start", "fetching": "Fetching the repository"}


def setting(name: str, default: str = "") -> str:
    try:
        return st.secrets[name]
    except (KeyError, FileNotFoundError):
        return os.getenv(name, default)


def backend_url() -> str:
    return setting("BACKEND_URL", "http://127.0.0.1:8000")


def visitor_headers() -> dict[str, str]:
    """Tell the API who is asking, so that visitors do not share one rate limit."""
    secret = setting("UI_SECRET")
    if not secret:
        return {}
    chain = [st.context.headers.get("X-Forwarded-For"), st.context.ip_address or "127.0.0.1"]
    return {"X-UI-Secret": secret, "X-Visitor-Chain": ", ".join(filter(None, chain))}


api = Api(backend_url(), visitor_headers())


@st.cache_data(ttl=300, show_spinner="Connecting to the server. If it was asleep, this can take a minute or two.")
def load_demos(_base_url: str) -> list[dict]:
    return api.demos()


@st.cache_data(ttl=300, show_spinner=False)
def public_ingest(_base_url: str) -> bool:
    return api.public_ingest()


def repo_key(repo: dict) -> str:
    return f"{repo['repo_id']}@{repo['commit_sha']}"


def show_trace(result: dict) -> None:
    trace = result["tool_trace"]
    title = f"Agent reasoning & tool calls ({len(trace)})"
    with st.expander(title, icon=":material/account_tree:"):
        st.dataframe(
            [
                {
                    "#": number,
                    "Tool": event["tool_name"],
                    "Latency": format_latency(event["latency_ms"]),
                    "Arguments": format_args(event["args"]),
                    "Result": event["result_summary"] if event["ok"] else f"Failed: {event['result_summary']}",
                }
                for number, event in enumerate(trace, start=1)
            ],
            hide_index=True,
            width="stretch",
            column_config={
                "#": st.column_config.NumberColumn(width=30),
                "Tool": st.column_config.TextColumn(width=160),
                "Latency": st.column_config.TextColumn(width=70),
                "Arguments": st.column_config.TextColumn(width=300),
                "Result": st.column_config.TextColumn(width=200),
            },
        )


def show_sources(result: dict) -> None:
    repo_id, sha = result["repo_id"], result["commit_sha"]
    count = len(result["citations"]) + len(result["commit_citations"])
    if not count:
        return
    with st.expander(f"Verified sources ({count})", icon=":material/verified:"):
        for citation in result["citations"]:
            url = citation_url(repo_id, sha, citation)
            st.markdown(f"[`{citation_label(citation)}`]({url})")
            st.code(numbered(citation), language=language(citation["file_path"]))
        for commit in result["commit_citations"]:
            url = commit_url(repo_id, commit["sha"])
            st.markdown(f"[`{commit['sha'][:7]}`]({url}) {commit['date'][:10]}, {commit['author']}")
            st.text(commit["subject"])


def show_result(result: dict) -> None:
    if result["abstained"]:
        st.warning(f"**Not enough evidence.** {result['answer']}", icon=":material/block:")
    else:
        st.markdown(link_citations(result))
    tokens = result["token_usage"].get("total_tokens", 0)
    st.caption(
        f"{format_latency(result['total_latency_ms'])} · {result['steps']} model calls · "
        f"{len(result['tool_trace'])} tool calls · {tokens:,} tokens"
    )
    show_trace(result)
    show_sources(result)


def ask_live(repo_id: str, sha: str, query: str) -> dict:
    """Ask a question and show each step while the agent works."""
    with st.status("Planning the investigation", expanded=True) as status:
        for kind, data in api.ask(repo_id, sha, query):
            if kind == "result":
                return data
            if line := event_line(data):
                st.markdown(line)
            if data["type"] not in ("tool_finished", "revising"):
                # Streamlit closes the panel on any update that does not repeat expanded.
                status.update(label=event_status(data), expanded=True)
    raise ApiError("The server stopped before finishing. Try again.")


def show_exchange(exchange: dict) -> None:
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(exchange["query"])
    with st.chat_message("assistant", avatar=":material/terminal:"):
        if "error" in exchange:
            st.error(exchange["error"], icon=":material/error:")
        else:
            show_result(exchange["result"])


def write_brief(repo_id: str, sha: str, refresh: bool) -> dict:
    """Generate the brief and show which sections are done."""
    with st.status("Starting the brief", expanded=True) as status:
        for kind, data in api.brief(repo_id, sha, refresh):
            if kind == "result":
                return data
            if data["type"] == "section_finished":
                mark = ":material/check:" if data["has_evidence"] else ":material/remove:"
                st.markdown(f"{mark} {data['title']}")
                label = f"Investigated {data['done']} of {data['total']} sections"
                status.update(label=label, expanded=True)
            elif data["type"] == "writing_verdict":
                status.update(label="Summarizing the findings", expanded=True)
    raise ApiError("The server stopped before finishing. Try again.")


def show_brief(brief: dict) -> None:
    titles = {s["key"]: s["title"] for s in brief["sections"]}
    reasons = "\n".join(f"- {r['text']} *({titles[r['section']]})*" for r in brief["reasons"])
    show = st.success if brief["verdict"] == "good_candidate" else st.warning
    show(f"**{VERDICTS[brief['verdict']]}**\n\n{reasons}")

    facts = brief["facts"]
    columns = st.columns(4)
    columns[0].metric("Last commit", facts["last_commit_date"])
    columns[1].metric("Commits, prior year", f"{facts['commits_last_year']:,}")
    columns[2].metric("Authors, prior year", facts["authors_last_year"])
    columns[3].metric("Test / source files", f"{facts['test_files']} / {facts['source_files']}")
    st.caption(
        "Numbers come from git, and the prior year is counted back from the last commit. The verdict is written by a model "
        "from the cited findings below. "
        f"{format_latency(brief['total_latency_ms'])} · {brief['token_usage']['total_tokens']:,} tokens"
    )
    for section in brief["sections"]:
        st.subheader(section["title"])
        if section["error"] or section["result"]["abstained"]:
            st.info(section_text(section), icon=":material/block:")
        else:
            st.markdown(section_text(section))
        if section["result"]:
            show_trace(section["result"])
            show_sources(section["result"])


def brief_page(repo: dict) -> None:
    key, repo_id, sha = repo_key(repo), repo["repo_id"], repo["commit_sha"]
    brief = st.session_state.briefs.get(key)
    st.caption(
        "Should you adopt this library? The agent investigates six areas and cites the evidence "
        "for each, or says when there is none."
    )
    left, right, _ = st.columns([2, 2, 3])
    label = "Write it again" if brief else "Write the brief"
    clicked = left.button(label, type="secondary" if brief else "primary", width="stretch")
    if brief:
        right.download_button(
            "Download as Markdown",
            brief_markdown(brief),
            file_name=f"{repo_id}-adoption-brief.md",
            mime="text/markdown",
            width="stretch",
        )
    if clicked:
        live = st.empty()
        try:
            with live.container():
                st.session_state.briefs[key] = write_brief(repo_id, sha, refresh=bool(brief))
        except ApiError as exc:
            live.empty()
            st.error(str(exc), icon=":material/error:")
        else:
            st.rerun()
    if brief:
        show_brief(brief)


def index_repository(url: str, branch: str) -> None:
    progress = st.progress(0.0, text="Starting")
    try:
        job = api.start_ingest(url.strip(), branch.strip())
        while job["status"] not in {"done", "failed"}:
            total = job["chunks_total"]
            text = STATUS_TEXT.get(job["status"], "Reading files")
            if total:
                text = f"Embedding {job['chunks_done']} of {total} chunks"
            progress.progress(job["chunks_done"] / total if total else 0.0, text=text)
            time.sleep(1)
            job = api.ingest_status(job["job_id"])
    except ApiError as exc:
        progress.empty()
        st.error(str(exc))
        return
    progress.empty()
    if job["status"] == "failed":
        st.error(job["error"]["message"])
        return
    repo = {**job["result"], "description": "", "prompts": []}
    st.session_state.indexed[repo_key(repo)] = repo
    st.session_state.next_repo = repo_key(repo)
    st.rerun()


st.set_page_config(
    page_title="GitHub Onboarding Agent", page_icon=":material/terminal:", layout="wide"
)
st.session_state.setdefault("indexed", {})
st.session_state.setdefault("history", {})
st.session_state.setdefault("briefs", {})

repos: dict[str, dict] = {}
demo_error = None
can_index = False
try:
    demos = load_demos(backend_url())
    repos = {repo_key(demo): demo for demo in demos if demo["ready"]}
    if not repos:
        demo_error = "The demo repositories are not indexed yet."
    can_index = public_ingest(backend_url())
except ApiError as exc:
    demo_error = str(exc)
repos |= {key: repo for key, repo in st.session_state.indexed.items() if key not in repos}

with st.sidebar:
    st.subheader("Repository")
    if "next_repo" in st.session_state:
        st.session_state.selected = st.session_state.pop("next_repo")
    selected = st.selectbox(
        "Repository",
        options=list(repos),
        format_func=lambda key: f"{repo_name(repos[key]['repo_id'])} @ {repos[key]['commit_sha'][:7]}",
        key="selected",
        label_visibility="collapsed",
        placeholder="No repositories yet",
    )
    if selected and repos[selected]["description"]:
        st.caption(repos[selected]["description"])
    if selected and st.button("Clear questions", icon=":material/delete:", width="stretch"):
        st.session_state.history.pop(selected, None)

    if can_index:
        st.divider()
        with st.expander("Index another repository", expanded=not repos):
            with st.form("ingest", border=False):
                url = st.text_input("GitHub URL", placeholder="https://github.com/owner/repo")
                branch = st.text_input("Branch", placeholder="Default branch")
                submitted = st.form_submit_button("Index", type="primary", width="stretch")
            if submitted:
                index_repository(url, branch)

st.title("GitHub Onboarding Agent")
page = st.segmented_control(
    "View", ["Ask", "Adoption brief", "Evaluation"], default="Ask", label_visibility="collapsed"
)
if page == "Evaluation":
    evaluation_page()
    st.stop()

if demo_error:
    left, right = st.columns([5, 1], vertical_alignment="center")
    left.warning(demo_error)
    if right.button("Retry", width="stretch"):
        load_demos.clear()
        st.rerun()

if not selected:
    if can_index:
        st.info("Index a public GitHub repository from the sidebar to get started.")
    st.stop()

repo = repos[selected]
repo_id, sha = repo["repo_id"], repo["commit_sha"]
st.markdown(
    f"Answers come only from **{repo_name(repo_id)}** at commit "
    f"[`{sha[:12]}`]({commit_url(repo_id, sha)}), and every source is checked against it. "
    "Each question is answered on its own."
)

if page == "Adoption brief":
    brief_page(repo)
    st.stop()

history = st.session_state.history.setdefault(selected, [])
query = None
if repo["prompts"]:
    columns = st.columns(2)
    for index, prompt in enumerate(repo["prompts"]):
        if columns[index % 2].button(prompt, key=f"{selected}-{index}", width="stretch"):
            query = prompt

query = st.chat_input("Ask how something works, where it lives, or why it changed", max_chars=2000) or query

if query:
    exchange = {"query": query}
    live = st.empty()
    with live.container():
        with st.chat_message("user", avatar=":material/person:"):
            st.markdown(query)
        try:
            exchange["result"] = ask_live(repo_id, sha, query)
        except ApiError as exc:
            exchange["error"] = str(exc)
    live.empty()
    history.insert(0, exchange)

# Newest first, so an answer always appears right below the prompts.
for exchange in history:
    show_exchange(exchange)
