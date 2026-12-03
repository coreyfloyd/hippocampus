# Produced surfaces routing contract

Read from `../SKILL.md` (improve-harness).

The lesson routing may include a **Produced surfaces** block. Each entry names
one canonical source path and every produced surface's path and regeneration
command. Paths resolve relative to the knowledge profile unless absolute; expand
home/environment references and resolve symlinks before matching a source.
A source with no entry produces no surfaces; an explicit empty list has the same
meaning. Edit these sources without asking about outputs. Example:

```yaml
Produced surfaces:
  rules/shared.md:
    - path: generated/AGENTS.md
      regeneration command: "make instructions"
  skills/local/SKILL.md: []
```

Use the package's existing `scripts/compose_rules.py surfaces --source <path>`
entry point to read this mapping (optional `--profile <file>` names the knowledge profile).
It returns JSON with canonical `sources` and `surfaces`, including each regeneration
command. If handed a produced path, trace it to its owning source; never edit a generated surface.
The routing block uses the indentation shown above and plain, double-quoted or
single-quoted strings; malformed entries are errors, not declarations of no outputs.

After a source edit, regenerate its listed surfaces with the declared commands,
within the user's authorized scope. For rule targets use
`python3 scripts/compose_rules.py refresh --config <targets.json>`, then
`python3 scripts/compose_rules.py check --config <targets.json>`; check reports
missing or changed target content as drift and writes nothing. Mapping lookup
runs nothing and does not authorize unknown generators against live configuration.

