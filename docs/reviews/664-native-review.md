# Independent review: loader activity repair

Refs coreyfloyd/hippocampus#664.
Review identity: native-664-review-20261229.
Examined HEAD: f8de4d2c5754d1b8f6b6cb1dca869b7b6a665502.
Base: 05ae68f. Verdict: PASS.

What this change does: Keep-warm excludes loader notices that continue its own wake, a timed checkpoint, or a scheduled durable pass. It shares the existing loader recognition with durable activity detection and preserves ordinary incoming-message reads. (validated: complete candidate diff and caller trace)

Safe because:

- A productive first wake followed only by loaders produces no second checkpoint for Claude Code, Codex event messages, and Codex response items. New work and loaders outside a pass remain activity. (validated: nine parameterized two-wake regressions and focused suites)
- The default incoming-events reader still includes loader notices, so maintenance-only and enablement consumers retain their inputs. Durable activity detection uses the same recognition conditions as before. (validated: all repository callers traced; raw-message assertions run for both harnesses; durable-due suite)
- Wrapped scheduled prompts, injected context, output rows, non-object JSON rows, and malformed JSON lines preserve the prior activity key within the pass. Invalid message payloads return unknown activity rather than productive activity. Real follow-ups end pass exclusion. (validated: 42 additional assertions against the candidate functions in disposable transcripts)

## Commands and results

- `git rev-parse HEAD`: exact examined HEAD above, checked before and after verification.
- `git diff 05ae68f..f8de4d2`: four changed files reviewed in full.
- `PYTHONDONTWRITEBYTECODE=1 UV_CACHE_DIR=/tmp/hipp664-uv uv run --with pytest python -B -m pytest -q -p no:cacheprovider tests/test_keep_warm.py tests/test_durable_due.py`: 228 passed, 12 skipped in 18.45 seconds, exit 0.
- `UV_CACHE_DIR=/tmp/hipp664-uv uv run --with pytest python -B -`: independent inline disposable-transcript probe, 42 assertions passed, exit 0. Both harnesses, five pass/wrapper forms, raw-reader preservation, real follow-up and outside-pass loaders, malformed/non-object JSON, invalid payload fail-closed. Initial system-Python attempt could not import pytest; rerun used the same pytest environment as the focused suites.
- `git diff --check`: exit 0.
- `python3 -B scripts/generate-release-metadata.py --check`: exit 0.
- `python3 -B tests/test-fold-names.py`: 5 passed, exit 0.
- `python3 -B tests/test-public-docs.py`: 14 run, 1 skipped, exit 0.
- `python3 -B scripts/check-skill-surface.py skills`: exit 0.

Read live issue body/comments, repository instructions and glossary, README, interface contract, implementation evidence, full changed functions, all callers and focused tests. Expected workload is per-session local transcript reads; the change retains one sequential scan and adds constant per-row classification. (validated: source trace)

## Findings and limits

No actionable correctness, scope, risky coverage, or minimality findings. Verdict: Ship. (inferred: reviewed behavior and passing independent evidence above)

No full local suite or live installed-harness/scheduler check; neither was authorized for this independent review. Search API returned a rate-limit error; direct live issue body/comments reads succeeded. Existing implementation report's commit-blocker section describes the earlier writer stage; candidate is now committed at the examined HEAD. (validated: command outputs and Git HEAD)

Checklist consulted at wrap. Commit, push, issue mutation, closure, and additional project-file writes remain with the operator under the explicit review brief. This review does not claim deployment or acceptance evaluation. Report is the only project file written by this reviewer.
