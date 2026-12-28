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

Verification proves that a citation is real. It does not prove that the cited code supports the statement, which is a job for evaluation. Headings and list items of up to three words are not checked.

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

To index repositories of your own, set `ALLOW_PUBLIC_INGEST=true` in `.env`. It is off by default.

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

The evaluation asks the agent and the original single-shot pipeline the same 77 questions about the five demo repositories. Twenty ask about features that do not exist.

- **Dev** (35 questions, Click and ItsDangerous) was used to improve the agent.
- **Held-out** (12 questions, the same two) was written before those changes and only used to measure them.
- **New repos** (30 questions) covers three repositories added after the agent was finished: G2's [query_builders](https://github.com/g2crowd/query_builders) (Ruby), [ViewComponent](https://github.com/ViewComponent/view_component) (Ruby) and [autoevals](https://github.com/braintrustdata/autoevals) (TypeScript and Python). The questions were committed before the agent was run on them.

```bash
python -m evals.run --check    # verify the reference answers against the code, no keys needed
python -m evals.run --smoke    # 3 questions, to test the setup
python -m evals.run --split new_repos    # one question set
python -m evals.run            # everything
```

It measures correctness against key facts, whether cited code supports each statement, abstention precision and recall, latency and cost. A separate model does the grading and is not told which system wrote an answer. Results are written to `evals/results/report.md` and `report.json`. An interrupted run continues where it stopped.

### Results

**Repositories the agent had not seen**

| Metric | New repos: baseline | New repos: agent |
|---|---:|---:|
| Fully correct answers | 33% (7/21) | 71% (15/21) |
| Key facts covered | 40% (18/45) | 78% (35/45) |
| Refusals that were right | 0% (0/4) | 90% (9/10) |
| Unanswerable questions refused | 0% (0/9) | 100% (9/9) |
| Cited statements fully supported | 78% (142/183) | 84% (56/67) |
| Statements with a citation | 61% (183/302) | 100% (67/67) |
| Median latency | 6.9 s | 10.8 s |
| Mean cost per question | $0.0008 | $0.0027 |

- The results from the original repositories carry over to Ruby and TypeScript. The difference in fully correct answers is unlikely to be chance (paired p = 0.02), but 21 questions is still a small sample.
- The agent did worst on ViewComponent, the largest of the three: 3 of 7 fully correct, against 6 of 7 on each of the others. It explained how templates are checked and named instead of how one is chosen.
- Questions about who added something and when are still weak: 1 of 3 fully correct. It once gave the date of the repository's first commit instead of the commit that added the feature.
- These scores are for commit `e496fc0`. The answering prompt and tools have not changed since. See the [full report](evals/results/report-new-repos.md).

**Original repositories**

| Metric | Held-out: baseline | Held-out: agent | Dev: baseline | Dev: agent before fixes | Dev: agent |
|---|---:|---:|---:|---:|---:|
| Fully correct answers | 11% (1/9) | 67% (6/9) | 30% (8/27) | 67% (18/27) | 70% (19/27) |
| Key facts covered | 33% (6/18) | 72% (13/18) | 40% (25/63) | 67% (42/63) | 81% (51/63) |
| Refusals that were right | 0% (0/2) | 50% (2/4) | 0% (0/3) | 67% (6/9) | 100% (6/6) |
| Unanswerable questions refused | 0% (0/3) | 67% (2/3) | 0% (0/8) | 75% (6/8) | 75% (6/8) |
| Cited statements fully supported | 73% (45/62) | 79% (22/28) | 72% (105/146) | 69% (41/59) | 70% (70/100) |
| Statements with a citation | 59% (62/105) | 100% (28/28) | 49% (146/300) | 100% (59/59) | 100% (100/100) |
| Median latency | 6.7 s | 11.3 s | 6.2 s | 7.2 s | 12.0 s |
| Mean cost per question | $0.0009 | $0.0032 | $0.0009 | $0.0016 | $0.0033 |

What this shows:

- The agent gives more fully correct answers than the baseline: 6 against 1 of 9 on held-out questions, and 19 against 8 of 27 on dev. The held-out set is too small to be conclusive by itself (paired p = 0.06; dev p = 0.003).
- It refuses most questions about features that do not exist. The baseline never does, but its prompt does not ask it to.
- Citations are not clearly more accurate. About 70 to 80% of cited statements are fully supported in both systems. The difference is that every statement the agent makes has a citation.
- The last round of fixes raised key facts covered on dev from 67% to 81%, but fully correct answers only from 18 to 19. It also made answers slower and about twice as expensive.
- The agent still fails on questions about who changed something and when (1 of 3), and it can describe a missing feature as if it existed, as it did for `async def` commands.

The baseline is the project's original single-shot pipeline on the improved index. The scores are for commit `318e023`. Later changes added the live trace and the brief, and tightened how citations are parsed, which leaves all the saved answers unchanged. A model graded the answers. Checking the agent's refusals by hand found one that was missed (the OAuth question), and the table keeps the original grade. Every question and answer is in the UI's **Evaluation** view, and the [full report](evals/results/report.md) sits next to the [report from before the fixes](evals/results/before-fixes.md).

## API

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness, whether keys are set, and whether indexing is allowed |
| `GET /demos` | Demo repositories, starter questions and index status |
| `POST /ingest` | Start indexing a public GitHub repository; returns a job. Needs `ALLOW_PUBLIC_INGEST=true` |
| `GET /ingest/{job_id}` | Indexing progress and result |
| `POST /chat` | Ask a question about an indexed commit |
| `POST /chat/stream` | The same, sending each agent step as a JSON line |
| `POST /brief/stream` | Write an adoption brief, sending progress as JSON lines |

Errors have the form `{"error": {"code": "...", "message": "..."}}`.

## Deploy

**API on Render or Railway.** Create a web service from this repository using the `Dockerfile`. Set `PINECONE_API_KEY` and `OPENAI_API_KEY`, and use `/health` as the health check. The image includes the embedding model and the demo clones. Run a single instance, because indexing jobs are kept in memory.

**UI on Streamlit Community Cloud.** Point it at `frontend/streamlit_app.py` and add two secrets:

```toml
BACKEND_URL = "https://your-api.example.com"
UI_SECRET = "a long random value, the same as on the API"
```

Run `python -m scripts.index_demos --create-index` once from your machine with the same Pinecone key.

**Limits.** The API has no login, so these settings protect your quota:

| Setting | Default | Effect |
|---|---|---|
| `ALLOW_PUBLIC_INGEST` | `false` | Visitors can only ask about the demo repositories, and cannot index others |
| `RATE_LIMIT_PER_HOUR` | `20` | Questions and briefs allowed per IP address, counted together. `0` turns it off |
| `UI_SECRET` | empty | Lets the UI pass on each visitor's address. Without it, all UI visitors share one limit |
| `TRUSTED_PROXIES`, `UI_TRUSTED_PROXIES` | `0` | How many proxies stand in front of the API and the UI |

Hosting platforms put proxies in front of your app. If visitors on different networks share one limit, raise the matching number by one and try again. Do not set it higher than the real number of proxies, because visitors could then fake their address.

Counts are kept in memory and reset when the server restarts. One person can also use many addresses, so set a spending limit on your OpenAI account as well.

## Tests

```bash
pip install -r requirements-dev.txt
pytest                    # everything
pytest -m "not model"     # skip the test that downloads the embedding model
```

Tests use local Git repositories and stand-in services, so they need no keys. GitHub Actions runs them on every push and pull request.

`constraints.txt` pins the exact version of every package. To update them, install [uv](https://docs.astral.sh/uv/), run this, and test the result:

```bash
grep -hv "^-" requirements.txt frontend/requirements.txt requirements-dev.txt \
  | uv pip compile - --universal --python-version 3.11 --no-annotate --upgrade -o constraints.txt
```

## Limitations

- Only public GitHub repositories are supported.
- Each question is answered on its own, without earlier questions as context.
- Files over 400 KB, lock files and vendored folders are not embedded, but text search still covers them.

## License

[MIT License](LICENSE)
