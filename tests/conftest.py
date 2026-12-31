"""Keep hippocampus tests independent of the caller's live handoff ledger."""
import os
import functools
import json
import sys
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest


# Remove caller credentials before any test setup copies the environment.
for _key in list(os.environ):
    if _key.endswith(("_TOKEN", "_KEY", "_SECRET", "_PASSWORD")):
        del os.environ[_key]

# Capture only path identities, never read the caller's state or backups.
_STATE_GUARD_DIR = Path(__file__).parent / "state_guard"
sys.path.insert(0, str(_STATE_GUARD_DIR))
from state_write_guard import install_write_guard

_PROTECTED_STATE = json.loads(os.environ["HIPPOCAMPUS_TEST_PROTECTED_STATE"]) if os.environ.get(
    "HIPPOCAMPUS_TEST_PROTECTED_STATE") else [str(Path.home() / path) for path in (
        ".local/state/hippocampus", ".config/hippocampus", ".claude", ".codex")]
_PROTECTED_STATE += [os.environ[key] for key in (
    "HANDOFF_STATE_DIR", "HANDOFF_LEDGER_DIR", "HANDOFF_TIMER_DIR", "HANDOFF_COMPACT_STATE_DIR",
    "CHECKLIST_STATE_DIR", "HIPPOCAMPUS_CONFIG", "CODEX_HOME", "CLAUDE_CONFIG_DIR",
    "HANDOFF_PATH", "HANDOFF_GUARD_OVERRIDE_PATH", "HANDOFF_GUARD_OVERRIDE_LEDGER")
    if os.environ.get(key) and not os.environ.get("HIPPOCAMPUS_TEST_PROTECTED_STATE")]
_PROTECTED_STATE = [str(Path(root).expanduser().resolve()) for root in _PROTECTED_STATE]
install_write_guard(_PROTECTED_STATE)
ROOT = Path(__file__).resolve().parents[1]
# The caller's git environment, before isolate_git_configuration hides its global excludes file.
_CALLER_GIT_ENV = {key: value for key, value in os.environ.items()
                   if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}


def copy_checkout(destination, source, temporary_root):
    """Copy a checkout as a clone sees it: tracked and unignored files only, so no
    .git, .worktrees or dist, and nothing under a temporary root inside it."""
    source = Path(source).resolve()
    temporary_root = Path(temporary_root).resolve()
    # An xdist worker's basetemp is popen-gwN; the run's root holds its siblings too.
    if temporary_root.name.startswith('popen-gw'):
        temporary_root = temporary_root.parent
    skipped = [root for root in (temporary_root, Path(tempfile.gettempdir()).resolve())
               if root.is_relative_to(source)]
    listing = subprocess.run(['git', '-C', str(source), 'ls-files', '-z', '--cached', '--others',
                              '--exclude-standard'], capture_output=True, text=True, check=True,
                             env=_CALLER_GIT_ENV).stdout
    for name in sorted(set(filter(None, listing.split('\0')))):
        path = source / name
        # A nested repository is listed as one folder entry; a clone would not hold it.
        if path.is_dir() and not path.is_symlink():
            continue
        if os.path.lexists(path) and not any(path.is_relative_to(root) for root in skipped):
            (destination / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination / name, follow_symlinks=False)


@pytest.fixture
def checkout_copy(tmp_path_factory):
    """copy_checkout of this repository, skipping the run's temporary root."""
    return functools.partial(copy_checkout, source=ROOT, temporary_root=tmp_path_factory.getbasetemp())


@pytest.fixture(autouse=True)
def removed_folders(tmp_path, monkeypatch):
    """Folders removed when the test finishes, pass or fail; pytest keeps them otherwise."""
    folders = [tmp_path]
    yield folders
    monkeypatch.undo()  # a test's patched os or shutil call must not run the removal
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture(autouse=True)
def isolate_all_state(tmp_path, tmp_path_factory, monkeypatch, removed_folders):
    """Subprocesses inherit isolation; omitted overrides trip a fake-home guard.

    Never inspect the caller's state. The fake home models its default layout,
    with sentinels that must survive every test and all its fixture teardowns.
    Explicit state/config/tool paths live outside those guarded defaults.
    """
    monkeypatch.setenv("HIPPOCAMPUS_TEST_PROTECTED_STATE", json.dumps(_PROTECTED_STATE))
    monkeypatch.setenv("PYTHONPATH", str(_STATE_GUARD_DIR) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    home = tmp_path_factory.mktemp("isolated-home")
    removed_folders.append(home)
    roots = [home / name for name in (".local", ".config", ".cache", ".claude", ".codex")]
    for root in roots:
        root.mkdir(parents=True)
        (root / "sentinel").write_text("default state must remain untouched")

    def contents():
        return {str(path.relative_to(home)): ("symlink:" + os.readlink(path) if path.is_symlink() else
                    "missing" if not path.exists() else "directory" if path.is_dir() else path.read_bytes())
                for root in roots for path in [root, *root.rglob("*")]}

    before = contents()
    surfaces = {
        "HOME": home,
        "XDG_CONFIG_HOME": tmp_path / "xdg-config",
        "XDG_STATE_HOME": tmp_path / "xdg-state",
        "XDG_CACHE_HOME": tmp_path / "xdg-cache",
        "XDG_DATA_HOME": tmp_path / "xdg-data",
        "CODEX_HOME": tmp_path / "codex-home",
        "CLAUDE_CONFIG_DIR": tmp_path / "claude-config",
        "HIPPOCAMPUS_CONFIG": tmp_path / "hippocampus-config.json",
        "HANDOFF_STATE_DIR": tmp_path / "handoffs",
        "HANDOFF_LEDGER_DIR": tmp_path / "handoff-ledger",
        "HANDOFF_TIMER_DIR": tmp_path / "timed-checkpoints",
        "HANDOFF_COMPACT_STATE_DIR": tmp_path / "compact-state",
        "CHECKLIST_STATE_DIR": tmp_path / "checklist-state",
    }
    for key, path in surfaces.items():
        monkeypatch.setenv(key, str(path))
    for key in ("HANDOFF_PATH", "HANDOFF_GUARD_OVERRIDE_PATH", "HANDOFF_GUARD_OVERRIDE_LEDGER",
                "CHECKLIST_USER_PROFILE"):
        monkeypatch.delenv(key, raising=False)
    yield
    assert contents() == before, "unisolated state write: a fixture used a default home path; set its override"


@pytest.fixture
def codex_cli():
    """Resolve the installed CLI before timer isolation adds its queue-only stub."""
    return shutil.which('codex')


@pytest.fixture
def requires_codex_cli(codex_cli):
    if not codex_cli:
        if os.environ.get('CI'):
            pytest.fail('codex command required in CI', pytrace=False)
        pytest.skip('codex command unavailable')


@pytest.fixture
def under_tools(tmp_path):
    """Wrap a command in bash processes named `claude` and `codex`, outer tool first."""
    bin_dir = tmp_path / 'tool-processes'
    bin_dir.mkdir()
    for name in ('claude', 'codex'):
        (bin_dir / name).symlink_to(shutil.which('bash'))

    def wrap(tools, command):
        command = [str(arg) for arg in command]
        for tool in reversed(tools):
            command = [str(bin_dir / tool), '-c', '"$@"; exit $?', '_', *command]
        return command

    return wrap


@pytest.fixture(autouse=True)
def isolate_session_identity(monkeypatch):
    """No test takes its invoking worker's session as a pickup successor."""
    monkeypatch.delenv("CLAUDE_SESSION_ID", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    monkeypatch.delenv("HIPPOCAMPUS_HARNESS", raising=False)


@pytest.fixture(autouse=True)
def isolate_git_configuration(monkeypatch):
    """Fixture repositories never use the caller's git identity or configuration."""
    for key in os.environ:
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")


@pytest.fixture(autouse=True)
def isolate_timed_checkpoints(tmp_path, tmp_path_factory, monkeypatch, codex_cli, removed_folders):
    """Test timers cannot survive as future queues into the caller's sessions."""
    directory = tmp_path / 'timed-checkpoints'
    monkeypatch.setenv('HANDOFF_TIMER_DIR', str(directory))
    if not codex_cli:
        # Timer scheduling only needs queue. Keep native verification unavailable,
        # and put the stub outside tmp_path so fixture git repositories stay clean.
        commands = tmp_path_factory.mktemp('codex-timer-bin')
        removed_folders.append(commands)
        stub = commands / 'codex'
        stub.write_text('#!/bin/sh\n[ "$1" = queue ] && exit 0\n'
                        'echo "codex timer stub only supports queue" >&2\nexit 1\n')
        stub.chmod(0o755)
        monkeypatch.setenv('PATH', str(commands), prepend=os.pathsep)
    yield
    # Workers observe removal under their schedule lock and then exit.
    for path in directory.glob('*.pending.json'):
        path.unlink(missing_ok=True)
