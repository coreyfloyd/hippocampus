#!/usr/bin/env python3
"""Publish configured instruction targets and source artifacts in one transaction.

The caller supplies source selections, legacy ownership and destination paths.
This module has no dependency on a runtime, a particular rule layout or a fleet.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
from string import Template
import sys
import tempfile


class CompositionFailure(ValueError):
    def __init__(self, target, cause, key=None):
        self.target, self.cause = str(target), str(cause)
        self.key = key or self.target
        super().__init__(self.target + ': ' + self.cause)


class NoInstalledCheckout(CompositionFailure):
    """An installation requires a stable checkout, rather than its running copy."""


class Installation:
    def __init__(self, config, variables=None, report=None):
        self.config = config
        self.variables = dict(os.environ, HOME=str(Path.home()),
                              XDG_CONFIG_HOME=os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config')),
                              CODEX_HOME=os.environ.get('CODEX_HOME', str(Path.home() / '.codex')))
        self.variables.update(variables or {})
        self.report = report or (lambda failures, successes: None)

    def path(self, value, root=None):
        value = Template(value).substitute(self.variables)
        path = Path(os.path.expanduser(value))
        return ((root / path) if root is not None and not path.is_absolute() else path).absolute()

    def knowledge_root(self):
        override = os.environ.get(self.config.get('knowledge_root_env', ''))
        if override or self.config.get('knowledge_root'):
            return self.path(override or self.config['knowledge_root'])
        override = os.environ.get(self.config.get('profile_env', ''))
        profile = self.path(override or self.config['profile'])
        if not profile.exists():
            return None
        frontmatter = profile.read_text().split('---', 2)
        if len(frontmatter) >= 3:
            for line in frontmatter[1].splitlines():
                if line.startswith('knowledge_root:'):
                    value = line.split(':', 1)[1].strip().strip('\"\'')
                    if value:
                        return self.path(value)
        return None

    def installed_link(self):
        return self.path(self.config['installed_checkout'])

    def installed_checkout(self):
        link = self.installed_link()
        if not link.exists():
            raise NoInstalledCheckout(link, 'no installed checkout: the link is missing or dangling')
        checkout = link.resolve()
        required = self.config.get('checkout_required_file')
        if required and not (checkout / required).is_file():
            raise NoInstalledCheckout(link, f'no installed checkout: {checkout} has no configured entry')
        self.variables['INSTALLED_CHECKOUT'] = str(checkout)
        return checkout

    def user_targets(self):
        return [(row['tool'], self.path(row['file'])) for row in self.config['targets']
                if row.get('scope', 'user') == 'user']

    def onboarded_root(self, targets=None):
        root = self.knowledge_root()
        if root is None:
            return None
        documents = [self.path(name, root) for name in self.config.get('activation_sources', self.config.get('required_sources', []))]
        if root.is_dir() and all(path.is_file() for path in documents):
            return root
        if any(path.is_file() and b'<!-- hippocampus-rules:' in path.read_bytes()
               for path in (targets if targets is not None else [p for _, p in self.user_targets()])):
            missing = [str(p) for p in documents if not p.is_file()]
            raise CompositionFailure(missing[0] if missing else root,
                                     'rules source missing or unavailable after composition: ' + ', '.join(missing))
        return None

    def composer(self):
        path = Path(os.environ.get(self.config.get('composer_env', ''), str(Path(__file__).with_name('compose_rules.py'))))
        try:
            if not path.is_file():
                raise ValueError('Hippocampus composer missing; install a composer-enabled release or configure its path')
            spec = importlib.util.spec_from_file_location('hippocampus_rules_composer', path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            return module
        except (Exception, SystemExit) as exc:
            raise CompositionFailure(path, exc, key='composer') from exc

    def legacy_owned(self, path, row):
        if path.is_symlink():
            return path.resolve() in [self.path(value).resolve() for value in row.get('legacy_symlinks', [])]
        if not path.exists():
            return False
        first = path.read_text().splitlines()[:1]
        return bool(first and first[0] in row.get('legacy_headers', []))

    def refresh(self, check=False):
        root = self.onboarded_root()
        if root is None:
            print('rules: inactive knowledge root; user instructions preserved')
            return [], []
        self.variables['KNOWLEDGE_ROOT'] = str(root)
        if self.config.get('installed_checkout'):
            self.installed_checkout()
        module = self.composer()
        if os.environ.get('HIPPOCAMPUS_ROUTING'):
            print('rules: HIPPOCAMPUS_ROUTING is retired since Hippocampus 0.16.0; nothing written for it', file=sys.stderr)
        plans, seen = [], set()
        rows = []
        for row in self.config['targets']:
            if row.get('if_env') and not os.environ.get(row['if_env']):
                continue
            destination = self.path(row['file'])
            if row.get('if_env') and any(path == destination for _, path, _ in rows):
                continue
            sources = [self.path(row['source'], root), *[self.path(p, root) for p in row.get('extras', [])]]
            sources += [p for p in (self.path(value, root) for value in row.get('optional_extras', [])) if p.is_file()]
            rows.append((row, destination, sources))
        required = [self.path(name, root) for name in self.config.get('required_sources', [])]
        artifacts = self.config.get('artifacts')
        artifact_sources = []
        if artifacts:
            directory = self.path(artifacts['source'], root)
            if not directory.is_dir() or any(p.is_dir() for p in directory.iterdir()):
                raise CompositionFailure(directory, 'artifact source must be a directory without subdirectories')
            artifact_sources = sorted(directory.glob('*.md'))
        sources = {p.resolve() for _, _, paths in rows for p in paths}
        sources.update(p.resolve() for p in [*required, *artifact_sources])
        for source in required:
            module.read_source(source)

        def reserve(path):
            if path.resolve() in sources or path.resolve() in seen:
                raise CompositionFailure(path, 'duplicate target or target overlaps source')
            seen.add(path.resolve())

        for row, path, paths in rows:
            reserve(path)
            try:
                owned = self.legacy_owned(path, row)
                if row.get('preserve_unowned') and (path.exists() or path.is_symlink()) and not owned and (
                        path.is_symlink() or not module.has_ownership_header(path.read_bytes())):
                    print('rules: user-owned target preserved: ' + str(path))
                    continue
                if path.is_symlink() and not owned:
                    raise ValueError('unrecognized instruction symlink: ' + str(path))
                target = module.Target(row['tool'], row.get('scope', 'user'), path, paths, row.get('render', 'default'))
                original, mode = module.preflight_target(target, allow_missing_parents=True, read_only=check)
                bodies = [module.read_source(p) for p in paths]
                for old, new in row.get('replacements', {}).items():
                    bodies = [body.replace(old.encode(), Template(new).substitute(self.variables).encode()) for body in bodies]
                content = module.target_content(target, bodies)
                generated = owned or original is None or module.has_ownership_header(original)
                if generated and original is not None and any(module.is_block_delimiter(line.rstrip(b'\r\n')) for line in original.splitlines()):
                    module.parse_user_block(original, content, path)
                if row.get('require_owned') and not generated:
                    raise ValueError('unrecognized generated target: ' + str(path))
                desired = content if generated else module.parse_user_block(original or b'', content, path)
                maximum = row.get('max_bytes')
                if maximum is not None and len(desired) >= maximum:
                    raise ValueError(f'{path}: {len(desired)} bytes; exceeds configured {maximum / 1048576:g} MiB instruction limit')
                if row.get('reject_pattern') and re.search(row['reject_pattern'], desired.decode()):
                    raise ValueError('retired rule reference remains in ' + str(path))
                plans.append(module.PlannedWrite(target, original, mode, desired, 'composer-owned' if generated else 'user-owned'))
            except Exception as exc:
                raise CompositionFailure(path, exc) from exc
        if artifacts:
            manifest = self.path(artifacts['manifest'])
            installed = []
            for source in artifact_sources:
                path = manifest.parent / artifacts.get('directory', 'practices') / source.name
                reserve(path)
                target = module.Target('codex', 'artifact', path, [source])
                original, mode = module.preflight_target(target, allow_missing_parents=True, read_only=check)
                plans.append(module.PlannedWrite(target, original, mode, module.read_source(source), 'composer-owned'))
                installed.append(str(path))
            reserve(manifest)
            target = module.Target('codex', 'artifact-manifest', manifest, artifact_sources)
            original, mode = module.preflight_target(target, allow_missing_parents=True, read_only=check)
            desired = (json.dumps({'files': installed, 'sources': list(map(str, artifact_sources))}, indent=2) + '\n').encode()
            plans.append(module.PlannedWrite(target, original, mode, desired, 'composer-owned'))
        if check:
            stale = [str(p.target.path) for p in plans if p.original != p.desired or p.target.path.is_symlink()]
            if stale:
                raise ValueError('stale composed rules: ' + ', '.join(stale))
        else:
            for item in plans:
                item.target.path.parent.mkdir(parents=True, exist_ok=True)
            links = {p.target.path: os.readlink(p.target.path) for p in plans if p.target.path.is_symlink()}
            try:
                module.write_all(plans)
            except Exception:
                for path, destination in links.items():
                    if not path.is_symlink() or os.readlink(path) != destination:
                        with tempfile.TemporaryDirectory(prefix='.rules-rollback-', dir=path.parent) as directory:
                            temporary = Path(directory) / 'link'
                            temporary.symlink_to(destination)
                            os.replace(temporary, path)
                raise
        for item in plans:
            print('rules: ' + item.ownership + ': ' + str(item.target.path))
        print('rules: checked user targets for retired references')
        return [str(p.target.path) for p in plans], []

    def report_safe(self, failures, successes):
        try:
            self.report(failures, successes)
        except Exception as exc:
            print('rules: WARNING: Needs you unavailable: ' + str(exc))

    def refresh_safe(self):
        root = None
        try:
            root = self.knowledge_root()
            if root is None or self.onboarded_root() is None:
                return False
            completed, failures = self.refresh()
            completed += [str(root), 'composer', *[str(self.path(name, root)) for name in self.config.get('required_sources', [])]]
            if self.config.get('installed_checkout'):
                completed.append(str(self.installed_link()))
            if self.config.get('artifacts'):
                completed.append(str(self.path(self.config['artifacts']['source'], root)))
            completed += [str(self.path(value)) for value in self.config.get('recovery_paths', [])]
            self.report_safe(failures, completed)
        except (Exception, SystemExit) as exc:
            target = getattr(exc, 'target', str(root or self.config.get('profile', 'profile')))
            cause = getattr(exc, 'cause', str(exc))
            print(f'rules: WARNING: {target}: {cause}; composition left the target set unchanged')
            self.report_safe([dict(target=target, cause=cause, key=getattr(exc, 'key', target))], [])
        return True
