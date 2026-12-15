# Search plan

Write the plan before searching, including local lookup and external discovery.
State the user's actual question in their words, the decision it informs, and
known constraints from their setup, projects and work. Keep the plan in the
conversation for inline research and in the report for durable research.

List the angles and a concrete query or read location for each. Always include:

- **vendor plugin catalogs** — search the relevant vendors' official plugin,
  extension or integration catalogs for an existing capability, not only web
  articles about the product.
- **past decisions** — search the user's configured knowledge locations and
  available decision records. Quote a decision with its source and scope before
  using it to justify a recommendation; do not broaden it by implication.
- **already installed** — inspect the available tools, plugins, versions and
  configuration relevant to the question, using read-only inventory or supplied
  evidence. Do not assume an absent tool in one client is absent in another.
- **user complaints** — search issue trackers, reviews and community discussions
  for failures, limitations and reasons people switch away.

Add the skill's subject-specific angles: competitor patterns, diagnostic
hypotheses, lived experience or primary evidence. Then search each angle; reuse
an existing lookup for the same question rather than repeating it. Preserve
caller-supplied sources as priority evidence.

Record each angle's query or location, result and source, including no matches.
When access is unavailable, record the attempted route and limitation. If an
angle is not applicable (for example, plugin catalogs for a medical question),
keep it in the plan and record the checked basis; do not silently omit it or
invent a relevant catalog. A missing profile or local inventory is a coverage
gap, not proof that no decision or installation exists. Surface material gaps
with the recommendation. Quick and developer research keep these receipts
concise and inline; they create no new artifact for the plan.

Before writing that something does not exist (no plugin, skill, feature or
tool does X), list the catalogs read to establish it: the directory or API
listing of each relevant vendor's official catalog or marketplace and the
installed inventory, each with its location and when it was read. A count or
summary in a README, article or changelog is not a listing. State the claim
only as wide as those listings; for a catalog that could not be read, say the
claim is unchecked there. When the question names more than one vendor or tool,
such as Claude Code and Codex, search and answer for each one named.
