# Release candidate: 0.17.0

## Scope

Package the work merged since 0.16.14, led by the durable-checkpoint decision-capture requirement in [hippocampus#497](https://github.com/coreyfloyd/hippocampus/issues/497) (merged through [PR498](https://github.com/coreyfloyd/hippocampus/pull/498)) and the knowledge-root memory layer in [hippocampus#248](https://github.com/coreyfloyd/hippocampus/issues/248) (merged through [PR480](https://github.com/coreyfloyd/hippocampus/pull/480)). Preparation is tracked on [hippocampus#497](https://github.com/coreyfloyd/hippocampus/issues/497).

This is a minor release: it adds the memory layer and tightens the durable checkpoint contract. It does not announce the Public launch milestone.

## Included

- **Decision capture is required in durable checkpoints** ([PR498](https://github.com/coreyfloyd/hippocampus/pull/498)). `checkpoint --durable` refuses a pass whose continuation JSON has neither a `type: "decision"` session item nor `decision_capture: {"found": 0, "reason": "..."}`; nothing is filed and the pass report names the missing step.
- **The sweep needs a record hit for a decision claimed as filed** ([PR498](https://github.com/coreyfloyd/hippocampus/pull/498)). A user decision judged already recorded is looked up in the `decisions` record write. A hit settles it with the record's receipt; no hit becomes an R3 ask; a failed lookup keeps it as failed.
- **Knowledge-root memory layer** ([PR480](https://github.com/coreyfloyd/hippocampus/pull/480)). The wiki contract documents `memory/` and `rules/`. Sessions in either tool write memory entries through a documented path. `improve-harness` promotes entries to wiki pages or rules destinations, and an unattended sweep records proposals. Set-up creates the layer only when the user chooses it.
- Durable checkpoint and catch-up fixes: success when planned items stay carried ([PR448](https://github.com/coreyfloyd/hippocampus/pull/448)), `durable-due` counts activity from session start until the first pass ([PR484](https://github.com/coreyfloyd/hippocampus/pull/484)), catch-up readiness for ask-delivered items, reasoned drops and conflicting carried copies ([PR472](https://github.com/coreyfloyd/hippocampus/pull/472)), strict typed-item provenance ([PR491](https://github.com/coreyfloyd/hippocampus/pull/491)), and one settled-store reader that skips undecodable lines ([PR496](https://github.com/coreyfloyd/hippocampus/pull/496)).
- Handoff and record fixes: open-loop lint requires context ([PR467](https://github.com/coreyfloyd/hippocampus/pull/467)), the wrap plan clears a resumed headline ([PR469](https://github.com/coreyfloyd/hippocampus/pull/469)), and an agent decision log entry needs no source location ([PR449](https://github.com/coreyfloyd/hippocampus/pull/449)).
- Install and set-up fixes: the installer refuses `--help` and unknown arguments ([PR445](https://github.com/coreyfloyd/hippocampus/pull/445)); one checkout install route that `--verify` checks ([PR447](https://github.com/coreyfloyd/hippocampus/pull/447)); a disabled Claude plugin stays disabled on rerun and upgrade ([PR468](https://github.com/coreyfloyd/hippocampus/pull/468)); configured rules document paths are honored and missing sources reported ([PR446](https://github.com/coreyfloyd/hippocampus/pull/446)); set-up reports success without read-skill proof when declined ([PR454](https://github.com/coreyfloyd/hippocampus/pull/454)); rules set-up stops with a one-line message on Python older than 3.11 ([PR459](https://github.com/coreyfloyd/hippocampus/pull/459)).
- Smaller fixes: the transcribe launcher runs in the caller's directory ([PR465](https://github.com/coreyfloyd/hippocampus/pull/465)); the doc link check accepts custom `<a name>` anchors ([PR455](https://github.com/coreyfloyd/hippocampus/pull/455)); the installation prerequisites list the Python version and jq ([PR450](https://github.com/coreyfloyd/hippocampus/pull/450)).

## Migration

No profile or data migration. A scheduler or agent that runs `checkpoint --durable` directly must now add the decision-capture result to its continuation JSON, or its passes fail with `decision capture missing`. Running the checkpoint skill with `durable` supplies it. The memory layer stays off until set-up turns it on.

## Compatibility and operational boundaries

Claude Code and Codex share every change. Handoff and ledger formats are unchanged; the `decision_capture` key is read by the durable pass and not written to the handoff. Open follow-ups from the memory layer's conditional pass ([hippocampus#474](https://github.com/coreyfloyd/hippocampus/issues/474) to [hippocampus#479](https://github.com/coreyfloyd/hippocampus/issues/479)) are not part of this release.

## Verification and publication state

Each included change passed full Linux and macOS pull-request CI before merge. PR498 added tests for the decision-capture refusal and the sweep lookup; they fail with the fix reverted and pass with it. Release preparation runs the repository quick checks and the documentation link check, plus full pull-request CI on the preparation change. Publication requires approval of the exact immutable candidate through the managed signer.

## Release-note draft

Hippocampus 0.17.0 requires a decision-capture result in every durable checkpoint, so a scheduled pass can no longer skip decision capture and report nothing filed. The sweep now checks the decisions record before accepting a handoff's claim that a decision was filed, and asks the user when no record exists. It adds an opt-in knowledge-root memory layer for facts and lessons that span repositories, with promotion to wiki pages and rules. It also includes durable-checkpoint, catch-up, handoff, installer and set-up fixes. Callers that run `checkpoint --durable` directly must supply the decision-capture result. No profile or data migration is required. This release does not announce the Public launch.
