#!/usr/bin/env python3
"""Transactionally install the Claude plugin from a checkout or extracted release."""
from __future__ import annotations

import argparse
import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from lib import install_recovery as recovery
from lib.install_conflicts import PLUGIN, marketplace_plan, read_object, refuse_standalone
from lib.lessons import warn_retired
from lib.rules_guard import without_registration

ROOT = Path(__file__).resolve().parent.parent
TRUST_WRITE_ATTEMPTS = 3


def owned_link(path, home):
    if not path.is_symlink():
        return False
    target = Path(os.readlink(path))
    root = home / '.local/share/hippocampus'
    return (target == root / 'current/skills' / path.name or
            target.parent.name == 'skills' and target.name == path.name and
            target.parent.parent.parent == root / 'releases')


def marketplace_source(runtime):
    """Register releases through `current`, so an upgrade keeps the same source."""
    if ROOT.parent != (runtime / 'releases').resolve():
        return ROOT
    current = runtime / 'current'
    if current.resolve() != ROOT:
        raise ValueError(f'this release is not active; run the helper from {current}')
    return current


def install(claude, plan, source, config):
    def cli(*command):
        subprocess.run([claude, 'plugin', *command], check=True)

    add = ('install', 'hippocampus', '--marketplace', str(source))
    settings = config / 'settings.json'
    # Install enables the plugin, so a disabled plugin is disabled again after any plan.
    disabled = read_object(settings).get('enabledPlugins', {}).get(PLUGIN) is False
    if plan == 'registered':
        # A moved `current` is the same source: install is a no-op, update records it.
        cli(*add)
        cli('marketplace', 'update', 'hippocampus')
        cli('update', PLUGIN)
    elif plan == 'earlier-release':
        # The CLI cannot change a marketplace's source, and uninstalling clears
        # the plugin's options, so they are carried across.
        options = read_object(settings).get('pluginConfigs', {}).get(PLUGIN)
        if PLUGIN in read_object(config / 'plugins/installed_plugins.json').get('plugins', {}):
            cli('uninstall', PLUGIN, '--keep-data')
        cli('marketplace', 'remove', 'hippocampus')
        cli(*add)
        if options is not None:
            recovery.write_plugin_options(settings, options)
    else:
        cli(*add)
    if disabled:
        cli('disable', PLUGIN)


def account_file(home):
    """Claude Code's account config: inside CLAUDE_CONFIG_DIR when set, else beside ~/.claude."""
    config_dir = os.environ.get('CLAUDE_CONFIG_DIR')
    return Path(config_dir).expanduser() / '.claude.json' if config_dir else home / '.claude.json'


def read_bytes(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def replace_if_unchanged(path, data, expected):
    """Atomically replace `path` only while it still holds `expected`.

    Claude Code has no lock another process can join, so this compare just before
    the replace narrows the window; the caller re-reads and retries if it lost.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, prefix=f'.{path.name}.',
                                     suffix='.tmp', delete=False) as temporary:
        temporary.write(json.dumps(data, indent=2, ensure_ascii=False) + '\n')
        temporary.flush()
        os.fsync(temporary.fileno())
    temporary = Path(temporary.name)
    try:
        if read_bytes(path) != expected:
            return False
        if expected is not None:
            os.chmod(temporary, path.stat().st_mode & 0o7777)
        temporary.replace(path)
        return True
    finally:
        temporary.unlink(missing_ok=True)


def record_release_trust(skills, account):
    """Record Claude Code trust for a release's skills folder, and nothing else.

    Claude Code checks trust on the resolved path, so each release's skills folder
    needs its own record. An unusable account file is left for its owner to repair.
    """
    for _ in range(TRUST_WRITE_ATTEMPTS):
        try:
            content = read_bytes(account)
            config = json.loads(content) if content is not None else {}
            if not isinstance(config, dict):
                raise ValueError('top-level JSON value is not an object')
            projects = config.setdefault('projects', {})
            if not isinstance(projects, dict):
                raise ValueError('projects value is not an object')
            project = projects.setdefault(str(skills), {})
            if not isinstance(project, dict):
                raise ValueError(f'project record for {skills} is not an object')
            if project.get('hasTrustDialogAccepted') is True:
                return
            project['hasTrustDialogAccepted'] = True
            if replace_if_unchanged(account, config, content):
                return
        except (OSError, ValueError) as error:
            print(f'hippocampus install: leaving Claude trust config unchanged: {error}', file=sys.stderr)
            return
    print('hippocampus install: leaving Claude trust config unchanged after concurrent updates', file=sys.stderr)


def rollback(paths, links, backup):
    """Restore every path and link it can; return what it could not restore."""
    problems, leftovers = [], []
    for path, target in links.items():
        if not os.path.lexists(path):
            recovery.attempt(problems, f'skill link {path} -> {target}', path.symlink_to, target)
    plugins, settings = paths
    saved = backup / plugins.name
    existed = os.path.lexists(saved)
    if existed:
        recovery.restore(saved, plugins, problems)
    if plugins.is_dir():
        recovery.prune(saved, plugins, leftovers)
    for name in recovery.REGISTRIES:
        if not os.path.lexists(saved / name):
            recovery.attempt(problems, str(plugins / name), recovery.forget_registrations, plugins / name)
    if not existed:
        with contextlib.suppress(OSError):  # Another tool's files keep it in place.
            plugins.rmdir()
    if os.path.lexists(backup / settings.name):
        recovery.restore(backup / settings.name, settings, problems)
    else:
        recovery.attempt(problems, str(settings), recovery.forget_registrations, settings)
    for leftover in leftovers:
        print(f'hippocampus install: left in place: {leftover}', file=sys.stderr)
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--claude', default=shutil.which('claude'))
    parser.add_argument('--uninstall', action='store_true')
    args = parser.parse_args()
    if not args.uninstall:
        refuse_standalone()
        warn_retired()
    if not args.claude:
        parser.error('claude executable is required')
    home = Path.home()
    config = Path(os.environ.get('CLAUDE_CONFIG_DIR', home / '.claude')).expanduser().resolve()
    runtime = home / '.local/share/hippocampus'
    if not args.uninstall:
        source = marketplace_source(runtime)
        plan = marketplace_plan(config, source, runtime)
    config.mkdir(parents=True, exist_ok=True)
    lock = config / '.hippocampus-install-lock'
    lock.mkdir()  # Refuse overlapping cutovers rather than snapshotting a partial state.
    try:
        recovery.refuse_pending(config)
        paths = [config / 'plugins', config / 'settings.json']
        links = {p: os.readlink(p) for p in (config / 'skills').glob('*') if owned_link(p, home)}
        for path in paths:
            if path.is_symlink():
                raise ValueError(f'cannot transactionally replace symlinked plugin settings: {path}')
        backup = recovery.create(config)
        try:
            for path in paths:
                recovery.snapshot(path, backup / path.name)
        except BaseException:
            recovery.discard(backup)  # Nothing has changed yet.
            raise
        try:
            for path in links:
                path.unlink()
            if args.uninstall:
                subprocess.run([args.claude, 'plugin', 'uninstall', PLUGIN], check=True)
                # Set-up wrote the rules guard into settings; uninstall removes it.
                settings, removed = without_registration(read_object(paths[1]))
                if removed:
                    paths[1].write_text(json.dumps(settings, indent=2) + '\n')
            else:
                install(args.claude, plan, source, config)
        except BaseException:
            problems = ['the restore was interrupted']
            try:
                problems = rollback(paths, links, backup)
            finally:
                recovery.close(backup, problems)
            raise
        recovery.discard(backup)
    finally:
        lock.rmdir()
    if not args.uninstall and source != ROOT:
        record_release_trust(ROOT / 'skills', account_file(home))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit('hippocampus Claude install: ' + str(error))
