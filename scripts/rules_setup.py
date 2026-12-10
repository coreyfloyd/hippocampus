#!/usr/bin/env python3
"""Inspect and propose the rules-and-memory part of Hippocampus set-up.

This helper deliberately separates detection and planning from mutation.  The
set-up skill presents the returned plan and calls ``apply`` only after the user
has approved its complete mutation list.  Tests pass fake tool homes; callers
without an explicit mapping receive the user's conventional tool homes.
"""
import argparse
import copy
import re
import sys

if sys.version_info < (3, 11):
    sys.exit(f"rules set-up needs Python 3.11 or newer (tomllib); this is Python {sys.version_info[0]}.{sys.version_info[1]}")

import tomllib
import hashlib
import importlib.util
import json
import os
import pathlib
import shlex
import shutil
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from lib import codex_trust as trust  # noqa: E402
from lib.rules_guard import GUARD, is_guard_command  # noqa: E402


TOOLS = {
    "claude-code": {"binary": "claude", "target": "CLAUDE.md", "composer": "claude"},
    "codex": {"binary": "codex", "target": "AGENTS.md", "composer": "codex"},
}

# How each tool finds the entries set-up writes (Claude Code and Codex documentation).
DEVELOPMENT_DISCOVERY = {
    "claude-code": "Claude Code loads CLAUDE.md from the working directory and every directory "
                   "above it, so CLAUDE.md at the development root, which imports the development "
                   "rules, applies to sessions started anywhere below that root.",
    "codex": "Codex reads AGENTS.md from the project root (usually the Git root) down to the "
             "working directory, so AGENTS.md at the development root applies when the "
             "development root is the project root or Codex finds no project root.",
}
REPOSITORY_DISCOVERY = {
    "claude-code": "Claude Code loads CLAUDE.md from the working directory and every directory "
                   "above it; the entry imports the shared AGENTS.md with @AGENTS.md. Claude Code "
                   "reads AGENTS.md on its own only when no CLAUDE.md is on that path, so an "
                   "explicit import is required.",
    "codex": "Codex reads AGENTS.md from the project root (usually the Git root) down to the "
             "working directory, so AGENTS.md is both its entry and the shared source.",
}
CLAUDE_IMPORT = "@AGENTS.md"
# The rules guard: a PreToolUse hook on each tool's file edits (hooks/rules-guard.sh).
GUARD_HOOKS = {"claude-code": ("settings.json", "Edit|Write|MultiEdit|NotebookEdit"), "codex": ("hooks.json", "apply_patch")}
SETTINGS_KINDS = ("memory setting", "rules guard", "rules guard trust")
DEFAULT_DOCUMENTS = {"cross_tool_document": "context/rules.md", "development_document": "context/development-rules.md"}
# An import of the sibling AGENTS.md anywhere in a line, outside code spans.
IMPORT_TOKEN = re.compile(r"(?<!\S)@(?:\./)?AGENTS\.md(?!\S)")


def default_homes():
    home = pathlib.Path.home()
    return {
        "claude-code": home / ".claude",
        "codex": pathlib.Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser(),
    }


def json_file(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc


def dump_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def toml_value(path, section, key):
    if not path.exists():
        return None
    return nested(tomllib.loads(path.read_text(encoding="utf-8")), *section.split("."), key)


def replace_toml_value(path, section, key, value):
    """Change a boolean token only if TOML parsing proves the exact semantic edit.

    This supports dotted keys, quoted keys, inline tables and comments without
    reserializing or discarding any unrelated configuration.
    """
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    data = tomllib.loads(text)
    current = nested(data, *section.split("."), key)
    if current == value:
        return
    if isinstance(current, bool) and isinstance(value, bool):
        expected = copy.deepcopy(data)
        set_nested(expected, (*section.split("."), key), value)
        for match in re.finditer(r"\b(?:true|false)\b", text):
            candidate = text[:match.start()] + str(value).lower() + text[match.end():]
            try:
                if tomllib.loads(candidate) == expected:
                    path.write_text(candidate, encoding="utf-8")
                    return
            except tomllib.TOMLDecodeError:
                continue
        raise ValueError(f"cannot safely update {section}.{key} in {path}")
    # Only used to build isolated fixtures when the key is absent.
    if current is None:
        literal = str(value).lower() if isinstance(value, bool) else json.dumps(value)
        candidate = text + f"\n[{section}]\n{key} = {literal}\n"
        tomllib.loads(candidate)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(candidate, encoding="utf-8")
        return
    raise ValueError(f"customized TOML setting {section}.{key} in {path}")


def nested(mapping, *keys):
    value = mapping
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def set_nested(mapping, keys, value):
    current = mapping
    for key in keys[:-1]:
        child = current.get(key)
        if not isinstance(child, dict):
            child = {}
            current[key] = child
        current = child
    current[keys[-1]] = value


def count_files(path):
    if not path.is_dir():
        return 0
    return sum(1 for candidate in path.rglob("*") if candidate.is_file())


def composer_owned(path):
    if not path.exists():
        return True
    try:
        first = path.read_text(encoding="utf-8").splitlines()[0]
    except (OSError, UnicodeError, IndexError):
        return False
    return first == "<!-- hippocampus-rules: generated; do not hand-edit -->" or (
        first.startswith("<!-- hippocampus-rules: generated from ")
        and first.endswith("; do not hand-edit -->")
    )


def guard_group(tool):
    # The release pointer survives upgrades; a checkout runs its own copy.
    current = pathlib.Path.home() / ".local/share/hippocampus/current"
    package = current if (current / GUARD).is_file() else pathlib.Path(__file__).absolute().parent.parent
    command = "bash " + shlex.quote(str(package / GUARD))
    return {"matcher": GUARD_HOOKS[tool][1], "hooks": [{"type": "command", "command": command, "timeout": 10}]}


def guard_handlers(value):
    """(group index, handler index, group, handler) for each rules guard in PreToolUse."""
    groups = nested(value, "hooks", "PreToolUse")
    return [(gi, hi, group, handler) for gi, group in enumerate(groups if isinstance(groups, list) else [])
            if isinstance(group, dict) for hi, handler in enumerate(group.get("hooks") or [])
            if isinstance(handler, dict) and is_guard_command(handler.get("command"))]


def guard_mutations(tool, home):
    """The rules guard registration for one tool, and for Codex its trust while it is untrusted."""
    hooks_file = home / GUARD_HOOKS[tool][0]
    value = json_file(hooks_file)
    mutations = []
    if not guard_handlers(value):
        group = guard_group(tool)
        mutations.append({"kind": "rules guard", "file": str(hooks_file), "current": "absent",
                          "proposed": "add the rules guard before file edits", "entry": {"PreToolUse": [group]}})
        value = trust.merge_hooks({"PreToolUse": [group]}, copy.deepcopy(value))
    if tool == "codex":
        # Codex skips a hook until its hash is trusted; a declined trust is offered again.
        config = home / "config.toml"
        state = nested(tomllib.loads(config.read_text(encoding="utf-8")) if config.exists() else {}, "hooks", "state") or {}
        realpath = os.path.realpath(hooks_file)
        pending, commands = {}, []
        for gi, hi, group, handler in guard_handlers(value):
            key = f"{realpath}:{trust.event_label('PreToolUse')}:{gi}:{hi}"
            digest_value = trust.hook_hash("PreToolUse", group, handler)
            if nested(state, key, "trusted_hash") != digest_value:
                pending[key] = digest_value
                commands.append(handler["command"])
        if pending:
            mutations.append({"kind": "rules guard trust", "file": str(config), "current": "untrusted",
                              "proposed": "trust the rules guard, only on its own explicit yes",
                              "command": "\n".join(commands), "trust": pending,
                              "applies_only_with": "--approve-codex-hook-trust; desired_contents shows the file after that yes"})
    return mutations


def render_settings(path, mutations, scratch):
    """The bytes of one settings file after every listed change to it, rendered in scratch."""
    if path.exists():
        scratch.write_bytes(path.read_bytes())
    for mutation in mutations:
        if mutation["kind"] == "rules guard":
            value = trust.merge_hooks(mutation["entry"], json_file(scratch))
            dump_json(scratch, value)
        elif mutation["kind"] == "rules guard trust":
            text = scratch.read_text(encoding="utf-8") if scratch.exists() else ""
            scratch.write_text(trust.update_config_text(text, mutation["trust"]), encoding="utf-8")
        elif path.suffix == ".json":
            data = json_file(scratch)
            set_nested(data, tuple(mutation["setting"].split(".")), mutation["proposed"])
            dump_json(scratch, data)
        else:
            section, key = mutation["setting"].rsplit(".", 1)
            replace_toml_value(scratch, section, key, mutation["proposed"])
    return scratch.read_bytes()


def settings_changes(mutation_list, trust_approved=True):
    changes = {}
    for mutation in mutation_list:
        if mutation["kind"] == "rules guard trust" and not trust_approved:
            continue  # Codex then asks the user to review the hook in /hooks.
        if mutation["kind"] in SETTINGS_KINDS:
            changes.setdefault(pathlib.Path(mutation["file"]), []).append(mutation)
    return changes


def installed(tool, home):
    binary = home / "bin" / TOOLS[tool]["binary"]
    return (binary.is_file() and os.access(binary, os.X_OK)) or bool(shutil.which(TOOLS[tool]["binary"]))


def claude_memory(home):
    settings_path = home / "settings.json"
    settings = json_file(settings_path)
    store = home / "projects"
    custom_directory = settings.get("autoMemoryDirectory")
    if custom_directory:
        candidate = pathlib.Path(custom_directory).expanduser()
        return "customized", settings_path, candidate, []
    enabled = settings.get("autoMemoryEnabled", True)
    state = "off" if enabled is False else "on"
    mutations = [] if state == "off" else [{
        "file": str(settings_path), "setting": "autoMemoryEnabled", "current": enabled, "proposed": False,
    }]
    return state, settings_path, store, mutations


def codex_memory(home):
    config_path = home / "config.toml"
    value = toml_value(config_path, "features", "memories")
    store = home / "memories"
    if value is not None and not isinstance(value, bool):
        return "customized", config_path, store, []
    state = "on" if value is True else "off"
    mutations = [] if state == "off" else [{
        "file": str(config_path), "setting": "features.memories", "current": value, "proposed": False,
    }]
    return state, config_path, store, mutations


def inspect_tools(homes=None):
    homes = {key: pathlib.Path(value) for key, value in (homes or default_homes()).items()}
    rows = []
    for tool in TOOLS:
        home = homes[tool]
        if not installed(tool, home):
            rows.append({"tool": tool, "home": str(home), "installed": False})
            continue
        target = home / TOOLS[tool]["target"]
        if tool == "claude-code":
            state, settings, store, mutations = claude_memory(home)
        else:
            state, settings, store, mutations = codex_memory(home)
        if tool == "claude-code" and state != "customized":
            locations = sorted((home / "projects").glob("*/memory"))
            file_count = sum(count_files(location) for location in locations)
        else:
            locations = [store]
            file_count = count_files(store)
        rows.append({
            "tool": tool,
            "home": str(home),
            "installed": True,
            "target": {"file": str(target), "exists": target.exists(), "ownership": "composer-owned" if composer_owned(target) else "user-owned"},
            "memory": {"state": state, "settings_file": str(settings), "store": {"location": str(store), "file_count": file_count, "empty": file_count == 0, "locations": [str(location) for location in locations]}},
            "off_mutations": mutations,
        })
    return rows


def approval_payload(plan_value):
    """Return the complete user-reviewable portion of a plan."""
    return {
        "preset": plan_value["preset"],
        "development_root": plan_value["development_root"],
        "tools": [{
            "tool": row["tool"],
            "rules_target": row["rules_target"],
            "memory": row["memory"],
            "memory_mutations": row["memory_mutations"],
            "rules_guard": row["rules_guard"],
        } for row in plan_value["tools"]],
        "mutation_list": plan_value["mutation_list"],
        "file_states": plan_value.get("file_states", {}),
    }


def plan_fingerprint(plan_value):
    payload = json.dumps(approval_payload(plan_value), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def recommend_preset(rows, portable=False):
    """Recommend thin for several installed tools or portable rules; standard otherwise."""
    tools = [row["tool"] for row in rows if row["installed"]]
    if len(tools) > 1:
        return {"preset": "thin", "reason": "more than one tool is installed: " + ", ".join(tools)}
    if portable:
        return {"preset": "thin", "reason": "the user wants rules and knowledge portable across tools"}
    return {"preset": "standard", "reason": "one tool is installed and portability was not requested"
            if tools else "no supported tool is installed"}


def plan(rows, preset, development_root=None, overrides=None, profile=None):
    if preset not in {"standard", "thin"}:
        raise ValueError("preset must be standard or thin")
    overrides = overrides or {}
    if profile:
        values = profile_reader().parse(pathlib.Path(profile))
        development_root = development_root or values.get("rules", {}).get("development_root")
    result = {"preset": preset, "development_root": str(development_root) if development_root else None, "tools": [], "mutation_list": [], "context_guidance": ["context/devices.md", "context/file-locations.md", "context/people.md", "context/preferences.md"]}
    result["homes"] = {row["tool"]: row["home"] for row in rows}
    for row in rows:
        if not row["installed"]:
            continue
        tool = row["tool"]
        choice = overrides.get(tool, {})
        rules_target = choice.get("rules_target", "none" if preset == "standard" else row["target"]["file"])
        memory = choice.get("memory", "native" if preset == "standard" else "off")
        if memory not in {"native", "off"}:
            raise ValueError(f"{tool} memory must be native or off")
        rules_guard = choice.get("rules_guard", "on")
        if rules_guard not in {"on", "off"}:
            raise ValueError(f"{tool} rules_guard must be on or off")
        state = row["memory"]["state"]
        mutations = row["off_mutations"] if memory == "off" and state == "on" else []
        flagged = memory == "off" and state == "customized"
        delivery = None
        if development_root:
            delivery = {"file": str(pathlib.Path(development_root) / TOOLS[tool]["target"]),
                        "discovery": DEVELOPMENT_DISCOVERY[tool]}
        proposed = {"tool": tool, "rules_target": rules_target, "memory": memory, "memory_mutations": mutations, "memory_change_count": len(row["off_mutations"]), "flagged": flagged, "development_delivery": delivery, "rules_guard": rules_guard}
        result["tools"].append(proposed)
        result["mutation_list"].extend({"kind": "memory setting", **mutation} for mutation in mutations)
        if rules_guard == "on":
            result["mutation_list"].extend(guard_mutations(tool, pathlib.Path(row["home"])))
    # Show each settings file whole, after every listed change to it.
    with tempfile.TemporaryDirectory(prefix="hippocampus-rules-preview-") as temporary:
        for index, (path, mutations) in enumerate(settings_changes(result["mutation_list"]).items()):
            if any(m["kind"] != "memory setting" for m in mutations):
                contents = render_settings(path, mutations, pathlib.Path(temporary) / (str(index) + path.suffix))
                for mutation in mutations:
                    if mutation["kind"] != "memory setting":
                        mutation["desired_contents"] = contents.decode("utf-8")
    if profile:
        profile = pathlib.Path(profile)
        current = None
        if profile.exists():
            current = profile_reader().parse(profile).get("rules")
        # Keep the user's configured rules documents; default only the ones not set.
        result["documents"] = {key: (current or {}).get(key) or default for key, default in DEFAULT_DOCUMENTS.items()}
        expected = {
            "preset": result["preset"],
            **result["documents"],
            "tools": [{"tool": row["tool"], "rules_target": row["rules_target"], "memory": row["memory"]} for row in result["tools"]],
        }
        if result["development_root"]:
            expected["development_root"] = result["development_root"]
        if current != expected:
            result["mutation_list"].append({"kind": "profile", "file": str(profile), "current": "rules section present" if current else "rules section absent", "proposed": "record approved rules and memory choices"})
    if profile:
        root = pathlib.Path(values["knowledge_root"]).resolve()
        composer, writes = target_plan(result, root)
        directories = set()
        for item in writes:
            if item.original == item.desired:
                continue
            parent = item.target.path.parent
            while not parent.exists():
                directories.add(parent)
                parent = parent.parent
            result["mutation_list"].append({
                "kind": "rule target", "file": str(item.target.path),
                "current": digest(item.original), "proposed": digest(item.desired),
                "desired_contents": item.desired.decode("utf-8"),
            })
        for mutation in result["mutation_list"]:
            if mutation["kind"] in SETTINGS_KINDS:
                parent = pathlib.Path(mutation["file"]).parent
                while not parent.exists():
                    directories.add(parent)
                    parent = parent.parent
        result["mutation_list"][0:0] = [
            {"kind": "directory", "file": str(path), "current": "absent", "proposed": "create directory"}
            for path in sorted(directories, key=lambda p: (len(p.parts), str(p)))
        ]
        files = {pathlib.Path(m["file"]) for m in result["mutation_list"] if m["kind"] != "directory"}
        files.update(item.target.path for item in writes)
        files.add(pathlib.Path(profile))
        result["file_states"] = {str(path): digest(path.read_bytes() if path.exists() else None) for path in sorted(files)}
    result["approval_fingerprint"] = plan_fingerprint(result)
    return result


def load_composer():
    path = pathlib.Path(__file__).with_name("compose_rules.py")
    spec = importlib.util.spec_from_file_location("hippocampus_composer", path)
    composer = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = composer
    spec.loader.exec_module(composer)
    return composer


def active_lines(composer, text):
    """The lines of a Markdown file outside fenced blocks, where an import is live."""
    fence = None
    for line in text.splitlines():
        opened, fence = fence, composer.fence_after(line, fence)
        if opened is None and fence is None:
            yield line.strip()


def generated_sources(composer, path, policy):
    """Sources a repository entry is produced from, or None when the file is its own source.

    A symlinked entry is compared by its resolved file, so a link is never mistaken for a
    generated surface.
    """
    mapped = composer.surfaces_for(path, policy)["sources"]
    if mapped and mapped != [str(path.resolve())]:
        return mapped
    try:
        lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    except (OSError, UnicodeError):
        return None
    first = lines[0].encode() if lines else b""
    if first.startswith(composer.GENERATED_HEADER_PREFIX) and first.endswith(composer.OWNERSHIP_HEADER_SUFFIX):
        return json.loads(first[len(composer.GENERATED_HEADER_PREFIX):-len(composer.OWNERSHIP_HEADER_SUFFIX)])
    if first != composer.CLAUDE_OWNERSHIP_HEADER:
        return None
    # The composer's import entry records its sources as its import lines.
    imports = [line[1:] for line in active_lines(composer, "\n".join(lines[1:])) if line.startswith("@")]
    if not imports:
        raise ValueError(f"{path} carries the composer's header but names no source; repair or remove the header")
    return imports


def repository_entries(repository, rows, profile=None):
    """Name a repository's provider-neutral rules source and each installed tool's entry.

    AGENTS.md is the shared source unless it is produced from another source; an
    absent AGENTS.md never makes CLAUDE.md the source. Existing files stay the
    user's: an entry the installed tools do not need is reported, never removed.
    """
    composer = load_composer()
    repository = pathlib.Path(repository).resolve()
    agents, claude = repository / "AGENTS.md", repository / "CLAUDE.md"
    try:
        # Without --profile, read the configured knowledge profile, as every policy reader does.
        policy = composer.load_policy(pathlib.Path(profile) if profile else None)
        produced = generated_sources(composer, agents, policy)
        claude_produced = generated_sources(composer, claude, policy)
    except composer.ComposeError as exc:
        raise ValueError(str(exc)) from exc
    source = {"files": produced or [str(agents)], "exists": agents.exists() if not produced else True,
              "generated_entry": str(agents) if produced else None}
    same_file = agents.exists() and claude.exists() and agents.resolve() == claude.resolve()
    installed_tools = {row["tool"] for row in rows if row["installed"]}
    entries, kept = [], []
    for tool, path in (("codex", agents), ("claude-code", claude)):
        if tool not in installed_tools:
            # AGENTS.md stays the shared source even when Codex is not installed.
            if tool == "claude-code" and path.exists():
                kept.append({"file": str(path), "reason": "no installed tool needs it; it is kept"})
            continue
        present = path.exists() or path.is_symlink()
        entry = {"tool": tool, "file": str(path), "exists": present, "discovery": REPOSITORY_DISCOVERY[tool]}
        if tool == "codex":
            entry["action"] = ("regenerate from its source" if produced else
                               "keep" if path.exists() else "create with the first repository rule")
        elif same_file:
            # One file serves both tools; an import of itself would be a loop.
            entry["action"] = "keep: the same file as AGENTS.md"
        elif claude_produced:
            entry["action"] = "keep: produced from its own source"
        elif path.is_symlink() and not path.exists():
            entry["action"] = "keep: a symlink to a missing file; repair it to import AGENTS.md"
        elif not path.exists():
            entry.update(action="create", contents=CLAUDE_IMPORT + "\n")
        else:
            text = path.read_text(encoding="utf-8")
            if any(IMPORT_TOKEN.search(re.sub(r"`[^`]*`", "", line)) for line in active_lines(composer, text)):
                entry["action"] = "keep"
            else:
                entry.update(action="add import; existing content stays", contents=CLAUDE_IMPORT + "\n\n" + text)
        entries.append(entry)
    if "claude-code" in installed_tools and claude.exists() and not agents.exists() and not produced:
        kept.append({"file": str(claude), "reason": "existing CLAUDE.md content stays where it is; "
                     "new repository rules go to AGENTS.md"})
    return {"repository": str(repository), "source": source, "entries": entries, "kept": kept}


def write_memory_state(home, tool, state):
    """Test fixture helper for all supported detector states."""
    home = pathlib.Path(home)
    if tool == "claude-code":
        settings = {} if state != "customized" else {"autoMemoryDirectory": str(home / "other-memory")}
        if state != "customized":
            settings["autoMemoryEnabled"] = state == "on"
        dump_json(home / "settings.json", settings)
    elif tool == "codex":
        value = {"on": "true", "off": "false", "customized": '"external"'}[state]
        (home / "config.toml").write_text(f"[features]\nmemories = {value}\n", encoding="utf-8")


def profile_reader():
    path = pathlib.Path(__file__).with_name("validate_profile.py")
    spec = importlib.util.spec_from_file_location("hippocampus_profile_reader", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rules_section(plan_value):
    lines = [
        "rules:",
        f"  preset: {plan_value['preset']}",
        *(f"  {key}: {value}" for key, value in documents(plan_value).items()),
        "  tools:",
    ]
    if plan_value.get("development_root"):
        lines[3:3] = [f"  development_root: {plan_value['development_root']}"]
    for row in plan_value["tools"]:
        lines.extend((
            f"    - tool: {row['tool']}",
            f"      rules_target: {row['rules_target']}",
            f"      memory: {row['memory']}",
        ))
    return lines


def replace_rules_section(profile, plan_value):
    lines = profile.read_text(encoding="utf-8").splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise ValueError("profile has no frontmatter")
    end = next((index for index, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
    if end is None:
        raise ValueError("profile has unterminated frontmatter")
    rewritten = []
    index = 1
    while index < end:
        if lines[index].strip() == "rules:":
            index += 1
            while index < end and (not lines[index].strip() or lines[index].startswith((" ", "\t", "#"))):
                index += 1
            continue
        rewritten.append(lines[index])
        index += 1
    replacement = [line + "\n" for line in rules_section(plan_value)]
    return "".join([lines[0], *rewritten, *replacement, *lines[end:]])


def documents(plan_value):
    return plan_value.get("documents", DEFAULT_DOCUMENTS)


def digest(content):
    return "absent" if content is None else hashlib.sha256(content).hexdigest()


def target_plan(plan_value, knowledge_root):
    composer = load_composer()
    targets = []
    for row in plan_value["tools"]:
        if row["rules_target"] != "none":
            targets.append({"tool": TOOLS[row["tool"]]["composer"], "scope": "user",
                            "file": row["rules_target"], "sources": [documents(plan_value)["cross_tool_document"]]})
    # A development root receives only the entries of the installed tools in the plan.
    for row in plan_value["tools"]:
        if row.get("development_delivery"):
            targets.append({"tool": TOOLS[row["tool"]]["composer"], "scope": "development",
                            "file": row["development_delivery"]["file"],
                            "sources": [documents(plan_value)["development_document"]]})
    if not targets:
        return composer, []
    with tempfile.TemporaryDirectory(prefix="hippocampus-rules-plan-") as temporary:
        config = pathlib.Path(temporary) / "targets.json"
        config.write_text(json.dumps({"knowledge_root": str(knowledge_root), "targets": targets}))
        try:
            _, parsed = composer.load_config(config)
            return composer, composer.plan(parsed, allow_missing_parents=True)
        except composer.ComposeError as exc:
            raise ValueError(str(exc)) from exc


def apply(plan_value, profile, knowledge_root=None, approved=False, approval_fingerprint=None, trust_approved=False):
    if not approved:
        raise ValueError("complete mutation list requires explicit approval")
    if approval_fingerprint != plan_fingerprint(plan_value):
        raise ValueError("approved mutation list changed; rerun plan and approve the new fingerprint")
    profile = pathlib.Path(profile)
    reader = profile_reader()
    values = reader.parse(profile)
    root = pathlib.Path(knowledge_root or values["knowledge_root"]).resolve()
    if root != pathlib.Path(values["knowledge_root"]).resolve():
        raise ValueError("knowledge_root does not match the profile")
    homes = plan_value.get("homes")
    if not homes:
        raise ValueError("apply requires a profile-backed plan")
    overrides = {row["tool"]: {"rules_target": row["rules_target"], "memory": row["memory"], "rules_guard": row["rules_guard"]}
                 for row in plan_value["tools"]}
    fresh = plan(inspect_tools(homes), plan_value["preset"], plan_value["development_root"], overrides, profile)
    if plan_fingerprint(fresh) != approval_fingerprint:
        raise ValueError("approved mutation list changed; rerun plan and approve the new fingerprint")
    composer, writes = target_plan(fresh, root)
    actual_targets = {str(item.target.path): (digest(item.original), digest(item.desired))
                      for item in writes if item.original != item.desired}
    approved_targets = {m["file"]: (m["current"], m["proposed"])
                        for m in fresh["mutation_list"] if m["kind"] == "rule target"}
    if actual_targets != approved_targets:
        raise ValueError("approved mutation list changed; rerun plan and approve the new fingerprint")
    # Render and validate every settings/profile update before touching targets.
    with tempfile.TemporaryDirectory(prefix="hippocampus-rules-settings-") as temporary:
        for index, (path, mutations) in enumerate(settings_changes(fresh["mutation_list"], trust_approved).items()):
            desired = render_settings(path, mutations, pathlib.Path(temporary) / (str(index) + path.suffix))
            target = composer.Target("codex", "settings", path, [])
            original, mode = composer.preflight_target(target, allow_missing_parents=True)
            writes.append(composer.PlannedWrite(target, original, mode, desired, "settings"))
        if any(m["kind"] == "profile" for m in fresh["mutation_list"]):
            candidate = pathlib.Path(temporary) / "profile.md"
            candidate.write_text(replace_rules_section(profile, fresh), encoding="utf-8")
            reader.validate(candidate)
            target = composer.Target("codex", "profile", profile, [])
            original, mode = composer.preflight_target(target)
            writes.append(composer.PlannedWrite(target, original, mode, candidate.read_bytes(), "profile"))
        else:
            reader.validate(profile)
    paths = [item.target.path for item in writes]
    if len(set(paths)) != len(paths):
        raise ValueError("target overlaps profile or memory settings")
    for path, expected in fresh["file_states"].items():
        path = pathlib.Path(path)
        if digest(path.read_bytes() if path.exists() else None) != expected:
            raise ValueError("approved mutation list changed; rerun plan and approve the new fingerprint")
    created = []
    try:
        for mutation in fresh["mutation_list"]:
            if mutation["kind"] == "directory":
                path = pathlib.Path(mutation["file"])
                path.mkdir()
                created.append(path)
        composer.write_all(writes)
    except (OSError, composer.ComposeError) as exc:
        for path in reversed(created):
            path.rmdir()
        raise ValueError(str(exc)) from exc
    return fresh


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("inspect", "plan", "apply", "repository"))
    parser.add_argument("--homes", help="JSON object mapping tool names to homes")
    parser.add_argument("--preset", choices=("standard", "thin"), default="standard")
    parser.add_argument("--development-root")
    parser.add_argument("--overrides", help="JSON object of per-tool approved row choices")
    parser.add_argument("--profile", help="profile to update after approval")
    parser.add_argument("--approve", action="store_true", help="apply the complete displayed mutation list")
    parser.add_argument("--approval-fingerprint", help="fingerprint printed by the approved plan")
    parser.add_argument("--approve-codex-hook-trust", action="store_true",
                        help="the user said yes to trusting the shown rules guard command in Codex")
    parser.add_argument("--portable", action="store_true", help="the user wants rules portable across tools")
    parser.add_argument("--repository", help="repository root for the repository command")
    args = parser.parse_args()
    homes = {key: pathlib.Path(value) for key, value in json.loads(args.homes).items()} if args.homes else None
    rows = inspect_tools(homes)
    overrides = json.loads(args.overrides) if args.overrides else None
    if args.command == "repository":
        if not args.repository:
            parser.error("repository requires --repository")
        try:
            print(json.dumps(repository_entries(args.repository, rows, args.profile), indent=2, sort_keys=True))
        except ValueError as exc:
            parser.error(str(exc))
        return
    try:
        value = rows if args.command == "inspect" else plan(rows, args.preset, args.development_root, overrides, args.profile)
    except ValueError as exc:
        parser.error(str(exc))
    if args.command == "plan":
        value["recommendation"] = recommend_preset(rows, args.portable)
    if args.command == "apply":
        if not args.profile:
            parser.error("apply requires --profile")
        if not args.approval_fingerprint:
            parser.error("apply requires --approval-fingerprint from the approved plan")
        try:
            value = apply(
                value,
                args.profile,
                approved=args.approve,
                approval_fingerprint=args.approval_fingerprint,
                trust_approved=args.approve_codex_hook_trust,
            )
        except ValueError as exc:
            parser.error(str(exc))
    print(json.dumps(value, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
