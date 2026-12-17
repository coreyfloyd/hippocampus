# Resolve missing sweep ticket destinations

Spec — 2026-12-17. Candidate for approval; approval pending. Independent review: PASS, round 1 ([full attributed report](2026-12-17-sweep-ticket-destinations-eval-spec.md)); no material findings or open product decisions. Only review metadata changed after the reviewed candidate; its behavior and criteria are unchanged.

Ticket: [hippocampus#509 — Resolve missing sweep ticket destinations](https://github.com/coreyfloyd/hippocampus/issues/509).

## Problem Statement

A sweep agent can find an open ticket for carried work yet omit that ticket from its comment judgment. The writer then has no comment destination, the item fails filing, and the handoff remains carried. The later report on the ticket describes 42 such judgments in one run and three in another; these counts are reported evidence, not a fresh reproduction or proof of an internal cause. (validated: issue's 2026-12-16 comment; inferred: procedure gap from its description)

The original creation-destination resolver is already merged in [hippocampus PR512](https://github.com/coreyfloyd/hippocampus/pull/512). Preserve it. The remaining work is to make the selected open ticket explicit in comment rows and carry that target into the existing filing path, while retaining unknown or unresolved items safely. The original historical omission was a not-offered item, not a demonstrated repository-dependent search failure. (validated: source investigation and current shared resolver/procedure)

## Solution

The sweep procedure produces a usable destination for each selected ticket action: the matched open ticket for a comment, or a resolved repository for a new ticket. When it cannot safely choose, it retains the item with an explicit failure or routes genuine ownership uncertainty to the configured ask owner.

Settled direction: complete the existing shared sweep procedure and preserve its merged resolver; do not rebuild the resolver, infer ticket ownership from the runner checkout, or relax writer target checks. A wording-only edit without observable transport checks does not establish that a comment destination survives planning.

## User Stories

### <a id="s1"></a>S1 — As a user of sweep, I want a selected open ticket to receive its carried update so that a known destination does not remain unfiled.

### <a id="s2"></a>S2 — As a user of sweep, I want work without an open match to resolve a creation destination or an explicit ask so that work is neither lost nor filed into a guessed repository.

### <a id="s3"></a>S3 — As a user of either supported agent, I want the same safe filing and retry behavior so that switching providers does not change where work lands.

## Acceptance criteria

Original investigation criteria A1–A6 below are preserved verbatim. A7–A9 specify the later comment-destination gap and its negative/transport cases. Criteria specify required behavior, not completion claims.

### [S1 — File the selected open-ticket update](#s1)

- [ ] A1 — For an offered, unambiguous item needing a ticket search, use the profile's unchanged `open_ticket_search` request even when no target repository is carried. Validate its response. One relevant open match becomes R2; several plausible matches become R3; only a successful empty search permits proceeding toward R5. Failed, unbound, unsupported and malformed reads remain unknown and retain the item.
  - Check: T3 and T4: inspect the exact reader request/response trace; zero results may proceed toward creation, one relevant open result yields a comment target, several yield an ask, and every invalid or failed result leaves the item retained without creation.

- [ ] A7 — When a successful validated read identifies one relevant open ticket and the agent selects R2 (comment), the judgment explicitly names that selected ticket as its destination. This applies both to a carried ticket whose status was checked and to a matching ticket found by open-ticket search. Preserve the producing identity, original text and source context.
  - Check: T2 and T3 inspect comment judgment and planned intent for both entry paths; destination identifies exactly the selected response ticket, even when it belongs outside the source repository. Compare the shared driving instructions to these two entry paths.

- [ ] A8 — A comment judgment with an absent, blank or unusable target cannot result in a successful comment or a creation fallback. Report the item failure and retain the source; continue processing independent valid items. A closed, not-found, unrelated or unknown ticket is not a valid reason to choose R2; several plausible destinations require R3 with named choices.
  - Check: T3 and T4 include missing/blank targets, failed or incomplete status coverage, closed/not-found and unrelated matches, and multiple plausible matches. Observe no comment/create for invalid cases, a named retained-source reason, and the unaffected valid comment reaching its own intent. Never assert an arbitrary opaque reference is invalid solely because it is not a GitHub URL.

- [ ] A9 — For a valid R2 row, the selected ticket target is preserved through judgment, plan, identity lookup, comment request and confirmed receipt, using the profile's tickets record write. A retry looks up the same producing identity and reuses its saved destination/receipt without adding another comment. Missing bindings, failed lookup, failed write or unusable receipt do not consume the carried source or count as successful filing.
  - Check: T2 drives the existing plan/perform/complete seam with a test-controlled tickets writer, including a non-default profile command and an opaque non-GitHub ticket reference. Assert request order, exact target and identity, one saved comment across a retry, receipt validation, retained failed items and no resolver or reader binding invocation by the engine.

### [S2 — Resolve creation or ownership uncertainty](#s2)

- [ ] A2 — After a successful empty search, resolve the creation repository from usable item-anchor evidence or the source session's repository evidence, as requested by the source issue. Validate hosted identity rather than treating a filesystem path or directory basename as `owner/repo`. Preserve item text, producing identity and source session context. Do not infer ownership of a cross-repository item solely from the sweep runner's working directory.
  - Check: T1 and T5: fixture anchors and hosted source remotes resolve the expected repository; assert unchanged identity/text/context and that an unrelated runner checkout is never selected.

- [ ] A3 — For a structurally valid item whose repository evidence is absent, unreadable, unsupported or conflicting, make an explicit R3 ask naming the item, the uncertainty, and available choices. Use the user's configured ask binding and its owner; never hard-code a particular coordinator. Deliver one ask for that identity through the existing idempotent ask path. An unbound or failed ask keeps the source unresolved.
  - Check: T5 and T6: fixture uncertainty produces an identity-bound ask containing item, reason and choices; a different configured ask owner is honored, retries reuse the receipt, and failed or unbound delivery retains the source.

- [ ] A4 — A resolved item reaches an R5 filing row and creation intent carrying the usable repository, recommended priority and reason; the ticket writer accepts that destination in a controlled fixture. Preserve its normal identity lookup before any write. Do not loosen the writer's missing-target refusal or assume a read failure means no matching ticket.
  - Check: T1: exercise actual repository-free fixture reader, response validator, resolver and sweep planning; inspect creation intent and pass its destination to a controlled tickets writer that rejects missing targets; trace lookup before write.

### [S3 — Preserve shared safety and provider behavior](#s3)

- [ ] A5 — Preserve ordered filing rules, malformed/ambiguous item refusals, offered-item batching, re-offer behavior, archive protections and binding separation. Never judge an item the engine has not offered, including the historical item in F4. R5 resolution must not make the engine execute a record-read binding.
  - Check: T7: preserve ordered-rule, malformed/ambiguous identity, batch/re-offer and archive-protection regression cases; unexpected record-read/write invocations fail the fixture.

- [ ] A6 — Claude Code and Codex use the same procedure and resolver. Reconcile `skills/sweep/SKILL.md`, `docs/sweep.md` and the relevant `INTERFACE.md` contract where the delivered behavior requires it. Do not add migration paths for unreleased session features.
  - Check: T8: compare shared procedure and both provider surfaces to the specified behavior; run surface/reference validation and the prescribed quick checks. Do not test skill wording or add compatibility handling.

## Simplest design

Keep one shared procedure and the existing ticket plan/perform/complete path. Explicit comment destinations satisfy A7 and A9; rejecting incomplete rows and retaining them satisfies A8. The existing repository-free search, resolver and configured ask fallback satisfy A1–A4. Existing binding, batching, receipt and archive checks satisfy A5–A6. No new entity, setting, service, store, module or background process is required. Choose any necessary internal correction within those existing seams from the implementation evidence.

The simpler alternative is to leave target selection implicit in the item anchor or to say only “one match becomes R2.” It fails A7 for unanchored items found by search and does not guarantee A9's destination transport. Reimplementing the merged creation resolver adds no required behavior. A new resolver for comment targets is unnecessary: the validated read already supplies the selected ticket.

## What stops working

Nothing that successfully files a valid comment or new ticket stops working. Targetless or blank-target R2 judgments cannot be treated as successful comments. Failed, unsupported or malformed reads cannot be interpreted as empty search results; missing lookup support cannot authorize a write. These invalid cases remain carried, as the existing safety contract requires. Opaque references accepted by the configured record remain supported.

## Guardrails

Preserve item text, producing identity and source session context; ordered filing rules; semantic ownership judgment by the agent; unique offered-item restrictions; batching and re-offer; archive/worktree protections; normal lookup before any write; writer missing-target refusals; and shared Claude Code/Codex behavior. A resolver or sweep planner executes no record-read binding. This planning task changes no source implementation, deployed installation, live sweep records or settings.

## Data Model

One carried item is one producing identity: session, production time and unchanged text, plus its original item and source context. One selected read row is one ticket candidate with record-owned reference, title, state and link; a status read also has latest progress. One judgment belongs to one unique offered item and has a filing rule, applicable destination and read evidence or explicit uncertainty. Several plausible candidates lead to one identity-bound ask, not several comments. One write intent belongs to one action on that identity; one confirmed receipt identifies its saved destination. Copies across successor handoffs retain the same identity and existing deduplication behavior.

Reference and link formats belong to the configured record. Choose the ticket target accepted by that record from the selected validated row; do not hard-code URL construction or GitHub syntax. For the controlled proof, the writer explicitly accepts the row's opaque reference. Creation repositories follow the existing hosted-identity contract, not that opaque ticket-reference convention.

## Documentation consulted

None for new external dependencies or changed third-party API use. This work reuses the package's existing read/write bindings and hosted repository resolution without changing their external APIs. The governing internal contracts and evidence are [record-read and sweep contracts](../../INTERFACE.md), [sweep procedure](../../skills/sweep/SKILL.md), [sweep documentation](../sweep.md), [glossary](../glossary.md), [source investigation](https://github.com/coreyfloyd/hippocampus/issues/419), [fix ticket and later evidence](https://github.com/coreyfloyd/hippocampus/issues/509), and [merged creation resolver](https://github.com/coreyfloyd/hippocampus/pull/512), read on 2026-12-17. The source investigation corrects the original historical premise; it does not establish a cause for the later R2 report.

## Testing Decisions

Use existing read-validator, destination-resolution and sweep plan/perform/complete seams. Prior art is the destination, sweep, results, batch and record-read test suites. Fixture inputs and binding command traces establish transport and retention; they do not establish that a language model will follow instructions in a live run. Reconcile the shared procedure and public contracts by source comparison, not assertions on their wording, counts or hashes. Verify provider surface resolution for both supported tools. The next ordinary use after a separately authorized installation is the live driving check; no staged interactive session or production mutation is a prerequisite for this planning deliverable.

Test specifications for later implementation:

- T1 — Preserve creation resolution: actual controlled repository-free reader request and validated empty response, hosted source checkout, resolver result, R5 intent and a controlled writer accepting the repository. Cover SSH/HTTPS and anchor evidence; assert no unrelated runner fallback.
- T2 — Comment transport: offered unanchored item plus one relevant open search result, and offered anchored item plus successful status read. Use a configured fixture ticket writer whose accepted targets include an opaque ticket reference and a ticket outside the source repository. Inspect exact target and unchanged identity through plan, lookup, write and receipt. Retry after a saved write returns the existing receipt with no duplicate comment. Include a mixed run where an invalid row fails while a valid comment proceeds. Inject unbound writer, failed lookup, failed/uncertain write and bad receipts; failed items stay carried and are not counted filed. Use controlled temporary state only.
- T3 — Search selection: zero relevant results permit only the existing creation path; one relevant open result permits R2 with explicit selected ticket; several plausible matches produce R3 candidate choices. An unrelated result does not justify R2; do not equate a nonempty response with permission to create. Preserve unresolved semantic cases for an ask rather than guessing.
- T4 — Read/target failures: explicit reader error, missing binding, unsupported shape, malformed/duplicate fields, incomplete requested-reference coverage and invalid state remain unknown. Closed/not-found tickets never become R2. Missing/blank comment targets fail with retention and no creation fallback. Include successful empty search as the distinct positive control.
- T5 — Existing resolver boundaries: usable anchor and source-session repository evidence resolve; conflicting/unsupported anchors, unreadable or missing checkout, ambiguous/no hosted remote and conflicting roots produce explicit uncertainty. Structurally malformed anchors preserve existing refusal/retention.
- T6 — Ask ownership/idempotency: a non-default configured owner and command receive the item, uncertainty and choices; lookup/write/lookup retry reuses the same identity and saved owner. Failed/unbound ask retains source. An opaque ticket reference remains a valid candidate choice.
- T7 — Existing safety regression: not-offered and duplicate-within-handoff identities receive no filing/read/write; copies across successor handoffs retain deduplication; batching/re-offer, new-ticket limits and archive/worktree protections remain intact. Override relevant existing limits in fixture configuration rather than pinning current values.
- T8 — Surface and documentation verification: compare both supported providers' shared procedure and public sweep contracts against A1–A9, including the explicit R2 destination from both read paths. Run affected behavioral tests and the repository's required diff, metadata, fold-name, public-doc and skill-surface checks. Full-suite execution stays with pull-request CI.

## Migration strategy and cutover criteria

No data migration, new compatibility path, baseline collection, shadow system, observation waiting period or backup operation is needed: this corrects new judgments while preserving source handoffs and existing receipts. Existing pending items follow normal retained-item/re-offer behavior; do not rewrite past judgments, sweep journals or receipts as part of this fix. If an already-recorded targetless judgment is replayed, it must still fail safely and remain carried; repairing historical stored judgments is outside this ticket.

Before any later cutover: the spec must be approved through the owning session, affected checks must pass, and the shared documentation/process map must match any changed flow. Installation or activation remains a separately authorized delivery step outside this planning assignment. After installation, the next ordinary sweep's comment destination and receipt provide the live check; failure leaves items carried and is reported without a repair sweep. Rollback uses the existing release/install process if authorized; there is no state/schema rollback. No additional rollout infrastructure or delay is proposed.

## Out of Scope

Rebuilding the merged creation resolver; tracker-specific adapters or writer weakening; inferring semantic ownership deterministically; changing sweep settings/defaults, filing rule order, batching, identity or binding protocols; repairing historical judgments; live sweep/filing trials; merge, build, deployment or approval by this planning child. The implementation owner updates a published process map only if its shown flow changes.

## Evaluator Rubric

Use the runtime rubric: production-state isolation, fail-mode correctness, shell boundaries, deterministic mechanics with semantic judgment retained, provider parity, cross-seam contracts, durability, observable errors and behavior-focused tests. Judge against A1–A9; a documentation-only change does not prove live model behavior.

## Open questions

None requiring a new product choice. Approval is pending with the parent, which owns the single chief approval ask. Planning commission and review authorization do not approve implementation.

## Further Notes

Ticket-count call: one existing ticket. All criteria concern one selected ticket destination crossing the existing sweep filing path; no breakdown or additional implementation ticket is required.

The existing six investigation criteria and meaningful test cases are preserved in scope; T1–T8 expand the concrete checks for the later comment gap. Current configured limits, destinations and ask owners are not fixed by this spec. The original creation resolver remains the delivered baseline. The review report is a separately attributed artifact; any changes after that one pass will identify their disposition without claiming a second review.

Approval: pending. No spec-readiness promotion is authorized by this document.

## Checks

### Measured later

None.
