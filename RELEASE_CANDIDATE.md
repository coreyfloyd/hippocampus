# Release candidate: 0.23.2

## Scope

Prepare Claude Code and Codex metadata and documentation for the complete
`v0.23.1..fix/821-sequential-edits` range. This patch release gives swept lessons
and knowledge explicit endings, preserves accepted lessons when Git metadata is
read-only, and replaces context restart instructions with an optional save
reminder. It is separate from the Public launch milestone.

## Included

- An act sweep with `auto_apply` enabled applies a lesson or knowledge item with
  a receipt, discards it with a reason, or escalates it with an item-specific ask.
  Results that simply leave an assessed item carried are refused. A first failure
  is retried; a second consecutive failure escalates with its error. Missing or
  uncertain results settle nothing and do not change the failure count.
  Copies share an outcome and ask, and an open escalation takes no apply slot
  ([issue 788](https://github.com/coreyfloyd/hippocampus/issues/788)).
- An escalation answer authorizes exactly its stored proposal. Approved knowledge
  runs through a separate native capture step before receipt validation. If no
  executable proposal exists, the choices are reassess or discard. Protected
  targets remain unwritten by the sweep; their owner chooses applied or discard.
  An unavailable ask binding or unreadable answer leaves the item open.
- With read-only Git metadata, a lesson in the knowledge root is **written,
  waiting for its commit**, preserving existing working-file edits. Other
  repositories stay **waiting for delivery**, with their checkout untouched.
  These states consume no further apply slot and do not raise failure asks.
  Confirmation checks the saved edit against remote content, including sequential
  line additions and exact line bytes. When confirmation is uncertain and the
  working and remote files match, the sweep asks for reassessment or discard;
  otherwise the lesson waits with its error. Edits missing from both copies
  are offered again with a reason
  ([issue 819](https://github.com/coreyfloyd/hippocampus/issues/819),
  [issue 821](https://github.com/coreyfloyd/hippocampus/issues/821)).
- The after-sweep command confirms knowledge-root delivery and delivers other
  repositories through the configured lesson pull-request command in an isolated
  clone and temporary worktree. It preserves receipts on retry, retains failures
  and their reasons, rechecks open sessions, and refreshes archive eligibility.
  Relative local remotes work in the isolated clone; trusted remote credentials
  stay inside Git's execution environment.
- At 50% context, Claude Code and Codex remind the session to save durable progress
  and checkpoint, without instructions to clear or restart the session. The
  reminder rearms below 50%. A self-started checkpoint still has a nonrenewable
  five-minute budget including preparation. `HIPPOCAMPUS_SAVE_REMINDER=false`
  disables the reminder and self-started pass admission without consuming a pass
  ([issue 820](https://github.com/coreyfloyd/hippocampus/issues/820)).

## Compatibility and operation

No required profile or saved-state migration from 0.23.1. `auto_apply` and
`owed_asks` remain off by default. This release does not declare the optional
owed-work route ready; its joint live test remains separate.

Whoever schedules the sweep must run the following after-sweep command **outside
the sandbox**, after the sandboxed agent ends, using that run's report path:

```bash
python3 scripts/lib/sweep.py deliver-waiting --report PATH
```

Run it from the installed runtime directory, with the sweep's configuration and
bindings available. Merely installing this release does not add this step to an
external scheduler. Without it, other repositories' lessons stay waiting for
delivery; the next sweep can also confirm knowledge-root lessons. Delivery
retains protection for sessions that have resumed. See the
[sweep delivery contract](docs/sweep.md#waiting-lesson-delivery).

The old ownership setting `HIPPOCAMPUS_CONTROLLER_OWNED` and hook field
`controller_owned` no longer do anything. Unset or `true`
`HIPPOCAMPUS_SAVE_REMINDER` enables the reminder; another value enables it with
one stderr diagnostic. Existing launchers may remove their ownership setting.

Ask readers may return a nonempty `answer` on a `waiting_status` row. A sweep
requires an answered or resolved row matching both the recorded receipt and the
exact choice; status alone cannot authorize a write. See
[the interface](INTERFACE.md#sweep-item-endings).

Claude Code and Codex share these runtime paths and contracts. `VERSION`
supplies the Codex receipt version and generated Claude plugin version.
Preparation changes metadata and documentation only. Full release verification
and the unsigned build follow the clean merged commit under
[RELEASING.md](RELEASING.md); this document claims no SIGN approval, publication
or installation for 0.23.2.

## Release notes

Hippocampus 0.23.2 gives swept lessons and knowledge an explicit outcome: apply
with a receipt, discard with a reason, or ask for a decision. A first failure is
retried; a second consecutive failure escalates. Open asks take no apply slot,
and approved knowledge captures run before receipt validation. Protected files
still require their owner's action. These changes use the opt-in `auto_apply`
route; it remains off by default.

Lessons accepted with read-only Git metadata are preserved. Knowledge-root
lessons keep existing working-file edits and wait for normal delivery; lessons
for other repositories wait without changing their checkout. Repeated sweeps do
not spend another apply slot on them. Edits missing from both the working file and remote branch return for
assessment. Uncertain confirmation asks for a decision when those files match;
otherwise it retains the waiting lesson with its error.

Whoever schedules the sweep must run
`python3 scripts/lib/sweep.py deliver-waiting --report PATH` **outside the
sandbox**, after the sandboxed agent ends, from the installed runtime directory
with its configuration and bindings. This after-sweep step confirms
knowledge-root commits and delivers other repositories through the configured
lesson pull-request command. It preserves receipts, retains failed delivery
reasons and protects resumed sessions. Installing the package does not update an
external scheduler.

The 50% context message now asks the session to save and checkpoint, without
clear or restart instructions. Set `HIPPOCAMPUS_SAVE_REMINDER=false` to disable
it and self-started checkpoint admission. The old ownership setting
`HIPPOCAMPUS_CONTROLLER_OWNED` and hook field `controller_owned` no longer have
any effect. The five-minute self-started checkpoint bound remains.

`owed_asks` stays off by default and still awaits its separate joint live test.
This release does not announce the Public launch.
