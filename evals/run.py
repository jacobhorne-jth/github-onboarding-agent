"""Evaluate the agent and the single-shot baseline on the same questions.

    python -m evals.run --check     verify the ground truth, no keys needed
    python -m evals.run --smoke     3 questions, to test the setup
    python -m evals.run             all questions
    python -m evals.run --split dev       only the questions used to improve the agent
    python -m evals.run --store memory    index locally instead of using Pinecone

Answers are saved as they arrive, so an interrupted run continues where it stopped.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from agent.config import Settings, get_settings
from agent.embeddings import get_embedder
from agent.errors import AgentError, ConfigurationError, ModelError
from agent.indexing import index_snapshot
from agent.llm import OpenAIChatModel
from agent.repository import RepoRef, RepoSnapshot
from agent.vector_store import InMemoryVectorStore, get_store

from .dataset import QUESTIONS_FILE, Question, find_problems, load_questions
from .judge import JudgeModel, OpenAIJudge, judge
from .metrics import Record
from .report import build_report, summary_table, to_markdown
from .systems import AgentSystem, BaselineSystem

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "evals" / "results"
SMOKE_IDS = ["itsd-key-rotation", "click-exit-codes", "itsd-no-rsa"]
ATTEMPTS = 3
MAX_FAILURES_IN_A_ROW = 3
JUDGE_WORKERS = 4


class RecordLog:
    """Append-only record file. The last line for a question and system wins."""

    def __init__(self, path: Path):
        self._path = path
        self.records: dict[tuple[str, str], Record] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    self._remember(Record.model_validate_json(line))
                except ValueError:
                    continue  # a line cut short by an interruption

    def _remember(self, record: Record) -> None:
        self.records[record.question_id, record.system] = record

    def save(self, record: Record) -> None:
        self._remember(record)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as file:
            file.write(record.model_dump_json() + "\n")


def _digest(config: list, paths: list[Path]) -> str:
    digest = hashlib.sha256(json.dumps(config).encode())
    for path in paths:
        digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


def answer_version(settings: Settings) -> str:
    """Changes whenever answers could, so that stale ones are not reused."""
    config = [settings.openai_model, settings.embed_model, settings.max_steps, settings.max_run_seconds]
    code = sorted((ROOT / "agent").glob("*.py"))
    return _digest(config, [QUESTIONS_FILE, *code, ROOT / "evals" / "systems.py"])


def judge_version(judge_model: str) -> str:
    """Changes whenever grades could. Saved answers are then graded again."""
    return _digest([judge_model], [ROOT / "evals" / "judge.py"])


def code_version() -> str:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()

    changed = git("status", "--porcelain", "--", "agent", "evals/*.py", "evals/questions.json")
    return (git("rev-parse", "--short", "HEAD") or "unknown") + (" with local changes" if changed else "")


def collect_answers(questions: list[Question], systems: list, log: RecordLog, retry_wait_s: float = 20) -> None:
    """Ask one question at a time, so that latency is not affected by other requests."""
    failures = 0
    for index, question in enumerate(questions):
        # Alternate the order so that neither system always goes first.
        for system in systems if index % 2 == 0 else reversed(systems):
            existing = log.records.get((question.id, system.name))
            if existing and existing.output:
                continue
            record = Record(question_id=question.id, system=system.name)
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    record.output, record.error = system.answer(question), None
                    break
                except ConfigurationError:
                    raise
                except AgentError as exc:
                    record.error = str(exc)
                    if attempt < ATTEMPTS:
                        time.sleep(retry_wait_s * attempt)
            log.save(record)
            status = f"{record.output.latency_ms / 1000:.1f} s" if record.output else record.error
            print(f"[{index + 1}/{len(questions)}] {question.id} {system.name}: {status}", flush=True)
            failures = 0 if record.output else failures + 1
            if failures == MAX_FAILURES_IN_A_ROW:
                raise ModelError(f"Stopped after {failures} failures in a row. Last: {record.error}")


def grade_answers(
    questions: list[Question], log: RecordLog, model: JudgeModel, version: str = ""
) -> None:
    by_id = {q.id: q for q in questions}
    pending = [
        r for r in log.records.values()
        if r.question_id in by_id and r.output
        and not (r.judgement and r.judge_version == version)
    ]
    if pending:
        print(f"Grading {len(pending)} answers", flush=True)
    with ThreadPoolExecutor(max_workers=JUDGE_WORKERS) as pool:
        futures = {pool.submit(judge, model, by_id[r.question_id], r.output): r for r in pending}
        for future in as_completed(futures):
            record = futures[future]
            try:
                graded = {"judgement": future.result(), "judge_version": version, "error": None}
                log.save(record.model_copy(update=graded))
            except AgentError as exc:
                failed = {"judgement": None, "error": f"Grading failed: {exc}"}
                log.save(record.model_copy(update=failed))
                print(f"{record.question_id} {record.system}: grading failed: {exc}", flush=True)


def write_report(
    questions: list[Question], total: int, systems: list[str], log: RecordLog,
    settings: Settings, judge_model: str, folder: Path, name: str,
) -> dict:
    records = [
        log.records[q.id, system]
        for q in questions for system in systems if (q.id, system) in log.records
    ]
    graded = sum(r.judgement is not None for r in records)
    meta = {
        "date": date.today().isoformat(),
        "model": settings.openai_model,
        "judge_model": judge_model,
        "embed_model": settings.embed_model,
        "max_steps": settings.max_steps,
        "code_version": code_version(),
        "questions_run": len(questions),
        "questions_total": total,
        "unanswerable": sum(not q.answerable for q in questions),
        "complete": len(questions) == total and graded == total * 2,
    }
    report = build_report(meta, questions, records)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (folder / f"{name}.md").write_text(to_markdown(report), encoding="utf-8")
    return report


def check_ground_truth(questions: list[Question], settings: Settings) -> int:
    failed = 0
    for repo_id, sha in dict.fromkeys((q.repo_id, q.commit_sha) for q in questions):
        with RepoSnapshot.open(RepoRef.from_id(repo_id), sha, settings.repos_dir) as snapshot:
            for question in (q for q in questions if q.repo_id == repo_id):
                for problem in find_problems(question, snapshot):
                    failed += 1
                    print(f"{question.id}: {problem}")
    print(f"{len(questions)} questions checked, {failed} problems")
    return 1 if failed else 0


def main() -> int:
    settings = get_settings()  # loads .env, which may set JUDGE_MODEL
    parser = argparse.ArgumentParser(description="Evaluate the agent against the baseline.")
    parser.add_argument("--check", action="store_true", help="only verify the ground truth")
    parser.add_argument("--smoke", action="store_true", help="run 3 questions")
    parser.add_argument("--split", choices=["dev", "held_out", "new_repos", "fresh"], help="run only this split")
    parser.add_argument("--ids", nargs="+", help="run only these question ids")
    parser.add_argument("--systems", nargs="+", choices=["agent", "baseline"], default=["baseline", "agent"])
    parser.add_argument("--store", choices=["pinecone", "memory"], default="pinecone")
    parser.add_argument("--judge-model", default=os.environ.get("JUDGE_MODEL") or "gpt-4o")
    parser.add_argument("--fresh", action="store_true", help="ignore saved answers")
    args = parser.parse_args()

    every = load_questions()
    wanted = args.ids or (
        SMOKE_IDS if args.smoke else [q.id for q in every if args.split in (None, q.split)]
    )
    questions = [q for q in every if q.id in wanted]
    if unknown := set(wanted) - {q.id for q in every}:
        parser.error(f"unknown question ids: {', '.join(sorted(unknown))}")

    try:
        if args.check:
            return check_ground_truth(questions, settings)

        judge_model = OpenAIJudge(settings.openai_api_key, args.judge_model)
        llm = OpenAIChatModel(settings.openai_api_key, settings.openai_model)
        store = (
            InMemoryVectorStore() if args.store == "memory"
            else get_store(settings.pinecone_api_key, settings.pinecone_index)
        )
        embedder = get_embedder(settings.embed_model)
        for repo_id, sha in dict.fromkeys((q.repo_id, q.commit_sha) for q in questions):
            print(f"Preparing {repo_id}", flush=True)
            with RepoSnapshot.open(
                RepoRef.from_id(repo_id), sha, settings.repos_dir, settings.git_timeout_s
            ) as snapshot:
                index_snapshot(snapshot, store, embedder)

        path = RESULTS_DIR / f"records-{answer_version(settings)}-{args.store}.jsonl"
        if args.fresh:
            path.unlink(missing_ok=True)
        log = RecordLog(path)
        classes = {"baseline": BaselineSystem, "agent": AgentSystem}
        systems = [classes[name](settings, llm, store, embedder) for name in dict.fromkeys(args.systems)]
        collect_answers(questions, systems, log)
        grade_answers(questions, log, judge_model, judge_version(args.judge_model))
    except AgentError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    total = sum(args.split in (None, q.split) for q in every)
    name = "partial-report"
    if len(questions) == total and len(systems) == 2:
        name = f"report-{args.split}".replace("_", "-") if args.split else "report"
    report = write_report(
        questions, total, [s.name for s in systems], log, settings, args.judge_model, RESULTS_DIR, name
    )
    print(f"\n{summary_table(report)}\n\nSaved evals/results/{name}.md and {name}.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
