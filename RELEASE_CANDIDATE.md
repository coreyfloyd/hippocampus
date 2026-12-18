# Release candidate: 0.19.0

## Scope

Package the fixes and additions merged since 0.18.0 through [PR537](https://github.com/coreyfloyd/hippocampus/pull/537): missing sweep ticket destinations are resolved through the profile's open ticket search, unattended decision asks can be routed by the host, Claude Code folder trust follows each installed release, and several sweep, lesson and durable checkpoint fixes. This release does not announce the Public launch milestone.

## Included

- Sweep ticket destinations: an offered item that needs a ticket search but carries no target repository now uses the profile's unchanged `open_ticket_search` request. One relevant open match becomes a comment target, several plausible matches become an ask, and only a successful empty search proceeds toward creation. Failed, unbound, unsupported or malformed reads keep the item ([PR546](https://github.com/coreyfloyd/hippocampus/pull/546)).
- Ticket anchors are checked before record bindings run: a malformed anchor gives a structured error, exit 1 and no binding calls, and leaves the item carried ([PR544](https://github.com/coreyfloyd/hippocampus/pull/544)).
- Routed decision asks: an ask binding may declare `"routed_owner": true` in place of `owner_agent`, so the host's ask writer chooses the owner for each ask. A command-only binding is still refused for durable asks ([PR528](https://github.com/coreyfloyd/hippocampus/pull/528)).
- Claude Code folder trust: `scripts/install-claude.py` records trust for the active release's resolved `skills` folder, so an unattended session that adds that folder does not stop at the trust prompt after an upgrade ([PR537](https://github.com/coreyfloyd/hippocampus/pull/537)).
- Sweep: the batch holds distinct item identities rather than copies ([PR534](https://github.com/coreyfloyd/hippocampus/pull/534)); the human report is separated from the authoritative journal, and archive undo records survive source recreation ([PR533](https://github.com/coreyfloyd/hippocampus/pull/533)); lessons for protected targets no longer fill the apply limit ([PR519](https://github.com/coreyfloyd/hippocampus/pull/519)).
- `apply-lessons` applies copies of one lesson once ([PR535](https://github.com/coreyfloyd/hippocampus/pull/535)).
- A durable checkpoint pass that files nothing while the handoff carries items now exits 1; items kept on purpose need a pending row with a reason ([PR530](https://github.com/coreyfloyd/hippocampus/pull/530)).
- Documentation: process maps for checkpoint, wrap-up, sweep and decisions ([PR526](https://github.com/coreyfloyd/hippocampus/pull/526)); research claims that nothing exists must list the catalogs they rest on ([PR523](https://github.com/coreyfloyd/hippocampus/pull/523)); the agent rules keep mapped flows current ([PR521](https://github.com/coreyfloyd/hippocampus/pull/521)).

## Migration

Existing installations and profile formats need no migration. `routed_owner` is opt-in; bindings that name `owner_agent` behave as before.

## Compatibility and operational boundaries

Claude Code and Codex use the same commands. Two refusals are new: a durable checkpoint pass with an empty filing set while items are carried, and a malformed ticket anchor, each exit 1 without filing. A caller that relied on either succeeding must supply filing rows or a valid anchor. The Claude Code trust record changes only the entry for the active release's `skills` folder and writes nothing when it is already set.

## Verification and publication state

Candidate preparation is in progress. Full pull-request CI and the release runbook's candidate checks are required before publication. No release signature or publication is claimed here. The exact immutable unsigned candidate will be frozen after merge; signing requires the exact SIGN approval in the candidate approval thread.

## Release-note draft

Hippocampus 0.19.0 resolves sweep items that need a ticket but carry no target repository by searching open tickets through the configured reader, and lets a host route unattended decision asks to the right owner. Claude Code installs now record folder trust for each release's skills folder, so unattended sessions keep running after an upgrade. The sweep batches distinct items, separates its short report from its journal and stops protected lessons filling the apply limit; apply-lessons applies repeated copies of a lesson once; and a durable checkpoint pass that files nothing while carrying items, or a malformed ticket anchor, now fails clearly instead of passing. Existing installations and profiles need no migration. This release does not announce the Public launch.
