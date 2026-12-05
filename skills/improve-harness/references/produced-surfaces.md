# Produced surfaces routing contract

Read from `../SKILL.md` (improve-harness).

The lesson routing may include a **Produced surfaces** block. Each entry names
one canonical source path and every produced surface's path and regeneration
command. Paths resolve relative to the knowledge profile unless absolute; expand
home/environment references and resolve symlinks before matching a source.
A source with no entry, or with an explicit empty list, produces nothing, and
neither does any path that is not a listed surface: edit it without asking about
outputs. Each surface takes either a `regeneration command` or, optional, an
`automatic regeneration` naming the step that already regenerates it (a hook, a
sync job). Example:

```yaml
Produced surfaces:
  rules/shared.md:
    - path: generated/AGENTS.md
      regeneration command: "make instructions"
  rules/tools.md:
    - path: generated/CLAUDE.md
      automatic regeneration: "the rules-sync job on the next push"
  skills/local/SKILL.md: []
```

Edit a source whose surfaces all declare automatic regeneration without asking
about produced surfaces, run nothing, and name each automatic step in the review.
A surface with a `regeneration command` is handled as below. Questions about rule
ownership and conflicts are unchanged.

Use the package's existing `scripts/compose_rules.py surfaces --source <path>`
entry point to read this mapping (optional `--profile <file>` names the knowledge profile).
It returns JSON with canonical `sources` and `surfaces`, including each regeneration
command. If handed a produced path, trace it to its owning source; never edit a generated surface.
The routing block uses the indentation shown above and plain, double-quoted or
single-quoted strings; malformed entries are errors, not declarations of no outputs.

After a source edit, regenerate its surfaces that have a regeneration command,
within the user's authorized scope. For rule targets use
`python3 scripts/compose_rules.py refresh --config <targets.json>`, then
`python3 scripts/compose_rules.py check --config <targets.json>`; check reports
missing or changed target content as drift and writes nothing. Mapping lookup
runs nothing and does not authorize unknown generators against live configuration.

