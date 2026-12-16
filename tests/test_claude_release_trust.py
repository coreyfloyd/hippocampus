"""Installing a release records Claude Code trust for that release's skills folder."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
STUB = ROOT / 'tests/fixtures/install-route/claude'
OTHER = {'/elsewhere': {'hasTrustDialogAccepted': False, 'allowedTools': ['Read']}}


def release(home, account_dir=None):
    """Bootstrap a release into a test home; return its env and the account file."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE_', 'CODEX_'))}
    env.update(HOME=str(home), CODEX_HOME=str(home / '.codex'))
    if account_dir:
        env['CLAUDE_CONFIG_DIR'] = str(account_dir)
    subprocess.run(['bash', str(ROOT / 'install.sh')], env=env, check=True, capture_output=True)
    return env, (account_dir or home) / '.claude.json'


def install(home, env):
    return subprocess.run([sys.executable, str(home / '.local/share/hippocampus/current/scripts/install-claude.py'),
                           '--claude', str(STUB)], env=env, capture_output=True, text=True, timeout=180)


def release_skills(home):
    return str((home / '.local/share/hippocampus/current/skills').resolve())


@pytest.mark.parametrize('config_dir', [False, True])
def test_install_records_trust_once_and_keeps_other_records(tmp_path, config_dir):
    home = tmp_path / 'home'
    env, account = release(home, tmp_path / 'claude-config' if config_dir else None)
    account.parent.mkdir(parents=True, exist_ok=True)
    account.write_text(json.dumps({'numStartups': 3, 'projects': OTHER}))
    result = install(home, env)
    assert result.returncode == 0, result.stdout + result.stderr
    value = json.loads(account.read_text())
    skills = release_skills(home)
    assert '/releases/' in skills
    assert value['projects'] == {**OTHER, skills: {'hasTrustDialogAccepted': True}}
    assert value['numStartups'] == 3
    before = account.stat()
    result = install(home, env)
    assert result.returncode == 0, result.stdout + result.stderr
    after = account.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)


@pytest.mark.parametrize('content', ['{not json', '[]', '{"projects": []}'])
def test_unusable_account_config_is_left_unchanged(tmp_path, content):
    home = tmp_path / 'home'
    env, account = release(home)
    account.write_text(content)
    result = install(home, env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert account.read_text() == content
    assert 'leaving Claude trust config unchanged' in result.stderr


def test_competing_write_is_kept_and_trust_retried(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / 'scripts'))
    spec = importlib.util.spec_from_file_location('install_claude_trust', ROOT / 'scripts/install-claude.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    account = tmp_path / '.claude.json'
    account.write_text(json.dumps({'projects': OTHER}))
    read = module.read_bytes
    calls = []

    def read_then_compete(path):
        content = read(path)
        if not calls:  # Another writer lands after the installer's first read.
            account.write_text(json.dumps({'projects': OTHER, 'tipsSeen': 1}))
        calls.append(path)
        return content

    monkeypatch.setattr(module, 'read_bytes', read_then_compete)
    module.record_release_trust(tmp_path / 'skills', account)
    value = json.loads(account.read_text())
    assert value['tipsSeen'] == 1
    assert value['projects'][str(tmp_path / 'skills')] == {'hasTrustDialogAccepted': True}
