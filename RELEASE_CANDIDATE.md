# Release candidate: 0.23.1

## Scope

Prepare Claude Code and Codex metadata and documentation for the complete
`v0.23.0..main` range. This patch release fixes sweep planning for items carried
by several handoffs, two owed-work ask defects, direct-ask recovery during a
checkpoint, a protected-lesson record, a slow prompt hook and a self-started
checkpoint that used up its pass without being able to run. It also adds a
written rule for correcting current facts on wiki pages. It is separate from the
Public launch milestone.

## Included

- An act sweep plans one intent per operation and item, however many handoffs
  carry the item. The other copies' report rows name the shared intent in
  `shares_ask` and take its result. A failed, uncertain or carried result keeps
  every copy's handoff, and an open session's copy stays protected
  ([PR 795](https://github.com/coreyfloyd/hippocampus/pull/795)).
- The prompt hook uses the message the tool hands it and no longer reads the
  whole conversation file to classify that message ([PR 796](https://github.com/coreyfloyd/hippocampus/pull/796)).
- An owed ask carries a GitHub issue or issue comment URL as `owner/repo#N`.
  Before, an ask writer that requires the short form refused the URL, so the
  item stayed carried and the checkpoint failed ([PR 802](https://github.com/coreyfloyd/hippocampus/pull/802)).
- With `owed_asks` on, an owed item whose ask was never confirmed stays carried
  on a second machine too. A recorded mark or a ticket-only settlement no longer
  settles it there ([PR 803](https://github.com/coreyfloyd/hippocampus/pull/803)).
- A lesson waiting on a protected file records the new file, edits and hash when
  a later assessment names a different protected file. Before, it took an apply
  slot on every later run ([PR 806](https://github.com/coreyfloyd/hippocampus/pull/806)).
- A direct ask (R3) that failed to write and was then saved while the checkpoint
  published its report now settles. Before, the item stayed carried and the
  checkpoint reported a failure. No second ask is written. A lesson or knowledge
  item still stays carried until its capture receipt exists ([PR 807](https://github.com/coreyfloyd/hippocampus/pull/807)).
- One written route corrects a current fact, such as a setting, path, version or
  scheduled job, on the wiki page that owns it, without compile. It needs an
  authorized change, a page your local policy lets the agent edit directly and
  evidence for that exact claim. `auto_apply` does not authorize it. This is a
  change to written rules; it has not been run in a real session
  ([PR 808](https://github.com/coreyfloyd/hippocampus/pull/808)).
- A self-started checkpoint checks that it can write its state and read the
  operating system's boot identity before it uses up its single pass. When it
  cannot, it refuses, names what it could not access and leaves the pass unused
  ([PR 813](https://github.com/coreyfloyd/hippocampus/pull/813)).

## Migration

No required profile change or state migration from 0.23.0.

`owed_asks` stays off by default. This release fixes two defects found by the
setting's joint test ([issue 699](https://github.com/coreyfloyd/hippocampus/issues/699)). The test has not yet been repeated on an
installed release, so this release does not call the setting ready.

A sweep run that 0.23.0 already planned still completes with its one-intent-per-copy
plan. It is not planned again.

Ask bindings receive `owner/repo#N` for an owed ask's GitHub ticket. Other
references pass through unchanged.

A durable checkpoint adapter that returns a settlement for a direct R3 ask: when
the item has a saved original request, the row now settles it only if that
writer's saved proof and ask receipt confirm it. A direct item with no saved
request still needs only the required destination. See the
[interface](INTERFACE.md).

Code that reads an act sweep's plan should expect work only for the first copy of
an item. Every other copy's row carries `shares_ask` and needs no write or
result.

Upgrades from before 0.23.0 should also read the
[0.23.0 migration notes](https://github.com/coreyfloyd/hippocampus/blob/v0.23.0/RELEASE_CANDIDATE.md#migration).

## Known limits

- In Codex's `workspace-write` sandbox on macOS, a self-started checkpoint pass
  still cannot run. It is now refused before the pass is used up
  ([issue 810](https://github.com/coreyfloyd/hippocampus/issues/810)).
- The end-of-turn and pre-compaction checks still read the conversation file.
- When several handoffs carry one item, only the first row shows the shared
  ask's delivery status ([issue 792](https://github.com/coreyfloyd/hippocampus/issues/792)). Copies that plan the same step use the
  first copy's destination and choices ([issue 794](https://github.com/coreyfloyd/hippocampus/issues/794)). If two copies' saved
  original requests conflict, one copy's proof can go unchecked or the ask can be
  withheld for every copy ([issue 793](https://github.com/coreyfloyd/hippocampus/issues/793)).
- A current-state correction taken from a research report row whose only source
  is a URL stays pending ([issue 780](https://github.com/coreyfloyd/hippocampus/issues/780)). The route's finishing steps do not say to
  commit the knowledge root ([issue 781](https://github.com/coreyfloyd/hippocampus/issues/781)).
- Switching between linked worktrees still writes a repository snapshot on each
  switch ([issue 674](https://github.com/coreyfloyd/hippocampus/issues/674)). Existing ledgers shrink only when `ledger-prune` is run.
- Sweeps started with a custom `CLAUDE_CONFIG_DIR` are not recovered
  automatically ([issue 695](https://github.com/coreyfloyd/hippocampus/issues/695)).
- A Claude Code session with an inherited `CODEX_THREAD_ID` still reads as Codex
  when its shell cannot list processes, or the listing takes more than two
  seconds. Setting `HIPPOCAMPUS_HARNESS=claude` names the tool. Sandboxed Claude
  Code sessions were not tested ([issue 774](https://github.com/coreyfloyd/hippocampus/issues/774)).

## Compatibility and operational boundaries

The changes apply to Claude Code and Codex alike. `VERSION` supplies the Codex
installation receipt version and the generated Claude plugin version. This
preparation changes metadata and documentation only.

Unsigned package preparation is checked in isolation. The release owner freezes
the clean merged commit only after full pull-request CI passes and repeats the
release checks from [RELEASING.md](RELEASING.md). Signing, tagging, publication,
installation and announcements were outside that preparation. Publication
results are recorded below.

## Publication verification

[Hippocampus 0.23.1](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.23.1)
was published on January 1, 2027 (Mountain time), neither a draft nor a
prerelease, after [main CI](https://github.com/coreyfloyd/hippocampus/actions/runs/53146435327)
passed. The remote annotated tag `v0.23.1` resolves to
`63389dba6b1ca97e52071f911b2d2d3b5c08336e`.

All six assets were downloaded from the public release.

- `hippocampus-0.23.1.tar.gz`
- `hippocampus-0.23.1.tar.gz.sha256`
- `hippocampus-0.23.1.tar.gz.asc`
- `hippocampus-release.asc`
- `install-release.sh`
- `verify-release.sh`

The public key and both scripts matched the tagged files byte for byte. The
verifier accepted the checksum signature against the pinned fingerprint and
verified the archive SHA-256
`ee9dc15e1276198d2266d36ffb4ec0be3da6fc516504499c13f427c320ceef30`. The
archive has 536 entries, all under `hippocampus/`.

On January 1, 2027, the release was installed on four of five machines.
`install.sh --verify` and `install.sh --verify-runtime` exit 0 on each. The
fifth machine was offline.

## Release notes

Hippocampus 0.23.1 is a fix release for Claude Code and Codex.

- A sweep no longer plans the same item once for every handoff that carries it.
  Very large plans could end a run with nothing applied.
- Prompts in long sessions no longer wait while the prompt hook reads the whole
  conversation file. End-of-turn and pre-compaction checks still read it.
- A direct ask saved while a checkpoint published its report now settles instead
  of being carried again. A lesson or knowledge item still waits for its capture.
- A lesson waiting on a protected file no longer takes an apply slot on every run
  after it is re-assessed against a different file.
- A self-started checkpoint that cannot access what it needs now says so and
  keeps its pass. In Codex's `workspace-write` sandbox on macOS it still
  [cannot run](https://github.com/coreyfloyd/hippocampus/issues/810).
- There is now a written rule for correcting a current fact, such as a version or
  path, directly on the wiki page that owns it, with evidence. It has not been
  run in a real session.

Owed-work asks: `owed_asks` stays off by default. New-ticket work now reaches its
ask, and an unconfirmed item stays carried on a second machine. The setting's
joint test has not been repeated on this release, so do not treat it as ready.

No profile change is required. Adapter authors should read the
[migration notes](https://github.com/coreyfloyd/hippocampus/blob/v0.23.1/RELEASE_CANDIDATE.md#migration). See also the
[known limits](https://github.com/coreyfloyd/hippocampus/blob/v0.23.1/RELEASE_CANDIDATE.md#known-limits).

This release does not announce the Public launch.
