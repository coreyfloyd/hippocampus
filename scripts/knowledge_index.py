#!/usr/bin/env python3
"""Regenerate the knowledge root's master index block and output catalog, using the standard library only.

``index`` rewrites the marked block in ``wiki/_master-index.md``: one line per wiki topic
folder with its link, article count and the description written on that line. Text
outside the block is never changed. ``catalog`` writes the output catalog (the profile's
``output_catalog_file``, default ``output/catalog.md``): reports waiting for absorb or a
decision first, then absorbed ones. ``all`` runs both. ``--check`` writes nothing and exits 1
when a file is stale. A file whose content would not change is not rewritten.

``hook plan`` previews the commit-time Git hook set-up offers in a knowledge root that is a
Git repository; ``hook apply`` installs exactly that preview. An existing hook is kept and
chained, never overwritten.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
START = "<!-- hippocampus:topics start -->"
END = "<!-- hippocampus:topics end -->"
NEEDED = "description needed"
NO_INDEX = f"{NEEDED} (no _index.md)"
DEFAULT_CATALOG = "output/catalog.md"
HOOK_MARK = "# hippocampus knowledge index hook"
CHAIN_SUFFIX = ".pre-hippocampus"
# A report whose status is one of these is done: absorb marks a finished report absorbed, then closed
# once every source owner confirms closure.
DONE = {"absorbed", "closed", "declined", "superseded"}
NOT_REPORTS = {"readme.md", "agents.md", "claude.md"}
LINE = re.compile(r"^- (?:\[\[[^|\]]*\|(?P<linked>[^\]]+)\]\]|(?P<bare>.+?)) · \d+ articles? — (?P<desc>.*)$")


def validator():
    spec = importlib.util.spec_from_file_location("validate_profile", HERE / "validate_profile.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def profile_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return pathlib.Path(base) / "hippocampus" / "profile.md"


def configured(profile):
    """The knowledge root, whether the wiki is enabled and the catalog path; the validator refuses a bad profile."""
    root, values = validator().validate(profile)
    return root, values.get("wiki_enabled") != "false", root / values.get("output_catalog_file", DEFAULT_CATALOG)


def write(path, text, check):
    """Return True when the file is stale; write it unless checking. An unchanged file is left alone."""
    if path.is_file() and path.read_bytes() == text.encode("utf-8"):
        return False
    if not check:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.tmp")
        temporary.write_bytes(text.encode("utf-8"))
        os.replace(temporary, path)
    return True


def link(root, path, label):
    target = path.relative_to(root).with_suffix("").as_posix()
    label = re.sub(r"[\[\]]", "", label.replace("|", "-")).strip()
    return f"[[{target}|{label}]]"


def descriptions(block):
    """Descriptions written on the existing block's lines, by topic, without the generated marker."""
    found = {}
    for line in block.splitlines():
        match = LINE.match(line)
        if match:
            description = match["desc"]
            for marker in (NO_INDEX + ": ", NO_INDEX, NEEDED):
                if description.startswith(marker):
                    description = description[len(marker):]
                    break
            found[match["linked"] or match["bare"]] = description.strip()
    return found


def seeded(text, topics):
    """First run only: a description from a hand-written line that links a topic's _index.md."""
    found = {}
    for topic in topics:
        name = re.escape(topic)
        pattern = re.compile(rf"(?:\[\[(?:wiki/)?{name}/_index(?:\.md)?(?:\|[^\]]*)?\]\]"
                             rf"|\[[^\]]*\]\((?:\.?/)?(?:wiki/)?{name}/_index(?:\.md)?\))\s*[—–:-]?\s*(.*)$")
        for line in text.splitlines():
            match = pattern.search(line)
            if match and match[1].strip():
                found[topic] = match[1].strip()
                break
    return found


def index_text(root, existing, catalog):
    if existing.count(START) != existing.count(END) or existing.count(START) > 1 or (
            START in existing and existing.index(START) > existing.index(END)):
        raise ValueError(f"wiki/_master-index.md has a broken generated block; keep exactly one {START} ... {END} pair")
    before, block, after = (existing.partition(START)[0], *existing.partition(START)[2].partition(END)[::2]) \
        if START in existing else (existing, "", None)
    wiki = root / "wiki"
    folders = sorted(path for path in wiki.iterdir() if path.is_dir() and not path.name.startswith((".", "_"))) \
        if wiki.is_dir() else []
    kept = descriptions(block) if after is not None else seeded(before, [folder.name for folder in folders])
    lines = [START]
    for folder in folders:
        # Articles sit flat in a topic folder (the contract); nested folders are not counted.
        count = sum(1 for path in folder.glob("*.md") if path.name != "_index.md")
        noun = "article" if count == 1 else "articles"
        description = kept.get(folder.name, "")
        if (folder / "_index.md").is_file():
            lines.append(f"- {link(root, folder / '_index.md', folder.name)} · {count} {noun} — {description or NEEDED}")
        else:
            text = f"{NO_INDEX}: {description}" if description else NO_INDEX
            lines.append(f"- {folder.name} · {count} {noun} — {text}")
    lines += ["", f"Outside the wiki: {link(root, catalog, 'Output catalog')}", END]
    generated = "\n".join(lines)
    if after is None:  # First run: the block goes after the existing text.
        separator = "" if not before or before.endswith("\n\n") else "\n" if before.endswith("\n") else "\n\n"
        return (before or "# Master index\n\n") + separator + generated + "\n"
    return before + generated + after


def frontmatter(text):
    lines = text.splitlines()
    values = {}
    if lines and lines[0].strip() == "---":
        for line in lines[1:]:
            if line.strip() == "---":
                break
            key, colon, value = line.partition(":")
            value = value.strip()
            if colon and key and not key.startswith((" ", "#")):
                values[key.strip()] = value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'" else value
    return values


def entry(root, path):
    text = path.read_text(encoding="utf-8", errors="replace")
    values = frontmatter(text)
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":  # The heading comes from the body, never the frontmatter.
        closing = next((number for number, line in enumerate(lines[1:], 1) if line.strip() == "---"), 0)
        lines = lines[closing + 1:]
    body = "\n".join(lines)
    heading = next((line[2:].strip() for line in body.splitlines() if line.startswith("# ")), None)
    dated = re.match(r"\d{4}-\d{2}-\d{2}", path.name)
    date = values.get("created") or values.get("date") or (dated.group(0) if dated else "undated")
    title = values.get("title") or heading or path.stem
    status = values.get("status") or "waiting"
    line = f"- {date} · {link(root, path, title)} · {status} · target: {values.get('promotable_to') or 'none'}"
    return status.lower() in DONE, date, path.relative_to(root).as_posix(), line


def report_files(folder):
    """Markdown reports: no hidden or underscore paths and no folder notes such as a README."""
    return [path for path in sorted(folder.rglob("*.md")) if path.name.lower() not in NOT_REPORTS
            and not any(part.startswith((".", "_")) for part in path.relative_to(folder).parts)]


def catalog_text(root, catalog):
    reports = [entry(root, path) for path in report_files(root / "output") if path != catalog]
    derived = root / "raw/derived"
    if derived.is_dir():  # Absorb retains a completed report here, marked absorbed.
        reports += [row for row in (entry(root, path) for path in report_files(derived)) if row[0]]
    waiting = sorted((row for row in reports if not row[0]), key=lambda row: row[2])
    absorbed = sorted((row for row in reports if row[0]), key=lambda row: row[2])
    # Newest first and undated last; the stable sort by path above breaks ties.
    waiting.sort(key=lambda row: (row[1] != "undated", row[1]), reverse=True)
    absorbed.sort(key=lambda row: (row[1] != "undated", row[1]), reverse=True)
    lines = ["# Output catalog", "", "Generated by hippocampus from each report's frontmatter; edits here are replaced.", "",
             f"## Waiting for absorb or a decision ({len(waiting)})", "", *(row[3] for row in waiting), "",
             f"## Absorbed or closed ({len(absorbed)})", "", *(row[3] for row in absorbed)]
    return "\n".join(lines).rstrip("\n") + "\n"


def regenerate(profile, which, check, stage):
    root, wiki, catalog = configured(profile)
    targets = []
    if which in ("index", "all"):
        if wiki:
            path = root / "wiki/_master-index.md"
            existing = path.read_bytes().decode("utf-8") if path.is_file() else ""
            targets.append((path, index_text(root, existing, catalog)))
        else:
            print("index: skipped, the wiki is not enabled")
    if which in ("catalog", "all"):
        targets.append((catalog, catalog_text(root, catalog)))
    changed = [path for path, text in targets if write(path, text, check)]
    for path, _ in targets:
        print(f"{'stale' if check else 'updated'} {path}" if path in changed else f"current {path}")
    if stage and changed and not check:
        # A generated file the repository ignores stays unstaged; git add would refuse it.
        tracked = [str(path) for path in changed if subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-q", "--", str(path)]).returncode != 0]
        if tracked:
            subprocess.run(["git", "-C", str(root), "add", "--", *tracked], check=True)
    return 1 if check and changed else 0


def hook_script():
    """The installed path that survives an upgrade: ``current`` when this release is the active one."""
    package = HERE.parent
    if package.parent.name == "releases" and (package.parent.parent / "current").resolve() == package:
        return package.parent.parent / "current/scripts/knowledge_index.py"
    return HERE / "knowledge_index.py"


def hook_plan(profile):
    root = configured(profile)[0]
    result = {"knowledge_root": str(root), "status": "not-a-repository", "hook_path": None, "chain_path": None,
              "hook_content": None}
    found = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-path", "hooks/pre-commit"],
                           text=True, capture_output=True)
    if found.returncode == 0:
        hook = (root / found.stdout.strip()).absolute()
        result["hook_path"] = str(hook)
        current = hook.read_text(errors="replace") if hook.is_file() else None
        if current is not None and HOOK_MARK in current:
            result["status"] = "installed"
        else:
            chain = hook.with_name(hook.name + CHAIN_SUFFIX)
            if hook.exists() or hook.is_symlink():
                if chain.exists() or chain.is_symlink():
                    raise ValueError(f"{chain} already exists; move it away before installing the hook")
                result["chain_path"] = str(chain)
            result["status"] = "proposed"
            script = hook_script()
            lines = ["#!/bin/sh", HOOK_MARK + ": regenerates the master index and output catalog, then stages them.",
                     f"script={shlex.quote(str(script))}", 'if [ -f "$script" ]; then',
                     '  python3 "$script" all --stage || echo "hippocampus: regeneration failed; commit continues" >&2',
                     "else",
                     '  echo "hippocampus: $script not found; master index and catalog not regenerated" >&2', "fi"]
            if result["chain_path"]:
                lines += [f'exec {shlex.quote(str(chain))} "$@"']
            result["hook_content"] = "\n".join(lines) + "\n"
    result["approval_fingerprint"] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result


def hook_apply(profile, fingerprint):
    plan = hook_plan(profile)
    if plan["approval_fingerprint"] != fingerprint:
        raise ValueError("the approved hook plan changed; rerun hook plan and approve the new fingerprint")
    if plan["status"] == "proposed":
        hook = pathlib.Path(plan["hook_path"])
        hook.parent.mkdir(parents=True, exist_ok=True)
        temporary = hook.with_name(f".{hook.name}.hippocampus-new")
        with temporary.open("x", encoding="utf-8") as handle:
            handle.write(plan["hook_content"])
        temporary.chmod(0o755)
        moved = False
        try:
            if plan["chain_path"]:
                os.rename(hook, plan["chain_path"])  # The existing hook keeps its bytes and runs after ours.
                moved = True
            os.replace(temporary, hook)
        except OSError:
            if moved:
                os.rename(plan["chain_path"], hook)
            temporary.unlink(missing_ok=True)
            raise
        plan["status"] = "installed"
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("index", "catalog", "all", "hook"))
    parser.add_argument("action", nargs="?", choices=("plan", "apply"), help="hook only")
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 when a file is stale")
    parser.add_argument("--stage", action="store_true", help="git add the files this run changed (the commit hook)")
    parser.add_argument("--approval-fingerprint", help="hook apply: fingerprint printed by the approved plan")
    parser.add_argument("--profile", type=pathlib.Path, default=None, help="knowledge profile (default: the configured one)")
    args = parser.parse_args()
    profile = args.profile or profile_path()
    try:
        if args.command != "hook":
            return regenerate(profile, args.command, args.check, args.stage)
        if args.action == "plan":
            print(json.dumps(hook_plan(profile), indent=2))
        elif args.action == "apply" and args.approval_fingerprint:
            print(json.dumps(hook_apply(profile, args.approval_fingerprint), indent=2))
        else:
            parser.error("hook needs plan, or apply with --approval-fingerprint")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"knowledge-index: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
