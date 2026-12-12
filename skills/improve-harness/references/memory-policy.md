# Memory policy

Read from `../SKILL.md` (improve-harness).

The lesson routing accepts `memory-policy` with values `native` | `promote`;
absent means `native` (including when there is no lesson routing). Example:

```yaml
memory-policy: native
```

- **`native`**: leave placement to the tool's memory system; propose no memory moves. Index hygiene and handling of verification failures still run.
- **`promote`**: propose moving each in-scope memory with a configured home to that home, then deleting the memory. Keep only facts with no other home. Use the routing table's destinations, not an instruction-versus-fact test: a knowledge destination can take facts too. With default routing, behavior instructions move to rules, skills, agent definitions, or hooks; facts without a home stay in memory.

A lesson routing can replace the default table with non-rule destinations, for example:

| A lesson is… | It goes to |
|---|---|
| User context or reference knowledge | A note in `knowledge/context/` or `knowledge/wiki/`, relative to the knowledge profile |

These destinations and the policy apply in both tools; a missing memory store
skips only the memory step. The knowledge-root memory layer (`memory/`) is read the
same way in both tools, so under `promote` Codex reviews it too: a fact entry goes to
the wiki page that owns it, a lesson entry to a rules destination. Promotion makes knowledge available beyond one tool's
memory; native placement preserves the tool's own choices.
