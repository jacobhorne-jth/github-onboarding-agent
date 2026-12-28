from .dataset import Question
from .metrics import Record, cost_usd, grade, refused, summarize

SPLIT_TITLES = {"dev": "Dev", "held_out": "Held-out", "new_repos": "New repos", "fresh": "Fresh"}
SYSTEM_TITLES = {"baseline": "Single-shot baseline", "agent": "Agent"}

_ROWS = [
    ("Fully correct answers", "fully_correct"),
    ("Key facts covered", "key_facts_covered"),
    ("Answers with a contradiction", "contradicted"),
    ("Abstention precision", "abstention_precision"),
    ("Abstention recall", "abstention_recall"),
    ("Cited statements fully supported", "citations_supported"),
    ("Statements with a citation", "statements_cited"),
]


def build_report(meta: dict, questions: list[Question], records: list[Record]) -> dict:
    splits = {}
    for split in SPLIT_TITLES:
        chosen = [q for q in questions if q.split == split]
        ids = {q.id for q in chosen}
        if chosen:
            splits[split] = _build_split(
                meta, chosen, [r for r in records if r.question_id in ids]
            )
    return {"meta": meta, "splits": splits}


def _build_split(meta: dict, questions: list[Question], records: list[Record]) -> dict:
    by_id = {q.id: q for q in questions}
    systems = [name for name in SYSTEM_TITLES if any(r.system == name for r in records)]
    categories = list(dict.fromkeys(q.category for q in questions))

    def select(system: str, category: str | None = None) -> list[Record]:
        return [
            r for r in records
            if r.system == system and category in (None, by_id[r.question_id].category)
        ]

    return {
        "size": len(questions),
        "summary": {name: summarize(by_id, select(name), meta["model"]) for name in systems},
        "categories": {
            category: {name: _tally(by_id, select(name, category)) for name in systems}
            for category in categories
        },
        "questions": [
            {
                **question.model_dump(
                    include={"id", "repo_id", "category", "query", "answerable", "key_facts"}
                ),
                "results": {
                    r.system: _detail(question, r, meta["model"])
                    for r in records
                    if r.question_id == question.id
                },
            }
            for question in questions
        ],
    }


def _tally(by_id: dict[str, Question], records: list[Record]) -> dict:
    scored = [r for r in records if r.judgement]
    correct = sum(grade(by_id[r.question_id], r.judgement) == "correct" for r in scored)
    return {"correct": correct, "total": len(scored)}


def _detail(question: Question, record: Record, model: str) -> dict:
    if not record.output or not record.judgement:
        return {"error": record.error or "Not graded."}
    output, judgement = record.output, record.judgement
    return {
        "grade": grade(question, judgement),
        "declined": refused(judgement),
        "refusal_quote": judgement.refusal_quote,
        "facts_covered": judgement.facts_covered,
        "contradictions": judgement.contradictions,
        "answer": output.answer,
        "claims": [
            {"text": claim.text, "sources": [*claim.evidence, *claim.invalid_references], "verdict": verdict}
            for claim, verdict in zip(output.claims, judgement.claim_verdicts)
        ],
        "stop_reason": output.stop_reason,
        "latency_ms": output.latency_ms,
        "model_calls": output.model_calls,
        "tool_calls": output.tool_calls,
        "tokens": output.input_tokens + output.output_tokens,
        "cost_usd": cost_usd(model, output.input_tokens, output.output_tokens),
    }


def _show_ratio(value: dict) -> str:
    if value["value"] is None:
        return "n/a"
    return f"{value['value']:.0%} ({value['count']}/{value['total']})"


def _show_seconds(latency: dict | None, key: str) -> str:
    return f"{latency[key] / 1000:.1f} s" if latency else "n/a"


def _show_cost(cost: float | None) -> str:
    return "n/a" if cost is None else f"${cost:.4f}"


def summary_table(report: dict) -> str:
    """The headline table, ready to paste into the README."""
    columns = {
        f"{SPLIT_TITLES[split]}: {SYSTEM_TITLES[system].lower()}": summary
        for split, data in report["splits"].items()
        for system, summary in data["summary"].items()
    }
    lines = ["| Metric | " + " | ".join(columns) + " |", "|---|" + "---:|" * len(columns)]

    def row(title: str, cells: list[str]) -> None:
        lines.append(f"| {title} | " + " | ".join(cells) + " |")

    summaries = columns.values()
    for title, key in _ROWS:
        row(title, [_show_ratio(s[key]) for s in summaries])
    row("Median latency", [_show_seconds(s["latency_ms"], "p50") for s in summaries])
    row("95th percentile latency", [_show_seconds(s["latency_ms"], "p95") for s in summaries])
    row("Mean cost per question", [_show_cost(s["cost_usd_mean"]) for s in summaries])
    if any(s["failed"] for s in summaries):
        row("Failed questions (not scored)", [str(s["failed"]) for s in summaries])
    return "\n".join(lines)


def to_markdown(report: dict) -> str:
    meta = report["meta"]
    parts = ["# Evaluation report", ""]
    if not meta["complete"]:
        parts += [
            f"> Partial run: {meta['questions_run']} of {meta['questions_total']} questions, "
            "or some of them failed. Do not publish these numbers.",
            "",
        ]
    parts += [
        f"{meta['questions_run']} questions ({meta['unanswerable']} unanswerable) on {meta['date']}. "
        f"Answers: `{meta['model']}`. Judge: `{meta['judge_model']}`. Code: `{meta['code_version']}`.",
        "",
        "Dev questions were used to find and fix weaknesses in the agent, so those scores are "
        "partly tuned. Held-out questions were written before the fixes and did not guide them. New "
        "repos were unseen when first measured, and then guided a second round of changes. Fresh "
        "questions were written before that round and did not guide it.",
        "",
        summary_table(report),
    ]
    for split, data in report["splits"].items():
        parts += _split_details(SPLIT_TITLES[split], data)
    parts += [
        "",
        "## How to read this",
        "",
        "- **Fully correct** covers answerable questions only: every key fact is stated and none is contradicted.",
        "- **Abstention precision** is the share of refusals that were right. **Recall** is the share of unanswerable questions that were refused. The judge has to quote the sentence that refuses, by the same rule for both systems. An answer that ignores the question is wrong, not a refusal.",
        "- **Cited statements fully supported** is judged from the cited text alone. Partial support does not count.",
        "- The baseline keeps the original queries, ranking and prompt, but uses the improved index. Its prompt asks for a fixed onboarding outline and never mentions refusing.",
        "- Each run asks one question at a time. A long evaluation can be split over a few parallel runs, which may add a little latency. Cost uses list prices without caching discounts, and excludes the judge.",
        "- The sets are small, so a difference of a few questions can be chance. `report.json` has 95% intervals for every ratio.",
        "- A model did the grading. Check a sample of verdicts in `report.json` by hand before relying on them.",
        "",
    ]
    return "\n".join(parts)


def _split_details(title: str, data: dict) -> list[str]:
    systems = list(data["summary"])
    header = " | ".join(SYSTEM_TITLES[s] for s in systems)
    parts = ["", f"## {title}: correct answers by category", "", f"| Category | {header} |",
             "|---|" + "---:|" * len(systems)]
    for category, tallies in data["categories"].items():
        cells = [f"{tallies[s]['correct']}/{tallies[s]['total']}" for s in systems]
        parts.append(f"| {category} | " + " | ".join(cells) + " |")
    parts += ["", f"## {title}: every question", "", f"| Question | {header} |",
              "|---|" + "---|" * len(systems)]
    for question in data["questions"]:
        cells = [_cell(question["results"].get(s, {"error": "Not run."})) for s in systems]
        parts.append(f"| {question['query']} | " + " | ".join(cells) + " |")
    return parts


def _cell(result: dict) -> str:
    if "error" in result:
        return "failed"
    text = result["grade"]
    if result["declined"]:
        text += ", declined"
    elif result["claims"]:
        supported = sum(c["verdict"] == "supported" for c in result["claims"])
        text += f", {supported}/{len(result['claims'])} supported"
    return text
