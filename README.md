# GitHub Onboarding Agent

Ask how an unfamiliar codebase works and get answers backed by exact lines of code.

The agent explores a repository with search and file-reading tools, cites `file:start-end` for what it says, and declines to answer when the evidence is not there. Every tool call is locked to one commit.

## How it works

```text
Streamlit UI ──HTTP──> FastAPI ──> agent.runner.run_onboarding_query
                                      │
                                      ▼
                    agent <──> tools ──> verify ──> finalize
                                 │
             Pinecone (vectors)  +  git objects at the selected commit
```

1. **Index.** The repository is fetched with its full history, split into chunks of up to 400 tokens on line boundaries, embedded locally with `bge-small-en-v1.5`, and stored in a Pinecone namespace for that commit. Commits that are already indexed are reused.
2. **Investigate.** A LangGraph loop lets the model choose tools for up to 8 steps, within a time limit.
3. **Verify.** Code checks that each cited line range or commit exists and was returned by a tool. The agent gets one chance to fix problems. After that, only the paragraphs that fail the check are removed. If no cited paragraph is left, the answer is withheld.

| Tool | Purpose |
|---|---|
| `semantic_search` | Find code and docs by meaning |
| `search_symbol_or_text` | Exact or regex search with `git grep` |
| `read_file_range` | Read exact lines |
| `list_repo_tree` | See the directory structure |
| `get_recent_commits` | See when and why something changed |

Verification proves that a citation is real. It does not prove that the cited code supports the statement, which is a job for evaluation.

## Adoption brief

The **Adoption brief** view helps decide whether to depend on a library. The agent investigates six areas: purpose, maturity, tests and CI, recent activity, license and dependencies, and upgrade risks. Each finding passes the same citation checks as a normal answer, and an area without evidence says so.

Commit, author and file counts come straight from git. A model writes the verdict from the findings, and a reason is kept only if it names an area that has evidence. That check does not prove the reason follows from the finding, so read the cited sources before deciding. Briefs can be downloaded as Markdown.

## Run it locally

You need Python 3.11+, Git, a [Pinecone](https://www.pinecone.io) key and an [OpenAI](https://platform.openai.com) key.

```bash
git clone https://github.com/jacobhorne-jth/github-onboarding-agent.git
cd github-onboarding-agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r frontend/requirements.txt
cp .env.example .env    # then add your two keys
```

Create the Pinecone index and load the demo repositories. This is needed once:

```bash
python -m scripts.index_demos --create-index
```

Start the API and the UI in two terminals:

```bash
uvicorn backend.app.main:app --port 8000
streamlit run frontend/streamlit_app.py
```

Open http://localhost:8501 and pick a starter question. One question per demo repository asks about a feature that does not exist, to show the agent declining.

## Use the agent from Python

The `agent` package does not depend on FastAPI or Streamlit:

```python
from agent.runner import run_onboarding_query

result = run_onboarding_query(
    "How does Signer verify a signature?",
    repo_id="pallets_itsdangerous",
    commit_sha="672971d66a2ef9f85151e53283113f33d642dabd",
)
result.answer
result.citations         # file_path, start_line, end_line, snippet
result.commit_citations  # sha, author, date, subject
result.tool_trace        # tool_name, args, latency_ms, result_summary, ok
result.abstained         # with result.stop_reason saying why
result.token_usage
```

Pass `on_event=` to receive each step as it happens, and `llm=`, `store=` or `embedder=` to replace a service. `agent.vector_store.InMemoryVectorStore` works without Pinecone. Service failures raise a subclass of `agent.errors.AgentError`.

## Evaluate it

The evaluation asks the agent and the original single-shot pipeline the same 47 questions about the two demo repositories. Eleven ask about features that do not exist. The 35 dev questions were used to improve the agent. The 12 held-out questions were written before those changes and only used to measure them.

```bash
python -m evals.run --check    # verify the reference answers against the code, no keys needed
python -m evals.run --smoke    # 3 questions, to test the setup
python -m evals.run            # everything
```

It measures correctness against key facts, whether cited code supports each statement, abstention precision and recall, latency and cost. A separate model does the grading and is not told which system wrote an answer. Results are written to `evals/results/report.md` and `report.json`. An interrupted run continues where it stopped.

## API

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness, and whether keys are set |
| `GET /demos` | Demo repositories, starter questions and index status |
| `POST /ingest` | Start indexing a public GitHub repository; returns a job |
| `GET /ingest/{job_id}` | Indexing progress and result |
| `POST /chat` | Ask a question about an indexed commit |
| `POST /chat/stream` | The same, sending each agent step as a JSON line |
| `POST /brief/stream` | Write an adoption brief, sending progress as JSON lines |

Errors have the form `{"error": {"code": "...", "message": "..."}}`.

## Deploy

**API on Render or Railway.** Create a web service from this repository using the `Dockerfile`. Set `PINECONE_API_KEY` and `OPENAI_API_KEY`, and use `/health` as the health check. The image includes the embedding model and the demo clones. Run a single instance, because indexing jobs are kept in memory.

**UI on Streamlit Community Cloud.** Point it at `frontend/streamlit_app.py` and add a secret:

```toml
BACKEND_URL = "https://your-api.example.com"
```

Run `python -m scripts.index_demos --create-index` once from your machine with the same Pinecone key.

The API has no authentication, so anyone with its URL can use your OpenAI and Pinecone quota. Set a spending limit before you share it.

## Tests

```bash
pip install -r requirements-dev.txt
pytest                    # everything
pytest -m "not model"     # skip the test that downloads the embedding model
```

Tests use local Git repositories and stand-in services, so they need no keys.

## Limitations

- Only public GitHub repositories are supported.
- Each question is answered on its own, without earlier questions as context.
- Files over 400 KB, lock files and vendored folders are not embedded, but text search still covers them.

## License

MIT License
