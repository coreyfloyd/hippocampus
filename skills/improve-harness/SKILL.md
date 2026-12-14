---
name: improve-harness
description: "Fold what a session taught into rules files, skills, agent definitions, or memory, with one placement per lesson. Use at wrap-up, or when the user says \"from now on\", \"remember this\", \"make this a durable rule\", \"always/never do X\", or asks where a rule belongs; also, on a schedule, to sweep the knowledge-root memory store. Interactive: proposes, then waits. Unattended: carries proposals."
---

# Improve Harness

The **inward-writing** wrap-up pass. The record holds what this session *did*; this skill folds what the session *taught* back into the instructions that will govern the next one. It is also the place to decide where a single durable rule belongs when the user asks for one mid-session.

Rules, skills and agent definitions, and memory are covered in one pass, because the interesting decision is shared: **where does this lesson belong?** Answering that separately per surface means several scans of the same transcript and constant hand-offs.

## Implementation: where a solution should live

Start on the lowest rung. Climb only when the rung below is no longer enough,
and never block work while a higher rung is being built. On every rung, build
it yourself or use a third-party tool, whichever costs less. For example,
structured project records can start as notes before an application exists.

For low-consequence, reversible errors, improve construction at the point of use
first. Do not commission a generator or blocking validator solely because an
error recurred; justify it against the expected cost of correction, false
positives, maintenance and extra model calls. Failures invalidating the task
justify stronger verification.

1. **Wiki:** knowledge.
2. **Context:** the more important knowledge, which agents read.
3. **Rules:** stronger than context, because they are composed into agents' instruction files instead of being linked. They overlap a little with context.
4. **System prompt and output style:** stronger than rules because they are repeated every turn. Use them for an important rule that is still being missed. A rule placed here lives only here; remove its copies from lower rungs so the highest, most effective placement is its only home.
5. **Skills:** for something that has outgrown a rule, or needs to be a repeatable process for an agent.
6. **A decision service:** for an important rule that agents still do not follow reliably. The agent sends the facts and gets a decision back before anyone writes a hook or script.
7. **Hooks and scripts:** deterministic systems.
8. **Plugins:** they package the lower rungs together with skills.
9. **Applications:** an application is the best place for anything that needs no tokens or agent judgment.

Choose the rung here, then use the lesson routing or default table below to choose
its exact surface. User-specific names and paths belong in the lesson routing.

## Routing: the user's lesson routing, or the default

The **lesson routing** is the `## Lesson routing` section of the knowledge profile,
`hippocampus/profile.md` under `$XDG_CONFIG_HOME` (default `~/.config`). The section runs to
the next level-one or level-two heading; its own headings start at level three. When the
section exists, read all of it: it **replaces** the default routing table below, and it may
also name where the sources live, where unattended proposals are filed, recording
conventions, and extra steps for this procedure. Follow it wherever it differs from this
skill. Without the section, or without a profile, use the default routing; it needs no
configuration. A standalone `hippocampus/routing.md`, or `$HIPPOCAMPUS_ROUTING`, is a retired
owner: stop and have the user move it with `hippocampus-set-up`; never read it.

### Default routing

Make the placement call **once per lesson**, using the implementation ladder above, then write to whichever surface won. Prefer the narrowest surface that still loads when the lesson is needed: always-loaded files cost every future session context.

| A lesson is… | It goes to |
|---|---|
| A deterministic "always / whenever / before X" whose placement has reached rung 7 | A **hook** in the tool's settings |
| Something that matters only while running one skill | **That skill** (its steps or gotchas) |
| Behavior of one agent type | **That agent's definition** |
| A constraint of one repository | **That repository's shared source**, named by `rules_setup.py repository` (below) |
| Something every session must obey, in any repository | **The user-level rules file** (`~/.claude/CLAUDE.md` for Claude Code, `~/.codex/AGENTS.md` for Codex; both when it binds both tools). Last resort for rules |
| A fact or lesson spanning repositories whose wiki page or rule is not settled yet | **The knowledge-root memory layer** (`memory/`), when set-up turned it on: write it with `memory_store.py write` (below) |
| A cross-session fact the agent needs that is not a rule and has no narrower trigger | **Memory**, when the running tool has an agent-written store; otherwise flag the missing destination |

### Repository rules

Before writing a repository lesson, run
`python3 <package-root>/scripts/rules_setup.py repository --repository <repository-root>`,
where the package root is two directories above this skill's real directory;
Claude Code and Codex run the same command and it writes nothing. It reads the
configured knowledge profile's Produced surfaces; `--profile` names another. Write the
lesson to `source.files`: the repository's `AGENTS.md`, or the source it is
produced from. An absent `AGENTS.md` never makes `CLAUDE.md` the source. Show
each `entries` row whose action is not `keep`, with its `contents`, in the same
proposal: Codex reads `AGENTS.md` itself; Claude Code needs a `CLAUDE.md` that
imports it. Existing entry content stays the user's; report `kept` rows and
never delete or move a file.

### Memory policy

The lesson routing's `memory-policy` is `native` (the default: leave placement to the
tool's memory system) or `promote` (move each memory with a configured home there). Before
memory step (e), when the routing sets `promote` or adds non-rule destinations, read
`references/memory-policy.md`.

### Recording form

**Recording form.** Write each rule as the rule plus a one-line why with its date and source, and keep inline whatever mechanism is needed to apply it (the exact command or construct). One home per rule: other sites get a one-line pointer if discovery matters, never a second copy. A pointer to the canonical home beats a restatement.

Fixing an *existing* rule edits it where it already lives; placement applies to new lessons, or to proposing a **move** when something is clearly in the wrong place. Flag moves explicitly; never silently relocate.

**A single rule asked for mid-session** ("from now on…", "remember this") gets the same lookup: place it, state the placement (which surface, which trigger) so the user can redirect, and follow the mode rules below.

## Produced surfaces routing contract

The lesson routing may include a **Produced surfaces** block naming, per source, each
generated surface and its regeneration command or automatic regeneration step. Never edit
a generated surface: trace it to its source, edit that, then regenerate. A path no entry
lists produces nothing, and an automatic step is named, not asked about. Before editing a
listed source, read `references/produced-surfaces.md` for the block format, the
`scripts/compose_rules.py surfaces` lookup and the refresh/check commands.

## Over-limit files and duplicate rules — independent passes

Every pass also measures each covered file in context this session against the running
tool's limit and runs the duplicate-rule detector on the same loaded set, using
`../slim-harness/scripts/harness.py`. Before reporting, read
`references/size-and-duplicates.md` for the manifest, the **Over-limit files** and
**Duplicate rules** blocks, unattended carrying, and recording when auto-apply is on.
Their rows are exempt from the grounding rule (the measurement or spans are the evidence),
and improve-harness never runs slim-harness on its own.

## The one rule that makes this safe: every edit must be grounded

A proposed edit is legitimate only if you can point at the **specific moment in this conversation** that motivates it. The failure mode is generating plausible-sounding improvements traceable to nothing — that is how rules files bloat and skills drift from how they actually behave.

Legitimate motivations:

- **A rule or skill led you wrong** — you followed it as written and the user corrected the outcome.
- **An error hit** — a command failed, a path was stale, a step didn't work as written.
- **A missing step** — you had to figure out something the instructions should have told you.
- **A repeated instruction** — the user stated a preference or convention that nothing records.
- **A stale reference** — a named path, flag, command, or label vocabulary no longer exists.
- **A contradiction** — two rules, or a rule and reality, conflict and this session had to resolve it.
- **A trigger miss** — a skill should have fired (or fired wrongly) for what the user asked.
- **A memory that failed verification** — a recalled or newly written fact that no longer holds.
- **A process done by hand** — this session worked through a multi-step procedure no skill covers (source (f)).

If you can't cite the moment, don't propose the edit. "This could be clearer" with no incident behind it is not grounds. A rule the user dictates is its own grounding.

## Mode — decide this first

| Mode | Detection | Behavior |
|---|---|---|
| **HITL** | interactive session the user is present in | Proposal table → **wait** → apply approved edits |
| **AFK** | the user left the session to run unattended, or it is a scheduled or pipeline run | Record proposals as AFK output below; do not apply them (mechanical memory-index hygiene is exempt) |

**The auto-apply setting overrides this table.** With `plan` returning
`auto_apply.lessons: apply`, follow Auto-apply below in either mode. With it off, or
with `auto_apply.lessons: propose`, this table applies.

Unattended runs carry proposals because approval needs a present user; waiting stalls the run, and self-approval defeats the gate. A subagent inherits its parent's mode.

**Memory sweep.** `/hippocampus:improve-harness memory sweep` reviews the whole
knowledge-root store without the user, for a schedule, in both tools: run
`memory_store.py list`, propose every entry as under `promote` in step (e), and emit
the proposals as AFK output. The entries are their own grounding. It runs only the
memory step and changes no file, even with auto-apply on; with the layer off it
reports that and stops.

**AFK output.** Emit one proposal per placement decision, in full, never self-approved
or applied. Before emitting, read `references/afk-output.md` for the item fields, a
configured durable sink, factory sessions and subagents, and how carried items return.

## Auto-apply

The auto-apply setting (`auto_apply` in the knowledge profile) is off by default. With
`plan` returning `auto_apply.lessons: apply`, a wrap writes lessons with the checklist
module's `apply-lessons` instead of showing the table and waiting, attended or not;
`lesson-policy: propose` in the lesson routing forbids it. A new-skill lesson is never
applied. In that case read `references/auto-apply.md` before step 5 and follow it.

## Procedure

### 1. Collect grounded candidates across all surfaces

Scan the conversation once for the motivations above. Cover:

**(a) Rules you followed or fought** — the user-level rules file and every repository instruction file (`AGENTS.md`, `CLAUDE.md`) loaded this session.

**(b) Skills used** — invoked by name, loaded as guidance, or whose workflow you followed.

**(c) Skills that should have fired but didn't.** The available-skills list has been in your context all session; check the work you actually did against it. Signals, strongest first: the user pointed you at a skill mid-task ("why didn't you use /<skill>?") — ground truth; you reinvented a workflow a skill already encodes; a skill's domain matched but its "when to use" phrasing didn't match how the task arose.

When (c) holds and the skill genuinely applied, the fix is almost always a **description / triggering edit** — broaden or sharpen the when-to-use so it fires next time on that phrasing. Stay grounded: flag a skill only when you can point at the work *in this conversation* it was built for. Distinguish **correctly didn't fire** (leave it alone) from **trigger missed** (fix the description). When *no* skill covers the work, see (f).

**(d) Agent definitions dispatched this session.** If a subagent misbehaved because its *definition* was wrong — stale path, missing constraint, an instruction that produced the wrong behavior — same grounded-edit pattern applied to that agent's definition file. An agent never dispatched this session is out of scope.

**(e) Memory.** Two stores can apply. The running tool's own agent-written store
(resolve symlinks first): Codex currently has none, so report it skipped. And the
knowledge-root memory layer, when the knowledge profile sets `memory_enabled: true`:
both tools read it with `python3 <package-root>/scripts/memory_store.py list`, which
writes nothing and gives each entry's `kind` and `proposal`. If neither store exists
or memory is disabled, skip this step and report why; do not emulate a store or use
another tool's. Routing still runs for the other surfaces.

To write a knowledge-root entry, pipe its body to `memory_store.py write --kind
fact|lesson --title <title> [--subject <owning concept>]`; it refuses while the layer
is off and never overwrites an entry.

Review native memories **recalled or written this session**; no full-store sweep.
Check their facts, paths, flags, and commands against reality and later decisions.
Under `native`, propose no placement changes; flag verification failures and
propose correction or deletion through the mode's approval path. Under `promote`,
also check each memory against the configured destinations: propose every move
as one HITL table row or AFK `lesson` item with its target text and deletion of
the original. Keep only facts with no other home; never delete before the target
has been written successfully. Accuracy corrections use the same approval path.

Under `promote`, review every knowledge-root entry, one row or `lesson` item each: a
`fact` goes to a wiki page (its `proposal.target` when one page matches, otherwise the
page you find owns it or a new one) through `wiki-compile`, which cites the entry; a
`lesson` goes to the rules destination the routing chooses (`proposal.target` is the
configured cross-tool rules document). After the target is written, run
`memory_store.py retire --entry <entry> --target <written file>`, which moves the entry to
`raw/archive/memory/`; it refuses while the target is unwritten, is in the memory store,
is a page that does not cite a fact entry, or for a lesson is neither a rules document nor a
file holding its text, so the entry stays.

In both modes and under either policy, mechanically cross-check any index:
every memory file gets one index line, every line points at an existing file.
Fix orphan and dangling index entries without asking; this index check may list
the store, but does not broaden the memory-content review.

**(f) Repeatable processes done by hand.** A process this session carried out in
three or more ordered steps, likely to recur, that no available skill covers, is a
**new-skill lesson**. Read `references/new-skill.md` for what counts, the six parts
every row holds (no draft skill text), and the handoff to the running tool's skill
creator. Work a skill covers is a (c) trigger edit; a shorter procedure is a rule or gotcha.

### 2. Place each candidate

Run each through the routing (the lesson routing, or the default table).

### 3. Locate source files

Skills, agents, and rules files are often symlinked into the tool's home directory from a repository. Resolve before editing, so the change lands where it will be committed:

```bash
readlink -f <path to the installed SKILL.md>
```

A file inside an installed plugin is not yours to edit — flag it instead.

### 4. Draft to the house style

- **Explain the why.** "Do X because Y happens otherwise" is worth ten bare "ALWAYS do X" lines. Heavy all-caps MUSTs are a yellow flag — reframe as reasoning.
- **Keep it lean: pair every addition with a cut.** A long section is a signal to restructure, not to keep appending. Before proposing lines for a file, read the section you are adding to and look for what the new text makes removable: a line it supersedes or duplicates, an incident narrative that compresses to rule plus one-line why, a stale path or flag, a rule another home (a hook, a skill, the ticket) already carries. Propose those cuts in the same row. A row that adds lines and cuts none must say what you checked; leaving a file larger is a cost the row has to justify.
- **Descriptions are the trigger.** For a triggering fix, the frontmatter description is the thing to edit — specific about when to fire *and when not to*.
- **Progressive disclosure.** Large reference material belongs in a `references/` file the SKILL.md points at, not inline.
- **Rules files are aggressively concise** — match that register; they load in every session.
- Tone: written to the future agent, not to this reviewer.

### 5. HITL — present one table, then stop

One table for all surfaces. Grounding gets a candidate INTO the table; impact decides whether it should be applied. Every row carries both:

- **Impact this session** — what it actually cost: turns burned, a wrong action taken, or nothing because you caught it.
- **Impact on future sessions** — how often the moment recurs and what it costs when it does: damage (a wrong or destructive action), a lost cycle, or noise.
- **Strip / compress** — the cuts from step 4 for the same file, and the row's net line change (`+3 −5`).
- **Recommend** — apply / skip, from those two. Skip a grounded edit whose future impact is noise; every line added is context every session pays for. Say which rows you recommend and why the others are not worth their line.

```
| Target | Repo | Tier (placement) | Proposed change | Evidence (this conversation) | Impact this session | Impact on future sessions | Strip / compress | Recommend |
|---|---|---|---|---|---|---|---|---|
| build-sim skill | tools | skill (gotchas) | Note: booting an already-booted simulator exits non-zero but is harmless | We read that message as a build failure | 2 turns lost | Every re-run on a warm simulator; a lost cycle each time | Fold the two older simulator-boot notes into this one; `+1 −2` | apply |
| write-nudge hook | tools | hook | Exclude `merge-base` from the push/merge trigger | Nudge fired after a read-only ancestry check | none, ignored | Advisory noise only | none: config change, no prose; `+0` | skip |
| old-path memory | — | memory → delete | Recorded path no longer exists | `ls` failed on it | 1 turn | Misleads every recall until removed | the whole file; `−1 file` | apply |
```

**"Nothing grounded" is a normal, good outcome.** Still report the independent size and duplicate passes, then say so plainly and stop — "skills used this session all ran cleanly; no rule friction; memory reviewed or skipped as reported." Manufacturing edits to fill the table is the failure mode, not the absence of them.

**Limitation:** self-detecting under-trigger is best-effort. If you never knew a skill existed, you may not realize it at wrap-up either. The retrospective scan catches most of it; the user's mid-task corrections catch the rest.

### 6. Apply

After approval (HITL) — surgical edits only. An approved new-skill lesson goes to the
running tool's skill creator, never written here (`references/new-skill.md`). Don't reflow unrelated content; match each file's existing heading style. Keep any memory index in step with memory files added, changed, or removed.

### 7. Leave commits to the persist step

**Do not commit or push from this skill**, unless the auto-apply setting is on. Edits land as working-tree changes; report which repositories are now dirty so the checklist's `persist` step (or the user) commits them.

## Output format

```
Routing: <knowledge profile path | default>
Surfaces scanned: rules · skills+agents (<list>) · memory (<n> recalled or written)
Memory: <policy; native reviewed count, knowledge-root entries count | skipped — reason>
Mode: HITL | AFK
Over-limit files: <measurement rows | recorded lines and reported rows (auto-apply) | none>
Duplicate rules: <duplicate-rule rows with both spans, match, score and action | recorded lines and reported rows (auto-apply) | none>

<the table from step 5 with impact, strip/compress, and recommend columns, or "nothing grounded — <one line on what was checked>">
Net: <per file touched, lines added and removed>
Recommend: apply <rows> · skip <rows> — <one line why the skips are not worth their line>

[HITL, after approval]
Applied:
- <target> (<repo>): <one-line change>
New skills: <name> → skill creator at <location | ask the user> | carried, no skill creator: <install line>
Repositories now dirty: <list>

[AFK]
Proposed: <configured sink + receipt | handoff lesson items | parent/caller | persistence blocker>
<full proposals>
Index hygiene: <mechanical fixes | none>
```

## Gotchas

- **Memory placement follows the policy.** `native` leaves it alone; `promote` uses configured destinations, including knowledge folders. Propose the move and deletion together so two copies cannot drift.
- **Symlinked sources.** Editing through a symlink is fine, but resolve it before reasoning about which repository the change commits to; getting this wrong leaves the edit uncommitted in a repository you never look at.
- **Don't route a skill-local lesson into a shared rules file.** A user-level rules file loads in *every* session. A gotcha that only matters inside one skill costs every unrelated session context if it lands there.
