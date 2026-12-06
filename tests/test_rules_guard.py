"""The rules guard refuses an edit to a composed rules file and names its source, in both tools."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "hooks/rules-guard.sh"
COMPOSER = ROOT / "scripts/compose_rules.py"


def compose(tmp_path, tool, render="default"):
    """Compose one target from a test-owned source; return (source, target)."""
    knowledge = tmp_path / "knowledge"
    (knowledge / "context").mkdir(parents=True, exist_ok=True)
    source = knowledge / "context/rules.md"
    source.write_text("a rule\n")
    target = tmp_path / "home" / f"{tool}-{render}.md"
    target.parent.mkdir(exist_ok=True)
    config = tmp_path / f"{tool}-{render}.json"
    config.write_text(json.dumps({"knowledge_root": str(knowledge), "targets": [
        {"tool": tool, "file": str(target), "sources": ["context/rules.md"], "render": render}]}))
    subprocess.run([sys.executable, str(COMPOSER), "compose", "--config", str(config)], check=True, capture_output=True)
    return source, target


def claude_payload(path, tool="Edit", cwd=None):
    key = "notebook_path" if tool == "NotebookEdit" else "file_path"
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {key: str(path)},
            "cwd": str(cwd or Path(path).parent)}


def codex_payload(paths, cwd, verb="Update"):
    body = "*** Begin Patch\n" + "".join(f"*** {verb} File: {p}\n@@\n-old\n+new\n" for p in paths) + "*** End Patch\n"
    return {"hook_event_name": "PreToolUse", "tool_name": "apply_patch", "tool_input": {"command": body}, "cwd": str(cwd)}


def run(payload):
    result = subprocess.run(["bash", str(GUARD)], input=json.dumps(payload), text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["hookSpecificOutput"] if result.stdout.strip() else None


def assert_refused(decision, target, source):
    assert decision["hookEventName"] == "PreToolUse"
    assert decision["permissionDecision"] == "deny"
    assert str(target) in decision["permissionDecisionReason"]
    assert str(source) in decision["permissionDecisionReason"]


@pytest.mark.parametrize("tool,render", [("claude", "default"), ("claude", "literal"), ("codex", "default")])
@pytest.mark.parametrize("edit", ["Edit", "Write", "MultiEdit", "NotebookEdit"])
def test_claude_edit_to_a_composed_file_is_refused_with_its_source(tmp_path, tool, render, edit):
    source, target = compose(tmp_path, tool, render)
    assert_refused(run(claude_payload(target, edit)), target, source)


def test_claude_relative_path_resolves_from_the_session_directory(tmp_path):
    source, target = compose(tmp_path, "codex")
    assert_refused(run(claude_payload(target.name, cwd=target.parent)), target, source)


@pytest.mark.parametrize("verb", ["Update", "Delete", "Add"])
def test_codex_patch_to_a_composed_file_is_refused_with_its_source(tmp_path, verb):
    source, target = compose(tmp_path, "codex")
    assert_refused(run(codex_payload([target.name], target.parent, verb)), target, source)


def test_codex_patch_moving_onto_a_composed_file_is_refused(tmp_path):
    source, target = compose(tmp_path, "codex")
    other = target.parent / "notes.md"
    other.write_text("notes\n")
    payload = codex_payload([other], target.parent)
    payload["tool_input"]["command"] = payload["tool_input"]["command"].replace(
        "@@", f"*** Move to: {target}\n@@", 1)
    assert_refused(run(payload), target, source)


def test_codex_patch_naming_one_composed_file_among_others_is_refused(tmp_path):
    source, target = compose(tmp_path, "codex")
    other = target.parent / "notes.md"
    other.write_text("notes\n")
    assert_refused(run(codex_payload([other, target], target.parent)), target, source)


def test_edits_to_the_source_or_any_other_file_pass(tmp_path):
    source, target = compose(tmp_path, "claude")
    plain = tmp_path / "plain.md"
    plain.write_text("plain\n")
    for path in (source, plain, tmp_path / "absent.md"):
        assert run(claude_payload(path)) is None
        assert run(codex_payload([path], tmp_path)) is None


def test_a_user_owned_file_with_a_composed_block_passes(tmp_path):
    knowledge = tmp_path / "knowledge"
    (knowledge / "context").mkdir(parents=True)
    (knowledge / "context/rules.md").write_text("a rule\n")
    target = tmp_path / "AGENTS.md"
    target.write_text("my own rules\n")
    config = tmp_path / "targets.json"
    config.write_text(json.dumps({"knowledge_root": str(knowledge), "targets": [
        {"tool": "codex", "file": str(target), "sources": ["context/rules.md"]}]}))
    subprocess.run([sys.executable, str(COMPOSER), "compose", "--config", str(config)], check=True, capture_output=True)
    assert run(claude_payload(target)) is None


def test_no_composed_files_is_a_no_op(tmp_path):
    plain = tmp_path / "AGENTS.md"
    plain.write_text("rules\n")
    assert run(claude_payload(plain)) is None
    assert run(codex_payload([plain.name], tmp_path)) is None
    assert run({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": str(tmp_path)}) is None


@pytest.mark.parametrize("payload", ["not json", "[]", '{"tool_name": "Edit", "tool_input": "x"}'])
def test_a_malformed_payload_never_blocks(payload):
    result = subprocess.run(["bash", str(GUARD)], input=payload, text=True, capture_output=True)
    assert result.returncode == 0 and result.stdout == ""


def test_a_symlink_to_a_composed_file_is_refused(tmp_path):
    source, target = compose(tmp_path, "codex")
    link = tmp_path / "AGENTS.md"
    link.symlink_to(target)
    decision = run(claude_payload(link))
    assert decision["permissionDecision"] == "deny" and str(source) in decision["permissionDecisionReason"]


def test_codex_patch_moving_a_composed_file_away_is_refused(tmp_path):
    source, target = compose(tmp_path, "codex")
    payload = codex_payload([target], tmp_path)
    payload["tool_input"]["command"] = payload["tool_input"]["command"].replace(
        "@@", f"*** Move to: {tmp_path / 'elsewhere.md'}\n@@", 1)
    assert_refused(run(payload), target, source)


def test_a_directory_path_passes(tmp_path):
    assert run(claude_payload(tmp_path)) is None
    assert run(codex_payload([tmp_path], tmp_path)) is None


def test_a_broken_composer_fails_open(tmp_path):
    source, target = compose(tmp_path, "codex")
    package = tmp_path / "package"
    (package / "hooks").mkdir(parents=True)
    (package / "scripts/lib").mkdir(parents=True)
    shutil.copy(GUARD, package / "hooks/rules-guard.sh")
    shutil.copy(ROOT / "scripts/lib/rules_guard.py", package / "scripts/lib/rules_guard.py")
    (package / "scripts/compose_rules.py").write_text("raise SystemExit(3)\n")
    result = subprocess.run(["bash", str(package / "hooks/rules-guard.sh")], input=json.dumps(claude_payload(target)),
                            text=True, capture_output=True)
    assert result.returncode == 0 and result.stdout == ""
