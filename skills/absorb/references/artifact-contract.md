# Research artifact contract

Every durable artifact produced by `research-sources` or `research-topic` is a
transient, evidence-grounded handoff to `absorb`. (`feature-research`
and `feedback-research` produce deliverables that are read and retained or filed with their project, not absorbed; each defines its own document in its SKILL.md. Their reusable public sources reach the wiki only through an approved [Wiki candidates](wiki-candidates.md) section.) It is not raw wiki input. Its purpose is to let the user make the decisions the evidence raises, then execute the approved plan and preserve the completed report in `raw/derived/` as an excluded reference artifact.

This contract is the only place the artifact's sections are defined. A producing
skill adds requirements of its own; it does not restate the section list.

For a worked artifact in a source checkout, see the [public example](https://github.com/coreyfloyd/hippocampus/blob/main/docs/examples/2026-09-03-fable-5-1-model-routing.md). The example is not required at runtime; installed packages carry this complete contract.

## Required sections

1. **Question and Scope** — two required subsections, in this order:
   - `### Question` — the decision, target, or question addressed. Three or
     more questions get short codes (`Q1`, `Q2`). State scope and what is
     deliberately out of scope.
   - `### Answer` — one entry per question, answer first. Follow the entries
     with a **Confidence** line stating how much to trust the answer and what
     that rests on, and a **What would change the answer** line naming the
     evidence that would flip it. When the evidence does not support an
     answer, say so here and point to the Gaps row that would close it. The Answer is the first thing the user judges; it must be readable
     without opening any later section.
2. **Source Summary** — what the sources actually say. The claims, frameworks,
   lists, and arguments themselves, in enough detail that every later section
   can be read and judged without opening a source. Apply
   [Insights & Highlights](insights-highlights.md) here to preserve high-value
   specifics alongside general conclusions, with provenance, uncertainty and
   dispositions linked to the existing plan. Use a compact subsection/table only
   when it adds visibility; do not duplicate content already legible. This
   section carries content, not commentary about content.
3. **Source Assessment** — whether those sources can be trusted: reliability,
   method, incentives, confidence, and provenance caveats. Where the sources
   disagree with each other belongs in the next section, not here. It says
   nothing about the user's systems.
4. **Agreement, Disagreement and Gaps** — three required subsections, in this
   order: `### Agreement`, `### Disagreement`, `### Gaps` (shape below). It
   comes before How to Absorb because every absorption item is chosen in light
   of it.
5. **How to Absorb** — the proposed distribution plan (shape below).
6. **Evidence Record** — one entry per source: what it is, how it was obtained
   and verified, any retrieval fallback, and notebook IDs. Each source carries
   its own retrieval, so no fact appears twice. Record here what was searched
   for beyond the supplied sources, including searches that returned nothing (a
   verified negative must say how the absence was verified) and channels not
   searched because the runtime is blocked from them or the cost exceeded the
   stakes. Distinguish "searched directly and absent" from "absent from
   indirect search" — they carry different confidence. If local policy names an
   alternate route for a blocked channel, record whether it was used and why or
   why not. A verification that *closed* a question belongs here, not in
   Gaps. For the two eligible skills, include the
   [optional claim-vote record](../../research-sources/references/claim-vote.md):
   policy/request, effective counts and removal threshold, whether voting ran,
   recommendation and rationale, selected claims with wording/sources/reasons,
   verifier identities and individual evidence/judgments, dispositions, resulting
   answer edits, removed claims, dissent and unresolved limits. Distinguish
   incomplete checks from completed checks that found uncertainty. A voting
   recommendation also appears with its rationale in the user-facing response;
   it never starts checks. This reference grants no voting to other skills.
7. **Execution Appendix** — machine-actionable rows (shape below).

Run the absorb helper's `check-research RECORD` before presenting the
artifact. It reports a missing or out-of-order section or subsection and any
How to Absorb item without a **Direction** row, and a direction fork that is
misplaced, has fewer than two paths or no **Recommended:** line; fix every
finding.

### Sizing rule

The Answer subsection sizes to the question set: one entry per question, and
the Confidence and What-would-change lines are single sentences or short
bullets, never a restatement of Source Assessment. Source Summary sizes to the
content: anything a later section relies on must be stated there. Agreement,
Disagreement and Gaps sizes to the sources' positions: every disagreement and
every dissenting source appears, however few items it changes. Every other section sizes to the decisions the artifact must
enable — not to source volume, and not to analysis effort expended. Write one
assessment per claim that changes how a source is trusted, and one item per
thing to absorb. Verification work that succeeded collapses to a line in the
Evidence Record, not a section.

## Agreement, disagreement and gaps

This section compares the sources with each other. Source Summary says what each
source says; Source Assessment says how far each can be trusted; this section
says where they converge, where they split, and what none of them answers.

- **`### Agreement`** — one bullet per finding the sources share, naming how
  many and which sources hold it (by Evidence Record ID) and whether that
  support is **evidence** or **opinion**. Say whether the agreeing sources are
  independent (different methods or incentives) or repeat one another; only the
  first raises confidence. When the sources agree on nothing material, say so
  in one line.
- **`### Disagreement`** — one entry per question on which sources take
  different positions. Each entry is a level-4 heading with a short code and
  the question (`#### X1. Must a human review the code?`), followed by a
  `| Source | Position | Basis | Citation |` table with one row per source
  that takes a position. **Basis** is **evidence** (the source's own run,
  data, measurement or incident) or **opinion** (argument, demonstration
  narration, a cited third party). Name the silent sources in one line under
  the table, and close the entry with what would settle the question. Every
  dissenting position appears, a single source's minority view included:
  weight is shown by Basis and in How to Absorb, never by leaving a source
  out. When no material disagreement exists, say so and name the closest
  tension considered.
- **`### Gaps`** — what no source tested, measured or answered, including
  questions the request raised that remain unanswered. Each gap states why it
  is open and names the follow-up that would close it, including an explicit
  **none** with its reason: unclosable, already tracked elsewhere, or not worth
  the cost. A gap with no stated follow-up cannot be distinguished from one
  nobody attended to. A follow-up the user can run in a minute is worth naming
  precisely, with the exact step. The gaps are one two-column
  `| Gap | Follow-up |` table.

## How to Absorb

Build the plan on Agreement, Disagreement and Gaps. Where the sources split on a
question an item touches, the item chooses a side in its **Direction** field and
says why; an Action, which changes something directly, never implements a
contested choice without naming the side it implements. The side not taken is a
rejected direction and stays inline in the item's **Rejected** field. When the
side chosen changes which items are worth doing, lay it out as a direction fork
(below) so the reader picks the path and the plan follows it.

Before proposing destinations, inventory the user's intended outcomes from the request and subsequent decisions. Give each an explicit disposition: already satisfied (with evidence), proposed below, deferred (with reason and the outstanding decision), or declined. Check personal application/actions, wiki knowledge, maintained documents, and declared custom classes when the objective calls for them; do not manufacture an item merely to fill a category. A request to understand or apply material is not satisfied by compilation alone. If the approved work covers only part of a broader objective, state that boundary and preserve the remaining outcome in the plan or a named follow-up artifact. Proposed application is not adoption, and a custom class follows local policy without authorizing first-person drafting.

Before proposing personal application, compare the source with existing practice; record no change when it is already covered, and keep research-process repairs separate from content-derived actions.

Core research outcomes use three existing classes, split by what the result
touches. Each core outcome belongs to one class. Locally declared custom classes add
optional routes, and explicit retention/discard decisions use the shared
distribution kinds described below.

- **Actions** — anything that is not a document: installing or updating a skill,
  installing software, changing an agent harness, a workflow, or the user's own
  code.
- **Wiki Additions** — the compiled knowledge base only.
- **Document Updates** — every other file: context files, project briefs,
  standing documents, repository docs.

Routing knowledge into the knowledge base or into a standing document is never
an Action. When a class has no items, say so in one line — that is the whole
subsection.

The Wiki Additions class exists only for wiki-enabled profiles. Check the
profile before writing How to Absorb: when it records the wiki as disabled, a
wiki-disabled artifact omits the Wiki Additions class entirely — not even an
empty-class line — and any candidate that would have gone there is a Document
Update or discarded instead.

**Absorb or discard; never stage.** Staging a source without absorbing it is a
failure state, not an option. No item may propose an outcome that leaves
knowledge parked.

**Reach the target the user named.** When the document the evidence is meant to
serve does not exist yet, route the knowledge into the standing document that
does — the project brief, the context file, whatever the next session will
actually open. A knowledge-base compile alone leaves the material invisible to
the work that consumes it.

### Direction forks

Some disagreements change which items to do, not only how one item is written:
on one side the reader would do three items, on the other a different two.
Present each such disagreement as a fork.

- A `### Direction forks` subsection opens How to Absorb, before the item
  classes. Omit it when no disagreement changes the item set; a disagreement
  that changes only one item's content is settled in that item's Direction row.
- One entry per fork: a level-4 heading with the disagreement's code and
  question (`#### X1. Must a human review the code?`), then a
  `| Path | Stance | Brings | Drops |` table with one row per path, at least
  two. **Stance** is the side the reader would hold, with the sources that hold
  it; **Brings** and **Drops** name items by target path or decision ID. Follow
  the table with a **Recommended:** line naming the path and why the evidence
  favors it.
- Every item still appears once, in its class. An item that belongs to one path
  names that path in its Direction row (`Path X1-A only`); an item every path
  keeps is not marked.
- Choosing a path approves its items and discards the items only other paths
  bring; those stay inline as rejected directions. Forks are chosen
  independently unless an entry names a combination that conflicts.
- The chosen stance is the reader's position, not a source's. Each Wiki
  Addition the fork touches records it (Item shape, below).

### Item shape

Every proposed outcome, including a custom-class candidate, states in order:

| Field | Contents |
|---|---|
| **What exists now** | The target's current state, specific enough that the change is legible against it: what it says today, and what it does not cover. |
| **Change** | The edit itself — what is added or modified, and what is deliberately left alone. |
| **Why** | The value, including what is lost by skipping it. |
| **Direction** | For each disagreement the item touches, its code, the side taken and why; for each gap it rests on, how the item proceeds without that evidence. `None applies` when it touches neither. Never omitted. |
| **Confidence** | How much to trust this, and what that rests on. |
| **Rejected** | Alternatives considered and declined, with the reason, including each side of a disagreement the item did not take. Omit when there are none. |

An Action item also names its execution route inside its **Change**: filed as a
task for another session, or run inline on approval. Wiki Additions and Document
Updates always execute inline and carry no route.

A Wiki Addition on a question where the reader holds a side, chosen through a
fork or recommended by its Direction row, states in its **Change** the position
the page records: the side, attributed to the reader with the date and this
report, alongside the other side with its sources. Before approval it carries
the recommended stance; the path the reader chooses replaces it, and the
execution row's change carries the approved stance to the compiler.

### Options

Present 2–4 options with their tradeoffs, plus a recommendation and the reason
it beats the alternatives, **only when a genuine choice exists**. An item with
one right answer states it and moves on; a fixed option quota manufactures
filler. A trial option is only an option when it is defined: it uses the
source's own installation or adoption mechanism (deviating only for a stated
risk), and it names success criteria, a review date, and a removal path. An
undefined trial is a deferral, not an option.

### Rejected candidates stay inline

A candidate that was considered and rejected is recorded inline in its parent
item, with the reason. So is the side of a disagreement the item did not take. It is not escalated as its own item, and no standalone
"confirm the drops" section exists. Approval of the plan covers the discards.
Escalate a rejection only when it forecloses something contentious the user
might weigh differently.

## Evidence sufficiency

Sufficiency is derived from the decision set, not from the source count. Before
writing How to Absorb, check each item: can its options actually be chosen from
the evidence gathered? An Action about adopting third-party work always requires
evidence the primary source cannot contain — real-world usage, community
sentiment, maintenance signals — bounded to what would change the choice,
gathered through the producing skill's evidence-improvement path.

Completion test: if an item's recommended option amounts to "gather more
evidence," the research stopped early — go gather it. The exceptions are
evidence obtainable only first-party (by the user running it themselves) and
evidence whose collection cost exceeds the stakes; name the exception when
relying on one.

### Named referents

Evidence may introduce a **named referent** — a person, organization, product,
or concept — that the material establishes as a substantive subject rather than
an incidental mention. A source's own author or subject counts, even when no
other source in the set names them. When a referent clears that bar, emit an
item for it — a Wiki Addition or Document Update, whichever local policy's
destination implies. It is a distinct actionable result from the sections it
appears in, and the producer is the only stage holding both the evidence and the
authority to propose it. Resolve its destination and page conventions from local
policy; do not invent a taxonomy. Emit no item when nothing clears the bar — a
considered-and-rejected note is not an item.

## Writing rules

- **Every item is answerable from the artifact.** Whatever the user is asked to
  judge must be present: inline first, a named section of this artifact second,
  a link to the source last. An item referencing a framework states what the
  framework is. An item the user cannot answer without leaving the artifact is
  malformed.
- **Expand every abbreviation on first use.**
- **Three or more items is a list**, never prose inside a paragraph.
- **Absorption items, disagreements and the gap list are tables.** Each item is
  a level-4 heading naming the literal target path, followed by a two-column
  table with the header `| Field | Detail |` and one row per field. The path
  never sits inside the table: a long path in a header cell squeezes the field
  column and wraps badly. Disagreements and gaps use the tables defined in
  [Agreement, disagreement and gaps](#agreement-disagreement-and-gaps).
- **No bare URLs or long inline-code spans inside table cells.** Use a linked
  label. An unbreakable token sets a minimum column width that squeezes every
  row of the table, not just the cell containing it.

## Execution appendix

The absorption sections are the surface the user judges. The mechanics of
executing them live in an appendix of machine-actionable rows keyed by item ID,
for `absorb` to validate and run:

| ID | Decision | Destination and action | Target | Task route | Preconditions | Terminal disposition |
|----|----------|------------------------|--------|------------|---------------|----------------------|
| E1 | W1 | stage source then compile | named knowledge base area | — | approval; target available | integrated |

`Destination and action` must say whether the result needs source staging,
synthesis, direct document update, or a follow-up task. Only an Action row may
carry a task route, and it must name `artifact_followup_destination`, not the
wiki-maintenance destination. A knowledge-base row names the supporting external
source(s), not the report as raw input. Rows derive from items; a row with no
parent item is invalid.

## Lifecycle invariants

- The producer proposes the plan; `absorb` validates and executes an
  approved plan. It does not create a second plan.
- Every row ends as **integrated**, **target document updated**, **task filed**,
  or **explicitly discarded**. A pending row prevents cleanup.
- Staging is never a terminal disposition. A staged source that was not absorbed
  leaves its row pending.
- Approval of the plan is the explicit discard for every inline-rejected
  candidate; no per-item confirmation is required.
- After all rows are terminal, `absorb` moves the completed artifact from `output/` to `raw/derived/` and records its absorbed status, original path, date, and compile exclusion. Pending rows keep it in output. Never overwrite an existing archive or delete the completed record by default.
- **An Action row's task must be independently actionable.** It carries the evidence, options and tradeoffs, source assessment, and what would settle the question inside the task; the preserved report can supplement those details. File the task after relevant Wiki Additions and Document Updates execute so it can cite their actual destinations. Repoint path references when the report moves.
- Do not treat a report as a raw knowledge-base source. Preserve selected source
  provenance in canonical `raw/research/` as the extracted source text under
  provenance frontmatter, never as a summary alone, then use `wiki-compile`
  for the curated subset. Retain a completed report as `use: artifact` and `compile_mode: exclude`; retaining execution history does not authorize mining an agent synthesis as primary evidence.
- When the profile records the wiki as disabled, `absorb` does not stage source provenance into `raw/research/` for compilation and never invokes `wiki-compile`.


## Shared distribution and custom proposal classes

Read [the shared distribution contract](distribution-contract.md) for stable
row identities, source evidence, authorization, custom declarations, receipts
and retry semantics. Preserve the existing research sections and execution table.
Propose custom classes only when declared in local policy; when none is declared,
propose none. Search the declared locations before proposing, report coverage
and matches, and include required fields, source pointers, attribution, reuse
limits and approval state. An explicit no-candidate result with its basis is valid.
A missing writable destination leaves the candidate here. `absorb` uses only the
declared workflow or destination and confirms receipts through read-back.
Never draft first-person prose or publish during capture.

The prose plan stays the review surface. Its execution table can be normalized
into the shared fenced JSON block by absorb after reading and validating the
legacy artifact. Preserve original headings, prose, decision identifiers and
execution results; migration is not a new authorization request. The helper's
`prepare-research` and `plan` operations add mechanics, not independent evidence.
