"""The Evaluation view. It shows the saved reports in evals/results."""

import json
from pathlib import Path

import streamlit as st

from formatting import format_latency, repo_name

RESULTS_DIR = Path(__file__).resolve().parent.parent / "evals" / "results"
UNSEEN = {"fresh": "Fresh", "held_out": "Held-out"}
TUNED = {"new_repos": "New repos", "dev": "Dev"}
SPLITS = UNSEEN | TUNED
SYSTEMS = {"baseline": "baseline", "agent": "agent"}
RATIOS = {
    "Fully correct answers": "fully_correct",
    "Key facts covered": "key_facts_covered",
    "Refusals that were right": "abstention_precision",
    "Unanswerable questions refused": "abstention_recall",
    "Cited statements fully supported": "citations_supported",
    "Statements with a citation": "statements_cited",
}
MARKS = {"correct": ":green[correct]", "partial": ":orange[partial]", "incorrect": ":red[incorrect]"}


def load_report(name: str) -> dict | None:
    path = RESULTS_DIR / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def metric_rows(columns: dict[str, dict]) -> list[dict]:
    """One row per metric and one column per system and question set."""
    def ratio(value: dict) -> str:
        return "n/a" if value["value"] is None else f"{value['value']:.0%} ({value['count']}/{value['total']})"

    rows = [
        {"Metric": title} | {name: ratio(summary[key]) for name, summary in columns.items()}
        for title, key in RATIOS.items()
    ]
    rows.append({"Metric": "Median latency"} | {
        name: format_latency(s["latency_ms"]["p50"]) if s["latency_ms"] else "n/a"
        for name, s in columns.items()
    })
    rows.append({"Metric": "Mean cost per question"} | {
        name: "n/a" if s["cost_usd_mean"] is None else f"${s['cost_usd_mean']:.4f}"
        for name, s in columns.items()
    })
    return rows


def report_columns(report: dict, titles: dict[str, str]) -> dict[str, dict]:
    return {
        f"{title}: {label}": report["splits"][split]["summary"][system]
        for split, title in titles.items() if split in report["splits"]
        for system, label in SYSTEMS.items()
    }


def evaluation_page() -> None:
    report = load_report("report.json")
    if not report:
        st.info("No evaluation report has been saved yet. Run `python -m evals.run`.")
        return
    meta = report["meta"]
    st.markdown(
        f"The agent and the original single-shot pipeline answered the same "
        f"**{meta['questions_run']} questions**, {meta['unanswerable']} of them about features "
        "that do not exist."
    )
    if unseen := report_columns(report, UNSEEN):
        st.markdown("#### Questions that never guided the agent")
        st.table(metric_rows(unseen))
        st.caption(
            "Held-out questions were written before the first round of improvements, and fresh "
            "questions before the second. These are the scores to trust."
        )
    if tuned := report_columns(report, TUNED):
        st.markdown("#### Questions used to improve the agent")
        if first := load_report("new-repos-first-run.json"):
            tuned["New repos: agent, first run"] = first["splits"]["new_repos"]["summary"]["agent"]
        st.table(metric_rows(tuned))
        st.caption(
            "These scores are partly tuned. The first run on the new repositories was before their "
            "questions guided any change."
        )
    st.caption(
        f"The sets are small, so a few questions can be chance. Both systems used {meta['model']}. "
        f"Graded by {meta['judge_model']} on {meta['date']}."
    )

    st.subheader("Every question")
    left, right = st.columns(2)
    splits = [split for split in SPLITS if split in report["splits"]]
    split = left.selectbox("Question set", splits, format_func=SPLITS.get)
    only_misses = right.toggle("Only questions the agent did not get right")
    for question in report["splits"][split]["questions"]:
        results = question["results"]
        grades = {system: results.get(system, {}).get("grade") for system in SYSTEMS}
        if only_misses and grades["agent"] == "correct":
            continue
        verdicts = " · ".join(
            f"{label} {MARKS.get(grades[system], 'not graded')}" for system, label in SYSTEMS.items()
        )
        with st.expander(f"{question['query']} — {verdicts}"):
            show_question(question)


def show_question(question: dict) -> None:
    expected = "\n".join(f"- {fact}" for fact in question["key_facts"])
    if question["answerable"]:
        st.markdown(f"**{repo_name(question['repo_id'])}.** Expected facts:\n\n{expected}")
    else:
        st.markdown(f"**{repo_name(question['repo_id'])}.** Expected: decline, because this does not exist.")
    for system, column in zip(SYSTEMS, st.columns(2)):
        result = question["results"].get(system, {"error": "Not run."})
        with column.container(border=True):
            st.markdown(f"**{SYSTEMS[system].capitalize()}**")
            if "error" in result:
                st.error(result["error"])
                continue
            st.caption(f"{format_latency(result['latency_ms'])} · {result['tokens']:,} tokens")
            st.markdown(result["answer"])
