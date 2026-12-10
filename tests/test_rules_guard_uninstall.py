"""Uninstalling either tool removes the rules guard set-up wrote, and only it."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
USER_HOOK = {"matcher": "Bash", "hooks": [{"type": "command", "command": "user-hook", "timeout": 5}]}
GUARD = {"matcher": "apply_patch", "hooks": [{"type": "command", "command": "bash /pkg/hooks/rules-guard.sh", "timeout": 10}]}


def test_claude_uninstall_removes_the_rules_guard(tmp_path):
    home = tmp_path / "home"
    settings = home / ".claude/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"theme": "dark", "hooks": {"PreToolUse": [USER_HOOK, {**GUARD, "matcher": "Edit|Write"}]}}))
    cli = tmp_path / "agent"
    cli.write_text("#!/bin/sh\nexit 0\n")
    cli.chmod(0o755)
    result = subprocess.run([sys.executable, str(ROOT / "scripts/install-claude.py"), "--claude", str(cli), "--uninstall"],
                            env=dict(os.environ, HOME=str(home), CLAUDE_CONFIG_DIR=str(home / ".claude")),
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(settings.read_text()) == {"theme": "dark", "hooks": {"PreToolUse": [USER_HOOK]}}


def test_codex_uninstall_removes_the_rules_guard_and_its_trust(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("guard_uninstall_codex", ROOT / "scripts/install-codex.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / ".codex"
    home.mkdir()
    hooks = home / "hooks.json"
    hooks.write_text(json.dumps({"hooks": {"PreToolUse": [USER_HOOK, GUARD]}}))
    real = os.path.realpath(hooks)
    config = home / "config.toml"
    config.write_text(f'model = "x"\n\n[hooks.state."{real}:pre_tool_use:0:0"]\ntrusted_hash = "sha256:user"\n\n'
                      f'[hooks.state."{real}:pre_tool_use:1:0"]\ntrusted_hash = "sha256:guard"\n')
    monkeypatch.setattr(sys, "argv", ["install", "--codex-home", str(home), "--uninstall"])
    assert module.main() == 0
    assert json.loads(hooks.read_text()) == {"hooks": {"PreToolUse": [USER_HOOK]}}
    text = config.read_text()
    assert "sha256:user" in text and "sha256:guard" not in text and 'model = "x"' in text


def test_codex_uninstall_keeps_trust_for_a_user_hook_after_the_guard(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    from lib import codex_trust as trust
    spec = importlib.util.spec_from_file_location("guard_uninstall_codex_order", ROOT / "scripts/install-codex.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / ".codex"
    home.mkdir()
    hooks = home / "hooks.json"
    hooks.write_text(json.dumps({"hooks": {"PreToolUse": [GUARD, USER_HOOK]}}))
    real = os.path.realpath(hooks)
    user_hash = trust.hook_hash("PreToolUse", USER_HOOK, USER_HOOK["hooks"][0])
    (home / "config.toml").write_text(f'[hooks.state."{real}:pre_tool_use:0:0"]\ntrusted_hash = "sha256:guard"\n\n'
                                      f'[hooks.state."{real}:pre_tool_use:1:0"]\ntrusted_hash = "{user_hash}"\n')
    monkeypatch.setattr(sys, "argv", ["install", "--codex-home", str(home), "--uninstall"])
    assert module.main() == 0
    assert json.loads(hooks.read_text()) == {"hooks": {"PreToolUse": [USER_HOOK]}}
    state = tomllib.loads((home / "config.toml").read_text())["hooks"]["state"]
    assert state[f"{real}:pre_tool_use:0:0"]["trusted_hash"] == user_hash


def test_uninstall_keeps_a_user_hook_that_only_names_the_guard_script(tmp_path):
    home = tmp_path / "home"
    settings = home / ".claude/settings.json"
    settings.parent.mkdir(parents=True)
    mine = {"hooks": [{"type": "command", "command": "my-wrapper /x/hooks/rules-guard.sh --mine", "timeout": 5}]}
    settings.write_text(json.dumps({"hooks": {"PreToolUse": [mine]}}))
    cli = tmp_path / "agent"
    cli.write_text("#!/bin/sh\nexit 0\n")
    cli.chmod(0o755)
    result = subprocess.run([sys.executable, str(ROOT / "scripts/install-claude.py"), "--claude", str(cli), "--uninstall"],
                            env=dict(os.environ, HOME=str(home), CLAUDE_CONFIG_DIR=str(home / ".claude")),
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(settings.read_text()) == {"hooks": {"PreToolUse": [mine]}}
