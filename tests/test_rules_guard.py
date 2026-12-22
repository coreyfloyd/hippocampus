"""The rules guard refuses an edit to a composed rules file, or inside a composed block, and names its source, in both tools."""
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


def compose_block(tmp_path, tool="codex", render="default"):
    """Compose a block into a user-owned file; return (source, target, the block's text)."""
    knowledge = tmp_path / "knowledge"
    (knowledge / "context").mkdir(parents=True, exist_ok=True)
    source = knowledge / "context/rules.md"
    source.write_text("a rule\n")
    target = tmp_path / "AGENTS.md"
    target.write_text("my own rules\n")
    config = tmp_path / "targets.json"
    config.write_text(json.dumps({"knowledge_root": str(knowledge), "targets": [
        {"tool": tool, "file": str(target), "sources": ["context/rules.md"], "render": render}]}))
    subprocess.run([sys.executable, str(COMPOSER), "compose", "--config", str(config)], check=True, capture_output=True)
    target.write_text(target.read_text() + "my closing rule\n")
    text = target.read_text()
    block = text[text.index("<!-- hippocampus-rules:block:start"):text.index("my closing rule")]
    return source, target, block


def edit_payload(target, old, new="changed", replace_all=False):
    payload = claude_payload(target)
    payload["tool_input"].update(old_string=old, new_string=new, replace_all=replace_all)
    return payload


def multi_edit_payload(target, olds):
    payload = claude_payload(target, "MultiEdit")
    payload["tool_input"]["edits"] = [{"old_string": old, "new_string": "changed"} for old in olds]
    return payload


def write_payload(target, content):
    payload = claude_payload(target, "Write")
    payload["tool_input"]["content"] = content
    return payload


def patch_payload(target, hunk):
    body = f"*** Begin Patch\n*** Update File: {target}\n{hunk}*** End Patch\n"
    return {"hook_event_name": "PreToolUse", "tool_name": "apply_patch", "tool_input": {"command": body},
            "cwd": str(target.parent)}


@pytest.mark.parametrize("tool,render", [("claude", "default"), ("claude", "literal"), ("codex", "default")])
def test_claude_edit_inside_a_composed_block_is_refused_with_its_sources(tmp_path, tool, render):
    source, target, block = compose_block(tmp_path, tool, render)
    inside = block.splitlines(keepends=True)[1]
    assert_refused(run(edit_payload(target, inside)), target, source)


def test_claude_edit_across_a_block_marker_is_refused(tmp_path):
    source, target, block = compose_block(tmp_path)
    assert_refused(run(edit_payload(target, "my own rules\n" + block.splitlines(keepends=True)[0])), target, source)


def test_claude_replace_all_reaching_into_a_composed_block_is_refused(tmp_path):
    source, target, _ = compose_block(tmp_path)
    assert_refused(run(edit_payload(target, "rule", replace_all=True)), target, source)


def test_claude_multi_edit_with_one_edit_inside_a_composed_block_is_refused(tmp_path):
    source, target, block = compose_block(tmp_path)
    inside = block.splitlines(keepends=True)[1]
    assert_refused(run(multi_edit_payload(target, ["my own rules", inside])), target, source)


def test_claude_write_changing_a_composed_block_is_refused(tmp_path):
    source, target, block = compose_block(tmp_path)
    assert_refused(run(write_payload(target, target.read_text().replace(block, ""))), target, source)


def test_claude_edits_outside_a_composed_block_pass(tmp_path):
    _, target, block = compose_block(tmp_path)
    assert run(edit_payload(target, "my own rules")) is None
    assert run(edit_payload(target, "my closing rule")) is None
    assert run(multi_edit_payload(target, ["my own rules", "my closing rule"])) is None
    assert run(write_payload(target, "new opening\n" + block + "new closing\n")) is None


def test_codex_hunk_inside_a_composed_block_is_refused_with_its_sources(tmp_path):
    source, target, block = compose_block(tmp_path)
    inside = block.splitlines()[1]
    assert_refused(run(patch_payload(target, f"@@\n-{inside}\n+changed\n")), target, source)


def test_codex_hunk_adding_a_line_inside_a_composed_block_is_refused(tmp_path):
    source, target, block = compose_block(tmp_path)
    start = block.splitlines()[0]
    assert_refused(run(patch_payload(target, f"@@\n {start}\n+added\n")), target, source)


def test_codex_hunks_outside_a_composed_block_pass(tmp_path):
    _, target, block = compose_block(tmp_path)
    end = block.splitlines()[-1]
    assert run(patch_payload(target, "@@\n-my own rules\n+my rules\n")) is None
    assert run(patch_payload(target, f"@@\n {end}\n-my closing rule\n+closing\n")) is None


def test_codex_patch_replacing_a_file_with_a_composed_block_is_refused(tmp_path):
    source, target, _ = compose_block(tmp_path)
    body = f"*** Begin Patch\n*** Add File: {target}\n+fresh\n*** End Patch\n"
    payload = {"hook_event_name": "PreToolUse", "tool_name": "apply_patch", "tool_input": {"command": body},
               "cwd": str(tmp_path)}
    assert_refused(run(payload), target, source)


def test_codex_hunk_outside_a_block_ending_the_file_without_a_newline_passes(tmp_path):
    _, target, block = compose_block(tmp_path)
    target.write_text("top\n" + block.rstrip("\n"))
    hunk = "@@\n-top\n+changed\n"
    assert run(patch_payload(target, hunk)) is None
    assert run(patch_payload(target, hunk + "\\ No newline at end of file\n")) is None


def move_payload(source, dest, hunk=""):
    body = f"*** Begin Patch\n*** Update File: {source}\n*** Move to: {dest}\n{hunk}*** End Patch\n"
    return {"hook_event_name": "PreToolUse", "tool_name": "apply_patch", "tool_input": {"command": body},
            "cwd": str(Path(dest).parent)}


def delete_payload(path, cwd):
    body = f"*** Begin Patch\n*** Delete File: {path}\n*** End Patch\n"
    return {"hook_event_name": "PreToolUse", "tool_name": "apply_patch", "tool_input": {"command": body}, "cwd": str(cwd)}


def test_codex_delete_of_a_file_holding_a_composed_block_is_refused(tmp_path):
    source, target, _ = compose_block(tmp_path)
    assert_refused(run(delete_payload(target, tmp_path)), target, source)
    assert_refused(run(delete_payload("AGENTS.md", tmp_path)), target, source)


@pytest.mark.parametrize("hunk", ["", "@@\n-my own rules\n+mine\n"])
def test_codex_move_away_from_a_file_holding_a_composed_block_is_refused(tmp_path, hunk):
    source, target, _ = compose_block(tmp_path)
    assert_refused(run(move_payload(target, tmp_path / "moved.md", hunk)), target, source)


@pytest.mark.parametrize("hunk", ["", "@@\n-x\n+y\n"])
def test_codex_move_onto_a_file_holding_a_composed_block_is_refused(tmp_path, hunk):
    source, target, _ = compose_block(tmp_path)
    other = tmp_path / "other.md"
    other.write_text("x\n")
    assert_refused(run(move_payload(other, target, hunk)), target, source)


def test_codex_move_onto_a_file_keeping_its_composed_block_passes(tmp_path):
    _, target, block = compose_block(tmp_path)
    copy = tmp_path / "copy.md"
    copy.write_text("new opening\n")
    hunk = "@@\n new opening\n" + "".join(f"+{line}\n" for line in block.splitlines())
    assert run(move_payload(copy, target, hunk)) is None


def test_codex_delete_and_move_of_files_without_a_well_formed_block_pass(tmp_path):
    _, target, block = compose_block(tmp_path)
    target.write_text(target.read_text().replace(block.splitlines(keepends=True)[-1], ""))
    plain = tmp_path / "plain.md"
    plain.write_text("plain\n")
    assert run(delete_payload(target, tmp_path)) is None
    assert run(delete_payload(plain, tmp_path)) is None
    assert run(move_payload(plain, tmp_path / "renamed.md")) is None


def test_codex_move_from_an_unreadable_source_fails_open(tmp_path):
    _, target, _ = compose_block(tmp_path)
    assert run(move_payload(tmp_path / "missing.md", target)) is None
