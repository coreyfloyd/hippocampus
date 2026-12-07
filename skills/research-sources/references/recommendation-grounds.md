# Check the grounds of a recommendation

Apply this before writing a recommendation, alongside [source currency](source-currency.md).

## A prior user decision cited as a reason

When a recommendation rests on something the user decided before, quote the
decision with its source (where it was recorded and when). Then check its scope
against the item at hand: what it covered, what it was about, and why. A decision
about specific items does not decide a general question, and a decision made for
a reason that does not apply to this item does not carry over. If the scope does
not cover the item, do not use the decision as a reason; say it was checked and
why it does not apply. If the source cannot be found, say so and do not rely on it.

## Port, install or build an external skill or tool

Before recommending whether to install an external skill or tool, port its idea,
or build something new, find the user's rules for adopting external tools: search
their always-loaded rules files, the repository's agent instructions and the
rules in their knowledge root. Cite the rule and say which branch applies to this
item and why, for example: works unmodified, so install and pin it; needs changes,
so port the idea. Say there is no such rule only after that search, and then give
the reason for the recommendation instead.

## Weigh a tool by what it would give

Every adopt or decline verdict on a tool or source first states what it is for
and what it would give the user, then its costs and its overlap with what the
user has, and only then the verdict. Never decline a tool only because it fails
a test it was not built for; name the test and say whether the user needs it.

A verdict reused from an earlier report is weighed again against the current
report's question. Say that it was reused, from where, and whether it still
holds for this question and why.

A claim that an installed tool covers another names the capability compared on
each side, for example "Archify draws chosen diagrams; Floorplan maps the whole
repository", and says whether that capability is what the user needs.

## Installed overlap before recommending

Before any recommendation, inventory existing capabilities that could cover,
complement or conflict with it: skills, plugins, scheduled jobs, hooks and rules
in both Claude Code and Codex. Follow symlinks; inspect runtime catalogs,
installed sources and enabled configuration. Include bundled capabilities that
have no skill directory. Distinguish installed, exposed, enabled and invoked;
record inaccessible surfaces instead of inferring absence.

Write an **Already installed and how it fits** report section. For each relevant
capability, state its role, provider availability, source, and actual-use evidence
from transcripts, job runs or retained outputs; say **unmeasured** when usage or
effectiveness is unknown. Missing invocation counts do not establish disuse.
Map it to each recommendation as covers, complements, conflicts or no direct
overlap. State the remaining gap and revise or withdraw recommendations that
duplicate existing capabilities or conflict with their constraints; prefer
reusing an existing mechanism when it meets the need. Report searched surfaces
and errors even when no relevant overlap is found.

Why: recommendations must account for controls the user already has before
proposing more tools, jobs or guidance.
