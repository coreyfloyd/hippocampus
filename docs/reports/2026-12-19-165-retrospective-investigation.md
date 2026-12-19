# Retrospective investigation: repeated lesson identities

Date: 2026-12-19. Investigation only; no implementation changes.

## Problem and result

Rows with different assessment indices but one session item identity could be processed independently, violating one decision per lesson. The merged implementation collapses those rows within one call, using the lowest index. Retain that approved behavior. (validated: [original issue](https://github.com/coreyfloyd/hippocampus/issues/165), [PR 535](https://github.com/coreyfloyd/hippocampus/pull/535), before/after source and controlled regression runs.)

This retrospective supplies an acceptance specification for the existing fix, not a new design or authorization to rebuild. The issue remains closed; scope/status belong to the assigning controller.

## Sources and contract

- F1 — [Parent issue 99](https://github.com/coreyfloyd/hippocampus/issues/99) requires one commit per applied lesson, skipped lessons dropped, failures carried, and identical behavior in both tools. Its November 6 conditional pass explicitly created issue 165 among its follow-ups. (validated: live issue body/comments.)
- F2 — [Issue 165](https://github.com/coreyfloyd/hippocampus/issues/165) permits collapse or refusal before application. PR 535 chose collapse, documented lowest-index precedence, and merged as `749f90f598bf826591e919f1f33fae4e3b42256e`. This is recorded implementation acceptance; no separately authored maintainer approval of the tie-break was located in the issue/PR comments read. (validated: live issue/PR records.)
- F3 — Session item identity is `(session_id, produced_at, type, context)`, not index or disposition: `scripts/lib/handoff.py:1050–1066`. The glossary describes retained/inherited items keeping original identity: `docs/glossary.md:188–211`. (validated: current source.)
- F4 — [Related issue 522](https://github.com/coreyfloyd/hippocampus/issues/522), merged by [PR 534](https://github.com/coreyfloyd/hippocampus/pull/534) as `382d6ab`, handles distinct sweep batches and copy-wide judgments. Sweep calls lesson application with one row per call at `scripts/lib/sweep.py:1392`. Within-call collapse alone cannot deduplicate independently submitted calls under separate ledgers. (validated: issue history and caller source.)

## Cause investigation

H1 — Missing within-call identity tracking: confirmed. `apply` loaded `known` outcomes once before the processing loop, rejected repeated indices, then looked up each item's identity in that unchanged snapshot. Recording the first row's new outcome did not update the snapshot. A second index with the same identity was therefore processed independently. The merged change adds `first` and `copies` dictionaries before application and propagates settlement/annotation afterward. See `scripts/lib/lessons.py:610–620, 675–695, 779–804` on current checkout. (validated: merge diff and synthetic before/after regression.)

H2 — Different disposition means different identity: refuted for the tested pair. Only the disposition differs between the two input items; identity excludes it, yet pre-fix output changes when the second row is processed. (validated: identity definition and test fixture.)

H3 — Repeated indices bypass validation: refuted for valid duplicate-index fixtures. Repeated indices already fail before application; different indices sharing an identity bypassed that guard. (validated: source and current duplicate-index tests.)

The original issue reports two commits and a duplicate line. The later operational comment reports 19 commits of one lesson. Neither historical live execution was replayed or inspected here. PR 535 explicitly says it did not confirm the path behind the 19 commits. Our immediate-pre-fix synthetic case instead produces one delivered commit with the later copy's text, and a skip/apply conflict ends as applied. The confirmed cause is independent processing of one identity; historical commit multiplicity and the exact operational incident path remain unverified. (validated: test failures and PR qualification; inferred: the cause explains the class of incorrect processing, not every historical incident.)

## Retrospective acceptance specification

These criteria restate issue 165's permitted collapse and PR 535's shipped semantics, within parent issue 99's contracts.

- A1 — All assessed indices sharing one valid session item identity form one lesson within the call. Lowest numeric index supplies the decision even when rows arrive in another order. Distinct identities remain independent. (validated: sorted-row loop and identity map.)
- A2 — When that decision applies an ordinary writable lesson, execute its change once and expose one latest outcome; copies settle consistently. In a controlled tracked Git target with successful delivery, exactly one new commit contains that selected edit and excludes the later copy's edit. (validated: merged and current regression tests.)
- A3 — When that decision skips, drop assessed copies, retain one dropped outcome with the selected reason, and apply none of the later copy's edit. (validated: merged and current regression tests.)
- A4 — Continue validating every supplied row before processing: malformed edits and repeated indices remain errors, including on rows that would later be ignored as copies. (validated: validation precedes collapse; current malformed-edit/duplicate-index tests.)
- A5 — Preserve existing failure and ask handling: a failed selected operation stays carried without trying an alternate copy; annotations from the selected row propagate to copies and ask queues are created for the selected row only. Ordinary lessons with no row remain carried. (validated: source inspection; duplicate-specific failure/ask cases not executed.)
- A6 — Apply the same contract in Claude Code and Codex; do not extend this ticket into sweep batching, global content matching, changed approval policy or new precedence rules. (validated: shared implementation, both tool fixture runs, original scope.)

## Controlled evidence and test specifications

Temporary Git repositories, local bare remotes and isolated profile/ledger/state directories supplied all mutable test data. No live lesson application, network delivery, installation or record retries were performed. An existing Python environment supplied pytest; plain system Python lacked pytest, and the runtime wrapper could not access its cache. Neither prerequisite failure counted as a test result. (validated: command outputs and test fixtures.)

E1 — Archived `749f90f^1` (immediate parent `382d6ab`) into temporary storage, copied the two regression tests from `749f90f`, then ran `python -m pytest -q -p no:cacheprovider tests/test_auto_apply_lessons.py -k copies`: **4 failed, 172 deselected**. The apply cases failed because delivered content was the later row's text; skip cases failed because the latest outcome was applied instead of dropped. Both tool fixtures failed. (validated: captured pytest output.)

E2 — Same tests and command on a temporary archive of `749f90f`: **4 passed, 172 deselected**. Assertions cover one delivered commit, selected text once, no later text, no carried copies, and one applied or dropped outcome. (validated: captured pytest output.)

E3 — Current checkout `7bab86c2452e40c70465e53fc8a48ca881c6f0c4`, `tests/test_auto_apply_lessons.py` with selection `copies or duplicate_index or malformed_edit or applied_lesson_is_settled or failed_lesson_is_reported or each_lesson_is_one_commit`: **18 passed, 158 deselected**. (validated: targeted run.)

E4 — Same checkout, `tests/test_sweep_batch.py` with selection `batch_holds_distinct or items_left_counts_distinct or copies_of_one_lesson`: **4 passed, 21 deselected**. These establish batch distinctness, backlog counting, and apply-slot accounting; the copy-slot test inspects planned work, not actual delivered Git commit multiplicity. (validated: targeted run and assertions.)

T1 — Existing regression specification: two copied items, conflicting apply text, one delivered commit with lowest-index edit. Repeat with lowest-index skip versus later apply, asserting no change and dropped settlement. Existing tests: `tests/test_auto_apply_lessons.py:529,545`. Run both tool fixtures. (validated: executed E1–E3.)

T2 — Additional coverage specification, not executed: reverse row-array order; put copies across open loops and unrecorded session items; include a distinct third lesson. Assert numeric-index precedence, one outcome per identity, consistent removal from both containers and independent processing of the third lesson. (inferred: directly exercises A1/A2 boundaries.)

T3 — Additional coverage specification, not executed: make the selected target fail with a missing replacement anchor while a later copy has a viable edit; assert no fallback application, one failed outcome, both copies carried, unrelated lesson succeeds. Repeat with a protected-target ask and verify one proposal with carried annotations. (inferred: exercises A5 without changing its policy.)

## Gaps, options and recommendation

- R1 — Historical operational commit counts remain unverified. Cross-handoff execution and within-call collapse are separate paths. Do not claim this investigation proves the 19-commit incident cannot recur. (validated: PR qualification and bounded synthetic evidence.)
- R2 — Duplicate-specific failure/ask, mixed-container and reversed-array coverage remains unexecuted; source inspection supports these behaviors but does not replace those tests. No new implementation defect was confirmed. (validated: tests read/run and bounded coverage.)

O1 — Retain merged collapse and attach this retrospective evidence. Preserves accepted behavior and completes the requested investigation; retains the stated coverage limits.

O2 — Gather a separately authorized historical execution trace and additional synthetic cases. Could resolve the operational attribution/coverage limits; requires further investigation scope and no change to accepted behavior.

Recommendation: O1. The bounded defect reproduces before the fix and its regressions pass after it in both tools. Route R1/R2 to the parent; no reopening, new fix ticket, deployment or policy redesign follows from this report. No full suite or live incident replay was run.
