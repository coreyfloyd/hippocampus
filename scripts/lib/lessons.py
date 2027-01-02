#!/usr/bin/env python3
"""Apply a wrap's recommended lessons, one commit each, using stdlib only.

The agent assesses each lesson; this module checks it, commits only its own lines at
delivery, where the push decides which branch may hold the commit, and keeps each
outcome in the session ledger, where the filing pass and the report read it. Nothing
here runs unless the auto-apply setting is on.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

import copy
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any, Mapping, Sequence

_GIT_ENV = ContextVar("lesson_git_env", default={})

SETTING = "auto_apply"
RETIRED_SETTING = "auto_apply_lessons"
OUTCOME = "lesson_outcome"
STATUSES = ("applied", "dropped", "failed", "asked")
NOT_PUSHED = "committed, not pushed"
CARRIED = "carried, not pushed"
PULL_REQUEST = "pull request"
WRITTEN_WAITING = "written, waiting for its commit"
DELIVERY_WAITING = "waiting for delivery"
LESSON_BRANCHES = "lesson/"
IN_PROGRESS = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")
GENERATED_MARK = b"<!-- hippocampus-rules: generated"
INSTRUCTION_FILES = ("CLAUDE.md", "AGENTS.md")
REFUSED_DIRECT = re.compile(r"GH006|GH013|protected branch|pull request|merge request", re.IGNORECASE)
REMOTE_MOVED = re.compile(r"non-fast-forward|fetch first")


_record_spec = importlib.util.spec_from_file_location("lessons_record_write", Path(__file__).with_name("record_write.py"))
record_write = importlib.util.module_from_spec(_record_spec)
_record_spec.loader.exec_module(record_write)


class UpgradeRequired(ValueError):
    """A retired policy owner is still in place: auto-apply is refused until set-up moves it."""


class LessonError(Exception):
    """One lesson could not be applied or delivered; the wrap continues without it."""


def _holds_retired_setting(config: Mapping[str, Any]) -> bool:
    return RETIRED_SETTING in config


def enabled(config: Mapping[str, Any]) -> bool:
    """The knowledge profile's auto-apply setting, refused while the configuration still holds it."""
    if _holds_retired_setting(config):
        raise UpgradeRequired(f"hippocampus config: {RETIRED_SETTING} moved to the knowledge profile's {SETTING}; "
                         "run hippocampus-set-up to move it")
    return bool(policy().auto_apply)


WARNED = "HIPPOCAMPUS_RETIRED_SETTINGS_WARNED"
SKIPPED = "retired-settings check skipped"


def config_file() -> Path:
    """The configuration file the readers read, by the rule handoff.config_path shares."""
    return Path(_load("config_location", Path(__file__).with_name("config_location.py")).config_path())


def _setting_warnings() -> list[str]:
    path = config_file()
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as error:
        return [f"{path}: config unreadable; {SKIPPED} ({error})"]
    if not isinstance(config, dict):
        return [f"{path}: config unreadable; {SKIPPED} (not a JSON object)"]
    if not _holds_retired_setting(config):
        return []
    return [f"{path} still sets {RETIRED_SETTING}: replace it with {SETTING} in the knowledge "
            "profile's frontmatter; run hippocampus-set-up to move it"]


def _routing_warnings() -> list[str]:
    compose = _compose_rules()
    try:
        # The retired-file check comes first and reads only the profile's path, so a profile
        # that does not parse still gets the warning.
        compose.lesson_routing(compose.Policy(compose.profile_path(), None, None))
    except compose.RetiredOwner as error:
        return [str(error)]
    return []


def retired_owners() -> tuple[int, list[str]]:
    """How many retired policy owners are still in place, and the warning lines: one per owner
    (the file, its replacement in the knowledge profile, and hippocampus-set-up) and one per
    check that could not run. A failed check never hides another check's warning."""
    found, lines = 0, []
    for check in (_setting_warnings, _routing_warnings):
        try:
            messages = check()
        except Exception as error:  # A warning must never turn a finished install into a failure.
            lines.append(f"{SKIPPED}: {error}")
            continue
        found += sum(SKIPPED not in message for message in messages)
        lines += messages
    return found, lines


def print_retired() -> int:
    """Print each warning line on stderr; returns how many retired owners were found."""
    try:
        found, lines = retired_owners()
    except Exception as error:
        found, lines = 0, [f"{SKIPPED}: {error}"]
    for line in lines:
        print(f"warning: {line}", file=sys.stderr)
    return found


def warn_retired() -> None:
    """An install helper's warning, once per install flow.

    The helper marks the environment with its process id, so the install.sh it runs as a child
    does not repeat the warning; a value naming any other process is stale and ignored.
    """
    if os.environ.get(WARNED) == str(os.getppid()):
        return
    os.environ[WARNED] = str(os.getpid())
    print_retired()


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve deferred annotations through sys.modules
    spec.loader.exec_module(module)
    return module


_COMPOSE: Any = None


def _compose_rules() -> Any:
    """The routing contract's parser, loaded once so its ComposeError is one class."""
    global _COMPOSE
    if _COMPOSE is None:
        _COMPOSE = _load("compose_rules", Path(__file__).parents[1] / "compose_rules.py")
    return _COMPOSE


def policy() -> Any:
    """The knowledge profile's policy; an unreadable profile is a ValueError."""
    compose = _compose_rules()
    try:
        return compose.load_policy()
    except compose.ComposeError as error:
        raise ValueError(str(error)) from None


def routing_rules() -> dict[str, Any]:
    """The lesson routing's delivery keys: `lesson-policy`, `lesson-pull-requests`, the command and
    `lesson-protected-targets`.

    A malformed Lesson routing section is a ValueError, which every caller reports as an error.
    """
    compose = _compose_rules()
    current = policy()
    try:
        parsed = compose.load_lesson_delivery(current)
    except compose.RetiredOwner as error:
        raise UpgradeRequired(str(error)) from None
    except compose.ComposeError as error:
        raise ValueError(str(error)) from None
    return {"path": str(current.path), "propose": parsed["policy"] == "propose",
            "pull_requests": parsed["pull_requests"], "command": parsed["command"],
            "protected_targets": parsed["protected_targets"]}


def forbidden_reason(rules: Mapping[str, Any]) -> str | None:
    if rules["propose"]:
        return f"lessons were carried because the knowledge profile {rules['path']} sets lesson-policy: propose"
    return None


def outcomes(module: Any, session_id: str) -> list[dict[str, Any]]:
    """The latest outcome per lesson in this session's ledger, in first-recorded order."""
    latest: dict[tuple[str, ...], dict[str, Any]] = {}
    for row in module._ledger_records(module.ledger_path(session_id)) if session_id else []:
        if row.get("kind") != OUTCOME:
            continue
        # A damaged historical row must not prevent unrelated lessons from applying
        # or delivering. Sweep reports damaged rows separately during ledger search.
        outcome = row.get("outcome")
        if not isinstance(outcome, dict):
            continue
        identity = outcome.get("identity")
        if (not isinstance(identity, list) or not identity
                or not all(isinstance(part, str) for part in identity)
                or outcome.get("status") not in STATUSES):
            continue
        latest[tuple(identity)] = outcome
    return list(latest.values())


def _public_outcomes(module: Any, session_id: str) -> list[dict[str, Any]]:
    return [{key: value for key, value in row.items() if key != "written_content"}
            for row in outcomes(module, session_id)]


def _record(module: Any, session_id: str, outcome: Mapping[str, Any]) -> None:
    module.append_ledger(session_id, {"kind": OUTCOME, "outcome": dict(outcome)})


def report_section(rows: Sequence[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    section: dict[str, list[dict[str, Any]]] = {status: [] for status in STATUSES}
    for row in rows:
        section[row["status"]].append({key: value for key, value in row.items()
                                       if key not in ("identity", "status", "edits", "written_content") and value is not None})
    return section


def ask_text(outcome: Mapping[str, Any]) -> str:
    """An ask is text: what already happened and how to undo it, with no choices."""
    if outcome.get("checkout") and not outcome.get("commit"):
        # Committed only at delivery: until then nothing is in the file.
        waiting = f"{CARRIED}: {outcome['error']}" if outcome.get("error") else "waiting for delivery"
        return (f"Lesson for always-loaded rules file {outcome['target']} is not committed yet ({waiting}). "
                f"Added: {outcome['added']} Evidence: {outcome['evidence']} Nothing is in the file yet; "
                "a later delivery commits it.")
    undo = (f"Commit: {outcome['commit']}. The change is already applied; undo it by reverting that "
            "commit through the repository's normal delivery."
            if outcome.get("commit") else
            f"The target is {outcome.get('delivery') or 'not in a git repository'}, so there is no commit; "
            "the change is already applied, and removing the added text undoes it.")
    return (f"Lesson applied to always-loaded rules file {outcome['target']}. Added: {outcome['added']} "
            f"Evidence: {outcome['evidence']} {undo}")


def _git(cwd: Path | str, *args: str, env: Mapping[str, str] | None = None,
         stdin: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(cwd), input=stdin, capture_output=True, timeout=120,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **_GIT_ENV.get(), **(env or {})})


def _text(result: subprocess.CompletedProcess) -> str:
    return result.stdout.decode(errors="replace").strip()


def _error(result: subprocess.CompletedProcess) -> str:
    return (result.stderr or result.stdout).decode(errors="replace").strip()


def _must(cwd: Path | str, *args: str, env: Mapping[str, str] | None = None,
          stdin: bytes | None = None) -> str:
    result = _git(cwd, *args, env=env, stdin=stdin)
    if result.returncode:
        raise LessonError(f"git {args[0]} failed: {_error(result)}")
    return _text(result)


def _edited(content: bytes, edits: Sequence[Mapping[str, str]], version: str) -> bytes:
    """Apply a lesson's edits: `old` to `new` when `old` is named, otherwise append `new`."""
    for edit in edits:
        new = edit["new"].encode()
        if edit.get("old"):
            old = edit["old"].encode()
            count = content.count(old)
            if count != 1:
                raise LessonError(f"the text to replace appears {count} times in the {version}, not once")
            content = content.replace(old, new)
        else:
            separator = b"\n" if content and not content.endswith(b"\n") else b""
            content += separator + new + (b"" if new.endswith(b"\n") else b"\n")
    return content


def _rule_files() -> list[Path]:
    """User-level rules files and every file they import, all resolved."""
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser() / "CLAUDE.md"
    codex = Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser() / "AGENTS.md"
    pending, seen = [claude.resolve(), codex.resolve()], []
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.append(path)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            continue
        for line in lines:
            imported = re.match(r"@(\S+)\s*$", line)
            if imported:
                pending.append((path.parent / Path(imported[1]).expanduser()).resolve())
    return seen


def _source(target: Path) -> tuple[Path, list[dict[str, str]]]:
    """Trace a target to the one source a lesson may edit, with its produced surfaces."""
    compose = _compose_rules()
    mapped = compose.surfaces_for(target.resolve(), compose.load_policy())
    if len(mapped["sources"]) != 1:
        raise LessonError(f"{target} is produced from several sources: {', '.join(mapped['sources'])}")
    source = Path(mapped["sources"][0])
    if source.is_file() and source.read_bytes().startswith(GENERATED_MARK):
        raise LessonError(f"{source} is a generated copy; name its source")
    return source, mapped["surfaces"]


def _checkout(path: Path) -> Path | None:
    directory = path.parent
    while not directory.is_dir():
        directory = directory.parent
    result = _git(directory, "rev-parse", "--show-toplevel")
    return Path(_text(result)).resolve() if result.returncode == 0 else None


def _write(path: Path, before: bytes | None, after: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if before != after:
        path.write_bytes(after)


def _ready(checkout: Path) -> None:
    """Refuse a checkout a lesson commit cannot be built in."""
    if _git(checkout, "rev-parse", "--verify", "-q", "HEAD").returncode:
        raise LessonError("the repository has no commits yet")
    for state in IN_PROGRESS:
        if (checkout / _must(checkout, "rev-parse", "--git-path", state)).exists():
            raise LessonError(f"the checkout is in the middle of an operation ({state})")


def _blob(checkout: Path, revision: str, relative: str) -> tuple[str, bytes]:
    """A file's mode and content at a revision; a file the revision lacks is new and empty."""
    tree = _text(_git(checkout, "ls-tree", revision, "--", relative)).split()
    return (tree[0], _git(checkout, "cat-file", "blob", tree[2]).stdout) if tree else ("100644", b"")


def _staged(checkout: Path, relative: str, head: bytes) -> bytes:
    staged = _text(_git(checkout, "ls-files", "-s", "--", relative)).split()
    return _git(checkout, "cat-file", "blob", staged[1]).stdout if staged else head


def _check(checkout: Path, branch: str, path: Path, before: bytes | None, row: Mapping[str, Any]) -> None:
    """Check the lesson's commit can be built and its edits apply to the index's and the working
    copy; the commit object is left unreferenced and nothing in the checkout changes."""
    [(_, made)] = _build(checkout, branch, [{**row, "target": str(path)}])[2]
    if isinstance(made, Exception):
        raise made
    relative = path.relative_to(checkout).as_posix()
    head = _blob(checkout, "HEAD", relative)[1]
    index = _staged(checkout, relative, head)
    if index != head:
        _edited(index, row["edits"], "staged file")
    _edited(before or b"", row["edits"], "working file")


def _hook(checkout: Path, env: Mapping[str, str], name: str, *args: str) -> None:
    """Run a commit hook as `git commit` would, against the lesson's own index."""
    ran = _git(checkout, "hook", "run", "--ignore-missing", name, *(("--", *args) if args else ()), env=env)
    if ran.returncode:
        raise LessonError(f"the {name} hook refused the lesson: {_error(ran)}")


def _build(checkout: Path, branch: str, rows: Sequence[Mapping[str, Any]]) -> tuple[str, str, list[tuple[Any, Any]]]:
    """Stack one commit per lesson on the branch's tip with plumbing; nothing in the checkout moves.

    Returns the branch's tip, the new tip, and each row with its commit or the error that left it out.
    """
    _ready(checkout)
    old = _must(checkout, "rev-parse", "--verify", f"refs/heads/{branch}")
    tip, built = old, []
    with tempfile.TemporaryDirectory() as directory:
        env = {"GIT_INDEX_FILE": str(Path(directory) / "index")}
        for row in rows:
            try:
                relative = _inside(checkout, row["target"]).as_posix()
                mode, content = _blob(checkout, tip, relative)
                blob = _must(checkout, "hash-object", "-w", "--stdin",
                             stdin=_edited(content, row["edits"], "committed file"))
                _must(checkout, "read-tree", tip, env=env)
                _must(checkout, "update-index", "--add", "--cacheinfo", f"{mode},{blob},{relative}", env=env)
                _hook(checkout, env, "pre-commit")
                tree = _must(checkout, "write-tree", env=env)
                message = Path(directory) / "message"
                message.write_text(_message(row["change"]) + "\n", encoding="utf-8")
                _hook(checkout, env, "commit-msg", str(message))
                tip = _must(checkout, "commit-tree", tree, "-p", tip, "-F", str(message))
                built.append((row, tip))
            except (LessonError, OSError, ValueError, subprocess.SubprocessError) as error:
                built.append((row, error))
    return old, tip, built


def _land(checkout: Path, branch: str, old: str, tip: str, built: Sequence[tuple[Any, Any]]) -> dict[int, dict[str, str]]:
    """Move the branch to the lessons' commits, then bring each lesson into the index and working file.

    The branch moves only from the tip the commits were built on. A user's staged and unstaged
    changes to the file stay as they were: the lesson's edit is made to each copy. The commits
    stand from here on, so a copy that cannot take the edit is a note, not a failed lesson.
    """
    notes: dict[int, dict[str, str]] = {}
    if tip == old:
        return notes
    _must(checkout, "update-ref", "-m", "lesson", f"refs/heads/{branch}", tip, old)
    current = _git(checkout, "symbolic-ref", "--short", "HEAD")
    if current.returncode or _text(current) != branch:
        return notes  # The branch is not checked out: no index or working file holds it.
    for row, commit in built:
        if not isinstance(commit, str):
            continue
        relative = _inside(checkout, row["target"]).as_posix()
        mode, parent = _blob(checkout, f"{commit}^", relative)
        committed = _blob(checkout, commit, relative)[1]
        note = notes.setdefault(id(row), {})
        try:
            index = _staged(checkout, relative, parent)
            after = committed if index == parent else _edited(index, row["edits"], "staged file")
            blob = _must(checkout, "hash-object", "-w", "--stdin", stdin=after)
            _must(checkout, "update-index", "--add", "--cacheinfo", f"{mode},{blob},{relative}")
        except LessonError as error:
            note["index_note"] = f"the index was not updated: {error}"
        path = checkout / relative
        try:
            before = path.read_bytes() if path.exists() else None
            _write(path, before, _edited(before or b"", row["edits"], "working file"))
        except (LessonError, OSError) as error:
            note["working_note"] = f"the working file was not updated: {error}"
    return notes


def _message(change: str) -> str:
    return f"lesson: {' '.join(change.split())}"


def _git_writable(checkout: Path) -> bool:
    """Probe both object and ref storage, including linked worktrees, before building."""
    for name in ("objects", "refs"):
        path = Path(_must(checkout, "rev-parse", "--git-path", name))
        if not path.is_absolute():
            path = checkout / path
        try:
            with tempfile.TemporaryFile(dir=path):
                pass
        except OSError:
            return False
    return True


def _knowledge_checkout(checkout: Path) -> bool:
    config = json.loads(config_file().read_text())
    root = config.get("knowledge_root")
    return bool(root) and _checkout(Path(root).expanduser() / "placeholder") == checkout


def _atomic_edit(path: Path, before: bytes | None, after: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(after)
            stream.flush()
            if path.exists():
                os.chmod(temporary, path.stat().st_mode)
            if (path.read_bytes() if path.exists() else None) != before:
                raise LessonError("working file changed while writing the lesson; retry")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def _apply_one(row: Mapping[str, Any]) -> dict[str, Any]:
    target = Path(row["target"]).expanduser()
    if not target.is_absolute():
        raise LessonError(f"target {row['target']} must be an absolute path")
    source, surfaces = _source(target)
    before = source.read_bytes() if source.exists() else None
    checkout = _checkout(source)
    outcome: dict[str, Any] = {"target": str(source), "commit": None, "surfaces": surfaces,
                               "always_loaded": bool(row.get("always_loaded")) or source in _rule_files()
                               or source.name in INSTRUCTION_FILES or any(
                                   Path(surface["path"]).name in INSTRUCTION_FILES for surface in surfaces)}
    delivery = "not in a git repository"
    if checkout is not None:
        # A tracked file has a committed copy to build the lesson's commit from, and a new file
        # the repository would track gets its own first commit. An existing untracked file or
        # an ignored path is written in place, like a file outside git.
        tracked = _git(checkout, "--literal-pathspecs", "ls-files", "--error-unmatch", "--",
                       str(source)).returncode == 0
        if not tracked:
            ignored = _git(checkout, "check-ignore", "-q", "--", str(source)).returncode == 0
            if ignored or before is not None:
                delivery = "ignored by its repository" if ignored else "not tracked by its repository"
                checkout = None
    if checkout is None:
        _write(source, before, _edited(before or b"", row["edits"], "file"))
        return {**outcome, "delivery": delivery}
    branch = _git(checkout, "symbolic-ref", "--short", "HEAD")
    if branch.returncode:
        raise LessonError("the checkout has no branch checked out (detached HEAD)")
    if not _git_writable(checkout):
        after = _edited(before or b"", row["edits"], "working file")
        written = _knowledge_checkout(checkout)
        if not written:
            _edited(_blob(checkout, "HEAD", source.relative_to(checkout).as_posix())[1],
                    row["edits"], "committed file")
        if written:
            outcome["written_content"] = {"before": (before or b"").hex(),
                                          "head": _must(checkout, "rev-parse", "HEAD")}
            _atomic_edit(source, before, after)
        return {**outcome, "checkout": str(checkout), "branch": _text(branch),
                "delivery": WRITTEN_WAITING if written else DELIVERY_WAITING,
                "reason": "Git folder is read-only"}
    # Committed at delivery, once the push shows which branch may hold the commit.
    _check(checkout, _text(branch), source, before, row)
    return {**outcome, "checkout": str(checkout), "branch": _text(branch), "delivery": None}


def new_skill(row: Mapping[str, Any], item: Mapping[str, Any]) -> bool:
    """A new-skill lesson: its row or its carried item says `new_skill: true`."""
    return row.get("new_skill") is True or item.get("new_skill") is True


# The new-skill ask's choice that approves creating the skill; any other answer drops the lesson.
CREATE = "create the skill"
NO_ASK = {"asked": False, "delivered": False, "approved": False, "handed_off": False, "protected": False,
          "choices": [], "outcome": None}


def ask_record(module: Any, identity: Sequence[str]) -> dict[str, Any]:
    """What every session's ledger records about one new-skill lesson's ask: whether it was raised,
    delivered, answered yes and handed to the skill creator, and the choices it offered."""
    found = [outcome for session in module.ledger_sessions() for outcome in outcomes(module, session)
             if tuple(outcome["identity"]) == tuple(identity) and outcome["status"] == "asked"
             and not outcome.get("sweep_escalation")]
    if not found:
        return dict(NO_ASK)
    flags = {key: any(outcome.get(field) is True for outcome in found)
             for key, field in (("delivered", "ask_delivered"), ("approved", "approved"),
                                ("handed_off", "creator_handed_off"))}
    choices = next((outcome["choices"] for outcome in found
                    if isinstance(outcome.get("choices"), list) and outcome["choices"]), [])
    # The fullest record, so a new row keeps its delivery and the user's yes.
    fullest = max(found, key=lambda outcome: (outcome.get("creator_handed_off") is True,
                                              outcome.get("approved") is True, outcome.get("ask_delivered") is True))
    return {"asked": True, **flags, "protected": any(outcome.get("protected") is True for outcome in found),
            "choices": list(choices), "outcome": fullest}


def _is_new_skill(row: Mapping[str, Any], item: Mapping[str, Any], record: Mapping[str, Any]) -> bool:
    """A new-skill lesson: flagged on its row or item, or its ask was already raised (a protected
    target's ask is not a new-skill ask)."""
    return new_skill(row, item) or (record["asked"] and not record["protected"])


def _asks(row: Mapping[str, Any], item: Mapping[str, Any], record: Mapping[str, Any]) -> bool:
    """Whether this row raises the new-skill ask: only `apply` with no answer, never after the
    user's yes, and never while a delivered ask is still open.

    A skip, dictated or not, drops a new-skill lesson; an `approved` one waits for the skill creator.
    """
    return (row["recommend"] == "apply" and "answer" not in row and not record["approved"]
            and not record["delivered"] and _is_new_skill(row, item, record))


def _offered(row: Mapping[str, Any], item: Mapping[str, Any], record: Mapping[str, Any]) -> list[Any]:
    """The choices the user answered from: the recorded ask's, else the row's or the item's."""
    choices = record["choices"] or (row["choices"] if "choices" in row else item.get("choices"))
    return list(choices) if isinstance(choices, list) else []


def asking(item: Mapping[str, Any], choices: Sequence[str]) -> dict[str, Any]:
    """A new-skill lesson stays carried, whole, with the choices its ask offers the user; an ask
    is no yes, so it never carries `approved`."""
    kept = {key: value for key, value in copy.deepcopy(dict(item)).items() if key != "approved"}
    return {**kept, "new_skill": True, "choices": list(choices)}


def approve(item: Mapping[str, Any]) -> dict[str, Any]:
    """A new-skill lesson the user said yes to, `context` unchanged. Its ask is answered, so it
    carries no choices; the ledger keeps them."""
    kept = {key: value for key, value in copy.deepcopy(dict(item)).items() if key != "choices"}
    return {**kept, "new_skill": True, "approved": True}


def deliver_ask(module: Any, session_id: str, outcome: Mapping[str, Any], receipt: Any) -> None:
    """Record a delivered new-skill ask beside its outcome, so the open ask is not raised again."""
    _record(module, session_id, {**outcome, "ask_delivered": True, "receipt": receipt})


def _protected(row: Mapping[str, Any]) -> str | None:
    """The path a lesson would edit, when it or the source it traces to matches a protected glob."""
    globs = routing_rules()["protected_targets"]
    target = Path(row["target"]).expanduser()
    if not globs or not target.is_absolute():
        return None
    paths = [target.resolve()]
    try:
        paths.append(_source(target)[0].resolve())
    except LessonError:
        pass  # Several sources or a generated copy: _apply_one would refuse it anyway.
    return next((str(path) for path in paths if _compose_rules().protected_target(path, globs)), None)


def target_fingerprint(path: str) -> str | None:
    """A protected target's content hash; a later sweep assesses its lesson again only once it differs."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def proposal_text(item: Mapping[str, Any], outcome: Mapping[str, Any]) -> str:
    """A protected target's ask: the exact change, proposed and not applied, with no choices."""
    return (f"Lesson proposed, not applied: {outcome['target']} is a protected target, so it was not written "
            "or committed. Apply it through that repository's own authorized workflow; once it is in the file, "
            f"the next assessment drops the lesson. Change: {outcome['change']} "
            f"Edits: {json.dumps(outcome['edits'])} Evidence: {outcome['evidence']} "
            f"Lesson as recorded: {item.get('context')}")


def proposing(item: Mapping[str, Any], outcome: Mapping[str, Any]) -> dict[str, Any]:
    """A protected lesson stays carried, whole, with its proposed change and its ask text."""
    kept = {key: value for key, value in copy.deepcopy(dict(item)).items() if key != "approved"}
    proposed = {key: copy.deepcopy(outcome[key]) for key in ("identity", "target", "change", "edits", "evidence")}
    return {**kept, "proposed": proposed, "ask_text": proposal_text(item, outcome)}


def _with_ask(item: Mapping[str, Any], outcome: Mapping[str, Any]) -> dict[str, Any]:
    """Mark a carried lesson as applied, so no later wrap or successor applies it again.

    Its ask is text only, so choices the lesson was carried with do not travel with it.
    """
    kept = {key: value for key, value in item.items() if key != "choices"}
    return {**kept, "applied": True, "commit": outcome.get("commit"), "ask_text": ask_text(outcome)}


def apply(handoff: Mapping[str, Any], rows: Sequence[Mapping[str, Any]], module: Any,
          session_id: str) -> dict[str, Any]:
    """Apply, drop or fail each assessed lesson; return the payload without settled items.

    `rows` index the filing pass's list: open loops, then unrecorded session items.
    Lessons with no row stay carried. A lesson already applied is never applied again. Rows whose
    items share one session item identity are one lesson: the first row by index decides for every copy.
    A new-skill lesson is never applied: a row recommending `apply` makes it `asked`, carried with
    its choices, until the user answers; a delivered ask is not raised again. A row's `answer` is the
    user's answer to that ask, one of its choices: `create the skill` records the yes in the ledger,
    which alone approves it, and lists the proposal in `skill_creator_handoffs`; the ledger marks it
    handed off (`creator_handed_off`). Once marked, it is never handed off again: it stays carried
    and every later call lists it in `skill_creator_waiting`, until a `skip` reports the skill
    written, whatever answer a later row repeats. Any other answer drops it with that reason. A skip,
    dictated or not, drops it with its reason. A lesson whose target matches the lesson routing's
    `lesson-protected-targets` is never written either: it is `asked` with its exact change, listed
    in `protected_asked` until its ask is delivered, and reuses its recorded ask on every later call.
    """
    if not session_id:
        raise ValueError("apply-lessons requires a session id")
    resume = handoff.get("resume", {})
    loops = list(resume.get("open_loops", []))
    current = [item for item in handoff.get("session_items", []) if item.get("recorded") is not True]
    items = [*loops, *current]
    if not isinstance(rows, list) or not all(isinstance(row, Mapping) for row in rows):
        raise ValueError("lessons must be an array of objects")
    indices = [row.get("index") for row in rows]
    if len(set(indices)) != len(indices):
        duplicates = sorted({index for index in indices if indices.count(index) > 1}, key=repr)
        raise ValueError(f"lessons: one row per lesson; index {duplicates[0]!r} appears more than once")
    known = {tuple(outcome["identity"]): outcome for outcome in outcomes(module, session_id)}
    records: dict[int, dict[str, Any]] = {}

    def prior_of(item: Mapping[str, Any]) -> Mapping[str, Any] | None:
        identity = module.session_item_identity(item)
        return known.get(identity) if identity else None

    for row in rows:
        index = row.get("index")
        if type(index) is not int or not 0 <= index < len(items) or items[index].get("type") != "lesson":
            raise ValueError(f"lessons: index {index!r} does not name a lesson item")
        if row.get("recommend") not in ("apply", "skip"):
            raise ValueError(f"lessons: row {index}: recommend must be apply or skip")
        item, prior = items[index], prior_of(items[index])
        identity = module.session_item_identity(item)
        records[index] = (ask_record(module, identity) if identity and (
            new_skill(row, item) or "answer" in row or "proposed" in item
            or (prior or {}).get("status") == "asked") else dict(NO_ASK))
        record = records[index]
        skill = _is_new_skill(row, item, record)
        if "answer" in row:
            # No skill without the user's yes, and the yes only answers an ask that was raised.
            if not skill or not record["asked"]:
                raise ValueError(f"lessons: row {index}: an answer needs the new-skill lesson's ask raised first")
            if not isinstance(row["answer"], str) or row["answer"] not in _offered(row, item, record):
                raise ValueError(f"lessons: row {index}: answer must be one of the ask's choices")
            expected = "apply" if row["answer"] == CREATE else "skip"
            if row["recommend"] != expected:
                raise ValueError(f"lessons: row {index}: recommend {row['recommend']!r} contradicts the answer "
                                 f"{row['answer']!r}; that answer is recommend {expected!r}")
        elif skill and row["recommend"] == "apply":
            # A new skill is never written here: the user's yes comes first, through an ask.
            choices = _offered(row, item, record)
            if _asks(row, item, record) and (not isinstance(choices, list) or not choices
                                            or not all(isinstance(c, str) and c.strip() for c in choices)):
                raise ValueError(f"lessons: row {index}: a new-skill lesson requires the user's choices")
        elif row["recommend"] == "skip" and (skill or not row.get("dictated")):
            if not isinstance(row.get("reason"), str) or not row["reason"].strip():
                raise ValueError(f"lessons: row {index}: a skipped lesson requires its reason")
        else:
            edits = row.get("edits")
            if (any(not isinstance(row.get(field), str) or not row[field].strip()
                    for field in ("target", "change", "evidence"))
                    or not isinstance(edits, list) or not edits
                    or not all(isinstance(edit, Mapping) and isinstance(edit.get("new"), str) and edit["new"]
                               and ("old" not in edit or (isinstance(edit["old"], str) and edit["old"]))
                               for edit in edits)):
                raise ValueError(f"lessons: row {index}: an applied lesson requires target, change, evidence and edits")
    removed: list[Mapping[str, Any]] = []
    dropped: list[Mapping[str, Any]] = []
    annotated: dict[int, dict[str, Any]] = {}
    asked: list[int] = []
    proposals: list[int] = []
    creators: list[int] = []
    waiting: list[int] = []
    handed: set[tuple[str, ...]] = set()
    # Rows whose items share one session item identity are one lesson: the first row by index
    # decides, and its copies take its outcome, so it is written and committed once (hippocampus#165).
    first: dict[tuple[str, ...], int] = {}
    copies: dict[int, int] = {}
    for row in sorted(rows, key=lambda row: row["index"]):
        item = items[row["index"]]
        identity = module.session_item_identity(item)
        if identity is None:
            raise ValueError(f"lessons: item {row['index']} has no session item identity")
        if identity in first:
            copies[row["index"]] = first[identity]
            continue
        first[identity] = row["index"]
        prior = known.get(identity)
        if prior and prior["status"] == "dropped":
            dropped.append(item)
        if item.get("applied"):
            continue
        record = records[row["index"]]
        skill = _is_new_skill(row, item, record)
        if skill and not (prior and prior["status"] in ("applied", "dropped")):
            base = {**(record["outcome"] or {}), "identity": list(identity), "new_skill": True,
                    "change": row.get("change") or (record["outcome"] or {}).get("change") or item["context"],
                    "target": row.get("target") or (record["outcome"] or {}).get("target"),
                    "choices": _offered(row, item, record)}
            if row.get("answer") is not None and row["answer"] != CREATE:
                # Any answer but the yes drops it, below, with that reason.
                row = {**row, "reason": row.get("reason") or f"the user answered {row['answer']!r}"}
            elif row.get("answer") == CREATE or (row["recommend"] == "apply" and record["approved"]):
                # The yes, read from the ledger: carried without choices until a skip reports the skill
                # written. Handed to the skill creator once, marked in the ledger; no answer hands it again.
                annotated[row["index"]] = approve(item)
                if identity in handed:
                    continue
                handed.add(identity)
                if not record["handed_off"]:
                    creators.append(row["index"])
                    _record(module, session_id, {**base, "status": "asked", "approved": True,
                                                 "creator_handed_off": True,
                                                 **({"answer": row["answer"]} if "answer" in row else {})})
                else:
                    waiting.append(row["index"])
                continue
            elif row["recommend"] == "apply":
                if _asks(row, item, record):
                    annotated[row["index"]] = asking(item, _offered(row, item, record))
                    asked.append(row["index"])
                    if not (prior and prior["status"] == "asked"):
                        _record(module, session_id, {**base, "status": "asked", "evidence": row.get("evidence"),
                                                     "choices": _offered(row, item, record)})
                continue  # A delivered ask still open: unchanged until the user answers.
            # A skip drops it below, with its reason.
        elif prior and prior.get("delivery") in (WRITTEN_WAITING, DELIVERY_WAITING):
            continue
        elif prior and prior["status"] not in ("failed", "asked"):
            if prior.get("ask"):
                annotated[row["index"]] = _with_ask(item, prior)
            else:
                removed.append(item)
            continue
        outcome: dict[str, Any] = {"identity": list(identity), "evidence": row.get("evidence")}
        if row["recommend"] == "skip" and (skill or not row.get("dictated")):
            outcome.update(status="dropped", target=row.get("target"), change=row.get("change") or item["context"],
                           reason=row["reason"], **({"answer": row["answer"]} if "answer" in row else {}))
            removed.append(item)
            dropped.append(item)
        else:
            added = " ".join(edit["new"].strip() for edit in row["edits"])
            outcome.update(change=row["change"], added=added, dictated=bool(row.get("dictated")),
                           edits=[{key: edit[key] for key in ("old", "new") if edit.get(key)} for edit in row["edits"]])
            try:
                protected = _protected(row)
                if protected is None:
                    outcome.update(_apply_one(row), status="applied")
                else:
                    outcome.update(status="asked", protected=True, target=protected,
                                   target_sha256=target_fingerprint(protected))
            except (LessonError, OSError, ValueError, subprocess.SubprocessError) as error:
                outcome.update(status="failed", target=row["target"], error=str(error))
            except _compose_rules().ComposeError as error:  # A malformed Lesson routing section fails one lesson.
                outcome.update(status="failed", target=row["target"], error=str(error))
            if outcome["status"] == "asked":
                # A protected target is never written here: its exact change goes to one ask, reused
                # from the recorded one when this lesson was asked before.
                record = records[row["index"]]
                annotated[row["index"]] = proposing(item, outcome)
                if not record["delivered"]:
                    proposals.append(row["index"])
                # Recorded again when the target changed, so the sweep compares against its current content.
                if not (prior and prior["status"] == "asked"
                        and prior.get("target") == outcome["target"]
                        and prior.get("target_sha256") == outcome["target_sha256"]):
                    _record(module, session_id, {**(record["outcome"] or {}), **outcome})
                continue
            if outcome["status"] == "applied":
                outcome["ask"] = outcome.pop("always_loaded")
                # Its outcome is kept before anything else can fail; delivery commits it.
                _record(module, session_id, outcome)
                if outcome.get("checkout"):
                    module.touched_checkouts(session_id, [outcome["checkout"]])
                if outcome.get("delivery") in (WRITTEN_WAITING, DELIVERY_WAITING):
                    continue
                if outcome["ask"]:
                    annotated[row["index"]] = _with_ask(item, outcome)
                else:
                    removed.append(item)
                continue
        _record(module, session_id, outcome)
    for index, source in copies.items():
        if items[source] in removed:
            removed.append(items[index])
        if items[source] in dropped:
            dropped.append(items[index])
        if source in annotated:
            annotated[index] = annotated[source]
    result = copy.deepcopy(dict(handoff))
    if "resume" in result and "open_loops" in result["resume"]:
        result["resume"]["open_loops"] = [annotated.get(index, item) for index, item in enumerate(loops)
                                          if item not in removed]
    if current:
        offset = len(loops)
        kept = [annotated.get(offset + index, item) for index, item in enumerate(current) if item not in removed]
        result["session_items"] = [*(item for item in handoff["session_items"] if item.get("recorded") is True), *kept]
    module.settle_session_items(removed, session_id, settlement=lambda item: (
        ("dropped", "the lessons step skipped it") if item in dropped
        else ("applied", "the lessons step applied it")))
    module.retain_session_items(list(annotated.values()), session_id)
    result["lesson_outcomes"] = _public_outcomes(module, session_id)
    # Only the lessons this call asked about: the caller builds their asks and removes the key.
    result["new_skill_asked"] = [annotated[index] for index in asked]
    # Protected-target lessons this call proposed in an ask: none was written or committed.
    result["protected_asked"] = [annotated[index] for index in proposals]
    # Approved new-skill lessons: the agent hands each proposal, unchanged, to the skill creator.
    result["skill_creator_handoffs"] = [annotated[index] for index in creators]
    # Approved lessons already handed off, waiting for the skill, and where each proposal is kept.
    result["skill_creator_waiting"] = [{"proposal": annotated[index],
                                        "kept_in": "resume.open_loops" if index < len(loops) else "session_items"}
                                       for index in waiting]
    return result


def _remote(checkout: Path, branch: str) -> str | None:
    """The remote a push of this branch goes to, in git's own order of precedence."""
    remotes = _text(_git(checkout, "remote")).split()
    for key in (f"branch.{branch}.pushRemote", "remote.pushDefault", f"branch.{branch}.remote"):
        configured = _text(_git(checkout, "config", key))
        if configured in remotes:
            return configured
    return "origin" if "origin" in remotes else remotes[0] if len(remotes) == 1 else None


def _remote_url(checkout: Path, remote: str) -> str:
    url = _text(_git(checkout, "remote", "get-url", remote)).lower()
    return re.sub(r"\.git$", "", url.rstrip("/"))


def _requires_pull_request(checkout: Path, remote: str, rules: Mapping[str, Any]) -> bool:
    url = _remote_url(checkout, remote)
    return any(url.endswith((f"/{name}", f":{name}")) for name in rules["pull_requests"])


def _on_remote(checkout: Path, remote: str | None, branch: str, commit: str) -> bool:
    """Whether the selected remote's branch holds the commit; another remote's copy does not count."""
    return bool(remote) and _git(checkout, "merge-base", "--is-ancestor", commit,
                                 f"refs/remotes/{remote}/{branch}").returncode == 0


def _default_branch(checkout: Path, remote: str) -> str | None:
    head = _git(checkout, "symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD")
    return _text(head).removeprefix(f"{remote}/") if head.returncode == 0 else None


def _push(checkout: Path, remote: str, branch: str, tip: str, land: Any) -> tuple[bool, str, int, bool]:
    """Push the lessons' tip to the branch; when the remote moved, bring its commits in and push again, once.

    `land` commits the lessons on the checkout's branch. It runs once a push is accepted, or once
    one fails for any reason but a refused direct push, which leaves the checkout untouched for
    the pull request. The retry pushes a merge of the lessons with the remote's commits, built
    without touching the checkout; a merge keeps the commit named in the report and the ask.
    Returns whether it pushed, the error (or, once pushed, why the checkout's branch was not
    brought level with the remote), the attempts and whether it landed.
    """
    first = _git(checkout, "push", remote, f"{tip}:refs/heads/{branch}")
    if first.returncode == 0:
        land()
        return True, "", 1, True
    error = _error(first)
    if REFUSED_DIRECT.search(error):
        return False, error, 1, False
    current = _git(checkout, "symbolic-ref", "--short", "HEAD")
    if not REMOTE_MOVED.search(error) or current.returncode or _text(current) != branch:
        land()
        if not REMOTE_MOVED.search(error):
            return False, error, 1, True
        # A merge acts on the checked-out branch; bringing the remote's commits into another
        # branch would change work the lesson never touched.
        return False, (f"{error}; the checkout is on {_text(current) or 'a detached HEAD'}, not {branch}, "
                       "so the remote's commits were not brought in"), 1, True
    theirs = f"refs/remotes/{remote}/{branch}"
    fetched = _git(checkout, "fetch", remote, f"+refs/heads/{branch}:{theirs}")
    if fetched.returncode:
        land()
        return False, _error(fetched), 1, True
    merged = _git(checkout, "merge-tree", "--write-tree", tip, theirs)
    if merged.returncode:
        land()
        return False, (f"could not bring in the remote's commits: {_text(merged) or _error(merged)}; "
                       "listing this repository under lesson-pull-requests in the knowledge profile "
                       "avoids the direct push"), 1, True
    merge = _must(checkout, "commit-tree", _text(merged).splitlines()[0], "-p", tip, "-p", theirs,
                  "-m", f"Merge remote-tracking branch '{remote}/{branch}'")
    second = _git(checkout, "push", remote, f"{merge}:refs/heads/{branch}")
    if second.returncode:
        error = _error(second)
        if REFUSED_DIRECT.search(error):
            return False, error, 2, False
        land()
        return False, error, 2, True
    land()
    # The merge only adds the remote's commits to the lessons' tip, so the branch moves forward to it.
    brought = _git(checkout, "merge", "--ff-only", "-q", merge)
    note = "" if brought.returncode == 0 else (
        f"{branch} in the checkout was not brought level with the remote: {_error(brought)}; pull to bring it in")
    return True, note, 2, True


def _lesson_branch(session_id: str) -> str:
    """`lesson/<readable id>-<digest>`: readable, a valid ref, and distinct for distinct sessions.

    Dots are replaced too, so `..`, `.lock` and a leading dot cannot make an invalid ref; the
    digest of the exact id keeps two ids that read the same after replacement apart.
    """
    name = re.sub(r"-+", "-", re.sub(r"[^A-Za-z0-9_-]", "-", session_id)).strip("-")[:40]
    if not name:
        raise LessonError(f"session id {session_id!r} names no lesson branch")
    return f"{LESSON_BRANCHES}{name}-{hashlib.sha256(session_id.encode()).hexdigest()[:8]}"


def _pull_requests(checkout: Path, remote: str, session_id: str, rows: Sequence[Mapping[str, Any]],
                   command: str | None) -> list[dict[str, Any]]:
    """Deliver a wrap's lessons for one checkout on one lesson branch, with one pull request.

    The branch is cut from the remote's copy of the base branch, or continues the session's
    existing lesson branch, in a temporary worktree, so the user's checkout is not touched:
    a lesson delivered this way is never committed on the checkout's branch.
    Each lesson is re-applied from its edits as one commit of its own; the lessons stack, so
    two of them for one file do not conflict with each other when they merge. The user's
    command opens the request and owns how it merges; the package never merges. It reads one
    JSON request on stdin and prints the pull request's reference last.
    """
    if not command:
        raise LessonError("a pull request is required, but the knowledge profile's lesson routing names no lesson-pull-request-command")
    base = rows[0]["branch"]
    lesson_branch = _lesson_branch(session_id)
    _must(checkout, "fetch", remote, f"+refs/heads/{base}:refs/remotes/{remote}/{base}")
    existing = f"refs/remotes/{remote}/{lesson_branch}"
    continued = _git(checkout, "fetch", remote, f"+refs/heads/{lesson_branch}:{existing}").returncode == 0
    updates: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as directory:
        worktree = str(Path(directory) / "lesson")
        _must(checkout, "worktree", "add", "--detach", worktree, existing if continued else f"refs/remotes/{remote}/{base}")
        try:
            for row in rows:
                update: dict[str, Any] = {"lesson_branch": lesson_branch}
                try:
                    # One bad target fails its own row; the others still reach the branch.
                    update["lesson_path"] = _inside(checkout, row["target"]).as_posix()
                    if continued and row.get("lesson_commit") and _git(
                            worktree, "merge-base", "--is-ancestor", row["lesson_commit"], "HEAD").returncode == 0:
                        update["lesson_commit"] = row["lesson_commit"]
                    else:
                        update["lesson_commit"] = _reapply(checkout, worktree, row)
                except (LessonError, OSError, ValueError, subprocess.SubprocessError) as error:
                    update.pop("lesson_path", None)
                    update.update(delivery=_undelivered(row), error=f"{lesson_branch}: {error}")
                updates.append(update)
            if any("lesson_commit" in update for update in updates):
                _must(worktree, "push", remote, f"HEAD:refs/heads/{lesson_branch}")
                _git(checkout, "fetch", remote, f"+refs/heads/{lesson_branch}:{existing}")
        finally:
            _git(checkout, "worktree", "remove", "--force", worktree)
    delivered = [(row, update) for row, update in zip(rows, updates) if "lesson_commit" in update]
    if not delivered:
        return updates
    paths = [update.pop("lesson_path") for _, update in delivered]
    request = {"checkout": str(checkout), "remote": remote, "base": base, "branch": lesson_branch,
               "title": _message(delivered[0][0]["change"]) if len(delivered) == 1
               else f"lessons: {len(delivered)} applied at wrap",
               "body": "\n".join(f"- {_message(row['change'])} (`{path}`, {update['lesson_commit'][:12]})"
                                 for (row, update), path in zip(delivered, paths)),
               "lessons": [{"title": _message(row["change"]), "path": path, "commit": update["lesson_commit"]}
                           for (row, update), path in zip(delivered, paths)]}
    try:
        opened = subprocess.run(record_write.argv(command), cwd=str(checkout), input=json.dumps(request),
                                capture_output=True, text=True, timeout=120)
        reference = opened.stdout.strip().splitlines()[-1] if opened.stdout.strip() else ""
        if opened.returncode or not reference:
            raise LessonError(opened.stderr.strip() or f"the command exited {opened.returncode} with no reference")
    except (OSError, ValueError, subprocess.SubprocessError, LessonError) as error:
        for row, update in delivered:
            update.update(delivery=_undelivered(row),
                          error=f"pushed {lesson_branch}, but no pull request was opened: {error}")
        return updates
    for row, update in delivered:
        local = {"local_commit": row["commit"]} if row.get("commit") else {}
        update.update(commit=update.pop("lesson_commit"), **local, pull_request=reference,
                      delivery=PULL_REQUEST, error=None)
    return updates


def _inside(checkout: Path, target: str) -> Path:
    """A lesson target as a path inside its checkout, symlinks resolved on both sides."""
    try:
        return Path(target).resolve().relative_to(Path(checkout).resolve())
    except ValueError:
        raise LessonError(f"{target} is not inside {checkout}") from None


def _reapply(checkout: Path, worktree: str, row: Mapping[str, Any]) -> str:
    """Commit one lesson's edits on the lesson branch, from the branch's own copy of the file.

    A lesson that fails leaves nothing staged or changed, so the next lesson's commit holds
    only its own lines.
    """
    relative = _inside(checkout, row["target"])
    path = Path(worktree) / relative
    _inside(Path(worktree), str(path))
    if ".git" in relative.parts:
        raise LessonError("Git metadata is not a lesson target")
    before = path.read_bytes() if path.exists() else b""
    try:
        _write(path, before, _edited(before, row["edits"], "remote's file"))
        _must(worktree, "add", "--", relative.as_posix())
        _must(worktree, "commit", "-q", "-m", _message(row["change"]))
    except (LessonError, OSError, subprocess.SubprocessError):
        _git(worktree, "reset", "-q", "--hard", "HEAD")
        _git(worktree, "clean", "-q", "-fd", "--", relative.as_posix())
        raise
    return _must(worktree, "rev-parse", "HEAD")


def _undelivered(row: Mapping[str, Any]) -> str:
    """How an undelivered lesson stands: committed on the checkout's branch, or not committed at all."""
    return NOT_PUSHED if row.get("commit") else CARRIED


def _written_present(directory: Path, content: bytes, batches: Sequence[bytes] = ()) -> bool | None:
    """Would merging the lesson change this version? A conflict proves neither answer."""
    (directory / "current").write_bytes(content)
    result = subprocess.run(["git", "merge-file", "-p", "current", "before", "after"],
                            cwd=directory, capture_output=True, timeout=120,
                            env={"PATH": os.environ["PATH"], "GIT_CONFIG_GLOBAL": os.devnull,
                                 "GIT_CONFIG_SYSTEM": os.devnull, "GIT_CEILING_DIRECTORIES": str(directory.parent)})
    if result.returncode == 0:
        return result.stdout == content
    if not 1 <= result.returncode <= 127:
        raise LessonError("Git could not compare the written lesson")
    if not batches:
        return None
    # A combined edit proves presence only; it cannot prove any individual edit absent.
    after = (directory / "after").read_bytes()
    try:
        for batch in batches:
            (directory / "after").write_bytes(batch)
            if _written_present(directory, content) is True:
                return True
    finally:
        (directory / "after").write_bytes(after)
    return None


def _only_adds_lines(before: bytes, after: bytes) -> bool:
    """Preserve original lines byte-for-byte, allowing an unterminated last line to gain an ending."""
    remaining = iter(after.splitlines(keepends=True))
    return all(any(candidate == line or (not line.endswith((b'\r', b'\n'))
                                        and candidate.rstrip(b'\r\n') == line)
                   for candidate in remaining) for line in before.splitlines(keepends=True))


def _saved_revision(clean: Path, relative: str, commit: str, content: bytes,
                    row: Mapping[str, Any], links: Sequence[Mapping[str, Any]]) -> tuple[str | None, str | None]:
    """Return a remote receipt, or the reason presence is uncertain. Neither means clean absence."""
    evidence = row.get("written_content")
    if not isinstance(evidence, dict) or not isinstance(evidence.get("before"), str):
        return None, "Written lesson has no saved content evidence"
    before = bytes.fromhex(evidence["before"])
    directory = clean.parent
    (directory / "before").write_bytes(before)
    after = _edited(before, row["edits"], "saved file")
    (directory / "after").write_bytes(after)
    edits: dict[bytes, list[bytes]] = {}
    for link in links:
        if (link.get("target"), link.get("checkout"), link.get("branch")) != (row["target"], row["checkout"], row["branch"]):
            continue
        evidence_link = link.get("written_content")
        if not isinstance(evidence_link, dict) or not isinstance(evidence_link.get("before"), str):
            continue
        try:
            previous = bytes.fromhex(evidence_link["before"])
            following = _edited(previous, link["edits"], "saved file")
        except (KeyError, TypeError, ValueError, LessonError):
            continue
        if _only_adds_lines(previous, following):
            edits.setdefault(previous, []).append(following)
    batches: list[bytes] = []
    seen = {before, after}
    pending = [after] if _only_adds_lines(before, after) else []
    while pending:
        for following in edits.get(pending.pop(), []):
            if following not in seen:
                seen.add(following)
                batches.append(following)
                pending.append(following)
    present = _written_present(directory, content, batches)
    uncertain = present is None
    if present:
        return commit, None
    # The clone is unshallow. Limit comparisons to recent changes to this file since the write.
    head = evidence.get("head")
    if head != commit:
        if (not isinstance(head, str) or not re.fullmatch(r"[0-9a-f]{40,64}", head)
                or _git(clean, "merge-base", "--is-ancestor", head, commit).returncode):
            return None, "Cannot trace the remote branch back to the written lesson's starting commit"
        history = _must(clean, "--literal-pathspecs", "rev-list", "--full-history", "-65",
                        f"{head}..{commit}", "--", relative).splitlines()
        for revision in history[:64]:
            if revision == commit:
                continue
            historical = _written_present(directory, _blob(clean, revision, relative)[1], batches)
            if historical:
                return revision, None
            uncertain = uncertain or historical is None
        if len(history) > 64:
            return None, "More than 64 revisions of this file since the lesson was written"
    return None, "The lesson conflicts with a remote revision" if uncertain else None


def confirm_waiting(module: Any, session_id: str) -> None:
    rows = outcomes(module, session_id)
    if not any(row.get("delivery") == WRITTEN_WAITING for row in rows):
        return
    # Keep confirmed lessons as links, including those saved by another session.
    links = [row for session in module.ledger_sessions() for row in outcomes(module, session)]
    for row in rows:
        if row.get("delivery") != WRITTEN_WAITING:
            continue
        try:
            checkout = Path(row["checkout"])
            relative = _inside(checkout, row["target"]).as_posix()
            remote = _remote(checkout, row["branch"])
            url = _clone_url(checkout, remote) if remote else ""
            with tempfile.TemporaryDirectory() as temp, _clean_clone(url, Path(temp)) as clean:
                tip = _must(clean, "rev-parse", f"refs/remotes/origin/{row['branch']}")
                content = _blob(clean, tip, relative)[1]
                commit, uncertain = _saved_revision(clean, relative, tip, content, row, links)
                if commit:
                    _record(module, session_id, {**row, "delivery": "pushed", "commit": commit, "error": None})
                    continue
                target = Path(row["target"])
                working = target.read_bytes() if target.exists() else b""
                if not uncertain and _written_present(Path(temp), working) is False:
                    _record(module, session_id, {**row, "status": "failed", "delivery": None,
                                                "error": "Written lesson lost from working file and remote branch; offer again"})
                elif uncertain and working == content:
                    question = f"Reassess or discard the lesson for {relative}: {row['change']}?"
                    _record(module, session_id, {
                        "identity": row["identity"], "status": "asked", "sweep_escalation": True,
                        "reason": question, "assessment": {
                            "question": question, "choices": ["reassess", "discard"],
                            "recommendation": "reassess", "proposal": {"target": row["target"]},
                            "evidence": f"Working and remote files match. {uncertain}."}})
                elif uncertain and row.get("error") != uncertain:
                    _record(module, session_id, {**row, "error": uncertain})
        except (LessonError, OSError, ValueError, subprocess.SubprocessError) as error:
            _record(module, session_id, {**row, "error": str(error)})


def _clone_url(checkout: Path, remote: str) -> str:
    url = _must(checkout, "remote", "get-url", remote)
    # Local paths are relative to the source checkout, not the temporary clone.
    if ":" not in url and not Path(url).is_absolute():
        return str((checkout / url).resolve())
    return url


@contextmanager
def _clean_clone(url: str, directory: Path):
    # Never inherit executable Git settings or hooks from the agent's checkout.
    if not url or url.startswith("-") or (":" in url and not re.match(r"^(https://|ssh://|file://|[^/:]+@[^:]+:)", url)):
        raise LessonError("unsupported remote URL")
    helpers = []
    for scope in ("--system", "--global"):
        configured = _git(directory, "config", scope, "--includes", "--null", "--get-regexp",
                          r"^credential(\..*)?\.helper$")
        if configured.returncode not in (0, 1):
            raise LessonError(f"cannot read {scope} credential helpers: {_error(configured)}")
        for entry in configured.stdout.decode().split("\0"):
            if entry:
                helpers.append(tuple(entry.split("\n", 1)))
    clean = directory / "repository"
    credentials = [argument for key, value in helpers for argument in ("-c", f"{key}={value}")]
    _must(directory, *credentials, "-c", "core.hooksPath=/dev/null", "-c", "protocol.ext.allow=never",
          "clone", "--no-local", "--no-checkout", "--", url, str(clean),
          env={"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})
    for key, value in helpers:
        _must(clean, "config", "--add", key, value)
    _must(clean, "config", "core.hooksPath", os.devnull)
    _must(clean, "config", "user.name", "Lesson delivery")
    _must(clean, "config", "user.email", "lessons@example.invalid")
    token = _GIT_ENV.set({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})
    try:
        yield clean
    finally:
        _GIT_ENV.reset(token)


def deliver_waiting(module: Any, session_id: str, rules: Mapping[str, Any]) -> None:
    confirm_waiting(module, session_id)
    for row in outcomes(module, session_id):
        if row.get("delivery") != DELIVERY_WAITING:
            continue
        try:
            checkout = Path(row["checkout"])
            if ".." in Path(row["target"]).parts:
                raise LessonError("target contains parent traversal")
            relative = _inside(checkout, row["target"])
            if _protected(row):
                raise LessonError("protected target")
            remote = _remote(checkout, row["branch"])
            if not remote or not _requires_pull_request(checkout, remote, rules):
                raise LessonError("repository is not listed under lesson-pull-requests")
            with tempfile.TemporaryDirectory() as directory, _clean_clone(
                    _clone_url(checkout, remote), Path(directory)) as clean:
                mapped = {**row, "target": str(clean / relative)}
                updates = _pull_requests(clean, "origin", session_id, [mapped], rules["command"])
            update = updates[0]
            if update.get("delivery") != PULL_REQUEST:
                update["delivery"] = DELIVERY_WAITING
            _record(module, session_id, {**row, **update})
        except (LessonError, OSError, ValueError, subprocess.SubprocessError) as error:
            _record(module, session_id, {**row, "error": str(error)})


def deliver(module: Any, session_id: str, persist_bound: bool, rules: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Run after the persist binding: commit and deliver every undelivered lesson.

    A lesson is committed on the checkout's branch only when that branch's push is accepted, or
    when it fails for a reason other than a refused direct push (the remote moved, or nothing
    can push). A repository the lesson routing lists, or one that refuses the direct push, gets
    the lesson on a lesson branch with a pull request, and its checkout is untouched.
    """
    confirm_waiting(module, session_id)
    rows = [row for row in outcomes(module, session_id) if row["status"] == "applied" and row.get("checkout")
            and row.get("delivery") in (None, NOT_PUSHED, CARRIED)]
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault((row["checkout"], row["branch"]), []).append(row)
    requests: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for (path, branch), group in groups.items():
        checkout = Path(path)
        try:
            remote = _remote(checkout, branch)
            note: dict[str, Any] = {}
            if remote:
                default = _default_branch(checkout, remote)
                if default and default != branch:
                    note = {"default_branch": default, "note": f"Reaches {default} when {branch} does."}
            waiting = []
            for row in group:
                if row.get("commit") and _on_remote(checkout, remote, branch, row["commit"]):
                    _record(module, session_id, {**row, **note, "delivery": "pushed", "error": None})
                else:
                    waiting.append({**row, **note})
            if not waiting:
                continue
            listed = bool(remote) and _requires_pull_request(checkout, remote, rules)
            if listed and persist_bound:
                requests.setdefault((path, branch, remote), []).extend(waiting)
                continue
            reason = ("persist is unbound, so nothing pushes it" if not persist_bound
                      else "the repository has no remote" if not remote else None)
            if listed:
                # A listed repository's branch never holds a lesson commit, so it waits uncommitted.
                for row in waiting:
                    _record(module, session_id, {**row, "delivery": _undelivered(row), "error": reason})
                continue
            old, tip, built = _build(checkout, branch, [row for row in waiting if not row.get("commit")])
            notes: dict[int, dict[str, str]] = {}

            def land() -> None:
                notes.update(_land(checkout, branch, old, tip, built))

            if reason:
                land()
                pushed, error, attempts, landed = False, reason, 0, True
            else:
                pushed, error, attempts, landed = _push(checkout, remote, branch, tip, land)
            commits = {id(row): commit for row, commit in built}
            for row in waiting:
                made = commits.get(id(row))
                if isinstance(made, Exception):
                    _record(module, session_id, {**row, "delivery": CARRIED, "error": str(made)})
                    continue
                update = {**row, **notes.get(id(row), {}), **({"commit": made} if made and landed else {}),
                          **({"attempts": attempts} if attempts else {})}
                if pushed:
                    _record(module, session_id, {**update, "delivery": "pushed", "error": None,
                                                 **({"checkout_note": error} if error else {})})
                elif not landed or REFUSED_DIRECT.search(error):
                    requests.setdefault((path, branch, remote), []).append(update)
                else:
                    _record(module, session_id, {**update, "delivery": _undelivered(update), "error": error})
        except (LessonError, OSError, ValueError, subprocess.SubprocessError) as error:
            for row in group:
                _record(module, session_id, {**row, "delivery": _undelivered(row), "error": str(error)})
    for (checkout, _, remote), group in requests.items():
        try:
            updates = _pull_requests(Path(checkout), remote, session_id, group, rules["command"])
        except (LessonError, OSError, ValueError, subprocess.SubprocessError) as error:
            updates = [{"delivery": _undelivered(row), "error": str(error)} for row in group]
        for row, update in zip(group, updates):
            _record(module, session_id, {**row, **update})
    return _public_outcomes(module, session_id)


if __name__ == "__main__":
    if sys.argv[1:] != ["warn-retired"]:
        raise SystemExit("usage: lessons.py warn-retired")
    # install.sh decides whether its flow already warned; exit 10 tells it a retired owner was found.
    raise SystemExit(10 if print_retired() else 0)
