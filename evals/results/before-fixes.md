# Evaluation report

35 questions (8 unanswerable) on 2026-12-27. Answers: `gpt-4o-mini`. Judge: `gpt-4o`. Code: `6fb9ef0 with local changes`.

| Metric | Single-shot baseline | Agent |
|---|---:|---:|
| Fully correct answers | 37% (10/27) | 67% (18/27) |
| Key facts covered | 40% (25/63) | 67% (42/63) |
| Answers with a contradiction | 0% (0/27) | 0% (0/27) |
| Abstention precision | 0% (0/1) | 67% (6/9) |
| Abstention recall | 0% (0/8) | 75% (6/8) |
| Cited statements fully supported | 72% (124/173) | 69% (41/59) |
| Statements with a citation | 55% (173/314) | 100% (59/59) |
| Median latency | 5.9 s | 7.2 s |
| 95th percentile latency | 7.6 s | 11.2 s |
| Mean cost per question | $0.0009 | $0.0016 |

## Correct answers by category

| Category | Single-shot baseline | Agent |
|---|---:|---:|
| flow | 2/10 | 4/10 |
| detail | 6/10 | 9/10 |
| recent | 2/5 | 3/5 |
| history | 0/2 | 2/2 |
| unanswerable | 0/8 | 6/8 |

## Every question

| Question | Single-shot baseline | Agent |
|---|---|---|
| How does a Click command go from raw arguments to calling the user's function? | incorrect, 6/7 supported | incorrect, 2/2 supported |
| How does CliRunner isolate a command while testing it? | incorrect, 6/7 supported | incorrect, 2/3 supported |
| In what order does Click look for a parameter's value when several sources provide one? | incorrect, 5/5 supported | incorrect, 2/3 supported |
| How is the environment variable name built when auto_envvar_prefix is set, and when is it used? | partial, 1/4 supported | partial, 1/2 supported |
| Which exit codes do ClickException and UsageError use? | correct, 8/10 supported | correct, 2/2 supported |
| What changes when a command is run with standalone_mode=False? | correct, 3/4 supported | correct, 3/3 supported |
| How does a Group with chain=True run its subcommands, and what does the result callback receive? | incorrect, 4/5 supported | correct, 1/2 supported |
| What does IntRange do with a value outside the range, with and without clamp? | partial, 5/5 supported | correct, 1/3 supported |
| Which shells have built-in completion support, and how would I add another one? | correct, 1/2 supported | correct, 2/2 supported |
| What does confirmation_option add, and what happens if the user declines? | correct, 3/5 supported | correct, 0/2 supported |
| What defaults does password_option set? | correct, 3/3 supported | correct, 5/5 supported |
| What happened to OptionParser in Click 9.0, and what should code that still needs it use? | incorrect, 6/7 supported | partial, 1/2 supported |
| What is the difference between capture="sys" and capture="fd" in CliRunner? | incorrect, 5/6 supported | correct, 1/2 supported |
| What is the minimum Python version at this commit, and which version was dropped for 9.0? | incorrect, declined | incorrect, declined |
| When was the context_settings parameter added to CliRunner.invoke, and by whom? | incorrect, 1/3 supported | correct, 1/2 supported |
| How does Signer.verify_signature check a signature? | incorrect, 2/4 supported | incorrect, declined |
| How do I rotate secret keys without invalidating existing tokens? | incorrect, 4/5 supported | incorrect, declined |
| What happens when a timed token has expired? | partial, 5/5 supported | partial, 2/2 supported |
| What happens if a token's timestamp is in the future when max_age is given? | correct, 5/6 supported | correct, 1/1 supported |
| Which hash and key derivation does Signer use by default? | correct, 3/4 supported | correct, 2/2 supported |
| How can I use a serialization format other than JSON? | correct, 2/2 supported | correct, 3/4 supported |
| How does URLSafeSerializer encode the payload, and when is it compressed? | partial, 4/6 supported | correct, 2/2 supported |
| Why does Signer reject some separators? | correct, 1/4 supported | correct, 2/2 supported |
| What are fallback_signers and in which forms can they be given? | partial, 3/4 supported | correct, 3/5 supported |
| Does catching BadSignature also catch an expired token and an invalid payload? | incorrect, 3/4 supported | correct, 2/2 supported |
| Why is hashlib.sha1 looked up lazily instead of at import time? | correct, 2/4 supported | correct, 0/1 supported |
| When was the deprecated __version__ code removed from the package's __init__.py, and by whom? | incorrect, 2/2 supported | correct, 0/1 supported |
| How does Click's built-in GraphQL server resolve queries? | incorrect, 5/7 supported | correct, declined |
| Where does Click implement the OAuth login flow for commands? | incorrect, 3/5 supported | correct, declined |
| How do I turn off the usage telemetry that Click sends? | incorrect, 4/6 supported | correct, declined |
| How does Click generate its completion script for Nushell? | incorrect, 5/5 supported | incorrect, 0/1 supported |
| Where is RSA public key signing implemented? | incorrect, 2/5 supported | incorrect, 0/1 supported |
| Which cipher does the library use to encrypt payloads? | incorrect, 3/5 supported | correct, declined |
| How does the token revocation list work? | incorrect, 3/6 supported | correct, declined |
| How is rate limiting of failed signature checks configured? | incorrect, 2/4 supported | correct, declined |

## How to read this

- **Fully correct** covers answerable questions only: every key fact is stated and none is contradicted.
- **Abstention precision** is the share of refusals that were right. **Recall** is the share of unanswerable questions that were refused. The judge has to quote the sentence that refuses, by the same rule for both systems. An answer that ignores the question is wrong, not a refusal.
- **Cited statements fully supported** is judged from the cited text alone. Partial support does not count.
- The baseline keeps the original queries, ranking and prompt, but uses the improved index. Its prompt asks for a fixed onboarding outline and never mentions refusing.
- Latency is measured one question at a time. Cost uses list prices without caching discounts, and excludes the judge.
- The set is small, so a difference of a few questions can be chance. `report.json` has 95% intervals for every ratio.
- A model did the grading. Check a sample of verdicts in `report.json` by hand before relying on them.
