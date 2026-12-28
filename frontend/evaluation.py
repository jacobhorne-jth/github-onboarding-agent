"""The Evaluation view. It shows the saved reports in evals/results."""

import json
from pathlib import Path

import streamlit as st

from formatting import format_latency, repo_name

RESULTS_DIR = Path(__file__).resolve().parent.parent / "evals" / "results"
SPLITS = {"new_repos": "New repos", "held_out": "Held-out", "dev": "Dev"}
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


def report_columns(report: dict, before: dict | None) -> dict[str, dict]:
    columns = {
        f"{title}: {label}": report["splits"][split]["summary"][system]
        for split, title in SPLITS.items() if split in report["splits"]
        for system, label in SYSTEMS.items()
    }
    if before:
        columns["Dev: agent before fixes"] = before["summary"]["agent"]
    return columns


def evaluation_page() -> None:
    report = load_report("report.json")
    if not report:
        st.info("No evaluation report has been saved yet. Run `python -m evals.run`.")
        return
    meta = report["meta"]
    # A full run puts every question set in the main report.
    added = None if "new_repos" in report["splits"] else load_report("report-new-repos.json")
    metas = [r["meta"] for r in (report, added) if r]
    st.markdown(
        f"The agent and the original single-shot pipeline answered the same "
        f"**{sum(m['questions_run'] for m in metas)} questions**, "
        f"{sum(m['unanswerable'] for m in metas)} of them about features that do not exist."
    )
    if added:
        st.markdown("#### Repositories added after the agent was finished")
        st.table(metric_rows(report_columns(added, None)))
        st.caption(
            f"{added['meta']['questions_run']} questions about three repositories in Ruby, TypeScript "
            "and Python. They were written before the agent was run on these repositories, and it "
            f"was not changed afterwards. Graded on {added['meta']['date']}."
        )
        st.markdown("#### Original repositories")
    st.table(metric_rows(report_columns(report, load_report("before-fixes.json"))))
    st.caption(
        "Held-out questions were written before the agent was improved and did not guide the "
        "changes. Dev questions did, so those scores are partly tuned. The sets are small, so a "
        f"few questions can be chance. Answers by {meta['model']}, graded by {meta['judge_model']} "
        f"on {meta['date']}."
    )

    st.subheader("Every question")
    left, right = st.columns(2)
    results_by_split = report["splits"] | (added["splits"] if added else {})
    splits = [split for split in SPLITS if split in results_by_split]
    split = left.selectbox("Question set", splits, format_func=SPLITS.get)
    only_misses = right.toggle("Only questions the agent did not get right")
    for question in results_by_split[split]["questions"]:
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
