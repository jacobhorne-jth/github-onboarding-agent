# GitHub Onboarding Agent

Ask how an unfamiliar codebase works and get answers backed by exact lines of code.

**[Try the live demo](https://github-onboarding-ui.onrender.com)** · [Evaluation results](#results) · [How it works](#how-it-works)

![The agent answers a question about a G2 repository with links to the code, then declines one about a feature that does not exist](docs/demo.gif)

*Recorded on the live site. The investigation is shown at twice its real speed. The first visit may take up to a minute while the server wakes up.*

On 29 questions that never guided its development, the agent answered 20 of 23 fully correctly and declined all 6 about features that do not exist. The original single-shot version answered 11 of 23.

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
2. **Investigate.** A LangGraph loop lets the model choose tools for up to 10 steps, within a time limit. If a draft answer cites code that uses functions the agent has not read, it is shown where they are defined and asked to complete the answer.
3. **Verify.** Code checks that each cited line range or commit exists and was returned by a tool. The agent gets two chances to fix problems. After that, only the paragraphs that fail the check are removed. If no cited paragraph is left, the answer is withheld.

| Tool | Purpose |
|---|---|
| `semantic_search` | Find code and docs by meaning |
| `search_symbol_or_text` | Exact or regex search with `git grep` |
| `read_file_range` | Read exact lines |
| `list_repo_tree` | See the directory structure |
| `get_recent_commits` | See what changed lately and why |
| `find_first_commits` | See who first added something, and when |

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

The evaluation asks the agent and the original single-shot pipeline the same 106 questions about the five demo repositories. Of these, 26 ask about features that do not exist. The question sets differ in how they were used:

| Set | Questions | Use |
|---|---:|---|
| Dev | 35 | Guided the first round of improvements. Click and ItsDangerous |
| Held-out | 12 | Written before the first round, never used to guide a change |
| New repos | 30 | First run on three unseen repositories, then guided the second round |
| Fresh | 29 | Written and committed before the second round, never used to guide a change |

The three newer repositories are G2's [query_builders](https://github.com/g2crowd/query_builders) (Ruby), [ViewComponent](https://github.com/ViewComponent/view_component) (Ruby) and [autoevals](https://github.com/braintrustdata/autoevals) (TypeScript and Python).

```bash
python -m evals.run --check    # verify the reference answers against the code, no keys needed
python -m evals.run --smoke    # 3 questions, to test the setup
python -m evals.run --split fresh    # one question set
python -m evals.run            # everything
```

It measures correctness against key facts, whether cited code supports each statement, abstention precision and recall, latency and cost. A separate model does the grading and is not told which system wrote an answer. Results are written to `evals/results/report.md` and `report.json`. An interrupted run continues where it stopped.

### Results

**Questions that never guided the agent**

| Metric | Fresh: baseline | Fresh: agent | Held-out: baseline | Held-out: agent |
|---|---:|---:|---:|---:|
| Fully correct answers | 48% (11/23) | 87% (20/23) | 67% (6/9) | 100% (9/9) |
| Key facts covered | 65% (33/51) | 90% (46/51) | 72% (13/18) | 100% (18/18) |
| Refusals that were right | 55% (6/11) | 100% (6/6) | 60% (3/5) | 100% (3/3) |
| Unanswerable questions refused | 100% (6/6) | 100% (6/6) | 100% (3/3) | 100% (3/3) |
| Cited statements fully supported | 92% (240/262) | 87% (34/39) | 87% (103/118) | 91% (20/22) |
| Statements with a citation | 90% (262/292) | 100% (39/39) | 89% (118/132) | 100% (22/22) |
| Median latency | 4.7 s | 11.3 s | 4.7 s | 12.6 s |
| Mean cost per question | $0.0006 | $0.0035 | $0.0007 | $0.0039 |

**Questions used to improve the agent**, so these scores are partly tuned

| Metric | New repos: agent, first run | New repos: baseline | New repos: agent | Dev: baseline | Dev: agent |
|---|---:|---:|---:|---:|---:|
| Fully correct answers | 71% (15/21) | 57% (12/21) | 100% (21/21) | 70% (19/27) | 96% (26/27) |
| Key facts covered | 78% (35/45) | 62% (28/45) | 100% (45/45) | 79% (50/63) | 98% (62/63) |
| Refusals that were right | 90% (9/10) | 62% (8/13) | 100% (8/8) | 70% (7/10) | 100% (7/7) |
| Unanswerable questions refused | 100% (9/9) | 89% (8/9) | 89% (8/9) | 88% (7/8) | 88% (7/8) |
| Cited statements fully supported | 84% (56/67) | 86% (240/280) | 86% (38/44) | 90% (303/335) | 94% (63/67) |
| Statements with a citation | 100% (67/67) | 93% (280/301) | 100% (44/44) | 86% (335/389) | 100% (67/67) |
| Median latency | 10.8 s | 4.4 s | 9.9 s | 5.1 s | 10.0 s |
| Mean cost per question | $0.0027 | $0.0006 | $0.0032 | $0.0007 | $0.0038 |

What this shows:

- On fresh questions the agent gives 20 of 23 fully correct answers and the baseline 11 (paired p = 0.02). On held-out questions it is 9 of 9 against 6, which is too few to be conclusive by itself (p = 0.25).
- The agent's first run on the three new repositories got 15 of 21. It could not look up when something was first added, and it answered before reading the functions that did the work. The second round added a history search and a check for unread functions, and switched both systems from `gpt-4o-mini` to `gpt-6-luna`. The new model also helped the baseline a lot.
- Citations are not clearly more accurate than the baseline's. The difference is that every statement the agent makes has one.
- The agent takes more than twice as long as the baseline and costs five to six times as much, though still under half a cent per question.
- The three misses on fresh questions are incomplete answers rather than wrong ones.

`gpt-4o` graded the answers without knowing which system wrote them. Checking the agent's misses by hand found grades that look too strict, such as two refusals that were not counted, and the tables keep the original grades. One reference answer in the dev set named a later commit than the one that first added the feature, and was corrected before this run. The first run used commit `e496fc0`. The other scores use the agent at commit `c3ee4a7`.

Every question and answer is in the UI's **Evaluation** view and the [full report](evals/results/report.md). Earlier reports are kept: [before the first round](evals/results/before-fixes.md) and the [first run on the new repositories](evals/results/new-repos-first-run.md).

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
