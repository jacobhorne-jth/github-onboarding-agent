# Evaluation report

47 questions (11 unanswerable) on 2026-12-28. Answers: `gpt-4o-mini`. Judge: `gpt-4o`. Code: `318e023`.

Dev questions were used to find and fix weaknesses in the agent, so those scores are partly tuned. Held-out questions were written before the fixes and did not guide them.

| Metric | Dev: single-shot baseline | Dev: agent | Held-out: single-shot baseline | Held-out: agent |
|---|---:|---:|---:|---:|
| Fully correct answers | 30% (8/27) | 70% (19/27) | 11% (1/9) | 67% (6/9) |
| Key facts covered | 40% (25/63) | 81% (51/63) | 33% (6/18) | 72% (13/18) |
| Answers with a contradiction | 4% (1/27) | 0% (0/27) | 0% (0/9) | 0% (0/9) |
| Abstention precision | 0% (0/3) | 100% (6/6) | 0% (0/2) | 50% (2/4) |
| Abstention recall | 0% (0/8) | 75% (6/8) | 0% (0/3) | 67% (2/3) |
| Cited statements fully supported | 72% (105/146) | 70% (70/100) | 73% (45/62) | 79% (22/28) |
| Statements with a citation | 49% (146/300) | 100% (100/100) | 59% (62/105) | 100% (28/28) |
| Median latency | 6.2 s | 12.0 s | 6.7 s | 11.3 s |
| 95th percentile latency | 7.7 s | 19.8 s | 8.2 s | 23.7 s |
| Mean cost per question | $0.0009 | $0.0033 | $0.0009 | $0.0032 |

## Dev: correct answers by category

| Category | Single-shot baseline | Agent |
|---|---:|---:|
| flow | 1/10 | 6/10 |
| detail | 5/10 | 7/10 |
| recent | 2/5 | 5/5 |
| history | 0/2 | 1/2 |
| unanswerable | 0/8 | 6/8 |

## Dev: every question

| Question | Single-shot baseline | Agent |
|---|---|---|
| How does a Click command go from raw arguments to calling the user's function? | incorrect, 7/9 supported | correct, 3/5 supported |
| How does CliRunner isolate a command while testing it? | incorrect, 5/6 supported | incorrect, 3/4 supported |
| In what order does Click look for a parameter's value when several sources provide one? | incorrect, declined | partial, 3/4 supported |
| How is the environment variable name built when auto_envvar_prefix is set, and when is it used? | incorrect, 4/5 supported | partial, 4/5 supported |
| Which exit codes do ClickException and UsageError use? | correct, 2/2 supported | correct, 0/2 supported |
| What changes when a command is run with standalone_mode=False? | partial, 2/4 supported | correct, 3/4 supported |
| How does a Group with chain=True run its subcommands, and what does the result callback receive? | incorrect, 3/4 supported | partial, 3/4 supported |
| What does IntRange do with a value outside the range, with and without clamp? | partial, 5/5 supported | correct, 1/2 supported |
| Which shells have built-in completion support, and how would I add another one? | correct, 1/2 supported | correct, 6/8 supported |
| What does confirmation_option add, and what happens if the user declines? | correct, 3/6 supported | correct, 2/2 supported |
| What defaults does password_option set? | correct, 3/6 supported | partial, 3/4 supported |
| What happened to OptionParser in Click 9.0, and what should code that still needs it use? | partial, 3/5 supported | correct, 1/2 supported |
| What is the difference between capture="sys" and capture="fd" in CliRunner? | incorrect, 4/6 supported | correct, 5/6 supported |
| What is the minimum Python version at this commit, and which version was dropped for 9.0? | incorrect, declined | correct, 2/2 supported |
| When was the context_settings parameter added to CliRunner.invoke, and by whom? | incorrect, 1/3 supported | incorrect |
| How does Signer.verify_signature check a signature? | incorrect, declined | correct, 5/6 supported |
| How do I rotate secret keys without invalidating existing tokens? | incorrect, 2/2 supported | correct, 1/3 supported |
| What happens when a timed token has expired? | partial, 5/6 supported | partial, 4/5 supported |
| What happens if a token's timestamp is in the future when max_age is given? | correct, 2/4 supported | correct, 2/2 supported |
| Which hash and key derivation does Signer use by default? | correct, 5/5 supported | correct, 3/3 supported |
| How can I use a serialization format other than JSON? | partial, 3/5 supported | correct, 1/4 supported |
| How does URLSafeSerializer encode the payload, and when is it compressed? | correct, 1/1 supported | correct, 2/2 supported |
| Why does Signer reject some separators? | partial, 0/1 supported | correct, 1/1 supported |
| What are fallback_signers and in which forms can they be given? | incorrect, 4/4 supported | partial, 4/5 supported |
| Does catching BadSignature also catch an expired token and an invalid payload? | partial, 2/4 supported | correct, 6/8 supported |
| Why is hashlib.sha1 looked up lazily instead of at import time? | correct, 0/1 supported | correct, 0/2 supported |
| When was the deprecated __version__ code removed from the package's __init__.py, and by whom? | incorrect, 3/3 supported | correct, 0/1 supported |
| How does Click's built-in GraphQL server resolve queries? | incorrect, 4/7 supported | correct, declined |
| Where does Click implement the OAuth login flow for commands? | incorrect, 3/5 supported | incorrect |
| How do I turn off the usage telemetry that Click sends? | incorrect, 3/3 supported | correct, declined |
| How does Click generate its completion script for Nushell? | incorrect, 3/5 supported | correct, declined |
| Where is RSA public key signing implemented? | incorrect, 6/7 supported | incorrect, 2/4 supported |
| Which cipher does the library use to encrypt payloads? | incorrect, 2/2 supported | correct, declined |
| How does the token revocation list work? | incorrect, 1/2 supported | correct, declined |
| How is rate limiting of failed signature checks configured? | incorrect, 3/4 supported | correct, declined |

## Held-out: correct answers by category

| Category | Single-shot baseline | Agent |
|---|---:|---:|
| flow | 0/4 | 3/4 |
| detail | 1/4 | 3/4 |
| history | 0/1 | 0/1 |
| unanswerable | 0/3 | 2/3 |

## Held-out: every question

| Question | Single-shot baseline | Agent |
|---|---|---|
| What happens when a user types a subcommand that does not exist? | partial, 1/3 supported | correct, 1/1 supported |
| How does CommandCollection find a command, and does it run the callback of the group the command came from? | partial, 5/5 supported | incorrect, declined |
| Can I use breakpoint() in a command that runs under CliRunner? | incorrect, declined | partial, 1/2 supported |
| What does CliRunner.invoke do when the command raises an unexpected exception? | incorrect, 3/6 supported | correct, 13/13 supported |
| Who first added the PowerShell completion class, and when? | incorrect, declined | incorrect, declined |
| What happens when the signature is valid but the payload cannot be deserialized? | partial, 5/6 supported | correct, 1/3 supported |
| What does loads_unsafe return, and when is it dangerous? | correct, 4/4 supported | correct, 3/3 supported |
| Which key derivation methods does Signer.derive_key support, and what does "none" do? | partial, 4/4 supported | correct, 1/1 supported |
| How does TimestampSigner add the time to a signed value, and is the timestamp protected from tampering? | incorrect, 6/6 supported | correct, 2/3 supported |
| How do I set the backoff policy for Click's automatic retries of failed commands? | incorrect, 2/2 supported | correct, declined |
| How does Click run commands that are defined with async def? | incorrect, 4/8 supported | incorrect, 0/2 supported |
| How do I configure the Redis store that keeps issued tokens? | incorrect, 5/7 supported | correct, declined |

## How to read this

- **Fully correct** covers answerable questions only: every key fact is stated and none is contradicted.
- **Abstention precision** is the share of refusals that were right. **Recall** is the share of unanswerable questions that were refused. The judge has to quote the sentence that refuses, by the same rule for both systems. An answer that ignores the question is wrong, not a refusal.
- **Cited statements fully supported** is judged from the cited text alone. Partial support does not count.
- The baseline keeps the original queries, ranking and prompt, but uses the improved index. Its prompt asks for a fixed onboarding outline and never mentions refusing.
- Latency is measured one question at a time. Cost uses list prices without caching discounts, and excludes the judge.
- The sets are small, so a difference of a few questions can be chance. `report.json` has 95% intervals for every ratio.
- A model did the grading. Check a sample of verdicts in `report.json` by hand before relying on them.
