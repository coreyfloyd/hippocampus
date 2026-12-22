#!/usr/bin/env python3
"""Rules guard engine: refuse an edit to a rules file the composer owns, or inside a
composed block in a user-owned file, and name its source.

Reads a PreToolUse payload on stdin. Claude Code's Edit, Write, MultiEdit and
NotebookEdit name one file in `tool_input`; Codex's apply_patch names each file
in its patch text. A file is composer-owned when it starts with the composer's
ownership header (`compose_rules.owned_sources`), wherever it lives. In any other
file, the edit is applied to the file's text in memory and refused when the text
between the composer's block markers would change. Prints one deny decision, in
the shape both tools accept, or nothing.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import sys

GUARD = "hooks/rules-guard.sh"
PATCH_PATH = re.compile(r"^\*\*\* (?:(?:Add|Update|Delete) File|Move to): (.+?)\s*$", re.M)
PATCH_FILE = re.compile(r"^\*\*\* (Add|Update|Delete) File: (.+?)\s*$")
PATCH_MOVE = re.compile(r"^\*\*\* Move to: (.+?)\s*$")


def composer():
    path = Path(__file__).resolve().parent.parent / "compose_rules.py"
    spec = importlib.util.spec_from_file_location("hippocampus_composer", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up while loading
    spec.loader.exec_module(module)
    return module


def is_guard_command(command) -> bool:
    """Exactly the command set-up registers: bash and an absolute path to hooks/rules-guard.sh."""
    try:
        words = shlex.split(command) if isinstance(command, str) else []
    except ValueError:
        return False
    return (len(words) == 2 and words[0] == "bash" and os.path.isabs(words[1])
            and words[1].endswith("/" + GUARD))


def edited_paths(payload: dict) -> list[str]:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return []
    if payload.get("tool_name") == "apply_patch":
        patch = tool_input.get("command")
        return PATCH_PATH.findall(patch) if isinstance(patch, str) else []
    value = tool_input.get("file_path") or tool_input.get("notebook_path")
    return [value] if isinstance(value, str) and value else []


def composed_block(text: str, module) -> tuple[str, list[str]] | None:
    """The composed block (markers included) and the sources it names; None without one well-formed block."""
    delimiters, offset = [], 0
    for line in text.splitlines(keepends=True):
        if module.is_block_delimiter(line.rstrip("\n").encode()):
            delimiters.append((offset, offset + len(line), b":block:start " in line.encode()))
        offset += len(line)
    # A malformed pair makes compose refuse with nothing written, so no edit is lost.
    if len(delimiters) != 2 or not delimiters[0][2] or delimiters[1][2]:
        return None
    sources = module.owned_sources(text[delimiters[0][1]:delimiters[1][0]].encode())
    return text[delimiters[0][0]:delimiters[1][1]], sources or []


def replaced(text: str, edits) -> str | None:
    """Claude Code's Edit or MultiEdit applied in order; None when one would fail."""
    if not isinstance(edits, list):
        return None
    for edit in edits:
        old = edit.get("old_string") if isinstance(edit, dict) else None
        new = edit.get("new_string")
        if not isinstance(old, str) or not old or not isinstance(new, str):
            return None
        old, new = old.replace("\r\n", "\n"), new.replace("\r\n", "\n")
        if old not in text:
            return None
        text = text.replace(old, new) if edit.get("replace_all") is True else text.replace(old, new, 1)
    return text


def find_lines(lines: list[str], wanted: list[str], start: int) -> int | None:
    # Exact, then ignoring trailing, then surrounding whitespace, as apply_patch matches.
    for normal in (lambda s: s, str.rstrip, str.strip):
        target = [normal(line) for line in wanted]
        for index in range(start, len(lines) - len(wanted) + 1):
            if [normal(line) for line in lines[index:index + len(wanted)]] == target:
                return index
    return None


def patched(text: str, body: list[str]) -> str | None:
    """A Codex Update File section's hunks applied to text; None when one does not apply."""
    lines, cursor, hunks = text.splitlines(), 0, []
    for line in body:
        if line.startswith("@@"):
            hunks.append((line[2:].strip(), []))
        elif hunks and line[:1] in (" ", "-", "+"):
            hunks[-1][1].append(line)
        elif hunks and line == "":
            hunks[-1][1].append(" ")
        # Any other line, such as "\ No newline at end of file", is ignored; the file keeps its final newline state.
    for anchor, hunk in hunks:
        if anchor:
            found = find_lines(lines, [anchor], cursor)
            if found is None:
                return None
            cursor = found + 1
        old = [line[1:] for line in hunk if line[0] in " -"]
        new = [line[1:] for line in hunk if line[0] in " +"]
        index = len(lines) if not old else find_lines(lines, old, cursor)
        if index is None:
            return None
        lines[index:index + len(old)] = new
        cursor = index + len(new)
    return "\n".join(lines) + ("\n" if text.endswith("\n") or not text else "")


def read_text(base: Path, value: str) -> tuple[Path, str | None]:
    """The path resolved from the session directory, and its text; None when it is not a readable file."""
    path = (base / Path(value).expanduser()).absolute()
    try:
        if not path.is_file():
            return path, None
        return path, path.read_bytes().decode("utf-8", "surrogateescape").replace("\r\n", "\n")
    except OSError:
        return path, None


def proposed_edits(payload: dict, base: Path):
    """(path, function from the file's text to its text after the edit, or None when unknown)."""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return
    tool = payload.get("tool_name")
    value = tool_input.get("file_path")
    if tool == "apply_patch":
        patch = tool_input.get("command")
        sections = []
        for line in patch.splitlines() if isinstance(patch, str) else []:
            match = PATCH_FILE.match(line)
            move = PATCH_MOVE.match(line)
            if match:
                sections.append([match[1], match[2], [], None])
            elif move and sections and sections[-1][0] == "Update" and not sections[-1][2]:
                sections[-1][3] = move[1]
            elif sections:
                sections[-1][2].append(line)
        for verb, path, body, destination in sections:
            if verb == "Delete" or destination:
                yield path, lambda _: ""
            if destination:
                # An unreadable source makes the move fail, so it passes.
                source = read_text(base, path)[1]
                yield destination, lambda _, source=source, body=body: None if source is None else patched(source, body)
            elif verb == "Update":
                yield path, lambda text, body=body: patched(text, body)
            elif verb == "Add":
                yield path, lambda _, body=body: "".join(line[1:] + "\n" for line in body if line.startswith("+"))
    elif isinstance(value, str) and value:
        if tool == "Write":
            content = tool_input.get("content")
            yield value, lambda _: content.replace("\r\n", "\n") if isinstance(content, str) else None
        elif tool == "Edit":
            yield value, lambda text: replaced(text, [tool_input])
        elif tool == "MultiEdit":
            yield value, lambda text: replaced(text, tool_input.get("edits"))


def deny_reason(payload: dict) -> str | None:
    module = composer()
    owned_sources = module.owned_sources
    base = Path(payload.get("cwd") or os.getcwd())
    for value in edited_paths(payload):
        path = (base / Path(value).expanduser()).absolute()
        try:
            if not path.is_file():
                continue
            with path.open("rb") as handle:
                # The header is the first line; an import entry is a few short lines.
                sources = owned_sources(handle.read(65536))
        except (OSError, ValueError):
            continue
        if sources is None:
            continue
        named = ", ".join(sources) or "none named; repair or remove its header"
        return (f"rules guard: {path} is generated by the hippocampus rule composer, and the next "
                f"compose overwrites any hand edit. Edit its source instead: {named}")
    for value, edit in proposed_edits(payload, base):
        path, text = read_text(base, value)
        if text is None:
            continue
        block = composed_block(text, module)
        after = edit(text) if block else None
        if after is None or (composed_block(after, module) or (None,))[0] == block[0]:
            continue
        named = ", ".join(block[1]) or "none named; repair the block or remove it"
        return (f"rules guard: this edit changes the composed block in {path}, and the next compose "
                f"replaces any hand edit inside it. Edit outside the block, or edit its source "
                f"instead: {named}")
    return None


def without_registration(value):
    """A hooks object without the rules guard, and the (group, handler) indexes it held in PreToolUse."""
    value = copy.deepcopy(value)
    hooks = value.get("hooks") if isinstance(value, dict) else None
    groups = hooks.get("PreToolUse") if isinstance(hooks, dict) else None
    if not isinstance(groups, list):
        return value, []
    removed, kept = [], []
    for group_index, group in enumerate(groups):
        handlers = group.get("hooks") if isinstance(group, dict) else None
        if not isinstance(handlers, list):
            kept.append(group)
            continue
        remaining = []
        for handler_index, handler in enumerate(handlers):
            if isinstance(handler, dict) and is_guard_command(handler.get("command")):
                removed.append((group_index, handler_index))
            else:
                remaining.append(handler)
        if remaining:
            kept.append({**group, "hooks": remaining})
    if kept:
        hooks["PreToolUse"] = kept
    else:
        hooks.pop("PreToolUse")
    return value, removed


def main() -> None:
    payload = json.loads(sys.stdin.read() or "{}")
    reason = deny_reason(payload) if isinstance(payload, dict) else None
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "deny",
                                                 "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    main()
