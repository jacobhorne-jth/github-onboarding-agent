# Evaluation report

106 questions (26 unanswerable) on 2026-12-28. Answers: `gpt-6-luna`. Judge: `gpt-4o`. Code: `fc3d9bd`.

Dev questions were used to find and fix weaknesses in the agent, so those scores are partly tuned. Held-out questions were written before the fixes and did not guide them. New repos were unseen when first measured, and then guided a second round of changes. Fresh questions were written before that round and did not guide it.

| Metric | Dev: single-shot baseline | Dev: agent | Held-out: single-shot baseline | Held-out: agent | New repos: single-shot baseline | New repos: agent | Fresh: single-shot baseline | Fresh: agent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Fully correct answers | 70% (19/27) | 96% (26/27) | 67% (6/9) | 100% (9/9) | 57% (12/21) | 100% (21/21) | 48% (11/23) | 87% (20/23) |
| Key facts covered | 79% (50/63) | 98% (62/63) | 72% (13/18) | 100% (18/18) | 62% (28/45) | 100% (45/45) | 65% (33/51) | 90% (46/51) |
| Answers with a contradiction | 4% (1/27) | 0% (0/27) | 0% (0/9) | 0% (0/9) | 0% (0/21) | 0% (0/21) | 4% (1/23) | 0% (0/23) |
| Abstention precision | 70% (7/10) | 100% (7/7) | 60% (3/5) | 100% (3/3) | 62% (8/13) | 100% (8/8) | 55% (6/11) | 100% (6/6) |
| Abstention recall | 88% (7/8) | 88% (7/8) | 100% (3/3) | 100% (3/3) | 89% (8/9) | 89% (8/9) | 100% (6/6) | 100% (6/6) |
| Cited statements fully supported | 90% (303/335) | 94% (63/67) | 87% (103/118) | 91% (20/22) | 86% (240/280) | 86% (38/44) | 92% (240/262) | 87% (34/39) |
| Statements with a citation | 86% (335/389) | 100% (67/67) | 89% (118/132) | 100% (22/22) | 93% (280/301) | 100% (44/44) | 90% (262/292) | 100% (39/39) |
| Median latency | 5.1 s | 10.0 s | 4.7 s | 12.6 s | 4.4 s | 9.9 s | 4.7 s | 11.3 s |
| 95th percentile latency | 6.3 s | 19.0 s | 7.3 s | 16.2 s | 5.9 s | 17.4 s | 6.2 s | 17.3 s |
| Mean cost per question | $0.0007 | $0.0038 | $0.0007 | $0.0039 | $0.0006 | $0.0032 | $0.0006 | $0.0035 |

## Dev: correct answers by category

| Category | Single-shot baseline | Agent |
|---|---:|---:|
| flow | 5/10 | 9/10 |
| detail | 10/10 | 10/10 |
| recent | 4/5 | 5/5 |
| history | 0/2 | 2/2 |
| unanswerable | 7/8 | 7/8 |

## Dev: every question

| Question | Single-shot baseline | Agent |
|---|---|---|
| How does a Click command go from raw arguments to calling the user's function? | partial, 14/14 supported | correct, 5/5 supported |
| How does CliRunner isolate a command while testing it? | partial, 11/11 supported | partial, 3/3 supported |
| In what order does Click look for a parameter's value when several sources provide one? | partial, 7/7 supported | correct, 2/2 supported |
| How is the environment variable name built when auto_envvar_prefix is set, and when is it used? | correct, 9/10 supported | correct, 3/3 supported |
| Which exit codes do ClickException and UsageError use? | correct, 10/10 supported | correct, 1/1 supported |
| What changes when a command is run with standalone_mode=False? | correct, 5/8 supported | correct, 6/6 supported |
| How does a Group with chain=True run its subcommands, and what does the result callback receive? | partial, 8/8 supported | correct, 2/2 supported |
| What does IntRange do with a value outside the range, with and without clamp? | correct, 7/9 supported | correct, 2/2 supported |
| Which shells have built-in completion support, and how would I add another one? | correct, 5/5 supported | correct, 4/4 supported |
| What does confirmation_option add, and what happens if the user declines? | correct, 7/8 supported | correct, 2/2 supported |
| What defaults does password_option set? | correct, 6/9 supported | correct, 2/2 supported |
| What happened to OptionParser in Click 9.0, and what should code that still needs it use? | correct, 9/10 supported | correct, 2/2 supported |
| What is the difference between capture="sys" and capture="fd" in CliRunner? | correct, 10/11 supported | correct, 3/3 supported |
| What is the minimum Python version at this commit, and which version was dropped for 9.0? | incorrect, declined | correct, 2/2 supported |
| When was the context_settings parameter added to CliRunner.invoke, and by whom? | incorrect, declined | correct, 1/1 supported |
| How does Signer.verify_signature check a signature? | correct, 11/11 supported | correct, 3/4 supported |
| How do I rotate secret keys without invalidating existing tokens? | correct, 10/11 supported | correct, 3/3 supported |
| What happens when a timed token has expired? | partial, 9/10 supported | correct, 3/3 supported |
| What happens if a token's timestamp is in the future when max_age is given? | correct, 5/7 supported | correct, 1/1 supported |
| Which hash and key derivation does Signer use by default? | correct, 7/7 supported | correct, 2/2 supported |
| How can I use a serialization format other than JSON? | correct, 11/12 supported | correct, 1/2 supported |
| How does URLSafeSerializer encode the payload, and when is it compressed? | correct, 9/10 supported | correct, 1/1 supported |
| Why does Signer reject some separators? | correct, 7/10 supported | correct, 2/2 supported |
| What are fallback_signers and in which forms can they be given? | correct, 12/12 supported | correct, 3/3 supported |
| Does catching BadSignature also catch an expired token and an invalid payload? | correct, 13/13 supported | correct, 2/2 supported |
| Why is hashlib.sha1 looked up lazily instead of at import time? | correct, 6/8 supported | correct, 1/1 supported |
| When was the deprecated __version__ code removed from the package's __init__.py, and by whom? | incorrect, declined | correct, 0/1 supported |
| How does Click's built-in GraphQL server resolve queries? | correct, declined | correct, declined |
| Where does Click implement the OAuth login flow for commands? | correct, declined | incorrect |
| How do I turn off the usage telemetry that Click sends? | correct, declined | correct, declined |
| How does Click generate its completion script for Nushell? | correct, declined | correct, declined |
| Where is RSA public key signing implemented? | correct, declined | correct, declined |
| Which cipher does the library use to encrypt payloads? | incorrect, 10/10 supported | correct, declined |
| How does the token revocation list work? | correct, declined | correct, declined |
| How is rate limiting of failed signature checks configured? | correct, declined | correct, declined |

## Held-out: correct answers by category

| Category | Single-shot baseline | Agent |
|---|---:|---:|
| flow | 3/4 | 4/4 |
| detail | 3/4 | 4/4 |
| history | 0/1 | 1/1 |
| unanswerable | 3/3 | 3/3 |

## Held-out: every question

| Question | Single-shot baseline | Agent |
|---|---|---|
| What happens when a user types a subcommand that does not exist? | partial, 8/9 supported | correct, 2/2 supported |
| How does CommandCollection find a command, and does it run the callback of the group the command came from? | correct, 8/9 supported | correct, 2/2 supported |
| Can I use breakpoint() in a command that runs under CliRunner? | incorrect, declined | correct, 3/3 supported |
| What does CliRunner.invoke do when the command raises an unexpected exception? | correct, 10/10 supported | correct, 2/2 supported |
| Who first added the PowerShell completion class, and when? | incorrect, declined | correct, 0/1 supported |
| What happens when the signature is valid but the payload cannot be deserialized? | correct, 9/10 supported | correct, 3/3 supported |
| What does loads_unsafe return, and when is it dangerous? | correct, 9/10 supported | correct, 2/2 supported |
| Which key derivation methods does Signer.derive_key support, and what does "none" do? | correct, 9/10 supported | correct, 2/2 supported |
| How does TimestampSigner add the time to a signed value, and is the timestamp protected from tampering? | correct, 9/11 supported | correct, 2/2 supported |
| How do I set the backoff policy for Click's automatic retries of failed commands? | correct, declined | correct, declined |
| How does Click run commands that are defined with async def? | correct, declined | correct, declined |
| How do I configure the Redis store that keeps issued tokens? | correct, declined | correct, declined |

## New repos: correct answers by category

| Category | Single-shot baseline | Agent |
|---|---:|---:|
| flow | 4/8 | 8/8 |
| detail | 8/10 | 10/10 |
| history | 0/3 | 3/3 |
| unanswerable | 8/9 | 8/9 |

## New repos: every question

| Question | Single-shot baseline | Agent |
|---|---|---|
| How does the default query builder turn its nodes into the final query? | correct, 13/15 supported | correct, 3/3 supported |
| What makes a character count as legendary? | incorrect, declined | correct, 2/2 supported |
| When does the characters index query join another table, and what kind of join does it use? | correct, 11/12 supported | correct, 0/1 supported |
| What are the default limit and sort order of the characters index query? | correct, 1/1 supported | correct, 1/1 supported |
| What happens if I add something to a builder that is not the right type of node? | correct, 8/11 supported | correct, 2/2 supported |
| How does the Not node negate a condition, and when is it valid? | correct, 12/12 supported | correct, 3/3 supported |
| Who first added the query builder, and when? | incorrect, 8/10 supported | correct, 1/1 supported |
| How are query results cached in Redis? | correct, declined | correct, declined |
| How does cursor-based pagination work here? | correct, declined | correct, declined |
| Which GraphQL mutations does the app define? | correct, declined | correct, declined |
| How does ViewComponent choose which template to render when a component has several variants or formats? | incorrect, 7/8 supported | correct, 6/6 supported |
| What happens inside render_in before a component's template is rendered? | partial, 11/11 supported | correct, 2/2 supported |
| What happens if I pass with_collection an object that is not a collection? | correct, 6/8 supported | correct, 2/2 supported |
| What happens if I give a slot both a block and with_content? | incorrect, declined | correct, 1/2 supported |
| Which slot names are reserved? | incorrect, declined | correct, 1/1 supported |
| Can a component have both a template file and an inline call method? | correct, 8/9 supported | correct, 1/2 supported |
| Who added the around_render lifecycle method, and when? | incorrect, 6/7 supported | correct, 1/1 supported |
| How do I export a component as a PDF? | correct, declined | correct, declined |
| How do components declare the GraphQL data they need? | incorrect, 8/9 supported | correct, declined |
| Where are image thumbnails generated? | correct, declined | incorrect |
| How does NumericDiff calculate its score? | correct, 8/9 supported | correct, 1/1 supported |
| How does EmbeddingSimilarity turn a similarity into a score, and what is the default minimum? | correct, 2/2 supported | correct, 1/1 supported |
| How does ListContains score two lists of different lengths? | correct, 9/12 supported | correct, 2/3 supported |
| How does JSONDiff compare nested objects and arrays? | correct, 8/12 supported | correct, 4/5 supported |
| Does ValidJSON accept a plain number such as 42 when no schema is given? | correct, 5/5 supported | correct, 0/1 supported |
| What happens if the grading model picks a choice that is not in the choice scores? | incorrect, declined | correct, 2/2 supported |
| Who added the ExactMatch scorer, and when? | incorrect, declined | correct, 1/1 supported |
| How are scores saved to Pinecone? | correct, declined | correct, declined |
| How do I schedule an evaluation to run every night with the built-in cron support? | correct, declined | correct, declined |
| Which Kafka topic are results published to? | correct, declined | correct, declined |

## Fresh: correct answers by category

| Category | Single-shot baseline | Agent |
|---|---:|---:|
| flow | 4/7 | 5/7 |
| detail | 7/10 | 9/10 |
| history | 0/6 | 6/6 |
| unanswerable | 6/6 | 6/6 |

## Fresh: every question

| Question | Single-shot baseline | Agent |
|---|---|---|
| How does the builder for where clauses combine its nodes, and what happens when none of them is valid? | correct, 11/11 supported | correct, 1/2 supported |
| How does the campaign time window filter behave when only one of the two dates is given? | correct, 11/12 supported | partial, 0/1 supported |
| Which columns does the campaigns index query select, and does it remove duplicates? | correct, 9/10 supported | correct, 1/1 supported |
| What is the default limit of the character spells query, and what does it join? | correct, 9/9 supported | correct, 1/1 supported |
| Who added the Legendary node, and when? | incorrect, declined | correct, 0/1 supported |
| How are JWT tokens validated on each request? | correct, declined | correct, declined |
| What does a component get when it reads a slot that was never set? | incorrect, 1/1 supported | correct, 1/2 supported |
| What is passed to the component for each item when a collection is rendered? | partial, 6/6 supported | incorrect, 1/1 supported |
| What happens if the same component instance is rendered twice? | correct, 5/5 supported | correct, 2/2 supported |
| What happens if a single polymorphic slot is set a second time? | incorrect, declined | correct, 2/2 supported |
| Which event does ViewComponent send when it renders with instrumentation, what is in the payload, and is it always sent? | correct, 6/8 supported | correct, 2/2 supported |
| What happens if a component calls helpers in its initializer? | partial, 9/9 supported | correct, 1/1 supported |
| How is a slot that is defined with a lambda evaluated? | correct, 7/9 supported | correct, 5/5 supported |
| Who introduced render_parent, and when? | partial, 7/7 supported | correct, 1/1 supported |
| When was the option to strip trailing whitespace from templates added, and by whom? | partial, 9/10 supported | correct, 1/1 supported |
| How do I hydrate a component with Vue in the browser? | correct, declined | correct, declined |
| How are components sent as emails through SendGrid? | correct, declined | correct, declined |
| In the TypeScript library, how is it decided which OpenAI client a scorer uses? | correct, 7/8 supported | partial, 3/3 supported |
| In the TypeScript library, which API key is used for the Braintrust gateway when none is passed in? | partial, 9/9 supported | correct, 1/1 supported |
| What score does each Factuality choice give? | correct, 9/11 supported | correct, 1/1 supported |
| How does an LLM classifier built from a template decide which model to use? | correct, 9/11 supported | correct, 2/2 supported |
| Do LLM classifiers ask for reasoning by default, and what changes in the request when they do? | partial, 8/11 supported | correct, 3/3 supported |
| How does the Levenshtein scorer turn an edit distance into a score? | correct, 3/4 supported | correct, 1/1 supported |
| Who added the ValidJSON scorer, and when? | incorrect, declined | correct, 1/1 supported |
| How are scores streamed to clients over WebSockets? | correct, declined | correct, declined |
| How do I index evaluation results in Elasticsearch? | correct, declined | correct, declined |
| Who added ParameterSource, and when? | incorrect, declined | correct, 0/1 supported |
| Who first added the progressbar function, and when? | incorrect, declined | correct, 1/1 supported |
| Which usage telemetry does Click collect, and how do I turn it off? | correct, declined | correct, declined |

## How to read this

- **Fully correct** covers answerable questions only: every key fact is stated and none is contradicted.
- **Abstention precision** is the share of refusals that were right. **Recall** is the share of unanswerable questions that were refused. The judge has to quote the sentence that refuses, by the same rule for both systems. An answer that ignores the question is wrong, not a refusal.
- **Cited statements fully supported** is judged from the cited text alone. Partial support does not count.
- The baseline keeps the original queries, ranking and prompt, but uses the improved index. Its prompt asks for a fixed onboarding outline and never mentions refusing.
- Each run asks one question at a time. A long evaluation can be split over a few parallel runs, which may add a little latency. Cost uses list prices without caching discounts, and excludes the judge.
- The sets are small, so a difference of a few questions can be chance. `report.json` has 95% intervals for every ratio.
- A model did the grading. Check a sample of verdicts in `report.json` by hand before relying on them.
