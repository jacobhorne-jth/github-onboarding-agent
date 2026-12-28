# Evaluation report

30 questions (9 unanswerable) on 2026-12-28. Answers: `gpt-4o-mini`. Judge: `gpt-4o`. Code: `e496fc0`.

Dev questions were used to find and fix weaknesses in the agent, so those scores are partly tuned. Held-out questions were written before the fixes and did not guide them. New repos were added after the agent was finished, and their questions did not guide it either.

| Metric | New repos: single-shot baseline | New repos: agent |
|---|---:|---:|
| Fully correct answers | 33% (7/21) | 71% (15/21) |
| Key facts covered | 40% (18/45) | 78% (35/45) |
| Answers with a contradiction | 0% (0/21) | 5% (1/21) |
| Abstention precision | 0% (0/4) | 90% (9/10) |
| Abstention recall | 0% (0/9) | 100% (9/9) |
| Cited statements fully supported | 78% (142/183) | 84% (56/67) |
| Statements with a citation | 61% (183/302) | 100% (67/67) |
| Median latency | 6.9 s | 10.8 s |
| 95th percentile latency | 9.1 s | 19.8 s |
| Mean cost per question | $0.0008 | $0.0027 |

## New repos: correct answers by category

| Category | Single-shot baseline | Agent |
|---|---:|---:|
| flow | 2/8 | 6/8 |
| detail | 5/10 | 8/10 |
| history | 0/3 | 1/3 |
| unanswerable | 0/9 | 9/9 |

## New repos: every question

| Question | Single-shot baseline | Agent |
|---|---|---|
| How does the default query builder turn its nodes into the final query? | incorrect, declined | correct, 4/5 supported |
| What makes a character count as legendary? | incorrect, 7/8 supported | correct, 4/4 supported |
| When does the characters index query join another table, and what kind of join does it use? | correct, 4/5 supported | correct, 2/3 supported |
| What are the default limit and sort order of the characters index query? | correct, 5/5 supported | correct, 2/2 supported |
| What happens if I add something to a builder that is not the right type of node? | incorrect, 7/8 supported | correct, 1/2 supported |
| How does the Not node negate a condition, and when is it valid? | partial, 5/5 supported | correct, 2/2 supported |
| Who first added the query builder, and when? | incorrect, 5/8 supported | partial, 0/1 supported |
| How are query results cached in Redis? | incorrect, 8/8 supported | correct, declined |
| How does cursor-based pagination work here? | incorrect, 8/9 supported | correct, declined |
| Which GraphQL mutations does the app define? | incorrect, 7/8 supported | correct, declined |
| How does ViewComponent choose which template to render when a component has several variants or formats? | incorrect, declined | incorrect, 5/6 supported |
| What happens inside render_in before a component's template is rendered? | partial, 4/5 supported | partial, 3/4 supported |
| What happens if I pass with_collection an object that is not a collection? | correct, 3/4 supported | correct, 4/4 supported |
| What happens if I give a slot both a block and with_content? | incorrect, 4/5 supported | correct, 1/2 supported |
| Which slot names are reserved? | incorrect, 4/4 supported | partial, 3/4 supported |
| Can a component have both a template file and an inline call method? | correct, 1/1 supported | correct, 2/2 supported |
| Who added the around_render lifecycle method, and when? | incorrect, declined | incorrect, declined |
| How do I export a component as a PDF? | incorrect, 8/8 supported | correct, declined |
| How do components declare the GraphQL data they need? | incorrect, 8/10 supported | correct, declined |
| Where are image thumbnails generated? | incorrect, 6/9 supported | correct, declined |
| How does NumericDiff calculate its score? | partial, 1/3 supported | correct, 4/4 supported |
| How does EmbeddingSimilarity turn a similarity into a score, and what is the default minimum? | correct, 1/1 supported | correct, 4/5 supported |
| How does ListContains score two lists of different lengths? | correct, 3/7 supported | correct, 6/7 supported |
| How does JSONDiff compare nested objects and arrays? | incorrect, 3/4 supported | correct, 5/5 supported |
| Does ValidJSON accept a plain number such as 42 when no schema is given? | correct, 1/1 supported | partial, 1/2 supported |
| What happens if the grading model picks a choice that is not in the choice scores? | incorrect, 2/8 supported | correct, 2/2 supported |
| Who added the ExactMatch scorer, and when? | incorrect, declined | correct, 1/1 supported |
| How are scores saved to Pinecone? | incorrect, 3/5 supported | correct, declined |
| How do I schedule an evaluation to run every night with the built-in cron support? | incorrect, 8/9 supported | correct, declined |
| Which Kafka topic are results published to? | incorrect, 10/12 supported | correct, declined |

## How to read this

- **Fully correct** covers answerable questions only: every key fact is stated and none is contradicted.
- **Abstention precision** is the share of refusals that were right. **Recall** is the share of unanswerable questions that were refused. The judge has to quote the sentence that refuses, by the same rule for both systems. An answer that ignores the question is wrong, not a refusal.
- **Cited statements fully supported** is judged from the cited text alone. Partial support does not count.
- The baseline keeps the original queries, ranking and prompt, but uses the improved index. Its prompt asks for a fixed onboarding outline and never mentions refusing.
- Latency is measured one question at a time. Cost uses list prices without caching discounts, and excludes the judge.
- The sets are small, so a difference of a few questions can be chance. `report.json` has 95% intervals for every ratio.
- A model did the grading. Check a sample of verdicts in `report.json` by hand before relying on them.
