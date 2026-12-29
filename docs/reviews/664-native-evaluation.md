# Independent acceptance evaluation

Refs coreyfloyd/hippocampus#664.
Identity: native-664-eval-20261229.
Candidate: f8de4d2c5754d1b8f6b6cb1dca869b7b6a665502.
Base: 05ae68f. Release verdict: PASS for the bounded repair, pending operator PR/CI gates.

## Acceptance criteria

- AC1 — PASS: loaders after keep-warm, timed-checkpoint and scheduled durable-pass prompts preserve the activity key for Claude metadata, Codex event messages and Codex user response items. Wrapped durable prompts also preserve it. (validated: nine two-wake cases and independent disposable-transcript probe)
- AC2 — PASS: productive first wake checkpoints; loader-only second wake returns checkpoint=false and enabled=false across all three transcript shapes and all three pass types. (validated: test_loader_only_second_wake_is_empty, nine cases)
- AC3 — PASS: real incoming work ends pass exclusion; subsequent loaders and loaders outside passes change the activity key. Real work also restores durable activity. (validated: new regressions, existing durable-due controls and independent probe)
- AC4 — PASS: existing durable-pass exclusion remains correct. No thresholds, scheduling, filing, configuration or live deployment behavior changed. (validated: complete four-file candidate diff, durable-due tests and caller trace)

## Independent verification

- `git rev-parse HEAD`: candidate above before and after checks; no mismatch.
- `PYTHONDONTWRITEBYTECODE=1 UV_CACHE_DIR=/tmp/hipp664-uv uv run --with pytest python -B -m pytest -q -p no:cacheprovider tests/test_keep_warm.py tests/test_durable_due.py`: 228 passed, 12 skipped, 26.45 seconds, exit 0.
- `PYTHONDONTWRITEBYTECODE=1 python3 -B -` inline independent probe: 75 assertions passed, exit 0. Disposable transcript per shape; four pass forms including nested pasted-content/relay wrapper; injected context, assistant output, malformed JSON and non-object rows; preserved raw reader; real follow-up; outside-pass loader; invalid message payload returns unknown activity.
- `git diff --check`: exit 0.
- `python3 -B scripts/generate-release-metadata.py --check`: exit 0.
- `python3 -B tests/test-fold-names.py`: 5 passed, exit 0.
- `python3 -B tests/test-public-docs.py`: 14 run, 1 skipped, exit 0.
- `python3 -B scripts/check-skill-surface.py skills`: exit 0.

All command results above were observed independently during this evaluation.

## Consumer and rubric assessment

Default incoming_events remains unfiltered; incoming_messages, maintenance_only and keep_warm enablement retain their existing inputs. Only activity_key opts into pass-aware reads. last_activity uses the extracted identical loader predicate. The probe confirms the default reader still returns loader notices. Malformed JSON/non-object rows do not create activity; invalid payload yields unknown activity, which keep_warm_wake treats as nonproductive. (validated: all repository callers, full changed functions, focused tests and independent probe)

Applicable runtime rubric scores: isolation 8/10 (temporary test paths and mocked timer launch); fail-mode correctness 8/10 (unknown activity does not authorize checkpoint); shell boundary 8/10 (Python-only logic); determinism 8/10 (fixed recognition rules); cross-seam fidelity 8/10 (both transcript adapters and default consumers exercised); on-demand execution 8/10 (existing bounded wake state machine); extractability 8/10 (no new personal coupling); observability 8/10 (existing wake results preserved); architecture adherence 8/10 (shared existing recognition); test quality 8/10 (two-wake behavior and negative controls). (inferred: inspected diff and fresh verification above)

Deploy parity, new shell portability and outward system-of-record emissions are not applicable to this bounded candidate: no deployment, shell or outward emission changes. Shared Python implementation supplies both harnesses. No new dependency or persistent process. One sequential transcript scan remains. (validated: candidate diff and caller trace)

## Findings and limits

No actionable findings; all approved acceptance criteria pass. (inferred: independent evidence above)

Read live ticket body/comments, repository instructions and glossary, interface change, implementation evidence, reviewer report, complete candidate diff and relevant callers/tests. Reviewer report preserved; no implementation, commit, push, merge, label, closure or live deployment performed. Only this project report was written. Checklist consulted: delegated evaluators do not run its spine or write handoffs; operator owns wrap-up. (validated: executed actions and installed checklist scope)

Full local suite forbidden; CI remains the full gate. No live installed-harness or scheduler check performed. This verdict establishes candidate acceptance, not deployment readiness on a live node.
