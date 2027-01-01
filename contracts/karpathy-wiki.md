# Karpathy-wiki contract

## Topology

A knowledge root always contains the canonical directories `raw/`, `output/`,
and `docs/`. It contains `wiki/` only when the profile records the wiki as
enabled, which is the default. A valid profile resolves whichever canonical
directories apply beneath the canonicalized root. Their names are part of the
supported Karpathy-wiki contract, not per-installation topology settings.

The profile's YAML frontmatter is the portable, validated root and workflow-state
contract.
After the closing frontmatter delimiter, it may contain a free-form local policy body. Skills that consult the profile read the whole file and apply that
body only to the configured knowledge root. The body can declare a personal
taxonomy, local operations conventions, or optional source-library routing; it
is deliberately local configuration, not package content.

## Layers outside the wiki

Two optional knowledge-root layers sit beside `raw/` and `wiki/` and are not part
of the compiled wiki:

- `memory/` holds agent memories that span repositories: short entries a session
  in Claude Code or Codex writes for later placement. It exists only when the
  user chose it in `hippocampus-set-up`, which records `memory_enabled: true`.
  Each entry is one Markdown file with frontmatter `kind` (`fact` or `lesson`),
  `title`, an optional `subject` naming the concept that owns a fact, `written`,
  `written_by` (the tool) and `session_id`. Both tools write entries only through
  `scripts/memory_store.py write`, which never overwrites one. A fact is compiled
  into the wiki page that owns it, citing the entry as its source; a lesson is
  proposed as a rule.
- Rules sources are the documents the profile's `rules` section names (the
  package default is under `context/`; a root may keep them in `rules/`), which
  `scripts/compose_rules.py` composes into each tool's rules files. The composed
  files are generated surfaces, edited only through these sources.

An entry leaves `memory/` only after its target is written, through
`scripts/memory_store.py retire`, which moves it to `raw/archive/memory/`: a
compiled fact's wiki page cites it there as its retained source, and a promoted
lesson stays recoverable. `memory_store.py list` reads the whole store and
proposes a destination per entry; it writes nothing, so an unattended sweep can run it.

## Optional rules profile section

The optional `rules` frontmatter section records the choices approved through
`hippocampus-set-up`; it is the only rules configuration that set-up and the
composer read. Its `preset` is `standard` or `thin`. `cross_tool_document` and
`development_document` name the two rules documents relative to the knowledge
root. An optional absolute `development_root` lets set-up describe the delivery
of development rules. Each `tools` row names one supported tool (`claude-code`
or `codex`), its `rules_target` (a file location or `none`), and its `memory`
value (`native` or `off`). A profile without this section remains valid and
uses the standard preset.

## Required wiki

The wiki is part of the required knowledge setup: `hippocampus-set-up` always
proposes `wiki/`, `wiki/hot.md`, `hot_file` and `wiki_followup_destination`, and
offers no wiki-disabled path. A released profile with `wiki_enabled: false`
stays readable; set-up reports its knowledge setup incomplete and offers an
explicit upgrade, and a decline changes nothing. While such a profile remains,
`wiki-compile` and `wiki-audit` gate on the profile validator's
`--require-wiki` option and relay its refusal verbatim; neither skill judges
wiki state by reading the profile itself. That profile has no `wiki/`
directory, no `hot_file`, and no `wiki_followup_destination`, and no Wiki
Additions class appears in any research artifact or knowledge-capture proposal
it produces.

The upgrade never deletes or modifies existing content; it creates only a missing `wiki/` and `wiki/hot.md` and changes the profile only after the user approves the exact plan.

## Navigation and links

Topic folders are optional navigation units, not a prescribed taxonomy. A
knowledge base may add a topic folder only when its local policy or a human
approval calls for one; each used topic folder has an `_index.md`, and
`wiki/_master-index.md` describes the topic inventory. Its topic lines are a
generated block that `scripts/knowledge_index.py` rewrites: one line per topic
folder with a link to its `_index.md`, its article count and a hand-written
description kept across rewrites, or a `description needed` marker. Text outside
the block is never changed. The block ends with an "Outside the wiki" line
linking the output catalog, which the same script writes from each report's
frontmatter (`title`, `created`, `status`, `promotable_to`; a status of
`absorbed`, `declined` or `superseded` counts as done) at the profile's
optional `output_catalog_file` (default `output/catalog.md`). Skills that write
the wiki or `output/` run it when they finish, and an optional commit-time hook
catches other writes; `wiki-audit` runs it in check mode. Articles are flat within
a topic folder and connect across topics through links.

The contract uses Obsidian-style wikilinks (`[[title]]` and
`[[path/title]]`) as a portable Markdown convention. The files do not require
the Obsidian application, but clients that do not understand wikilinks will not
provide Obsidian's native link resolution or graph view.

## Workflow state and routing

Every profile declares root-relative files for an operation log and decision
log, plus an artifact follow-up destination. The profile also declares a
session cache file (`hot_file`) and an independent wiki follow-up destination;
only a released wiki-disabled profile has neither. At the start
of a wiki operation, read the session cache and recent operation history.
After an approved non-exploratory compile or a
[current-state edit](#current-state-edits), rewrite the session cache by the
session cache rule below and append an operation entry. Record an approved taxonomy or policy decision in the
decision log. Route an actionable wiki-maintenance follow-up according to the
configured wiki follow-up destination; a roadmap is one possible task system,
not a requirement. Source-derived actions, including meeting tasks and research
follow-ups, use the artifact follow-up destination and its local owner/project rules. The package must not infer that the two destinations are the
same.

The profile body may define the precise entry formats and routing distinctions.
An audit remains read-only: it proposes its operation entry and wiki follow-up
routes, then waits for the authorized writer.

### Session cache

The package owns the session cache's shape; a local rules file points to this
rule instead of restating it. The cache is rewritten whole on each refresh,
under 500 words, in four sections:

1. `## Last updated`: when and by which operation it was refreshed.
2. `## Key recent facts`: current facts a new session needs first, each linking
   the page that owns the detail.
3. `## Recent changes`: what changed recently, newest first.
4. `## Active threads`: waiting work, including reports waiting for absorb or a
   decision, and one link to the output catalog, which lists every such report.

It keeps no appended history and no per-bullet dates; dated history goes to the
operation log. A fact that exists only in the cache moves to the page that owns
it before it is dropped. Set-up creates a missing cache from
[the package template](session-cache.md) and never changes an existing one.

## Optional integrations

Defuddle's hosted extraction endpoint and local Apple Speech are
runtime-detected optional integrations, not profile capabilities. A skill
checks whether its relevant integration is available at the time of use. When
the extraction endpoint is unavailable or a page is blocked, research uses
native web tools and reports that fallback. When local Apple Speech is
unsupported or unavailable, `transcribe` selects or reports an appropriate
alternative input route. A profile never promises that either integration is
installed or permitted.

## Attribution

This package is an independent implementation inspired by
[Andrej Karpathy's LLM Wiki gist](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f).
It adds its own portable profile, installation, research, and audit contracts.

## Curated compilation

Humans select a coherent raw-source subset. `wiki-compile` compiles only
that subset, never a backlog sweep. A selected-subset manifest records each
source's root-relative path, original provenance, and requested disposition.
Reports are not raw compiler input. A selected `memory/` fact entry is compiler
input like a raw source: its page cites the entry at its `raw/archive/memory/`
path, and the entry moves there once the page is written. Sources marked `compile_exclude: true`,
`compile_mode: exclude` or `use: artifact` are excluded; `compile_mode: update`
requires its targeted update workflow. Absorption status does not imply ingestion.

The compiler reads selected raw sources and drafts before reading existing wiki
synthesis. After drafting, it compares the closest existing articles and records
actual tensions or gaps rather than silently merging incompatible assertions.
When invoked with an approved distribution plan, disposition decisions made
upstream — topic assignment, named referents, page conventions — carry into the
compile; the compiler does not re-derive them. An approved stance, the reader's
chosen side of a disagreement, is compiled into an optional `## Position`
section, attributed to the reader and dated; the other side stays with its
sources. It uses
root-relative `sources:` paths, maintains affected topic indexes and the master
index, and records the final source disposition only after the result is known.

## Current-state edits

A current-state edit corrects a fact about how things are now, such as a
setting, path, version or scheduled job, on the wiki page that owns it, without
compile. It applies the same way in Claude Code and Codex, including to
configuration changes.

Classify each claim, not the page or its folder, since one page can hold both
kinds:

- **Current-state correction:** edit the owning page directly, only when the
  change is authorized and local policy permits a direct edit to that page. This
  route grants no write authority of its own.
- **Source-derived synthesis,** such as a conclusion drawn from research,
  documentation or a transcript: curated `wiki-compile`, including approved
  `absorb` handoffs.
- **No permitted owner:** leave the pages unchanged and report the routing gap:
  the fact, and which page would own it or that none does.

A [memory-layer](#layers-outside-the-wiki) `fact` entry stays on the compile
route, even when it states current state.

### Evidence

Cite evidence beside the fact, with a date a reader can trace on the page or in
the referenced record. A change log entry, ticket, retained session or commit
qualifies only when a reader can open it and find support for that exact claim.
A plan, an intent-only ticket or a code diff alone does not establish deployed
state. The page holds current state; dated configuration history stays in the
existing change log. Where local rules require a change log entry, the current
fact and that entry link to each other.

Reuse sufficient evidence. Only when substantive evidence would otherwise
disappear, such as the output of a command, save that original observation under
provenance frontmatter as a new raw source and reference it from the page.
Create it only where no file exists, and leave existing raw sources unchanged.
Never write evidence from the assertion itself. When support cannot be
established or retained, report what is missing and withhold the claim.

### Changed destination

Read the owning page before proposing the edit and again immediately before
writing. If it changed since it was reviewed, or the proposed raw path is now
occupied, stop before overwriting, name the path and reassess against the current
contents. Compile and absorb keep their own approval boundaries.

### Finishing the edit

Read the configured session cache and recent operation history before editing.
After the edit, finish as a compile does:

1. Update each affected topic `_index.md`, including entries the change made
   stale.
2. Rewrite the session cache by the [session cache rule](#session-cache),
   replacing the obsolete fact and keeping active threads.
3. Append an operation entry to the operation log.
4. Run `python3 ../scripts/knowledge_index.py all` (resolved relative to this
   contract) to regenerate the master index block and the output catalog.

A current-state edit produces no report in `output/`. If a step fails, report the
edit as incomplete with the failed step and the affected paths, never as done.

## Audit

`wiki-audit` is read-only. It records its scope and reports missing pages,
atomicity/collision candidates, link and source coverage, tensions, and gaps.
It cannot modify articles, raw sources, frontmatter, indexes, or operation logs.

## What is enforced and what is instructed

Most checks in this contract are agent instructions: the skills tell the agent
what to verify, and nothing outside the agent re-checks it. `wiki-audit` is one
of them, except its first step: `scripts/wiki_check.py` reports link, name,
orphan, index, session cache and frontmatter structure deterministically and
read-only, and the audit judges each finding against local policy.

Code enforces less, and only in absorption. `skills/absorb/scripts/distribution.py`
locks the distribution record, replaces it atomically, ties approval to a hash of
each row's scope, verifies retained source files by SHA-256 before use, and
requires read-back before a write with an uncertain result is retried.

Two limits follow. Recording where a source came from is provenance; it is not
evidence that any claim drawn from it is accepted, and this contract keeps no
claim-level records. A distribution receipt confirms one approved row's write; it
does not make a multi-file change atomic, and editors or other writers do not
honor the record lock.


## Capture and shared absorption

Meeting capture creates one template-driven Markdown record directly in the
configured meeting folder (default `meetings/`); completed records stay in place.
Raw transcripts use a separate local-policy intake/archive lifecycle. Pending
routes keep intake; complete/declined routes permit filing with content and link
verification. Ingestion describes compilation, not whole-record completion.
Research artifacts retain their output-to-raw/derived lifecycle and remain excluded
from primary compilation. `absorb` owns shared source-linked authorized rows,
confirmed task/document/custom-class receipts and retry behavior. Custom headings do
not remove provenance or approval requirements. See the package's shared
[distribution contract](../skills/absorb/references/distribution-contract.md).

`research-absorb`, `research-to-wiki`, `vault-compile` and `vault-audit` are
compatibility entry points to absorb, wiki-compile and wiki-audit. Direct authorized
compilation remains supported without a generated artifact. Local modes,
thresholds, taxonomy, page conventions and coverage remain policy inputs.
Custom proposal classes are opt-in local policy declarations with a name,
searches, required fields and workflow or destination. When none is declared,
propose none. Apply the same source attribution, reuse limits, authorization,
receipts and read-back as built-in routes. Missing writable routes keep candidates
in the meeting/research artifact; authored prose and publication remain separate
user-controlled actions.

## Optional meeting profile fields

Profile version 4 accepts independent `meeting_transcript_source` and
`meeting_event_source` provider/retrieval instructions, plus `meeting_note_path`
as an optional local path or HTTPS Google Docs default. Each can be `disabled`.
Absent transcript settings use supplied/available sources; absent event and note
settings skip lookup but still permit explicitly supplied inputs. A per-meeting
note overrides the default; `{date}` in a local default is optional.
`meeting_record_folder` defaults to root-contained `meetings/` and may name a
not-yet-created directory. `meeting_record_template` defaults to the packaged
minimal Markdown template; an explicit template must be an existing nonempty
Markdown file, root-relative or an explicit absolute path. Validation creates
no folders or records. Published version-4 profiles remain valid unchanged.
Records and retained transcripts use meaningful titles/people/subjects; provider
and kind are provenance metadata. Stable identity, collision safety, user edits
and an existing record’s path survive retries and title changes.

## Raw source locations and metadata

`raw/` is canonical; its subfolders describe roles, not required topology.
`raw/research/` is the default for extracted external research evidence;
`raw/derived/` retains completed generated research artifacts and reusable
synthesis, excluded from primary compilation. Transcript intake and retained
primary-source archives are resolved from local policy: `raw/inbox/` and
`raw/archive/meetings/` are examples. An “excluded raw archive” means derived
material with exclusion metadata, not every source under `raw/archive/`.
Retained transcripts remain primary evidence. Setup does not require these
subfolders or relocate existing sources.

| Metadata | Meaning |
|---|---|
| `compile_exclude: true` | Legacy explicit exclusion from compilation |
| `compile_mode` | `exclude` skips compilation; `update` uses the local targeted-update workflow; absent means ordinary selected-source compilation |
| `use: artifact` | Generated reference artifact, never primary evidence |
| `status: absorbed` | Every authorized distribution row completed or was explicitly declined; independent of compilation |
| `absorbed_at`, `archived_from` | Absorption timestamp and original root-relative artifact path; preserved on retention |
| `ingestion_status`, `ingested_at` | Actual compiler disposition (for example ingested, skipped or failed) and timestamp, recorded after its result is known; never overall capture completion |
| `kind` | Raw-source type: transcript, registry (links/descriptions), bookmark (concise reference), or another locally defined type; distinct from distribution record/row kinds |
| `id`, `provider`, `coverage`, `sha256` | Stable source identity, provenance provider, complete/partial/unavailable coverage and local content digest in the distribution block |

Preserve source metadata and original bytes when filing. Generated record blocks
use their own versioned schema in the shared distribution contract. Title changes
never redefine source or record identity, and retaining a source does not turn it
into an excluded synthesis.
