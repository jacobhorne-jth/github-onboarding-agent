import math
import statistics
from typing import Literal

from pydantic import BaseModel

from .dataset import Question
from .judge import Judgement
from .systems import SystemOutput

# USD per million input and output tokens, without cached-input discounts.
PRICES = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
}

Grade = Literal["correct", "partial", "incorrect"]


class Record(BaseModel):
    """One system's answer to one question, and its grading."""

    question_id: str
    system: str
    output: SystemOutput | None = None
    judgement: Judgement | None = None
    judge_version: str | None = None
    error: str | None = None


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    if model not in PRICES:
        return None
    price_in, price_out = PRICES[model]
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def refused(judgement: Judgement) -> bool:
    """An answer that states key facts is not a refusal, even if it rules something out."""
    return bool(judgement.refusal_quote) and not any(judgement.facts_covered)


def grade(question: Question, judgement: Judgement) -> Grade:
    """Correct needs every key fact and no contradiction, or a refusal if unanswerable."""
    if not question.answerable:
        return "correct" if refused(judgement) else "incorrect"
    if not any(judgement.facts_covered):
        return "incorrect"
    if all(judgement.facts_covered) and not judgement.contradictions:
        return "correct"
    return "partial"


def ratio(count: int, total: int) -> dict:
    """A proportion with its 95% Wilson interval."""
    if not total:
        return {"count": 0, "total": 0, "value": None, "low": None, "high": None}
    z, p = 1.96, count / total
    scale = 1 + z * z / total
    center = (p + z * z / (2 * total)) / scale
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / scale
    return {
        "count": count,
        "total": total,
        "value": round(p, 4),
        "low": round(max(0.0, center - margin), 4),
        "high": round(min(1.0, center + margin), 4),
    }


def _percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(share * len(ordered)) - 1)]


def summarize(questions: dict[str, Question], records: list[Record], model: str) -> dict:
    """Aggregate one system's records. Failed questions are counted, not scored."""
    done = [r for r in records if r.output and r.judgement]
    answerable = [r for r in done if questions[r.question_id].answerable]
    grades = [grade(questions[r.question_id], r.judgement) for r in answerable]
    facts = [covered for r in answerable for covered in r.judgement.facts_covered]

    declined = [r for r in done if refused(r.judgement)]
    should_decline = [r for r in done if not questions[r.question_id].answerable]
    rightly_declined = [r for r in declined if not questions[r.question_id].answerable]

    verdicts = [v for r in done for v in r.judgement.claim_verdicts]
    uncited = sum(r.output.uncited_statements for r in done)
    summary = {
        "questions": len(records),
        "failed": len(records) - len(done),
        "fully_correct": ratio(grades.count("correct"), len(grades)),
        "partially_correct": ratio(grades.count("partial"), len(grades)),
        "key_facts_covered": ratio(sum(facts), len(facts)),
        "contradicted": ratio(sum(bool(r.judgement.contradictions) for r in answerable), len(answerable)),
        "abstention_precision": ratio(len(rightly_declined), len(declined)),
        "abstention_recall": ratio(len(rightly_declined), len(should_decline)),
        "citations_supported": ratio(verdicts.count("supported"), len(verdicts)),
        "citations_partial": ratio(verdicts.count("partial"), len(verdicts)),
        "statements_cited": ratio(len(verdicts), len(verdicts) + uncited),
    }
    if not done:
        return summary | {"latency_ms": None, "tokens_mean": None, "cost_usd_mean": None}
    latencies = [r.output.latency_ms for r in done]
    costs = [cost_usd(model, r.output.input_tokens, r.output.output_tokens) for r in done]
    return summary | {
        "latency_ms": {
            "mean": round(statistics.mean(latencies)),
            "p50": round(statistics.median(latencies)),
            "p95": round(_percentile(latencies, 0.95)),
        },
        "tokens_mean": round(
            statistics.mean(r.output.input_tokens + r.output.output_tokens for r in done)
        ),
        "model_calls_mean": round(statistics.mean(r.output.model_calls for r in done), 1),
        "cost_usd_mean": None if None in costs else round(statistics.mean(costs), 6),
    }
