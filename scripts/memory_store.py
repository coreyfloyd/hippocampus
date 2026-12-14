#!/usr/bin/env python3
"""Write, list and retire entries in the knowledge root's memory layer (``memory/``).

Claude Code and Codex run the same commands. ``write`` adds one entry: a ``fact``
waiting to be compiled into the wiki page that owns it, or a ``lesson`` waiting to
be proposed as a rule. ``list`` writes nothing: it reports every entry with its
proposed destination, for improve-harness and its unattended memory sweep. ``retire``
moves an entry from ``memory/`` to ``raw/archive/memory/`` only after its target is
written: a fact's wiki page cites it there, and a lesson stays recoverable.
"""
import argparse
import datetime
import importlib.util
import json
import os
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
ARCHIVE = pathlib.PurePosixPath("raw/archive/memory")
KINDS = {"fact": "wiki page", "lesson": "rules"}


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


validator = _load("memory_validate_profile", HERE / "validate_profile.py")
knowledge = _load("memory_knowledge", HERE / "lib/knowledge.py")


def store(profile):
    """The knowledge root, the profile values and the memory folder; refused while the layer is off."""
    path = knowledge.profile_path(profile)
    if not path.is_file():
        raise ValueError(f"no knowledge profile at {path}; run hippocampus-set-up")
    root, values = validator.validate(path)
    if values.get("memory_enabled") != "true":
        raise ValueError("the memory layer is off; hippocampus-set-up turns it on with the user's choice")
    if not (root / "memory").is_dir():  # Checked here, not in the profile check, so other skills still run.
        raise ValueError(f"{root / 'memory'} is missing; hippocampus-set-up creates it again")
    return root, values, root / "memory"


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def read_entry(path):
    """An entry's frontmatter fields and body; a malformed entry is a ValueError."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("missing frontmatter")
    end = lines.index("---", 1)
    fields = dict(line.split(":", 1) for line in lines[1:end] if ":" in line)
    fields = {key.strip(): value.strip() for key, value in fields.items()}
    if fields.get("kind") not in KINDS or not fields.get("title"):
        raise ValueError("kind must be fact or lesson, and title is required")
    return fields, "\n".join(lines[end + 1:]).strip()


def write(profile, kind, title, body, subject=None):
    _, _, folder = store(profile)
    for value in (title, subject or ""):
        if len(value.strip().splitlines()) > 1:  # Any separator read_entry splits on.
            raise ValueError("title and subject must be one line")
    if not title.strip() or not body.strip():
        raise ValueError("an entry needs a title and a body")
    # The writing session, for the citation: Codex's own thread, or HIPPOCAMPUS_HARNESS=codex,
    # takes priority over Claude session variables a Codex session inherited.
    codex = os.environ.get("HIPPOCAMPUS_HARNESS") == "codex"
    keys = (("CODEX_THREAD_ID", "codex"),) + (() if codex else (
        ("CLAUDE_SESSION_ID", "claude-code"), ("CLAUDE_CODE_SESSION_ID", "claude-code")))
    session, tool = next(((os.environ[key], tool) for key, tool in keys if os.environ.get(key)),
                         ("unknown", "codex" if codex else "unknown"))
    now = datetime.datetime.now(datetime.timezone.utc)
    rows = [f"kind: {kind}", f"title: {title.strip()}", *([f"subject: {subject.strip()}"] if subject else []),
            f"written: {now.strftime('%Y-%m-%dT%H:%M:%SZ')}", f"written_by: {tool}", f"session_id: {session}"]
    text = "---\n" + "\n".join(rows) + "\n---\n\n" + body.strip() + "\n"
    # Cap the title part on a word boundary so a long title stays inside the filename limit.
    name = slug(title)
    name = name[:80].rsplit("-", 1)[0] if len(name) > 80 else name
    stem = f"{now.date().isoformat()}-{name or 'entry'}"
    for number in range(1, 1000):
        path = folder / (f"{stem}.md" if number == 1 else f"{stem}-{number}.md")
        if (folder.parent / ARCHIVE / path.name).exists():  # Its citation path is taken.
            continue
        try:
            with path.open("x", encoding="utf-8") as handle:  # Never overwrite another entry.
                handle.write(text)
            return {"entry": f"memory/{path.name}", "kind": kind, "written_by": tool}
        except FileExistsError:
            continue
    raise ValueError(f"too many entries named {stem}")


def listing(profile):
    """Every entry with its proposed destination; reads only."""
    root, values, folder = store(profile)
    rules = values.get("rules") or {}
    pages = sorted(path for path in (root / "wiki").rglob("*.md")) if (root / "wiki").is_dir() else []
    entries, problems = [], []
    for path in sorted(folder.glob("*.md")):
        name = f"memory/{path.name}"
        try:
            fields, _ = read_entry(path)
        except (OSError, UnicodeError, ValueError) as exc:
            problems.append({"entry": name, "reason": str(exc)})
            continue
        proposal = {"destination": KINDS[fields["kind"]]}
        if fields["kind"] == "fact":
            subject = fields.get("subject") or fields["title"]
            wanted = slug(pathlib.PurePosixPath(subject).stem if subject.endswith(".md") else subject)
            candidates = [str(page.relative_to(root)) for page in pages if slug(page.stem) == wanted]
            proposal.update(target=candidates[0] if len(candidates) == 1 else None, candidates=candidates,
                            citation=str(ARCHIVE / path.name))
        else:
            proposal["target"] = rules.get("cross_tool_document") or validator.DEFAULT_RULES_DOCUMENTS["cross_tool_document"]
        entries.append({"entry": name, **{key: fields.get(key) for key in (
            "kind", "title", "subject", "written", "written_by", "session_id")}, "proposal": proposal})
    return {"memory": str(folder), "entries": entries, "problems": problems}


def rules_documents(root, values):
    """The profile's rules sources (or the package defaults) and each tool's composed rules file."""
    rules = values.get("rules") or {}
    documents = {(root / (rules.get(key) or default)).resolve()
                 for key, default in validator.DEFAULT_RULES_DOCUMENTS.items()}
    for row in rules.get("tools") or []:
        composed = pathlib.Path(row["rules_target"]).expanduser()
        if row["rules_target"] != "none" and composed.is_absolute():
            documents.add(composed.resolve())
    return documents


def written(fields):
    """The entry's written time as a timestamp; a missing or malformed one is a ValueError."""
    try:
        moment = datetime.datetime.strptime(fields.get("written", ""), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise ValueError("the entry has no valid written time; the entry stays in memory/") from None
    return moment.replace(tzinfo=datetime.timezone.utc).timestamp()


def holds(path, body):
    """Whether the file's text contains the entry's body, whitespace aside."""
    return " ".join(body.split()) in " ".join(path.read_text(encoding="utf-8").split())


def retire(profile, entry, target):
    root, values, folder = store(profile)
    path = (root / entry).resolve()
    if path.parent != folder.resolve() or not path.is_file():
        raise ValueError(f"{entry} is not an entry in memory/")
    fields, body = read_entry(path)
    destination = pathlib.Path(target).expanduser()
    destination = (destination if destination.is_absolute() else root / destination).resolve()
    if any(destination.is_relative_to(place.resolve()) for place in (folder, root / ARCHIVE)):
        raise ValueError(f"{target} is in the memory layer, not a target; the entry stays in memory/")
    if not destination.is_file():
        raise ValueError(f"{target} is not written yet; the entry stays in memory/")
    citation = str(ARCHIVE / path.name)
    if fields["kind"] == "fact":
        if not destination.is_relative_to((root / "wiki").resolve()):
            raise ValueError(f"a fact compiles into a wiki page; {target} is not in wiki/")
        if citation not in destination.read_text(encoding="utf-8"):
            raise ValueError(f"{target} does not cite {citation}; the entry stays in memory/")
    elif not holds(destination, body):
        if destination not in rules_documents(root, values):
            raise ValueError(f"{target} is not a rules document and does not hold the lesson; the entry stays in memory/")
        # A rules document reworded the lesson: it must have changed since the entry's written time
        # (not the entry file's, which a git sync resets).
        if destination.stat().st_mtime < written(fields):
            raise ValueError(f"{target} is not written yet; the entry stays in memory/")
    archived = root / citation
    if archived.exists():
        raise ValueError(f"{citation} already exists; the entry stays in memory/")
    archived.parent.mkdir(parents=True, exist_ok=True)
    path.rename(archived)
    return {"entry": entry, "target": str(destination), "action": "archived", "archived_to": citation}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profile", type=pathlib.Path, help="the knowledge profile (default: the configured one)")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("write", help="write one entry; the body is read from standard input")
    add.add_argument("--kind", choices=sorted(KINDS), required=True)
    add.add_argument("--title", required=True)
    add.add_argument("--subject", help="for a fact, the concept or wiki page that owns it")
    commands.add_parser("list", help="every entry with its proposed destination; writes nothing")
    done = commands.add_parser("retire", help="remove an entry whose target is written")
    done.add_argument("--entry", required=True, help="memory/<file>.md")
    done.add_argument("--target", required=True, help="the written wiki page or rules file")
    args = parser.parse_args()
    try:
        if args.command == "write":
            result = write(args.profile, args.kind, args.title, sys.stdin.read(), args.subject)
        elif args.command == "list":
            result = listing(args.profile)
        else:
            result = retire(args.profile, args.entry, args.target)
    except (OSError, ValueError) as exc:
        print(f"memory-store: {exc}", file=sys.stderr)
        return 1
    except SystemExit as exc:  # The profile validator reports its refusal on stderr.
        return exc.code if isinstance(exc.code, int) else 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
