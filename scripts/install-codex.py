#!/usr/bin/env python3
"""Install/uninstall all hippocampus skills and Codex hooks in one action."""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
from pathlib import Path
import shlex
import shutil
import sys

from lib import codex_trust as trust
from lib import install_recovery as recovery
from lib.rules_guard import without_registration
from lib.install_conflicts import refuse_standalone
from lib.lessons import warn_retired
from lib.restore_projection import POST_COMPACT_CONTEXT_BYTES

ROOT = Path(__file__).resolve().parent.parent
SKILLS = tuple(sorted(p.name for p in (ROOT / 'skills').iterdir() if (p / 'SKILL.md').is_file()))
REGISTRATIONS = (('SessionStart','post-compact',None), ('PreCompact','pre-compact',None),
                 ('UserPromptSubmit','context-guard',None), ('PostToolUse','ledger-record',None),
                 ('Stop','guard-decide',None), ('PostToolUse','checklist-nudge','Bash'),
                 ('PreToolUse','actor-guard','Bash'))


def registrations(package):
    hooks = {}
    for event, operation, matcher in REGISTRATIONS:
        group = {'hooks':[{'type':'command', 'command':'python3 '+shlex.quote(str(package/'scripts/codex-hook.py'))+' '+operation,'timeout':10}]}
        if operation == 'post-compact':
            group['hooks'][0]['additionalContextLimit'] = POST_COMPACT_CONTEXT_BYTES
        if matcher is not None:
            group['matcher'] = matcher
        hooks.setdefault(event,[]).append(group)
    return hooks


def read_hooks(path):
    if not path.exists():
        return {'hooks':{}}
    value=json.loads(path.read_text())
    if not isinstance(value,dict) or not isinstance(value.get('hooks',{}),dict):
        raise ValueError('existing hooks.json must hold an object of hook groups')
    value.setdefault('hooks',{})
    return value


def remove_managed(hooks, managed):
    result=copy.deepcopy(hooks)
    for event, groups in managed.items():
        keys={trust.handler_key(h) for g in groups for h in g['hooks']}
        remaining=[]
        for group in result['hooks'].get(event,[]):
            group=copy.deepcopy(group)
            group['hooks']=[h for h in group['hooks'] if (h.get('type'),h.get('command')) not in keys]
            if group['hooks']:
                remaining.append(group)
        if remaining:
            result['hooks'][event]=remaining
        else:
            result['hooks'].pop(event,None)
    return result


def assignment_key(line):
    """Decode a single TOML assignment key without interpreting its value."""
    match=re.match(r'''^\s*("(?:[^"\\]|\\.)*"|'[^']*'|[A-Za-z0-9_-]+)\s*=''', line)
    if not match:
        return None
    key=match.group(1)
    if key.startswith('"'):
        # JSON shares TOML's basic-key escapes except the eight-digit Unicode form.
        key=re.sub(r'\\(?:U([0-9a-fA-F]{8})|.)',
                   lambda escape: json.dumps(chr(int(escape.group(1), 16)))[1:-1]
                   if escape.group(1) else escape.group(0), key)
        try:
            return json.loads(key)
        except ValueError:
            return None
    return key[1:-1] if key.startswith("'") else key


def remove_trust(text, keys, replacements=None):
    """Remove owned tables, or refresh their hash while retaining user values."""
    lines=trust.config_lines(text); result=[];skip=False
    quote=None; depth=0; escaped=False
    preserve_table=False; preserve_value=False
    for line in lines:
        copied=False
        if quote is None and depth == 0:
            if line.lstrip().startswith('['):
                key=trust.state_key_from_header(line.strip())
                skip=key in keys
                preserve_table=skip and replacements is not None and key in replacements
                preserve_value=False
                if skip:
                    if replacements is not None and key in replacements:
                        ending=trust.config_line_ending(line) or '\n'
                        result.extend((line if line.endswith('\n') else line + ending,
                                       f'trusted_hash = {json.dumps(replacements[key])}' + ending))
                    continue
            if not skip:
                result.append(line)
                copied=True
            elif not re.match(r'^\s*[^#\s][^=]*=', line):
                result.append(line)
                continue
            else:
                preserve_value=preserve_table and assignment_key(line) != 'trusted_hash'
        elif not skip:
            result.append(line)
            copied=True
        if preserve_value:
            result.append(line)
        # Outside strings, comments and blank lines survive even within arrays.
        if quote is None and (not line.strip() or line.lstrip().startswith('#')):
            if not preserve_value and not copied:
                result.append(line)
            continue
        # Follow the complete value, so continuation lines cannot become tables.
        index=0
        while index < len(line):
            char=line[index]
            if quote is not None:
                if escaped:
                    escaped=False
                elif char == '\\' and quote[0] == '"':
                    escaped=True
                elif line.startswith(quote, index):
                    width=len(quote)
                    if width == 3:
                        # TOML permits one or two literal quote characters before a closing triple.
                        while index + width < len(line) and line[index + width] == quote[0]:
                            width += 1
                    quote=None
                    index += width
                    continue
            elif char == '#':
                # Keep trailing comments as standalone lines, excluding string content.
                indent=line[:len(line) - len(line.lstrip())]
                if not preserve_value and not copied:
                    result.append(indent + line[index:])
                break
            elif char in ('"', "'"):
                quote=char * 3 if line.startswith(char * 3, index) else char
                index += len(quote)
                continue
            elif char in '[{':
                depth += 1
            elif char in ']}':
                depth -= 1
            index += 1
    return ''.join(result)


def relocate_trust(original, cleaned, config_text, target):
    """Keep existing trust attached to the same definition when group indexes move.

    This never approves a foreign hook. Only an exact trusted_hash from that
    hook's original state table may move to its new discovery key.
    """
    trusted = {}
    section = None
    for line in config_text.splitlines():
        if line.lstrip().startswith('['):
            section = trust.state_key_from_header(line.strip())
        elif section and re.match(r'^\s*trusted_hash\s*=', line):
            value = line.split('=', 1)[1].strip()
            try:
                trusted[section] = json.loads(value)
            except ValueError:
                pass
    relocated = {}
    for event, groups in cleaned['hooks'].items():
        for gi, group in enumerate(groups):
            for hi, handler in enumerate(group['hooks']):
                if handler.get('type') != 'command' or not isinstance(handler.get('timeout'), int):
                    continue
                newkey = f'{os.path.realpath(target)}:{trust.event_label(event)}:{gi}:{hi}'
                for oi, oldgroup in enumerate(original['hooks'].get(event, [])):
                    for oj, oldhandler in enumerate(oldgroup['hooks']):
                        oldkey = f'{os.path.realpath(target)}:{trust.event_label(event)}:{oi}:{oj}'
                        if oldhandler == handler and oldgroup.get('matcher') == group.get('matcher'):
                            digest = trust.hook_hash(event, oldgroup, oldhandler)
                            if trusted.get(oldkey) == digest:
                                relocated[newkey] = digest
    return relocated


def copy_package(destination):
    destination.mkdir(parents=True)
    for name in ('scripts','skills','hooks','contracts','profiles'):
        shutil.copytree(ROOT/name,destination/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name in ('INTERFACE.md','LICENSE','VERSION'):
        shutil.copy2(ROOT/name,destination/name)


def snapshot_files(home, paths):
    """Keep the replaced files on disk until the run or its restore finishes."""
    files=recovery.create(home)
    try:
        for path in paths:
            recovery.snapshot(path,files/path.name)
    except BaseException:
        recovery.discard(files)  # Nothing has changed yet.
        raise
    return files


def put_runtime_back(package, backup):
    recovery.remove(package)
    backup.rename(package)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--codex-home',type=Path,default=Path(os.environ.get('CODEX_HOME') or os.path.expanduser('~/.codex')))
    parser.add_argument('--codex',default=shutil.which('codex'),help='Codex executable used to verify persisted hook trust')
    parser.add_argument('--uninstall',action='store_true')
    args=parser.parse_args()
    if not args.uninstall:
        refuse_standalone(codex_home=args.codex_home)
        warn_retired()  # first, so the install.sh --verify-runtime it may run does not repeat it
    if not args.codex and not args.uninstall:
        raise ValueError('codex executable required for hooks/list trust verification')
    home=args.codex_home.expanduser().resolve(); package=Path.home()/'.local/share/hippocampus/current'; skills=home/'skills'
    target=home/'hooks.json';config=home/'config.toml'; manifest=home/'hippocampus-install.json'
    saved=json.loads(manifest.read_text()) if manifest.exists() else None
    managed=saved['hooks'] if saved else registrations(package)
    # The release installer owns links through current or a versioned release.
    # Adopt that layout without treating arbitrary links as package ownership.
    def release_link(path, name):
        if not path.is_symlink():
            return False
        link = Path(os.readlink(path))
        releases = package.parent / 'releases'
        return (link == package / 'skills' / name or
                link.name == name and link.parent.name == 'skills' and
                link.parent.parent.parent == releases)

    adopting = not saved and package.is_symlink() and not args.uninstall
    previous_runtime = saved.get('previous_runtime') if saved else (os.readlink(package) if adopting else None)
    if adopting:
        release = package.resolve()
        if release.parent != (package.parent / 'releases').resolve() or not (release / 'manifest').is_file():
            raise ValueError('existing current pointer is not an installer release')
        # Reuse the released installer's manifest and content verification.
        import subprocess
        subprocess.run(['bash', str(ROOT / 'install.sh'), '--verify-runtime'], check=True)
    # Running the helper from the installed release must keep that release
    # active: replacing current would strand Claude and the helper's own source.
    shared_runtime = (not args.uninstall and package.is_symlink() and
                      ROOT == package.resolve()) or bool(saved and saved.get('shared_runtime'))
    if shared_runtime and not args.uninstall and ROOT != package.resolve():
        raise ValueError('shared release installed; bootstrap the desired release, then run the helper from current')
    if shared_runtime and not adopting:
        import subprocess
        subprocess.run(['bash', str(ROOT / 'install.sh'), '--verify-runtime'], check=True)
    oldlinks = {}
    if not args.uninstall:
        for name in SKILLS:
            path = skills/name
            if os.path.lexists(path):
                if not (release_link(path, name) and (saved or adopting)):
                    raise ValueError('existing skill '+str(path)+' is not owned by hippocampus')
                oldlinks[path] = os.readlink(path)
        if os.path.lexists(package) and not saved and not adopting:
            raise ValueError('existing package directory is not owned by hippocampus')
    old_hooks=target.read_text() if target.exists() else None
    old_config=config.read_bytes().decode('utf-8') if config.exists() else None
    hooks=read_hooks(target)
    guard_keys=set()
    if args.uninstall:
        # Set-up wrote the rules guard and its trust; uninstall removes both.
        unguarded,removed_guard=without_registration(hooks)
        guard_keys={f'{os.path.realpath(target)}:{trust.event_label("PreToolUse")}:{gi}:{hi}' for gi,hi in removed_guard}
    else:
        unguarded=hooks
    cleaned=remove_managed(unguarded,managed) if saved else unguarded
    clean_config=remove_trust(old_config or '',set(saved['trust_keys'])) if saved else old_config or ''
    if guard_keys:
        clean_config=remove_trust(clean_config,guard_keys)
    # Keep runtime renames on its filesystem, even when CODEX_HOME is another mount.
    backup=package.parent/'hippocampus-install-backup'
    if os.path.lexists(backup):
        raise ValueError(f'an earlier install backup needs recovery before installing: {backup}')
    recovery.refuse_pending(home)
    newlinks=[]
    foreign_hashes = relocate_trust(hooks, cleaned, old_config or '', target) if saved or guard_keys else {}
    if args.uninstall:
        if not saved:
            if guard_keys or cleaned != hooks:
                trust.atomic_write(target,json.dumps(cleaned,indent=2)+'\n')
                trust.atomic_write(config,trust.update_config_text(clean_config,foreign_hashes) if foreign_hashes else clean_config)
                print('hippocampus rules guard removed from Codex')
            print('hippocampus is not installed');return 0
        removed = {}
        moved = False
        files=snapshot_files(home,(target,config))
        try:
            trust.atomic_write(target,json.dumps(cleaned,indent=2)+'\n')
            trust.atomic_write(config,trust.update_config_text(clean_config,foreign_hashes) if foreign_hashes else clean_config)
            for name, destination in saved.get('skill_links', {name: str(package/'skills'/name) for name in SKILLS}).items():
                path=skills/name
                if path.is_symlink() and os.readlink(path) == destination:
                    removed[path] = destination
                    path.unlink()
            if not shared_runtime and os.path.lexists(package):
                package.rename(backup)
                moved = True
            if previous_runtime and not shared_runtime:
                package.symlink_to(previous_runtime)
            manifest.unlink()
        except BaseException:
            problems=['the restore was interrupted']
            try:
                failed=[]
                recovery.attempt(failed,str(target),trust.restore_file,target,old_hooks)
                recovery.attempt(failed,str(config),trust.restore_file,config,old_config)
                for path, destination in removed.items():
                    if not os.path.lexists(path):
                        recovery.attempt(failed,f'skill link {path} -> {destination}',path.symlink_to,destination)
                if moved:
                    recovery.attempt(failed,str(package),put_runtime_back,package,backup)
                problems=failed
            finally:
                recovery.close(files,problems,[backup] if os.path.lexists(backup) else [])
            raise
        recovery.discard(files)
        if backup.is_symlink():
            backup.unlink()
        elif backup.exists():
            shutil.rmtree(backup)
        print('hippocampus removed from Codex; handoffs and checklist state retained')
        return 0
    home.mkdir(parents=True,exist_ok=True);skills.mkdir(exist_ok=True)
    installed=trust.merge_hooks(registrations(package),cleaned)
    hashes=trust.managed_state(registrations(package),installed,target)
    if saved:
        # Reuse owned table positions so preserved separators are not duplicated.
        clean_config=remove_trust(old_config or '',set(saved['trust_keys']),hashes)
    moved = False
    copying = False
    files=snapshot_files(home,(target,config))
    try:
        if not shared_runtime:
            if os.path.lexists(package):
                package.rename(backup)
                moved = True
            copying = True
            copy_package(package)
        for name in SKILLS:
            path=skills/name
            if path.is_symlink():
                path.unlink()
            path.symlink_to(package/'skills'/name,target_is_directory=True);newlinks.append(path)
        trust.atomic_write(target,json.dumps(installed,indent=2)+'\n')
        trust.atomic_write(config,trust.update_config_text(clean_config,{**foreign_hashes,**hashes}))
        trust.verify_with_hooks_list(args.codex,home,home,hashes)
        trust.atomic_write(manifest,json.dumps({'version':(ROOT/'VERSION').read_text().strip(),'hooks':registrations(package),'trust_keys':list(hashes),
                                                  'skill_links':{name:str(package/'skills'/name) for name in SKILLS},
                                                  'previous_runtime':previous_runtime,'shared_runtime':shared_runtime},indent=2)+'\n')
    except BaseException:
        problems=['the restore was interrupted']
        try:
            failed=[]
            recovery.attempt(failed,str(target),trust.restore_file,target,old_hooks)
            recovery.attempt(failed,str(config),trust.restore_file,config,old_config)
            for link in newlinks:
                recovery.attempt(failed,str(link),link.unlink)
            for link, destination in oldlinks.items():
                if not link.is_symlink():
                    recovery.attempt(failed,f'skill link {link} -> {destination}',link.symlink_to,destination)
            if moved:
                recovery.attempt(failed,str(package),put_runtime_back,package,backup)
            elif copying:
                recovery.attempt(failed,str(package),recovery.remove,package)
            problems=failed
        finally:
            recovery.close(files,problems,[backup] if os.path.lexists(backup) else [])
        raise
    recovery.discard(files)
    if backup.is_symlink():
        backup.unlink()
    elif backup.exists():
        shutil.rmtree(backup)
    print(f'Installed {len(SKILLS)} hippocampus skills, six hooks, and the checklist actor guard; seven trusted handlers')
    return 0


if __name__=='__main__':
    try:
        raise SystemExit(main())
    except (OSError,ValueError,RuntimeError) as error:
        print('hippocampus install: '+str(error),file=sys.stderr)
        raise SystemExit(1)
