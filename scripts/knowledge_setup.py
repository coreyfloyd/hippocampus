#!/usr/bin/env python3
"""Plan and apply the complete knowledge setup for the configured knowledge profile, with approval.

The complete knowledge setup is a knowledge root with ``raw/``, ``output/``,
``docs/`` and ``wiki/``, the session cache ``wiki/hot.md``, the operation and
decision logs, and the two independent follow-up destinations, all recorded in a
valid knowledge profile. ``plan`` reports whether the configured profile already
has it, and the exact changes that would complete it, and writes nothing.
``apply`` recomputes the plan, refuses a changed plan, creates only what is
missing and writes the profile. Existing files, profile lines and body text are
kept; a released profile with ``wiki_enabled: false`` stays readable and is
upgraded only through an approved plan. The optional memory layer (``memory/`` and
``memory_enabled: true``) is planned only when the user chooses it with ``--memory on``.
The optional ``## Browser route`` body section is written only from ``--browser-route``.
"""
import argparse
import contextlib
import hashlib
import difflib
import importlib.util
import io
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


policy = _load("knowledge_policy_setup", HERE / "policy_setup.py")
reader = policy.reader
EXAMPLE = HERE.parent / "profiles/karpathy-wiki.example.md"
FOLDERS = ("raw", "output", "docs", "wiki")
BUILT_IN = FOLDERS  # Searched already; never a lookup addition.
# A new session cache starts from the package's shape (contracts/karpathy-wiki.md, Session cache).
SESSION_CACHE_TEMPLATE = pathlib.Path(__file__).resolve().parents[1] / "contracts/session-cache.md"
FILES = (("operation_log_file", "docs/log.md"), ("decision_log_file", "docs/DECISIONS.md"),
         ("hot_file", "wiki/hot.md"))
ROUTES = ("wiki_followup_destination", "artifact_followup_destination")
lookup_module = _load("knowledge_lookup", HERE / "lib/knowledge_lookup.py")
ROUTE_HEADING = "## Browser route"
# The section ends at the next level-one or level-two heading, so text after it is never replaced.
ROUTE_SECTION = re.compile(r"^## Browser route[ \t]*\n.*?(?=^#{1,2}[ \t]|\Z)", re.M | re.S)


def parsed(path):
    """The profile's frontmatter values, or the reader's refusal as an error."""
    errors = io.StringIO()
    try:
        with contextlib.redirect_stderr(errors):
            return reader.parse(path)
    except SystemExit:
        raise ValueError(f"{path}: {errors.getvalue().strip()}; repair it before set-up continues") from None


def unquoted(value):
    value = (value or "").strip()
    return value[1:-1].strip() if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'" else value


def placeholders():
    """The example profile's instructional destination text, which is never a configured route."""
    values = parsed(EXAMPLE)
    return {unquoted(values[key]) for key in ROUTES}


def kind(path):
    if path.is_dir():
        return "directory"
    return "file" if path.is_file() else "other" if path.exists() or path.is_symlink() else "absent"


def browser_route(text):
    """The text of the profile's one ``## Browser route`` section, or None."""
    sections = ROUTE_SECTION.findall(text or "")
    if len(sections) > 1:
        raise ValueError(f"the knowledge profile has more than one {ROUTE_HEADING!r} section; merge them first")
    return sections[0].split("\n", 1)[1].strip() or None if sections else None


def lookup_answer(base, current, lookup, problems, memory_on=False):
    """The section after the answer: each option replaces only its own part.

    Additions keep the given order with repeats collapsed; an unusable path is a conflict.
    """
    answer = dict(current)
    if lookup.get("clear"):
        answer.update(additions=[], tool=None)
    if lookup.get("tool"):
        answer["tool"] = lookup["tool"].strip() or None
    if lookup.get("prompt_reminder"):
        answer["prompt_reminder"] = lookup["prompt_reminder"] == "on"
    if not lookup.get("additions"):
        return answer
    rows = {}
    for item in lookup["additions"]:
        path, _, note = item.partition("=")
        path = path.strip().rstrip("/")
        target = base / path if base else None
        if not path or pathlib.PurePath(path).is_absolute() or "\n" in item or "`" in path:
            problems.append(f"lookup addition {path!r} must be a path relative to knowledge_root")
        elif base and not target.resolve().is_relative_to(base.resolve()):
            problems.append(f"lookup addition {path!r} is outside knowledge_root")
        elif pathlib.PurePath(path).parts[0] in BUILT_IN:
            problems.append(f"lookup addition {path!r} is a built-in location, searched already")
        elif memory_on and pathlib.PurePath(path).parts[0] == "memory":
            problems.append(f"lookup addition {path!r} is the memory layer, which improve-harness reviews; "
                            "it is not a lookup location while the memory layer is on")
        elif base and not (target.is_dir() or target.suffix == ".md" and target.is_file()):
            problems.append(f"lookup addition {path!r} is not a folder or Markdown index file in knowledge_root")
        else:
            rows.setdefault(path, note.strip() or None)
    answer["additions"] = [{"path": path, "note": note} for path, note in rows.items()]
    return answer


def plan(profile, root=None, routes=None, lookup=None, memory=None, research_vote=None, route_text=None):
    profile = pathlib.Path(profile)
    routes = {key: value for key, value in (routes or {}).items() if value is not None}
    original = profile.read_bytes().decode("utf-8") if profile.is_file() else None
    if original is None and profile.exists():
        raise ValueError(f"{profile} is not a file; move it away before set-up continues")
    values = parsed(profile) if original is not None else {}
    result = {"profile": str(profile), "profile_exists": original is not None, "needs": [], "conflicts": [],
              "create_directories": [], "create_files": [], "preserved": [], "profile_fields": []}
    fields, hot_path = {}, None

    def field(key, value):
        if values.get(key) != value:
            fields[key] = value
            result["profile_fields"].append({"field": key, "current": values.get(key), "proposed": value})

    if research_vote is not None:
        allowed = {"research_vote_policy", "research_vote_claim_limit", "research_vote_verifier_count"}
        if set(research_vote) - allowed:
            raise ValueError("unsupported research vote setting")
        effective = reader.research_vote_settings({**values, **research_vote})
        for key in research_vote:
            field(key, str(effective[key]))

    if original is None:
        field("profile_version", "4")
    elif values.get("profile_version") != "4":
        raise ValueError(f"{profile}: profile_version must be 4; repair it before set-up continues")
    root_value = root if root is not None else values.get("knowledge_root")
    if not root_value:
        result["needs"].append("knowledge_root: the absolute knowledge-root location")
    elif not pathlib.Path(root_value).is_absolute():
        raise ValueError(f"knowledge_root must be an absolute path: {root_value}")
    else:
        field("knowledge_root", root_value)
    if values.get("wiki_enabled") == "false":
        field("wiki_enabled", None)
    # The memory layer is the user's choice: only --memory changes it, and off keeps memory/ and its entries.
    memory_on = memory == "on" if memory else values.get("memory_enabled") == "true"
    result["memory"] = {"current": values.get("memory_enabled") == "true", "proposed": memory_on}
    if memory:
        field("memory_enabled", "true" if memory_on else None)
    for key, default in FILES:
        field(key, values.get(key) or default)
    unusable = placeholders()
    for key in ROUTES:
        value = routes.get(key, values.get(key))
        if not unquoted(value) or unquoted(value) in unusable:
            result["needs"].append(f"{key}: a concrete route another agent can follow "
                                   "(the example's instructional text is not one)")
        else:
            field(key, value)

    if root_value:
        base = pathlib.Path(root_value)
        resolved = base.resolve()
        if not base.exists() and not base.parent.is_dir():
            result["conflicts"].append(f"{base.parent} does not exist; create it or choose another root")
        directories = [base, *(base / name for name in FOLDERS), *([base / "memory"] if memory_on else [])]
        files = []
        for key, default in FILES:
            relative = pathlib.Path(values.get(key) or default)
            target = (base / relative).resolve()
            if relative.is_absolute() or not target.is_relative_to(resolved) or target == resolved:
                raise ValueError(f"{key} must name a file inside knowledge_root: {relative}")
            directories += [parent for parent in reversed((base / relative).parents) if parent.is_relative_to(base)]
            files.append(base / relative)
            if key == "hot_file":
                hot_path = str(base / relative)
        for path in dict.fromkeys(directories):
            state = kind(path)
            if state == "absent":
                result["create_directories"].append(str(path))
            elif state == "directory":
                result["preserved"].append(str(path))
            else:
                result["conflicts"].append(f"{path} exists and is not a directory; move it away")
        for path in files:
            state = kind(path)
            if state == "absent":
                result["create_files"].append(str(path))
            elif state == "file":
                result["preserved"].append(str(path))
            else:
                result["conflicts"].append(f"{path} exists and is not a file; move it away")

    proposed = original if original is not None else "---\n---\n"
    for key, value in fields.items():
        proposed = policy.with_field(proposed, key, value)
    # User search additions: detected folders are shown; only an explicit answer changes the section.
    base = pathlib.Path(root_value) if root_value and pathlib.Path(root_value).is_absolute() else None
    current = lookup_module.current(original)
    listed = {row["path"] for row in current["additions"]}
    detected = sorted(path.name for path in base.iterdir() if path.is_dir() and not path.name.startswith(".")
                      and path.name not in BUILT_IN and path.name not in listed
                      and not (memory_on and path.name == "memory")) if base and base.is_dir() else []
    result["lookup"] = {"detected": detected, "current": current, "proposed": None}
    if lookup is not None:
        answer = lookup_answer(base, current, lookup, result["conflicts"], memory_on)
        result["lookup"]["proposed"] = answer
        proposed = lookup_module.replaced(proposed, answer)
    # The browser route is the user's own text: only an approved --browser-route writes it.
    result["browser_route"] = {"current": browser_route(original), "proposed": None}
    if route_text is not None:
        route_text = route_text.strip()
        if not route_text or re.search(r"^#{1,2}\s", route_text, re.M):
            result["conflicts"].append("the browser route must be nonempty text without level-one or "
                                       "level-two headings")
        else:
            result["browser_route"]["proposed"] = route_text
            proposed = lookup_module.replace_section(proposed, ROUTE_SECTION, f"{ROUTE_HEADING}\n\n{route_text}\n")
    result["profile_diff"] = "".join(difflib.unified_diff(
        (original or "").splitlines(keepends=True), proposed.splitlines(keepends=True), str(profile), str(profile)))
    if original is not None and not result["profile_diff"]:
        result["preserved"].append(str(profile))
    current = None
    if not result["needs"] and not result["conflicts"]:
        # Validate the profile apply would write, counting what the plan creates, so an
        # approved plan is known to apply; a refusal is reported here, before approval.
        try:
            current = policy.checked(proposed, profile, require_wiki=True,
                                     planned=result["create_directories"] + result["create_files"])
        except ValueError as exc:
            result["conflicts"].append(f"the proposed profile would be refused: {exc}")
    result["ready"] = not result["needs"] and not result["conflicts"]
    changes = result["create_directories"] or result["create_files"] or result["profile_diff"]
    result["status"] = "complete" if result["ready"] and not changes else "incomplete"
    if current is None and original is not None:
        current = policy.compose.load_policy(profile)
    # A lesson routing problem is reported here, never hidden, and does not block the knowledge setup.
    result["problems"] = [current.routing_error] if current and current.routing_error else []
    result["file_states"] = {path: policy.state(pathlib.Path(path)) if kind(pathlib.Path(path)) != "directory"
                             else "directory" for path in sorted({str(profile), *result["preserved"],
                                                                  *result["create_directories"],
                                                                  *result["create_files"]})}
    payload = json.dumps(result, sort_keys=True)
    result["approval_fingerprint"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    result["_proposed"] = proposed
    result["_hot"] = hot_path
    return result


def apply(profile, fingerprint, root=None, routes=None, lookup=None, memory=None, research_vote=None, route_text=None):
    fresh = plan(profile, root, routes, lookup, memory, research_vote, route_text)
    if fresh["approval_fingerprint"] != fingerprint:
        raise ValueError("the approved knowledge setup changed; rerun plan and approve the new fingerprint")
    if not fresh["ready"]:
        raise ValueError("knowledge setup is incomplete: " + "; ".join(fresh["needs"] + fresh["conflicts"]))
    if fresh["status"] == "complete":
        return fresh
    profile = pathlib.Path(profile)
    created, committed = [], False
    try:
        for path in map(pathlib.Path, fresh["create_directories"]):
            path.mkdir()
            created.append(path)
        for path in map(pathlib.Path, fresh["create_files"]):
            with path.open("x", encoding="utf-8") as handle:
                if str(path) == fresh["_hot"]:
                    handle.write(SESSION_CACHE_TEMPLATE.read_text(encoding="utf-8"))
            created.append(path)
        policy.checked(fresh["_proposed"], profile, require_wiki=True)
        missing = [parent for parent in reversed(profile.parents) if not parent.exists()]
        for parent in missing:
            parent.mkdir()
            created.append(parent)
        policy.atomic_write(profile, fresh["_proposed"])
        committed = True
    finally:
        if not committed:
            for path in reversed(created):
                path.rmdir() if path.is_dir() else path.unlink()
    fresh["status"] = "complete"
    return fresh


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("plan", "apply"))
    parser.add_argument("--root", help="the absolute knowledge-root location to record")
    parser.add_argument("--wiki-followup", help="the route for wiki-maintenance follow-ups")
    parser.add_argument("--artifact-followup", help="the route for source-derived actions")
    parser.add_argument("--research-vote-policy", choices=("disabled", "on-request"))
    parser.add_argument("--research-vote-claim-limit", help="positive whole number of selected claims")
    parser.add_argument("--research-vote-verifier-count", help="positive whole number of verifiers per claim")
    parser.add_argument("--lookup-addition", action="append", default=[], metavar="PATH[=NOTE]",
                        help="a user search addition inside the knowledge root, in search order; repeat for each")
    parser.add_argument("--lookup-tool", help="the user's preferred search tool for the knowledge lookup")
    parser.add_argument("--lookup-clear", action="store_true", help="remove every user search addition and the tool")
    parser.add_argument("--lookup-prompt-reminder", choices=("on", "off"),
                        help="turn the lookup prompt reminder of both tools on or off")
    parser.add_argument("--memory", choices=("on", "off"),
                        help="the user's choice to turn the memory layer (memory/) on or off; off keeps memory/")
    parser.add_argument("--browser-route", metavar="TEXT",
                        help="the user's approved browser route, in plain language, for the profile's "
                             "'## Browser route' section; omit to keep the section as it is")
    parser.add_argument("--approval-fingerprint", help="fingerprint printed by the approved plan")
    args = parser.parse_args()
    lookup = None
    if args.lookup_clear and (args.lookup_addition or args.lookup_tool):
        parser.error("--lookup-clear cannot be combined with --lookup-addition or --lookup-tool")
    if args.lookup_clear or args.lookup_addition or args.lookup_tool or args.lookup_prompt_reminder:
        lookup = {"additions": args.lookup_addition, "tool": args.lookup_tool, "clear": args.lookup_clear,
                  "prompt_reminder": args.lookup_prompt_reminder}
    profile = policy.compose.profile_path()  # The one profile every knowledge reader reads.
    routes = {"wiki_followup_destination": args.wiki_followup,
              "artifact_followup_destination": args.artifact_followup}
    research_vote = {key: getattr(args, key) for key in
                     ("research_vote_policy", "research_vote_claim_limit", "research_vote_verifier_count")
                     if getattr(args, key) is not None} or None
    try:
        if args.command == "plan":
            result = plan(profile, args.root, routes, lookup, args.memory, research_vote, args.browser_route)
        else:
            if not args.approval_fingerprint:
                parser.error("apply requires --approval-fingerprint from the approved plan")
            result = apply(profile, args.approval_fingerprint, args.root, routes, lookup, args.memory, research_vote,
                           args.browser_route)
    except (OSError, ValueError, policy.compose.ComposeError) as exc:
        print(f"knowledge-setup: {exc}", file=sys.stderr)
        return 1
    result.pop("_proposed")
    result.pop("_hot")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
