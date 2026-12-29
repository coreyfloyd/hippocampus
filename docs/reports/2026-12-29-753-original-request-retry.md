# Original ask request preservation — implementation evidence

Date: 2026-12-29. Ticket: [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753).
Base: `c3d4c1d98d46704f4eacfc770e819e2adf5c9506`.
Branch: `epic-699/753-original-request-retry`.
Implementation head: `190af2c89c82a22d77c3d89f83ff012795faba12`. The following report-only commit records
the evidence; the parent handoff identifies its final candidate SHA.
Candidate ready for independent review/evaluation. (validated: committed implementation
and command results below)

## Criteria and evidence

| Check | Result and evidence |
| --- | --- |
| C1 — Preserve the complete source request through record, checkpoint, pickup and retry | `test_original_ask_retry.py` exercises both provider CLIs for owed asks, direct asks and writer questions. Writer-supplied fields survive, including omitted `default` and explicit-null `default`, `deadline` and `ticket`; nested fields survive and recommendation metadata stays outside the protocol request. (validated: focused regressions) |
| C2 — Lost reply reuses the original writer and yields one ask | Controlled writers save then lose their reply. Retry sends the identical lookup request, finds the original receipt, and leaves the store at one write. Changed owner, removed binding, expanded command paths, changed working directory and concurrent delivery are covered. Legacy missing/mismatched proof and an unverified carried writer produce no writer call. (validated: focused regressions) |
| C3 — Both tools and affected contracts agree | Shared Python behavior runs through Claude Code and Codex fixtures. Interface, glossary, session guide, record/checkpoint/pickup/checklist guidance and the checkpoint/wrap-up process maps describe the preserved request and refusal path. (validated: provider fixtures and changed-source review) |

## Preserved shape and authority

```json
{
  "original_request": {
    "binding": {
      "command": ["<original expanded executable>", "<original arguments>"],
      "cwd": "<original working directory>",
      "owner_agent": "<original configured owner, when supplied>"
    },
    "request": {
      "operation": "lookup",
      "kind": "asks",
      "identity": {"session_id": "<producer>", "produced_at": "<time>", "text": "<ask identity text>"},
      "item": {"context": "<ask identity text>", "text": "<display question>", "choices": ["<choice>"]},
      "filing": {}
    }
  }
}
```

The example abbreviates the full item/filing data; it does not prescribe optional
fields. The binding also retains `routed_owner` when supplied. The proof has exactly
`binding` and `request`; the request has exactly the five shown root keys.
A write changes only `operation` to `write`. Existing `owed-asks.jsonl` rows store
`request_identity` plus `original_request`, flushed before invoking the writer.
Replay requires the exact locally recorded proof; a carried executable or working
directory alone grants no authority. Lookup/write is serialized on that existing
ledger, and the original writer receives the original identity for its own lock.
Receipt ownership is checked against the saved original binding. (validated:
[`record_write.py`](../../scripts/lib/record_write.py),
[`checklist.py`](../../scripts/lib/checklist.py))

Owed/direct asks carry the proof on their retained item and filing row. Writer
questions carry it inside `writer_ask`. New owed asks use `Owed work: ` plus the
original context for both request identity text and ask payload context. Display
text and the carried source identity stay original. This satisfies the receiving
writer's identity-equals-payload check without changing the deterministic owed ask
identity. An old proof with differing identity/payload is refused before lookup;
it is never rewritten to another identity. A controlled consumer fixture enforces
that boundary and retries without a second prefix. (validated:
`test_new_owed_request_matches_consumer_identity_contract` and
`test_mismatched_retained_identity_is_refused_before_lookup`)

## Verification

`TEST_PYTHON` below denotes the test environment's Python with pytest installed;
all test state and writers use temporary directories.

```sh
"$TEST_PYTHON" -m pytest -q tests/test_original_ask_retry.py tests/test_record_writes.py tests/test_owed_asks.py tests/test_decision_records.py tests/test_durable_checkpoint.py tests/test_record_request_content.py tests/test_durable_keeps.py tests/test_pickup_filing.py tests/test_filing_catchup.py
"$TEST_PYTHON" -m pytest -q tests/test_original_ask_retry.py tests/test_record_request_content.py tests/test_owed_asks.py
git diff --check
python3 scripts/generate-release-metadata.py --check
python3 tests/test-fold-names.py
python3 tests/test-public-docs.py
python3 scripts/check-skill-surface.py skills
```

The broad affected caller run passed **974 tests** in 343.03 seconds. The focused
rerun after the last source/metadata changes passed **131 tests** in 55.82 seconds.
All five repository quick checks exited zero; fold names ran five tests and public
docs ran fourteen with one skip. (validated: command output)

Regression evidence before implementation: the first six cases failed on field
loss, missing saved request and legacy retry; two owner-change cases failed before
receipt validation used the original owner. The direct-ask durable transfer,
consumer identity, mismatched proof, unverified writer and malformed proof cases
also failed before their fixes. (validated: recorded red/green command output)

## Limits and integration ownership

- L1 — The receiving writer currently projects away supported `kind`, `default`
  and `building_anyway` fields and collapses optional presence. This slice preserves
  those original values in proof and does not project them away. The parent and
  receiving writer's owner retain that external integration work. No blanket
  replay helper, transport/version root or consumer implementation changed here.
  (validated: receiving writer source review and preserved-field fixture)
- L2 — A proof not confirmed in the local existing ledger stays unresolved;
  cross-node recovery needs its owner's trusted writer resolution. No carried
  command is executed on the authority of the proof alone. (validated: unverified
  writer regression)
- L3 — This is a source candidate for independent review/evaluation, with no local
  full-suite run, production probe, install, deploy, release or activation. Owed asks
  stay off. Publication settlement, pickup settlement and sweep quotas remain with
  the later approved slices. (validated: command/change scope)
