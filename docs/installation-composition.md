# Configured installation composition

`scripts/compose_installation.py` provides `Installation(config, variables=None, report=None)` for an installer that composes several instruction files and publishes source artifacts together. It uses the existing rules composer for rendering and ownership markers. It contains no source layout, node selection or runtime integration for a particular installation.

The caller supplies a dictionary, for example:

```json
{
  "knowledge_root": "/path/to/knowledge",
  "required_sources": ["policy.md"],
  "targets": [
    {
      "tool": "claude",
      "scope": "user",
      "file": "${HOME}/.claude/CLAUDE.md",
      "source": "policy.md",
      "render": "literal"
    }
  ],
  "artifacts": {
    "source": "practices",
    "manifest": "${HOME}/.local/share/example/index.json",
    "directory": "practices"
  }
}
```

Call `refresh()` to publish, `refresh(check=True)` to check without writing, or `refresh_safe()` at an installation or synchronization boundary. Direct refresh raises an exception on invalid inputs; safe refresh reports failures and preserves the target set. The optional `report(failures, successes)` callback connects the caller's own reporting system. The publisher performs no network or runtime-store operations.

Source paths are relative to the knowledge root unless absolute. Explicit paths support home expansion and `${NAME}` substitution from the environment and caller-supplied variables. `HOME`, `XDG_CONFIG_HOME` and `CODEX_HOME` have their conventional defaults; `KNOWLEDGE_ROOT` is available after root discovery. Instead of an explicit root, `profile` names a profile with a top-level `knowledge_root` scalar; `profile_env` and `knowledge_root_env` optionally name override variables. `activation_sources` optionally separates initial onboarding requirements from the complete `required_sources` preflight.

Each target may supply ordered `extras` and `optional_extras`, `legacy_headers`, explicit allowed `legacy_symlinks`, `preserve_unowned`, `require_owned`, content `replacements`, a `reject_pattern` and a `max_bytes` limit. An `if_env` target is included only when that named variable is nonempty; an optional alias to an already selected destination is selected once. Without explicit legacy ownership an instruction symlink is refused. User-authored text is preserved using the existing managed block format.

An optional `installed_checkout` identifies a stable installation; `checkout_required_file` verifies its entry point before publishing, and makes `INSTALLED_CHECKOUT` available to target paths. The running source directory is never its fallback.

Artifact publication copies Markdown files from one configured source directory and writes a manifest with their installed paths and original source paths. Nested source directories are refused. All source, destination, ownership and size checks finish before any target is replaced. A publication failure restores replaced bytes and any migrated legacy symlink identities. This transaction does not include the caller's reporting callback.

## Repository project instructions

`scripts/compose_project_instructions.py DIR [--check]` composes a repository's `AGENTS.md` project section from its `CLAUDE.md`, removing the self-import and preserving the complete committed rules block and following text. An incomplete block or output at the project instruction byte limit leaves the target unchanged. `--check` reports drift without writing. The command accepts any explicit repository directory and reads no knowledge root or runtime configuration.

The installed shared `scripts/lib/handoff.py activity` command exposes read-only
session activity in Claude Code and Codex without new settings or registration.
See the [activity interface](../INTERFACE.md#read-only-session-activity) for flags,
results and unknown-evidence diagnostics. Existing due queries remain available.
